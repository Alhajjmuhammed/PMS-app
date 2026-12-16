"""
The guest's bill as a document: one builder for the web print page, the mobile app
and the PDF, so all three show the same hotel details, lines, taxes and totals.

Lines, payments and totals are the folio's current ones. An invoice gives the document
its number and dates; without one it is the guest's bill of the folio (no number is
made up). Nothing here is saved or recalculated.
"""
import re
import unicodedata
from collections import OrderedDict
from decimal import Decimal

from django.utils import timezone

from apps.core.business_date import property_tz
from apps.core.money import format_money
from apps.properties.places import NOT_FISCAL, word

from .exchange import folio_currencies
from .invoice_sw import translator
from .models import RESTAURANT_CATEGORY

CENT = Decimal('0.01')
RECEIPT = 'TRA receipt no.:'
VOIDED, VOIDED_START = 'Voided: {description}', 'Voided: '
# The lines the PMS writes itself; everything else is the hotel's own text and is printed as stored.
OWN_LINES = (
    (re.compile(r'Room rate for (?P<date>\d{4}-\d\d-\d\d) - Room (?P<room>.+)'), 'Room rate for {date} - Room {room}'),
    (re.compile(r'No-show penalty for (?P<number>\S+)'), 'No-show penalty for {number}'),
    (re.compile(r'POS Order #(?P<number>\d+) - (?P<outlet>.+)'), 'POS Order #{number} - {outlet}'),
    (re.compile(r'Guests (?P<new>\d+) instead of (?P<old>\d+): (?P<night>\d{4}-\d\d-\d\d) - Room (?P<room>.+)'),
     'Guests {new} instead of {old}: {night} - Room {room}'),   # taxes.follow_guests
    *((re.compile(rf'{name}(?: \((?P<percent>[\d.]+)%\))?'), name) for name in (
        'Discount on room', 'Discount on food and drinks', 'Discount on other charges')),   # adjustments.GROUPS
)
# Who gives the fiscal receipt for what a restaurant charged to the room: the hotel's setting.
RESTAURANT_RECEIPT = {
    'restaurant': 'Restaurant charges: fiscal receipt issued by the restaurant.',
    'hotel': 'Restaurant charges: fiscal receipt issued by the hotel.',
}


def _clean(*parts):
    return [p.strip() for p in parts if p and p.strip()]


def _words(charge):
    """The text of a line the PMS wrote itself as {'text', 'values'}, for a bill in the guest's language; or None."""
    voided = bool(charge.void_of_id) and charge.description.startswith(VOIDED_START)
    description = charge.description[len(VOIDED_START):] if voided else charge.description
    for pattern, text in OWN_LINES:
        if found := pattern.fullmatch(description):
            values = {name: value for name, value in found.groupdict().items() if value is not None}
            text = f'{text} ({{percent}}%)' if 'percent' in values else text
            return {'text': VOIDED_START + text if voided else text, 'values': values}
    return {'text': VOIDED, 'values': {'description': description}} if voided else None


def _num(value):
    """A decimal without trailing zeros: 18.00 -> '18', 2.50 -> '2.5'."""
    text = f'{Decimal(value):f}'
    return text.rstrip('0').rstrip('.') if '.' in text else text


def _address_lines(address, city='', state='', postal_code='', country=''):
    lines = _clean(*(address or '').splitlines())
    place = ' '.join(_clean(postal_code, city))
    return lines + _clean(', '.join(_clean(place, state, country)))


def hotel_block(hotel):
    """The hotel's details; empty ones are left out."""
    if hotel is None:
        return {'name': '', 'address': []}
    block = {
        'name': hotel.name,
        'address': _address_lines(hotel.address, hotel.city, hotel.state, hotel.postal_code, hotel.country),
        'phone': hotel.phone, 'email': hotel.email, 'website': hotel.website,
        'tin': hotel.tax_id, 'vrn': hotel.vrn,
        'zra_number': hotel.zra_number if hotel.location == 'ZANZIBAR' else '',
    }
    return {k: v for k, v in block.items() if v or k in ('name', 'address')}


