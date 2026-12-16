"""
The arithmetic of one payslip. Nothing is read or written here and no statutory figure
is written down here: they all come in with ``rates`` (RateSet.snapshot()).

Rounding, the one rule: every line of the payslip is rounded once, half up, to the whole
shilling; everything below it (gross, taxable pay, deductions, net, the totals of the
run) is added up from those rounded lines, so the figures always tie out.

  gross        = all earnings lines (an unpaid absence is a line below zero)
  NSSF / ZSSF  = rate x the earnings that count for the pension; with pension_base BASIC only
                 basic pay after unpaid absence, and corrections of it that count
  taxable pay  = the taxable earnings - the employee's NSSF
  PAYE         = the bands on taxable pay;
                 second employment: one rate on taxable pay;
                 non-resident: one rate on the taxable earnings (NSSF taken off first only
                 when the rates say so)
  HESLB        = rate x basic pay after unpaid absence
  health fund  = (ZHSF, only when the rates have it switched on) rate x the pay the pension
                 is worked out on, also for who pays no pension; it does not lower the tax
  net          = gross - all deduction lines
  employer     = NSSF / ZSSF, health fund, SDL on gross, WCF on basic pay and monthly
                 allowances (no WCF outside the mainland: then there is no line for it)
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal('0')
HUNDRED = Decimal('100')


def whole(amount):
    return Decimal(amount).quantize(Decimal('1'), rounding=ROUND_HALF_UP)


def percent(amount, rate):
    return whole(Decimal(amount) * Decimal(rate) / HUNDRED)


def banded_tax(taxable, bands):
    """Each rate on the part of the pay in its band."""
    tax, steps = ZERO, sorted((Decimal(b['over']), Decimal(b['rate'])) for b in bands)
    for i, (over, rate) in enumerate(steps):
        top = steps[i + 1][0] if i + 1 < len(steps) else taxable
        tax += max(ZERO, min(taxable, top) - over) * rate / HUNDRED
    return whole(tax)


@dataclass
class Item:
    name: str
    kind: str                 # EARNING, DEDUCTION, ADJUSTMENT
    amount: Decimal
    taxable: bool = True
    pensionable: bool = True
    once: bool = False


@dataclass
class Advance:
    id: int
    name: str
    instalment: Decimal
    balance: Decimal


@dataclass
class Pay:
    """One employee's month."""
    basis: str = 'MONTHLY'
    # Salary per day of the month: [(amount, days employed at it)]; by day / hour only the last amount counts.
    salaries: list = field(default_factory=list)
    month_days: int = 30
    units: Decimal = ZERO                 # days or hours worked (DAILY / HOURLY)
    absent_days: Decimal = ZERO
    overtime_hours: Decimal = ZERO
    overtime_multiplier: Decimal = Decimal('1.5')
    service_charge: Decimal = ZERO
    items: list = field(default_factory=list)
    advances: list = field(default_factory=list)
    working_days: Decimal = Decimal('26')
    working_hours: Decimal = Decimal('195')
    resident: bool = True
    secondary: bool = False
    in_pension: bool = True
    student_loan: bool = False
    sdl_applies: bool = False


def text(number):
    """7.50 -> '7.5'"""
    out = f'{Decimal(number):f}'
    return out.rstrip('0').rstrip('.') if '.' in out else out


def hourly_rate(pay, salary):
    if pay.basis == 'HOURLY':
        return salary
    monthly = salary if pay.basis == 'MONTHLY' else salary * pay.working_days
    return monthly / pay.working_hours


