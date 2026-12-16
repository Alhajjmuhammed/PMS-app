"""
Payroll lists for the hotel and its accountant, on screen and as CSV. Only approved and
paid runs count. They are the hotel's own working papers, not forms of the TRA, NSSF,
ZSSF, WCF or HESLB.
"""
import csv
import io
from collections import OrderedDict
from decimal import Decimal

from apps.properties.places import Place, rules_of, word

from .models import PayRun, Payslip
from .services import month_name

ZERO = Decimal('0')
NOT_OFFICIAL = 'A working list of this hotel, not an official form.'

NAME, NUMBER = ('name', 'Employee', False), ('number', 'Staff no.', False)


def _money(key, label):
    return key, label, True


# kind -> (title, columns, which payslips). A column: (key, label, is money)
MONTHLY = {
    'summary': ('Payroll summary', [NUMBER, NAME, ('department', 'Department', False), _money('gross', 'Gross pay'),
                                    _money('taxable', 'Taxable pay'), _money('paye', 'PAYE'),
                                    _money('pension_employee', 'NSSF employee'), _money('student_loan', 'HESLB'),
                                    _money('advances', 'Advances'), _money('other_deductions', 'Other deductions'),
                                    _money('net', 'Net pay')], lambda s: True),
    'paye': ('PAYE', [NAME, ('tin', 'TIN', False), _money('gross', 'Gross pay'), _money('pension_employee', 'NSSF employee'),
                      _money('taxable', 'Taxable pay'), _money('paye', 'PAYE')], lambda s: True),
    'nssf': ('NSSF', [NAME, ('nssf_number', 'NSSF no.', False), _money('pension_base', 'Pay that counts'),
                      _money('pension_employee', 'Employee'), _money('pension_employer', 'Employer'),
                      _money('pension_total', 'Together')], lambda s: s.pension_base > 0),
    'sdl': ('SDL', [NAME, _money('gross', 'Gross pay'), _money('sdl', 'SDL')], lambda s: s.sdl > 0),
    'wcf': ('WCF', [NAME, _money('wcf_base', 'Pay that counts'), _money('wcf', 'WCF')], lambda s: s.wcf_base > 0),
    'heslb': ('HESLB', [NAME, ('student_loan_number', 'HESLB no.', False), _money('basic', 'Basic pay'),
                        _money('student_loan', 'HESLB')], lambda s: s.student_loan > 0),
    'health': ('Health fund', [NAME, _money('health_employee', 'Employee'), _money('health_employer', 'Employer'),
                               _money('health_total', 'Together')], lambda s: s.health_employee + s.health_employer > 0),
}
SUMS = ('gross', 'paye', 'pension_employee', 'pension_employer', 'student_loan', 'sdl', 'wcf', 'net', 'health_employee',
        'health_employer')
SUM_COLUMNS = [_money('gross', 'Gross pay'), _money('paye', 'PAYE'), _money('pension_employee', 'NSSF employee'),
               _money('pension_employer', 'NSSF employer'), _money('student_loan', 'HESLB'), _money('sdl', 'SDL'),
               _money('wcf', 'WCF'), _money('net', 'Net pay')]
GROUPED = {
    'departments': ('Totals per department', [('name', 'Department', False), ('people', 'Employees', False)] + SUM_COLUMNS),
    'year': ('Year to date', [NUMBER, NAME, ('months', 'Months', False)] + SUM_COLUMNS),
}
KINDS = tuple(MONTHLY) + tuple(GROUPED)
# Who gets the money, where it is not plain from the name of the list.
PAID_TO = {
    'paye': 'PAYE is paid to the TRA, by a hotel in Zanzibar too.',
    'sdl': 'Ask your accountant to which authority SDL is paid in Zanzibar, and by which day.',
    'nssf': 'Paid to the ZSSF. Ask your accountant by which day.',
    'health': 'Paid to the ZHSF. Ask your accountant whether your hotel has to pay it, and by which day.',
}


def _columns(columns, slips):
    """The health fund has its columns only where somebody pays it."""
    if not any(s.health_employee or s.health_employer for s in slips) or not any(c[0] == 'net' for c in columns):
        return columns
    extra = [_money('health_employee', 'Health fund, employee')]
    if any(c[0] == 'pension_employer' for c in columns):
        extra.append(_money('health_employer', 'Health fund, employer'))
    at = next(i for i, c in enumerate(columns) if c[0] == 'net')
    return columns[:at] + extra + columns[at:]


def _place(runs, prop):
    """Whose words the list uses: those of its payslips; general ones for a year with both."""
    places = {rules_of(run.place) for run in runs}
    return places.pop() if len(places) == 1 else prop.location if not places else Place.OTHER.value


def _value(slip, key):
    if key == 'department':
        return slip.department
    if key == 'pension_total':
        return slip.pension_employee + slip.pension_employer
    if key == 'health_total':
        return slip.health_employee + slip.health_employer
    return getattr(slip, key) if key in Payslip.FIGURES else slip.person.get(key, '')


