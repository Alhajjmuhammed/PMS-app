"""
The copy of a restaurant order as a PDF: the same paper as the web page
(web/src/app/restaurant-charges/[id]/copy), for A4 and for receipt printers of 80 and 58 mm.
Everything comes from order_copy.view(); nothing is worked out here.
"""
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from apps.billing.documents import printable
from apps.billing.invoice_sw import translator
from apps.core.money import format_money

from .order_sw import MONTHS, TEXTS

PAPERS = {'a4': None, '80mm': 80, '58mm': 58}
PART = {
    'whole': 'The whole order was charged to this room.',
    'items': 'The bill was split by items. Only the items of this room are shown.',
    'equal': 'The bill was shared equally: this room has share {person} of {people}. The items are those of the whole order.',
    'equal_rest': 'What was left to pay of this order was shared equally: this room has share {person} of {people}. '
                  'The items are those of the whole order.',
    'amount': 'Only a part of this order was charged to this room. The items are those of the whole order.',
}
TYPES = {'delivery': 'Delivery', 'pickup': 'Pick up'}


def clock(at, lang):
    """'16 Dec 2026, 13:05' of a moment on the hotel's clock."""
    if not at:
        return ''
    at = datetime.fromisoformat(at) if isinstance(at, str) else at
    month = MONTHS[at.month - 1] if lang == 'sw' else f'{at:%b}'
    return f'{at.day} {month} {at:%Y, %H:%M}'


