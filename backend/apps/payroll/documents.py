"""
A payslip to look at, print or download: one builder for the web page and the PDF.
Everything comes from what was stored with the payslip; nothing is worked out again.
"""
import calendar

from apps.billing.documents import hotel_block, printable
from apps.billing.invoice_sw import translator
from apps.core.money import format_money
from apps.properties.places import word

from .models import Employee, PayRun
from .payslip_sw import TEXTS

NAMES = {
    'BASIC': 'Basic pay', 'ABSENCE': 'Unpaid absence', 'OVERTIME': 'Overtime', 'SERVICE_CHARGE': 'Service charge',
    'ADJUSTMENT': 'Correction', 'PENSION': 'NSSF', 'PAYE': 'PAYE (income tax)',
    'STUDENT_LOAN': 'HESLB (student loan)', 'SDL': 'SDL', 'WCF': 'WCF',
}


def name_of_line(code, place):
    """In the words of the place the run was made for; they stay when the hotel's setting changes."""
    if code == 'HEALTH':
        return 'ZHSF (health fund)' if place == 'ZANZIBAR' else 'Health fund'
    return word(place, NAMES.get(code, ''))


def _lines(slip, group):
    """label: a word of the system (translated); name: typed by the hotel (as it is)."""
    out = []
    for x in slip.lines:
        if x['group'] != group:
            continue
        note = dict(x.get('note') or {})
        out.append({'label': name_of_line(x['code'], slip.run.place), 'name': x['name'], 'note': note.pop('text', ''),
                    'values': note, 'amount': x['amount']})
    return out


PER = {'MONTHLY': 'per month', 'DAILY': 'per day', 'HOURLY': 'per hour'}


def _agreed(slip):
    """What was agreed in another currency and what it became, with the rate; [] for a pay in shillings."""
    out = []
    for x in slip.inputs.get('agreed', []):
        basic = x['code'] == 'BASIC'
        split = basic and x['basis'] == 'MONTHLY' and x['days'] != slip.inputs['days_employed']
        out.append({
            'label': 'Basic pay' if basic else 'Correction' if x['code'] == 'ADJUSTMENT' else '', 'name': x['name'],
            'per': PER[x['basis']] if basic else '',
            'note': '{days} of {total} days' if split else '',
            'values': {'days': str(x['days']), 'total': str(slip.inputs['month_days'])} if split else {},
            'currency': x['currency'], 'amount': x['amount'], 'shillings': x['shillings'],
        })
    return out


def build_payslip(slip):
    run, person = slip.run, slip.person
    hotel = hotel_block(run.property)
    hotel.pop('vrn', None)
    hotel.pop('website', None)
    hotel.pop('zra_number', None)
    methods = dict(Employee.PayMethod.choices)
    account = {'BANK': ' '.join(filter(None, (person.get('bank_name'), person.get('bank_account')))),
               'MOBILE': person.get('mobile_number', '')}.get(person.get('pay_method'), '')
    paid = run.status == PayRun.Status.PAID
    return {
        'id': slip.pk, 'run': run.pk, 'status': run.status, 'final': run.is_final,
        'year': run.month.year, 'month': calendar.month_name[run.month.month], 'currency': run.currency,
        'hotel': hotel,
        'labels': {key: word(run.place, text) for key, text in (
            ('tin', 'TIN:'), ('pension', 'NSSF no.:'), ('student_loan', 'HESLB no.:'))},
        'employee': {k: person.get(k, '') for k in (
            'name', 'number', 'job_title', 'department', 'tin', 'nssf_number', 'student_loan_number')},
        'pay_method': methods.get(person.get('pay_method'), ''), 'account': account,
        # agreed in another currency: the amounts, and the rate(s) they were turned into shillings with
        'agreed': _agreed(slip), 'rates': sorted({x['rate'] for x in slip.inputs.get('agreed', [])}),
        'earnings': _lines(slip, 'earning'), 'deductions': _lines(slip, 'deduction'),
        'employer': _lines(slip, 'employer'),
        'gross': str(slip.gross), 'taxable': str(slip.taxable), 'total_deductions': str(slip.total_deductions),
        'net': str(slip.net),
        'paid_on': run.paid_on.isoformat() if paid and run.paid_on else '',
        'reference': run.paid_reference if paid else '',
    }