def _bill_to(folio, invoice):
    guest = folio.guest.full_name
    reservation = folio.reservation
    company = folio.company or (reservation.company if reservation else None)
    written = (invoice.bill_to_name if invoice else '').strip()
    # A name typed on the invoice wins; the automatic one is just the guest's name.
    name = written if written and written != guest else (company.name if company else guest)
    address = (invoice.bill_to_address if invoice else '') or folio.billing_address
    lines = _clean(*address.splitlines())
    block = {'name': name, 'address': lines}
    if company and name == company.name:
        block['address'] = lines or _address_lines(company.address, company.city, country=company.country)
        if company.tax_id:
            block['tin'] = company.tax_id
    if name != guest:
        block['guest'] = guest
    return block


def _stay(folio, tz):
    from apps.frontdesk.models import CheckIn
    reservation = folio.reservation
    if reservation is None:
        return None
    # The days the guest really came and left, when known: not always the days that were booked.
    came, left = CheckIn.objects.filter(reservation=reservation).values_list(
        'check_in_time', 'check_out__check_out_time').first() or (None, None)
    check_in = timezone.localdate(came, tz) if came else reservation.check_in_date
    check_out = timezone.localdate(left, tz) if left else reservation.check_out_date
    rooms = sorted({r.room.room_number for r in reservation.rooms.all() if r.room})
    return {
        'rooms': rooms,
        'check_in': check_in.isoformat(),
        'check_out': check_out.isoformat(),
        'confirmation_number': reservation.confirmation_number,
    }


def tax_breakdown(charges, taxes):
    """
    The tax on the bill split by the hotel's configured taxes.

    A charge stores one tax amount. It is split over the active taxes of its kind (room
    or service) only when they add up to exactly that amount; otherwise (rates changed
    since, POS orders with untaxed items) it stays together as "Tax" - never guessed.
    """
    rows = OrderedDict()

    def add(key, name, rate, base, amount):
        row = rows.setdefault(key, {'name': name, 'rate': rate, 'taxable': Decimal('0'), 'amount': Decimal('0')})
        row['taxable'] += base
        row['amount'] += amount

    for charge in charges:
        total = charge.tax_amount or Decimal('0')
        if not total:
            continue
        if charge.tax_parts:   # written down when it was charged
            for part in charge.tax_parts:
                people = part.get('persons', 0)
                key = (part['tax'], part['name'], part['rate'])
                add(key, part['name'], part['rate'], charge.amount if not people else Decimal('0'), Decimal(part['amount']))
                if people:
                    rows[key]['persons'] = rows[key].get('persons', 0) + people
                    rows[key].setdefault('each', {})[(part['each'], part['currency'], part['fx'])] = True
            continue
        is_room = charge.charge_code.category == 'ROOM'
        mine = [t for t in taxes if not t.per_person and (t.applies_to_room if is_room else t.applies_to_services)]
        parts = [charge.amount * t.rate / 100 if t.is_percentage else -t.rate if charge.void_of_id else t.rate for t in mine]
        # The tax of a discount is its share of taxes that were each rounded: some cents more or less.
        slack = 1 if charge.discount_id else CENT
        if not parts or abs(sum(parts) - total) >= slack:
            add(None, 'Tax', None, charge.amount, total)
            continue
        parts = [p.quantize(CENT) for p in parts]
        parts[-1] = total - sum(parts[:-1])   # the rows add up to the tax charged
        for tax, part in zip(mine, parts):
            rate = _num(tax.rate) if tax.is_percentage else None
            add((tax.pk, tax.name, rate), tax.name, rate, charge.amount, part)
    out = [row for row in rows.values() if row['amount'] or row['taxable']]   # a voided charge leaves nothing
    if len(out) > 1:
        for row in out:
            if row['name'] == 'Tax' and row['rate'] is None:
                row['name'] = 'Other tax'
    for row in out:
        if 'persons' in row:
            row['detail'] = _per_person(row.pop('persons'), list(row.pop('each')))
    return out