def render(order, now, lang='en', paper='a4'):
    """PDF (bytes). ``order``: order_copy.view(); ``now``: the hotel's clock."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    tr = translator(lang, TEXTS)
    roll = PAPERS[paper]
    size = {None: 10, 80: 8.5, 58: 7.5}[roll]
    side = (18 if roll is None else 4 if roll == 80 else 3) * mm
    width = (A4[0] if roll is None else roll * mm) - 2 * side
    normal = ParagraphStyle('n', parent=getSampleStyleSheet()['Normal'], fontSize=size, leading=size * 1.3)
    right = ParagraphStyle('r', parent=normal, alignment=TA_RIGHT)
    centre = ParagraphStyle('c', parent=normal, alignment=TA_CENTER)
    small = ParagraphStyle('s', parent=normal, fontSize=size - 1, leading=size * 1.2)
    big = ParagraphStyle('b', parent=centre, fontSize=size * 1.9, leading=size * 2.3)
    copy, money = order['copy'], lambda value: '' if value is None else format_money(value, order['currency'])
    tight = [('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
             ('TOPPADDING', (0, 0), (-1, -1), 1.5), ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5)]

    def p(text, style=normal, bold=False):
        text = escape(printable(text))
        return Paragraph(f'<b>{text}</b>' if bold else text, style)

    def pairs(rows, *style, left=.55):
        """[(label, value, bold)]"""
        return Table([[p(a, normal, b), p(v, right, b)] for a, v, b in rows], colWidths=[width * left, width * (1 - left)],
                     style=TableStyle([*tight, *style]))

    place = copy and (copy['table'] or tr(TYPES.get(copy['type'], '')))
    facts = [(tr(name), value, False) for name, value in (
        ('Restaurant', order['restaurant']), ('Order', order['order_number']),
        ('Ordered', clock(copy and copy['placed_at'], lang)), ('Table', place),
        ('Charged to the room', clock(order['charged_at'], lang)),
        ('Room and guest', ', '.join(filter(None, (tr('Room {number}', number=order['room']), order['guest'])))),
        ('Bill', order['folio_number']), ('Cashier', order['cashier'])) if value]
    by_items = bool(copy) and copy['part']['kind'] == 'items'
    figures = []
    if copy:
        sums = [('Subtotal', copy['subtotal']), ('Discount', f"-{copy['discount']}"), ('Service charge', copy['service_charge']),
                ('Delivery fee', copy['delivery_fee']), ('Tax', copy['tax']), ('Order total', copy['total'])]
        figures = [(tr(name), money(v), name == 'Order total') for name, v in sums
                   if Decimal(v) or name in ('Subtotal', 'Order total')]
    items = copy['items'] if copy else order['lines']

    def story():
        gap = Spacer(1, 3 * mm)
        mark = Table([[p(tr('COPY'), big, True)]], colWidths=[min(width, size * 14)], hAlign='CENTER',
                     style=TableStyle([('BOX', (0, 0), (-1, -1), 1.2, colors.black), ('TOPPADDING', (0, 0), (-1, -1), 2),
                                       ('BOTTOMPADDING', (0, 0), (-1, -1), 4)]))
        out = [p(order['hotel'], centre, True), Spacer(1, 1 * mm), mark, Spacer(1, 1.5 * mm),
               p(tr('Copy of a restaurant bill charged to room {number}', number=order['room']), centre, True),
               p(tr(order['not_fiscal']), centre, True), gap]
        back = order['taken_back']
        if back:
            text = [p(tr('This charge was taken back on {date}. The guest does not pay it.', date=clock(back['at'], lang)), normal, True)]
            why = ', '.join(filter(None, (back['reason'], back['by'])))
            out += [Table([[text + ([p(why)] if why else [])]], colWidths=[width],
                          style=TableStyle([('BOX', (0, 0), (-1, -1), 1, colors.black)])), gap]
        out += [pairs(facts, left=.4), gap]
        if copy:
            out.append(p(tr(PART[copy['part']['kind']], **{k: v for k, v in copy['part'].items() if k != 'kind'})))
        else:
            out.append(p(tr(order['missing']) + (' ' + tr('Only the items that came with the charge are known.') if items else '')))
        out.append(gap)
        if items:
            rows = [[p(tr('Item ordered'), bold=True), p(tr('Amount'), right, True)]]
            for x in items:
                count = f"{x['qty']} × {money(x['price'])}" if copy else f"× {x['qty']}"
                rows.append([[p(x['name']), p(count, small)], p(money(x['amount']), right)])
            out += [Table(rows, colWidths=[width * .62, width * .38], repeatRows=1, style=TableStyle([
                *tight, ('LINEABOVE', (0, 0), (-1, 0), .6, colors.black), ('LINEBELOW', (0, 0), (-1, 0), .6, colors.black),
                ('LINEBELOW', (0, 1), (-1, -1), .3, colors.HexColor('#94a3b8'))])), gap]
        if copy and copy['more']:
            out += [p(tr('{count} more items are not shown.', count=copy['more'])), gap]
        if copy and not by_items:
            out += [pairs(figures), gap]
        other = order['currency'] != order['currency_posted']
        charged = []
        if by_items and copy['rest'] is not None and Decimal(copy['rest']):
            charged.append((tr('Tax, fees, discounts and earlier payments'), money(copy['rest']), False))
        charged.append((tr('Charged to room {number}', number=order['room']), money(order['amount']), True))
        if Decimal(order['tax']) > 0:
            charged.append((tr('Tax in this amount'), money(order['tax']), False))
        if other:
            charged += [(tr('Rate used for this charge'), order['rate_text'], False),
                        (tr('On the hotel bill'), format_money(order['amount_posted'], order['currency_posted']), True)]
        out += [pairs(charged, ('LINEABOVE', (0, 0), (-1, 0), 1.2, colors.black), ('LINEBELOW', (0, -1), (-1, -1), 1.2, colors.black)), gap]
        if by_items:
            out += [p(tr('The whole order'), bold=True), pairs(figures), gap]
        if copy and copy['later']:
            text = tr('The restaurant sent this order on {date}, after the charge. It is the order as it was then.', date=clock(copy['taken_at'], lang))
            out += [p(text + (' ' + tr('The restaurant has changed it since the charge.') if copy['changed'] else ''), normal, copy['changed']), gap]
        out.append(p(tr('Printed by the hotel reception on {date}.', date=clock(now, lang)) + ' ' + tr(order['not_fiscal']),
                     ParagraphStyle('f', parent=small, alignment=TA_CENTER)))
        return out

    class End(Spacer):
        """Remembers where on the page it came: the end of the story."""
        def drawOn(self, canvas, x, y, _sW=0):
            self.y = y

    def build(height):
        """(PDF, how much of the page is used)"""
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=(A4[0] if roll is None else roll * mm, height), leftMargin=side - 6, rightMargin=side - 6,
                                topMargin=(14 if roll is None else 4) * mm, bottomMargin=(14 if roll is None else 8) * mm,
                                title=f"{tr('COPY')} {order['order_number']}", author=order['hotel'])
        end = End(1, 1)
        doc.build([*story(), end])
        return buffer.getvalue(), height - end.y if doc.page == 1 else height

    if roll is None:
        return build(A4[1])[0]
    # a receipt is one page, as long as what is on it: measured on a very long one first (a PDF page ends at 5 m)
    return build(max(80 * mm, build(5000 * mm)[1] + 13 * mm))[0]