def _group(slips, key_of, first):
    rows = OrderedDict()
    for s in slips:
        row = rows.setdefault(key_of(s), {**first(s), **{k: ZERO for k in SUMS}, 'n': 0})
        row['n'] += 1
        for k in SUMS:
            row[k] += getattr(s, k)
    return list(rows.values())


def build_report(prop, kind, month):
    """One table: title, period, columns, rows, totals (amounts as text)."""
    runs = PayRun.objects.filter(property=prop, status__in=PayRun.FINAL)
    if kind == 'year':
        runs = runs.filter(month__year=month.year, month__lte=month)
        period = f'{month.year}, up to {month_name(month)}'
    else:
        runs = runs.filter(month=month)
        period = month_name(month)
    slips = sorted(Payslip.objects.filter(run__in=runs).select_related('run'),
                   key=lambda s: (s.person.get('name', '').lower(), s.employee_id, s.run.month))
    if kind in MONTHLY:
        title, columns, wanted = MONTHLY[kind]
        columns = _columns(columns, slips)
        rows = [{key: _value(s, key) for key, _l, _m in columns} for s in slips if wanted(s)]
    else:
        title, columns = GROUPED[kind]
        columns = _columns(columns, slips)
        if kind == 'departments':
            rows = _group(slips, lambda s: s.department, lambda s: {'name': s.department or 'No department'})
            rows.sort(key=lambda r: r['name'].lower())
            rows = [{**r, 'people': r['n']} for r in rows]
        else:
            rows = _group(slips, lambda s: s.employee_id,
                          lambda s: {'name': s.person.get('name', ''), 'number': s.person.get('number', '')})
            rows = [{**r, 'months': r['n']} for r in rows]
    keys = [c[0] for c in columns]
    place = _place(runs, prop)
    columns = [(key, word(place, label), money) for key, label, money in columns]
    return {
        'kind': kind, 'title': word(place, title), **({'paid_to': PAID_TO[kind]} if place == Place.ZANZIBAR and kind in PAID_TO else {}),
        'period': period, 'note': NOT_OFFICIAL, 'currency': 'TZS',
        'found': runs.exists(),
        'columns': [{'key': k, 'label': label, 'money': money} for k, label, money in columns],
        'rows': [{k: str(r[k]) for k in keys} for r in rows],
        'totals': {k: str(sum((r[k] for r in rows), ZERO)) for k, _l, money in columns if money},
    }


# ── CSV ───────────────────────────────────────────────────────────────────────

def safe_cell(value):
    """A spreadsheet runs a cell that starts with one of these as a formula: make it plain text."""
    text = str(value)
    return "'" + text if text.lstrip()[:1] in ('=', '+', '-', '@', '|', '%') or text[:1] in ('\t', '\r', '\n') else text


def plain_number(value):
    """'150000.00' -> '150000': amounts are whole shillings; a number is never a formula."""
    return f'{Decimal(value):.0f}'


def to_csv(rows):
    """rows: lists of (value, is money)."""
    out = io.StringIO()
    writer = csv.writer(out)
    for row in rows:
        writer.writerow([plain_number(v) if money else safe_cell(v) for v, money in row])
    return '\ufeff' + out.getvalue()   # so spreadsheets read names with accents right


def _texts(*values):
    return [(v, False) for v in values]


def report_csv(report):
    columns = report['columns']
    return to_csv([
        _texts(report['title']), _texts(report['period']), _texts(report['note']),
        *([_texts(report['paid_to'])] if 'paid_to' in report else []), [],
        _texts(*(c['label'] for c in columns)),
        *([(r[c['key']], c['money']) for c in columns] for r in report['rows']),
        [(report['totals'][c['key']], True) if c['money'] else ('Total' if i == 0 else '', False)
         for i, c in enumerate(columns)],
    ])


def payment_rows(run):
    """Who gets how much, and where: for the bank or the mobile money company."""
    methods = {'BANK': 'Bank transfer', 'MOBILE': 'Mobile money', 'CASH': 'Cash'}
    out = []
    for s in sorted(run.slips.all(), key=lambda s: (s.person.get('pay_method', ''), s.person.get('name', '').lower())):
        if s.net <= 0:
            continue
        who = s.person
        bank, mobile = who.get('pay_method') == 'BANK', who.get('pay_method') == 'MOBILE'
        out.append({
            'number': who.get('number', ''), 'name': who.get('name', ''), 'method': methods.get(who.get('pay_method'), ''),
            'bank_name': who.get('bank_name', '') if bank else '',
            'account': who.get('bank_account', '') if bank else who.get('mobile_number', '') if mobile else '',
            'amount': str(s.net), 'currency': run.currency,
        })
    return out


def payments_csv(run):
    purpose = f'Salary {month_name(run.month)}'
    return to_csv([
        _texts('Staff no.', 'Name', 'Paid by', 'Bank', 'Account or mobile number', 'Amount', 'Currency', 'Text'),
        *([*_texts(r['number'], r['name'], r['method'], r['bank_name'], r['account']), (r['amount'], True),
           *_texts(r['currency'], purpose)] for r in payment_rows(run)),
    ])