PER_PERSON = '{count} guest nights x {amount}'
PER_PERSON_AT = '{count} guest nights x {amount} ({rate})'
GUEST_NIGHTS = '{count} guest nights'


def _per_person(count, each):
    """How a tax per person was worked out, as a text with its values: 6 guest nights x USD 3 (1 USD = 2,500 TZS)."""
    if len(each) > 1:   # the amount or the exchange rate changed during the stay
        return {'text': GUEST_NIGHTS, 'values': {'count': str(count)}}
    (amount, currency, fx), = each
    values = {'count': str(count), 'amount': f'{currency} {Decimal(amount):,f}'}
    return {'text': PER_PERSON_AT, 'values': {**values, 'rate': fx}} if fx else {'text': PER_PERSON, 'values': values}


def current_invoice(folio):
    """The folio's latest invoice that is not cancelled, or None."""
    live = [i for i in folio.invoices.all() if i.status != 'CANCELLED']
    return max(live, key=lambda i: i.pk) if live else None


def _payments(payments, received, tz):
    """
    The payments as printed. Only those with ``counts`` are part of what was paid: a
    voided one is listed but not counted, a refund counts as less (negative amount).
    """
    rows = []
    for p in payments:
        got = received.get(p.pk)
        company = p.company_account.company.name if p.company_account_id else ''
        rows.append({
            'date': timezone.localtime(p.payment_date, tz).strftime('%Y-%m-%d %H:%M'),
            'method': ' · '.join(_clean(p.get_payment_method_display(), company)),
            'reference': p.reference, 'amount': str(p.amount),
            'status': '' if p.status == 'COMPLETED' else p.get_status_display(),
            'counts': p.status == 'COMPLETED', 'refund': p.refund_of_id is not None,
            # What was handed over (or given back) when it was not the hotel's own currency.
            'received': got and {'currency': got['currency'], 'amount': got['amount'], 'rate_text': got['rate_text']},
        })
    return rows