def render_payslips(docs, lang='en'):
    """Payslips as one A4 PDF (bytes), each on a page of its own, in English or Swahili (lang='sw')."""
    from io import BytesIO
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    tr = translator(lang, TEXTS)
    base = getSampleStyleSheet()['Normal']
    normal = ParagraphStyle('n', parent=base, fontSize=9, leading=12)
    right = ParagraphStyle('r', parent=normal, alignment=TA_RIGHT)
    small = ParagraphStyle('s', parent=normal, fontSize=8, leading=10, textColor=colors.HexColor('#475569'))
    big = ParagraphStyle('b', parent=normal, fontSize=15, leading=19)
    grey, light = colors.HexColor('#94a3b8'), colors.HexColor('#f1f5f9')
    width = A4[0] - 36 * mm

    def p(text, style=normal, bold=False):
        text = escape(printable(text))
        return Paragraph(f'<b>{text}</b>' if bold else text, style)

    def fact(label, value, style=normal):
        return Paragraph(f'<b>{escape(tr(label))}</b> {escape(printable(value))}', style)

    def one(doc):
        def cash(value):
            return format_money(value, doc['currency'])

        def table(title, rows, total=None, hint=''):
            body = [[p(tr(title), bold=True), '']]
            for x in rows:
                name = ' · '.join(filter(None, (tr(x['label']) if x['label'] else '', x['name'])))
                note = tr(x['note'], **x['values']) if x['note'] else ''
                body.append([[p(name)] + ([p(note, small)] if note else []), p(cash(x['amount']), right)])
            if total:
                body.append([p(tr(total[0]), bold=True), p(cash(total[1]), right, True)])
            if hint:
                body.append([p(tr(hint), small), ''])
            return [Table(body, colWidths=[width - 45 * mm, 45 * mm], style=TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), light), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LINEBELOW', (0, 0), (-1, -1), .4, grey)])), Spacer(1, 4 * mm)]

        hotel, who = doc['hotel'], doc['employee']
        month = f"{tr(doc['month'])} {doc['year']}"
        title = tr('Payslip')
        plain = TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 0),
                            ('RIGHTPADDING', (0, 0), (-1, -1), 0)])
        left = [p(hotel['name'], big, bold=True)] + [p(line) for line in hotel['address']]
        left += [fact(label, hotel[key]) for key, label in (('phone', 'Phone:'), ('email', 'Email:'), ('tin', doc['labels']['tin'])) if key in hotel]
        head = [p(title.upper(), ParagraphStyle('t', parent=big, alignment=TA_RIGHT), bold=True), fact('Month:', month, right)]
        person = [p(tr('Employee'), small), p(who['name'], bold=True)] + [fact(label, who[key]) for key, label in (
            ('number', 'Staff no.:'), ('job_title', 'Job:'), ('department', 'Department:')) if who[key]]
        numbers = [fact(label, value) for label, value in (
            (doc['labels']['tin'], who['tin']), (doc['labels']['pension'], who['nssf_number']),
            (doc['labels']['student_loan'], who['student_loan_number']),
            ('Paid by:', ' · '.join(filter(None, (tr(doc['pay_method']), doc['account'])))),
            ('Paid on:', doc['paid_on']), ('Reference:', doc['reference'])) if value]

        story = [Table([[left, head]], colWidths=[width * .58, width * .42], style=plain), Spacer(1, 5 * mm)]
        if not doc['final']:
            story += [p(tr('Draft') + ': ' + tr('This pay is not approved yet.'), bold=True), Spacer(1, 3 * mm)]
        story += [Table([[person, numbers]], colWidths=[width * .5, width * .5], style=plain), Spacer(1, 5 * mm)]
        if doc['agreed']:
            rows = [[p(tr('Agreed in another currency'), bold=True), '', '']]
            for x in doc['agreed']:
                name = ' · '.join(filter(None, (tr(x['label']) if x['label'] else '', x['name'], tr(x['per']) if x['per'] else '')))
                note = tr(x['note'], **x['values']) if x['note'] else ''
                rows.append([[p(name)] + ([p(note, small)] if note else []), p(format_money(x['amount'], x['currency']), right),
                             p('= ' + cash(x['shillings']), right)])
            rows.append([p(tr('Exchange rate:') + ' ' + '; '.join(doc['rates'])), '', ''])
            story += [Table(rows, colWidths=[width - 90 * mm, 45 * mm, 45 * mm], style=TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), light), ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('SPAN', (0, 0), (-1, 0)),
                ('SPAN', (0, -1), (-1, -1)), ('LINEBELOW', (0, 0), (-1, -1), .4, grey)])), Spacer(1, 4 * mm)]
        story += table('Earnings', doc['earnings'], ('Gross pay', doc['gross']))
        story += table('Deductions', doc['deductions'], ('Total deductions', doc['total_deductions']))
        story += [Table([[p(tr('Net pay'), big, True), p(cash(doc['net']), ParagraphStyle('nr', parent=big, alignment=TA_RIGHT), True)]],
                        colWidths=[width * .5, width * .5], style=TableStyle([
                            ('BOX', (0, 0), (-1, -1), .8, grey), ('BACKGROUND', (0, 0), (-1, -1), light),
                            ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 7)])),
                  Spacer(1, 2 * mm), fact('Taxable pay', cash(doc['taxable']), small), Spacer(1, 4 * mm)]
        story += table('Paid by the employer', doc['employer'], hint='Not taken from the pay.')
        story += [Spacer(1, 8 * mm), p(tr('Received by') + ' ' + '_' * 45)]
        return story

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 8)
        canvas.setFillColor(grey)
        if len(docs) == 1:   # together they are handed out one by one
            canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, tr('Page {page}', page=canvas.getPageNumber()))
        canvas.restoreState()

    first = docs[0]
    title = [tr('Payslip'), tr(first['month']), str(first['year'])] + ([first['employee']['name']] if len(docs) == 1 else [])
    story = []
    for doc in docs:
        story += ([PageBreak()] if story else []) + one(doc)
    buffer = BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                      bottomMargin=18 * mm, title=' '.join(title), author=docs[0]['hotel']['name'],
                      ).build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