def work_out(pay, rates):
    """(lines, figures). A line: {group, code, name, note, amount}; see documents.py for the words."""
    lines = []
    taxable = pension_base = fixed = ZERO

    def add(group, code, amount, name='', note=None, **extra):
        lines.append({'group': group, 'code': code, 'name': name, 'note': note, 'amount': str(amount), **extra})
        return amount

    def earn(code, amount, name='', note=None, taxed=True, pensioned=True, monthly=False):
        nonlocal taxable, pension_base, fixed
        if not amount:
            return ZERO
        add('earning', code, amount, name, note, taxable=taxed, pensionable=pensioned)
        taxable += amount if taxed else ZERO
        pension_base += amount if pensioned else ZERO
        fixed += amount if monthly else ZERO
        return amount

    salary = pay.salaries[-1][0] if pay.salaries else ZERO
    employed = sum(days for _a, days in pay.salaries)
    share = Decimal(employed) / pay.month_days

    if pay.basis == 'MONTHLY':
        basic = whole(sum((a * d for a, d in pay.salaries), ZERO) / pay.month_days)
        part = {'text': '{days} of {total} days', 'days': str(employed), 'total': str(pay.month_days)}
        earn('BASIC', basic, note=part if employed != pay.month_days else None, monthly=True)
        away = min(basic, whole(salary * pay.absent_days / pay.working_days))
        if away:
            earn('ABSENCE', -away, note={'text': '{days} days', 'days': text(pay.absent_days)}, monthly=True)
            basic -= away
    else:
        basic = whole(salary * pay.units)
        word = '{days} days x {rate}' if pay.basis == 'DAILY' else '{hours} hours x {rate}'
        earn('BASIC', basic, monthly=True, note={
            'text': word, 'days' if pay.basis == 'DAILY' else 'hours': text(pay.units), 'rate': f'{whole(salary):,}'})

    overtime = whole(hourly_rate(pay, salary) * pay.overtime_hours * pay.overtime_multiplier)
    earn('OVERTIME', overtime, note={
        'text': '{hours} hours x {times}', 'hours': text(pay.overtime_hours), 'times': text(pay.overtime_multiplier)})
    earn('SERVICE_CHARGE', whole(pay.service_charge))
    for item in pay.items:
        if item.kind == 'EARNING':
            # a monthly allowance is paid for the days employed, a single one in full
            amount = whole(item.amount if item.once or pay.basis != 'MONTHLY' else item.amount * share)
            earn('ALLOWANCE', amount, item.name, taxed=item.taxable, pensioned=item.pensionable, monthly=not item.once)
        elif item.kind == 'ADJUSTMENT':
            earn('ADJUSTMENT', whole(item.amount), item.name, taxed=item.taxable, pensioned=item.pensionable)

    gross = sum((Decimal(x['amount']) for x in lines), ZERO)
    if rates.get('pension_base') == 'BASIC':
        pension_base = basic + sum((Decimal(x['amount']) for x in lines if x['code'] == 'ADJUSTMENT' and x['pensionable']), ZERO)
    health_base = max(ZERO, pension_base)
    pension_base = health_base if pay.in_pension else ZERO
    no_wcf = rates.get('place', '') not in ('', 'MAINLAND') and not Decimal(rates['wcf_rate'])
    wcf_base = ZERO if no_wcf else max(ZERO, fixed if rates['wcf_fixed_only'] else gross)

    def deduct(code, amount, name='', note=None, **extra):
        return add('deduction', code, amount, name, note, **extra) if amount else ZERO

    pension = percent(pension_base, rates['pension_employee_rate'])
    taxable_pay = max(ZERO, taxable - pension)
    if not pay.resident:
        if not rates['nonresident_after_pension']:
            taxable_pay = max(ZERO, taxable)
        paye = percent(taxable_pay, rates['nonresident_rate'])
        how = {'text': '{rate}% non-resident', 'rate': text(rates['nonresident_rate'])}
    elif pay.secondary:
        paye = percent(taxable_pay, rates['secondary_rate'])
        how = {'text': '{rate}% second employment', 'rate': text(rates['secondary_rate'])}
    else:
        paye, how = banded_tax(taxable_pay, rates['bands']), None
    deduct('PENSION', pension, note={'text': '{rate}%', 'rate': text(rates['pension_employee_rate'])})
    deduct('PAYE', paye, note=how)
    loan = percent(max(ZERO, basic), rates['student_loan_rate']) if pay.student_loan else ZERO
    deduct('STUDENT_LOAN', loan, note={'text': '{rate}% of basic pay', 'rate': text(rates['student_loan_rate'])})
    health = percent(health_base, rates['health_employee_rate']) if rates.get('health_on') else ZERO
    deduct('HEALTH', health, note={'text': '{rate}%', 'rate': text(rates.get('health_employee_rate', 0))})
    other = sum((deduct('DEDUCTION', whole(i.amount), i.name) for i in pay.items if i.kind == 'DEDUCTION'), ZERO)

    # An advance is taken back last and never makes the pay negative; the rest stays owed.
    left, advances, short = gross - pension - paye - loan - health - other, ZERO, []
    for a in pay.advances:
        due = min(whole(a.instalment), a.balance)
        taken = max(ZERO, min(due, left))
        if taken < due:
            short.append(a.id)
        deduct('ADVANCE', taken, a.name, note={'text': '{amount} left', 'amount': f'{whole(a.balance - taken):,}'}, advance=a.id)
        left -= taken
        advances += taken

    deductions = pension + paye + loan + health + other + advances
    employer = add('employer', 'PENSION', percent(pension_base, rates['pension_employer_rate']),
                   note={'text': '{rate}%', 'rate': text(rates['pension_employer_rate'])})
    health_employer = ZERO
    if rates.get('health_on'):
        health_employer = add('employer', 'HEALTH', percent(health_base, rates['health_employer_rate']),
                              note={'text': '{rate}%', 'rate': text(rates['health_employer_rate'])})
    sdl = percent(max(ZERO, gross), rates['sdl_rate']) if pay.sdl_applies else ZERO
    add('employer', 'SDL', sdl, note={'text': '{rate}%', 'rate': text(rates['sdl_rate'])} if pay.sdl_applies else None)
    wcf = ZERO if no_wcf else add('employer', 'WCF', percent(wcf_base, rates['wcf_rate']),
                                  note={'text': '{rate}%', 'rate': text(rates['wcf_rate'])})

    return lines, {
        'basic': basic, 'gross': gross, 'pension_base': pension_base, 'wcf_base': wcf_base, 'taxable': taxable_pay,
        'paye': paye, 'pension_employee': pension, 'pension_employer': employer, 'student_loan': loan,
        'advances': advances, 'other_deductions': other, 'total_deductions': deductions, 'net': gross - deductions,
        'sdl': sdl, 'wcf': wcf, 'health_employee': health, 'health_employer': health_employer,
    }, short