def build_document(folio, invoice=None):
    """Plain data (strings, lists) ready for JSON and for render_pdf()."""
    hotel = folio.hotel
    tz = property_tz(hotel)
    money = folio_currencies(folio)
    second = money['second']
    charges = sorted(folio.charges.all(), key=lambda c: (c.charge_date, c.pk))
    # A discount that was cancelled is two lines that make nothing: not on the guest's bill.
    charges = [c for c in charges if not (c.discount_id and c.discount.cancelled_at)]
    discounts = sum((c.amount for c in charges if c.discount_id), Decimal('0'))
    payments = sorted(folio.payments.all(), key=lambda p: (p.payment_date, p.pk))
    taxes = [t for t in hotel.taxes.all() if t.is_active] if hotel else []
    total = folio.total_charges + folio.total_taxes
    refunded = -sum((p.amount for p in payments if p.status == 'COMPLETED' and p.refund_of_id), Decimal('0'))
    receipts = [r for r in folio.fiscal_receipts.all() if not r.is_removed]
    cancelled = invoice is not None and invoice.status == 'CANCELLED'
    # What things are called: as when the invoice was made, else as where the hotel is now.
    place = invoice.place if invoice else getattr(hotel, 'location', '')
    restaurant = {c.pk for c in charges if c.charge_code.category == RESTAURANT_CATEGORY}
    if restaurant:
        from apps.poslink.services import TAX_NOTE, line_words, order_behind, settings_of
    return {
        'title': ('Cancelled invoice' if cancelled else 'Invoice') if invoice else 'Guest bill',
        'number': invoice.invoice_number if invoice else '',
        'invoice_id': invoice.pk if invoice else None,
        'status': invoice.status if invoice else '',
        'date': (invoice.invoice_date if invoice else timezone.localdate(timezone=tz)).isoformat(),
        'due_date': invoice.due_date.isoformat() if invoice and invoice.due_date else '',
        'folio_id': folio.pk,
        'folio_number': folio.folio_number,
        'currency': money['currency'],
        'labels': {'tin': word(place, 'TIN:'), 'vrn': word(place, 'VRN:')},
        'hotel': hotel_block(hotel),
        'bill_to': _bill_to(folio, invoice),
        'stay': _stay(folio, tz),
        'lines': [{
            'date': c.charge_date.isoformat(), 'description': c.description, 'quantity': _num(c.quantity),
            'unit_price': str(c.unit_price), 'amount': str(c.amount), 'tax_amount': str(c.tax_amount),
            'discount': c.discount_id is not None,
            **({'note': TAX_NOTE, **order_behind(c)} if c.pk in restaurant else {}),
            **({'words': own} if (own := _words(c)) else {}),
            **({'words': words} if c.pk in restaurant and (words := line_words(c.description)) else {}),
        } for c in charges],
        **({'restaurant_receipt': word(place, RESTAURANT_RECEIPT[settings_of(hotel).receipt_by])} if restaurant else {}),
        # Charges before discounts, and the discounts (below zero); '' without a discount.
        'charges_total': str(folio.total_charges - discounts) if discounts else '',
        'discount_total': str(discounts) if discounts else '',
        'subtotal': str(folio.total_charges),
        'taxes': [{**t, 'taxable': str(t['taxable']), 'amount': str(t['amount'])}
                  for t in tax_breakdown(charges, taxes)],
        'tax_total': str(folio.total_taxes),
        'total': str(total),
        # The same in the second currency the hotel takes, at its rate; None without one.
        'second': second and {k: second[k] for k in ('currency', 'rate_text', 'total', 'balance')},
        'payments': _payments(payments, money['payments'], tz),
        'paid': str(folio.total_payments),           # what was received minus what was given back
        'refunded': str(refunded) if refunded else '',
        'balance': money['amount_due'],              # without a leftover too small to pay
        # Receipts staff issued on the hotel's EFD / VFD and recorded; this document is never one.
        'fiscal_receipts': [{
            # only where it is not the TRA's
            **({'label': word(r.place, RECEIPT)} if word(r.place, RECEIPT) != RECEIPT else {}),
            'number': r.receipt_number, 'code': r.verification_code, 'url': r.verification_url,
            'date': f'{r.receipt_date.isoformat()} {r.receipt_time:%H:%M}',
        } for r in receipts],
        'not_fiscal': '' if receipts else word(place, NOT_FISCAL),
        # The amount the invoice was made for, when the folio has changed since.
        'invoiced_total': str(invoice.total) if invoice and invoice.total != total else '',
    }


# letters that are not a plain letter with a mark
PLAIN = str.maketrans({'Ł': 'L', 'ł': 'l', 'Đ': 'D', 'đ': 'd', 'ı': 'i', 'Ŋ': 'N', 'ŋ': 'n', 'Ɓ': 'B', 'ɓ': 'b', 'Ɗ': 'D',
                       'ɗ': 'd', 'Ħ': 'H', 'ħ': 'h', 'ʼ': "'", 'ʻ': "'"})


def printable(text):
    """
    The PDF font has the Western European letters only and prints a black box for any other.
    A name like Ngũgĩ or Łukasz is printed as Ngugi, Lukasz; other scripts cannot be helped here.
    """
    def one(char):
        try:
            char.encode('cp1252')
            return char
        except UnicodeEncodeError:
            plain = ''.join(c for c in unicodedata.normalize('NFKD', char.translate(PLAIN)) if not unicodedata.combining(c))
            return plain if plain.isascii() else char
    return ''.join(one(c) for c in unicodedata.normalize('NFC', str(text)))


def render_pdf(doc, lang='en'):
    """The document as an A4 PDF (bytes), in English or Swahili (lang='sw')."""
    from io import BytesIO
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    tr = translator(lang)
    title = tr(doc['title'])
    base = getSampleStyleSheet()['Normal']
    normal = ParagraphStyle('n', parent=base, fontSize=9, leading=12)
    right = ParagraphStyle('r', parent=normal, alignment=TA_RIGHT)
    small = ParagraphStyle('s', parent=normal, fontSize=8, leading=10, textColor=colors.HexColor('#475569'))
    big = ParagraphStyle('b', parent=normal, fontSize=15, leading=19)
    grey, light = colors.HexColor('#94a3b8'), colors.HexColor('#f1f5f9')

    def p(text, style=normal, bold=False):
        text = escape(printable(text))
        return Paragraph(f'<b>{text}</b>' if bold else text, style)

    def labelled(label, value, style=normal):
        return Paragraph(f'<b>{escape(tr(label))}</b> {escape(printable(value))}', style)

    def cash(value):
        return format_money(value, doc['currency'])

    buffer = BytesIO()
    width = A4[0] - 36 * mm
    pdf = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm,
                            title=f"{title} {doc['number'] or doc['folio_number']}",
                            author=doc['hotel']['name'])
    plain = TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 0),
                        ('RIGHTPADDING', (0, 0), (-1, -1), 0)])

    hotel = doc['hotel']
    left = [p(hotel['name'], big, bold=True)] + [p(line) for line in hotel['address']]
    left += [labelled(label, hotel[key]) for key, label in
             (('phone', 'Phone:'), ('email', 'Email:'), ('website', 'Website:'), ('tin', doc['labels']['tin']),
              ('vrn', doc['labels']['vrn']), ('zra_number', 'ZRA no.:'))
             if key in hotel]
    facts = [(tr('{title} no.:', title=title), doc['number']), ('Date:', doc['date']), ('Due date:', doc['due_date']),
             ('Folio:', doc['folio_number'])]
    head_right = [p(title.upper(), ParagraphStyle('t', parent=big, alignment=TA_RIGHT), bold=True)]
    head_right += [labelled(label, value, right) for label, value in facts if value]

    bill_to = doc['bill_to']
    to = [p(tr('Bill to'), small), p(bill_to['name'], bold=True)] + [p(line) for line in bill_to['address']]
    to += [labelled(label, bill_to[key]) for key, label in (('tin', doc['labels']['tin']), ('guest', 'Guest:')) if bill_to.get(key)]
    stay = []
    if doc['stay']:
        s = doc['stay']
        stay = [p(tr('Stay'), small)] + [labelled(label, value) for label, value in (
            ('Room:', ', '.join(s['rooms'])), ('Check-in:', s['check_in']), ('Check-out:', s['check_out']),
            ('Booking:', s['confirmation_number'])) if value]

    story = [
        Table([[left, head_right]], colWidths=[width * .58, width * .42], style=plain), Spacer(1, 6 * mm),
        Table([[to, stay]], colWidths=[width * .58, width * .42], style=plain), Spacer(1, 6 * mm),
    ]

    rows = [[p(tr('Date'), bold=True), p(tr('Description'), bold=True), p(tr('Qty'), right, True),
             p(tr('Unit price'), right, True), p(tr('Amount'), right, True)]]
    for line in doc['lines']:
        words = line.get('words')
        what = [p(tr(words['text'], **words['values']) if words else line['description'])] + ([p(tr(line['note']), small)] if line.get('note') else [])
        rows.append([p(line['date']), what, p(line['quantity'], right),
                     p(cash(line['unit_price']), right), p(cash(line['amount']), right)])
    if not doc['lines']:
        rows.append([p(''), p(tr('No charges')), '', '', ''])
    story += [Table(rows, colWidths=[22 * mm, width - 100 * mm, 14 * mm, 32 * mm, 32 * mm], repeatRows=1,
                    style=TableStyle([('BACKGROUND', (0, 0), (-1, 0), light), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                      ('LINEBELOW', (0, 0), (-1, -1), .4, grey)])), Spacer(1, 4 * mm)]

    totals = []
    if doc['discount_total']:
        totals += [(tr('Charges'), cash(doc['charges_total']), False),
                   (tr('Discount'), cash(doc['discount_total']), False)]
    totals.append((tr('Subtotal'), cash(doc['subtotal']), False))
    for tax in doc['taxes']:
        name = tr(tax['name']) + (f" {tax['rate']}%" if tax['rate'] else '')
        how = tax.get('detail')
        totals.append((f"{name}: {tr(how['text'], **how['values'])}" if how else
                       tr('{name} on {amount}', name=name, amount=cash(tax['taxable'])), cash(tax['amount']), False))
    if len(doc['taxes']) > 1:
        totals.append((tr('Total tax'), cash(doc['tax_total']), False))
    totals.append((tr('Total'), cash(doc['total']), True))
    second, balance = doc['second'], Decimal(doc['balance'])
    if second:
        totals.append((tr('Total in {currency} ({rate})', currency=second['currency'], rate=second['rate_text']),
                       format_money(second['total'], second['currency']), False))
    totals.append((tr('Paid'), cash(Decimal(doc['paid']) + Decimal(doc['refunded'] or 0)), False))
    if doc['refunded']:
        totals.append((tr('Refunded'), cash(-Decimal(doc['refunded'])), False))
    totals.append((tr('The hotel owes the guest' if balance < 0 else 'Balance due'), cash(abs(balance)), True))
    if second and balance:
        totals.append((tr('In {currency}', currency=second['currency']),
                       format_money(abs(Decimal(second['balance'])), second['currency']), False))
    lines_above = [('LINEABOVE', (0, i), (-1, i), .6, grey) for i, row in enumerate(totals) if row[2]]
    story.append(Table([[p(a, right, b), p(v, right, b)] for a, v, b in totals], hAlign='RIGHT',
                       colWidths=[82 * mm, 38 * mm],
                       style=TableStyle([('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
                                         *lines_above])))

    if doc['payments']:
        story += [Spacer(1, 4 * mm), p(tr('Payments'), bold=True), Spacer(1, 1 * mm)]
        rows = []
        for x in doc['payments']:
            # "City Ledger · Safari Ltd": the method in the guest's language, the company's name as it is
            method = ' · '.join(tr(part) for part in x['method'].split(' · '))
            what = [p((f"{tr('Refund')} · " if x['refund'] else '') + method
                      + (f" ({tr(x['status'])})" if x['status'] else ''))]
            got = x['received']
            if got:
                what.append(p(tr('Given back {amount} ({rate})' if x['refund'] else 'Received {amount} ({rate})',
                                 amount=format_money(abs(Decimal(got['amount'])), got['currency']),
                                 rate=got['rate_text']), small))
            amount = cash(x['amount'])
            # crossed out: it does not count
            shown = p(amount, right) if x['counts'] else Paragraph(f'<strike>{escape(amount)}</strike>', right)
            rows.append([p(x['date']), what, p(x['reference']), shown])
        story.append(Table(rows, colWidths=[32 * mm, 66 * mm, width - 130 * mm, 32 * mm],
                           style=TableStyle([('LINEBELOW', (0, 0), (-1, -1), .4, grey),
                                             ('VALIGN', (0, 0), (-1, -1), 'TOP')])))
    story.append(Spacer(1, 5 * mm))
    for r in doc['fiscal_receipts']:
        story.append(Paragraph(
            f"<b>{tr(r.get('label', RECEIPT))}</b> {escape(r['number'])} &nbsp; <b>{tr('Verification code:')}</b> {escape(r['code'])}"
            f" &nbsp; <b>{tr('Date:')}</b> {r['date']}", normal))
        if r['url']:
            story.append(p(r['url'], small))
    if doc.get('restaurant_receipt'):
        story.append(p(tr(doc['restaurant_receipt']), small))
    if doc['not_fiscal']:
        story.append(p(tr(doc['not_fiscal']), bold=True))
    if doc['invoiced_total']:
        story += [Spacer(1, 4 * mm), p(changed_note(doc, tr), small)]

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 8)
        canvas.setFillColor(grey)
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, tr('Page {page}', page=canvas.getPageNumber()))
        canvas.restoreState()

    pdf.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def changed_note(doc, tr):
    return tr('This invoice was made for {amount}. The bill has changed since; the amounts above are the current ones.',
              amount=format_money(doc['invoiced_total'], doc['currency']))
