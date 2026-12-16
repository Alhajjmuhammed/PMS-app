"""
Pay runs: draft -> calculated -> approved -> paid.

A run is worked out again as often as needed until it is approved. Approving works it out
once more under a lock and refuses when anything differs from what was shown, so nobody
approves figures that a later change of a salary, an advance or a rate made wrong. From
then on the run and its payslips are fixed. A mistake found later is put right with a
correction (PayItem ADJUSTMENT) in a later run, or the owner reopens the run while it is
not yet paid.

A run is always in TZS. An amount agreed in another currency is turned into shillings first,
each agreed amount once and rounded half up to the whole shilling (Shillings); from there on
it is worked with like any amount in shillings. The rate is typed for every month again: no
earlier rate is ever used by itself, it is only offered.
"""
import calendar
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.billing.exchange import convert, current_rate, rate_text, usual_unit
from apps.core.business_date import property_today
from apps.core.money import format_money, property_currency
from apps.properties.places import Place, rules_of, word

from .calc import Advance, Item, Pay, work_out
from .defaults import suggestions
from .models import (
    CURRENCY, Employee, LoanRepayment, PayrollSettings, PayRun, PayRunEvent, Payslip, RateSet, RunInput, SalaryChange, StaffLoan,
)

ZERO = Decimal('0')
MOST = Decimal('999999999')   # shillings of one salary or allowance; also the most that can be typed
OTHER_PLACE = ('The statutory rates of this month were entered for another place. Enter the rates for where the hotel is now '
               'and let the owner confirm them.')


class PayrollError(Exception):
    """A refusal the person can do something about."""

    def __init__(self, message, code='payroll', status=400):
        super().__init__(message)
        self.message, self.code, self.status = message, code, status


def name_of(user):
    return ((user.get_full_name() or user.email) if user else '')[:200]


def first_day(day):
    return day.replace(day=1)


def last_day(month):
    return month.replace(day=calendar.monthrange(month.year, month.month)[1])


def month_name(month):
    return f'{calendar.month_name[month.month]} {month.year}'


def check_currency(prop):
    """
    Tax bands, contributions and what is paid to the authorities are in shillings, whatever the
    hotel itself counts in. Only a hotel of another country with another currency is refused:
    its tax is not in shillings at all.
    """
    if prop.location == Place.OTHER and property_currency(prop) not in (CURRENCY, ''):
        raise PayrollError(
            'Payroll counts tax and contributions in TZS. This property is in another country and its currency is '
            f'{property_currency(prop)}.', 'currency')


# ── amounts agreed in another currency ────────────────────────────────────────

def rate_of(entry, currency):
    """'1 USD = 2,600 TZS'"""
    return rate_text(Decimal(entry['rate']), entry['unit'], CURRENCY if entry['unit'] == currency else currency)


class Shillings:
    """
    Turns what was agreed into TZS with the rates of one pay run: the whole agreed amount
    (per month, day or hour), once, half up to the whole shilling. Amounts in TZS are not
    touched. ``agreed`` remembers the others for the payslip.
    """

    def __init__(self, run):
        self.run, self.agreed = run, []

    def __call__(self, row, **what):
        if row.currency == CURRENCY:
            return row.amount
        entry = self.run.exchange_rates.get(row.currency)
        if entry is None:
            raise PayrollError(f'Enter the exchange rate of {month_name(self.run.month)} for {row.currency} first.',
                               'no_exchange_rate')
        amount = convert(row.amount, Decimal(entry['rate']), entry['unit'], CURRENCY)
        if abs(amount) > MOST:
            raise PayrollError(f'{format_money(row.amount, row.currency)} at {rate_of(entry, row.currency)} is too much for one '
                               'payslip. Check the amount and the rate.', 'too_much')
        self.agreed.append({**what, 'currency': row.currency, 'amount': f'{row.amount:.2f}',
                            'rate': rate_of(entry, row.currency), 'shillings': str(amount)})
        return amount


def currencies_of(run, people=None):
    """The other currencies something in this run is agreed in, with the highest salary (or else amount) in each."""
    if run.is_final:
        return {x['currency']: Decimal(x['amount']) for s in run.slips.all() for x in s.inputs.get('agreed', [])}
    start, end, salaries, others = first_day(run.month), last_day(run.month), {}, {}
    for e in employees_of(run) if people is None else people:
        from_day, to_day = max(start, e.start_date), min(end, e.end_date or end)
        for s, _days in _salaries(e, from_day, to_day)[1]:
            salaries[s.currency] = max(salaries.get(s.currency, ZERO), s.amount)
        for i in _items(e, run, from_day <= to_day):
            others[i.currency] = max(others.get(i.currency, ZERO), abs(i.amount))
    found = {**others, **salaries}
    found.pop(CURRENCY, None)
    return dict(sorted(found.items()))


def latest_rate(prop, currency, run=None):
    """
    What this hotel last wrote down for the currency, in another pay run or as the rate for
    its guests: {rate, unit, at, pay_run ('' for the guests' rate)} or None. Only ever a suggestion.
    """
    found = []
    for other in PayRun.objects.filter(property=prop, exchange_rates__has_key=currency).exclude(pk=run.pk if run else None):
        entry = other.exchange_rates[currency]
        found.append({'rate': Decimal(entry['rate']), 'unit': entry['unit'], 'at': parse_datetime(entry['at']),
                      'pay_run': month_name(other.month)})
    guests = current_rate(prop)
    if guests and {guests.base_currency, guests.second_currency} == {CURRENCY, currency}:
        found.append({'rate': guests.rate, 'unit': guests.unit_currency, 'at': guests.created_at, 'pay_run': ''})
    return max(found, key=lambda x: x['at'], default=None)


@transaction.atomic
def set_exchange_rate(prop, pk, *, currency, unit, rate, user):
    """The rate of one currency for one month. Returns (run, changed); a calculated run has to be calculated again."""
    run = locked_run(prop, pk)
    _open(run)
    check_rate_wanted(run, currency)
    now = run.exchange_rates.get(currency)
    if now and now['unit'] == unit and Decimal(now['rate']) == rate:
        return run, False
    entry = {'rate': f'{rate.normalize():f}', 'unit': unit, 'by_name': name_of(user), 'at': timezone.now().isoformat()}
    run.exchange_rates = {**run.exchange_rates, currency: entry}
    run.save(update_fields=['exchange_rates'])
    _event(run, 'RATE', user, rate_of(entry, currency))
    _typed(run)
    return run, True


def check_rate_wanted(run, currency):
    if currency not in currencies_of(run):
        raise PayrollError(f'Nothing in this pay run is agreed in {currency}.', 'not_needed')


def exchange_of(run, people=None):
    """For the screen: every other currency of the run with its rate, or with what could be suggested."""
    out = []
    for currency in currencies_of(run, people):
        entry = run.exchange_rates.get(currency)
        last = None if run.is_final else latest_rate(run.property, currency, run)
        out.append({
            'currency': currency, 'unit': (entry or last or {}).get('unit') or usual_unit(currency, CURRENCY),
            'rate': entry and entry['rate'], 'text': entry and rate_of(entry, currency),
            'by_name': entry and entry['by_name'], 'at': entry and entry['at'],
            'suggestion': last and {
                'rate': f"{last['rate'].normalize():f}", 'unit': last['unit'], 'at': last['at'].isoformat(),
                'text': rate_of(last, currency), 'pay_run': last['pay_run']},
        })
    return out


def settings_of(prop):
    return PayrollSettings.objects.filter(property=prop).first() or PayrollSettings(property=prop)


# ── statutory rates ───────────────────────────────────────────────────────────

def suggested_sets(prop):
    """The rates a hotel that has none yet starts with (not saved), the newest first; [] without any."""
    return [RateSet(property=prop, place=prop.location, valid_from=start, note=note, **figures)
            for start, note, figures in suggestions(prop)]


def suggested_rates(prop):
    """The newest of them, or None."""
    return next(iter(suggested_sets(prop)), None)


def for_another_place(prop, rates):
    """Whether these rates were entered while the hotel was set to another place than now."""
    return rules_of(rates.place) != rules_of(prop.location)


def seed_rates(prop):
    """Save the suggestion for a hotel without any rates. Caller holds a lock on the property."""
    if RateSet.objects.filter(property=prop).exists():
        return None
    rates = suggested_sets(prop)
    if not rates:
        raise PayrollError('There are no suggested rates for this country. Enter the statutory rates first.'
                           if prop.location == Place.OTHER else
                           'There are no suggested rates for this location (Zanzibar or outside Tanzania). '
                           'Enter the statutory rates first.', 'no_rates')
    for row in reversed(rates):
        row.save()
        row.refresh_from_db()
    return rates[0]


def rates_for(prop, month):
    return RateSet.objects.filter(property=prop, valid_from__lte=month).order_by('-valid_from', '-pk').first()


def _lock_property(prop):
    list(type(prop).objects.select_for_update(no_key=True).filter(pk=prop.pk).values_list('pk', flat=True))


@transaction.atomic
def confirm_rates(prop, user, pk=None):
    """The owner checked the figures."""
    _lock_property(prop)
    rates = RateSet.objects.filter(property=prop, pk=pk).first() if pk else seed_rates(prop)
    if rates is None:
        raise PayrollError('These rates do not exist.', 'not_found', 404)
    if rates.confirmed_at is None:
        rates.confirmed_by, rates.confirmed_by_name, rates.confirmed_at = user, name_of(user), timezone.now()
        rates.save(update_fields=['confirmed_by', 'confirmed_by_name', 'confirmed_at'])
    return rates


# ── salaries ──────────────────────────────────────────────────────────────────

@transaction.atomic
def change_salary(employee, *, basis, amount, valid_from, currency=CURRENCY, reason='', user=None):
    """Add a salary from a day on. Months already approved stay as they are, so they are refused."""
    _lock_property(employee.property)
    fixed = Payslip.objects.filter(
        employee=employee, run__status__in=PayRun.FINAL).order_by('-run__month').values_list('run__month', flat=True).first()
    if fixed and valid_from <= last_day(fixed):
        raise PayrollError(
            f'The pay of {month_name(fixed)} is already approved. Let the new salary start later and pay the '
            'difference as a correction.', 'month_approved')
    first = not employee.salaries.exists()
    if valid_from < employee.start_date:
        raise PayrollError('The salary cannot start before the first working day.', 'too_early')
    now = employee.salaries.filter(valid_from__lte=valid_from).first()
    if not first and now and now.basis != basis and valid_from.day != 1:
        raise PayrollError('Changing between monthly, daily and hourly pay must start on the first day of a month.', 'basis')
    return SalaryChange.objects.create(employee=employee, basis=basis, amount=amount, currency=currency,
                                       valid_from=valid_from, reason=reason, by=user, by_name=name_of(user))


def _salaries(employee, start, end):
    """(basis, [(SalaryChange, days)]) of the salary between two days; (None, []) without one."""
    changes = sorted(employee.salaries.all(), key=lambda s: (s.valid_from, s.pk))
    parts = []
    day = start
    while day <= end:
        now = [s for s in changes if s.valid_from <= day]
        later = [s.valid_from for s in changes if s.valid_from > day]
        until = min([end] + [d - timedelta(days=1) for d in later])
        if now:
            parts.append((now[-1], (until - day).days + 1))
        day = until + timedelta(days=1)
    if not parts:
        return None, []
    basis = parts[-1][0].basis
    return basis, [(s, days) for s, days in parts if s.basis == basis]


def _items(employee, run, employed):
    """The allowances, deductions and corrections of this month; who does not work in it gets only single ones."""
    start = first_day(run.month)
    return [i for i in employee.items.all() if i.first_month <= start and (i.last_month is None or i.last_month >= start)
            and (employed or i.once)]


# ── the run ───────────────────────────────────────────────────────────────────

def _event(run, action, user, reason=''):
    PayRunEvent.objects.create(run=run, action=action, reason=reason, by=user, by_name=name_of(user))


@transaction.atomic
def create_run(prop, month, user):
    check_currency(prop)
    month = first_day(month)
    if month > first_day(property_today(prop)) + timedelta(days=45):
        raise PayrollError('This month is too far ahead.', 'future')
    try:
        with transaction.atomic():
            run = PayRun.objects.create(property=prop, month=month, currency=CURRENCY)
    except IntegrityError:
        raise PayrollError(f'The pay run of {month_name(month)} already exists.', 'run_exists', 409)
    _event(run, 'CREATED', user)
    return run


def locked_run(prop, pk):
    run = PayRun.objects.select_for_update(of=('self',), no_key=True).filter(property=prop, pk=pk).first()
    if run is None:
        raise PayrollError('This pay run does not exist.', 'not_found', 404)
    run.property = prop
    return run


def _open(run):
    if run.is_final:
        raise PayrollError(f'The pay run of {month_name(run.month)} is already approved and cannot be changed.',
                           'run_approved', 409)


def employees_of(run):
    """Whoever works in the month, and who left earlier but is still owed something (a single payment)."""
    start, end = first_day(run.month), last_day(run.month)
    people = Employee.objects.filter(property=run.property_id).select_related('department').prefetch_related(
        'salaries', 'items', 'loans__repayments').order_by('name', 'pk')
    return [e for e in people if e.start_date <= end and (
        e.end_date is None or e.end_date >= start
        or any(i.once and i.first_month == start and i.kind != 'DEDUCTION' for i in e.items.all()))]


def _person(e):
    return {
        'number': e.number, 'name': e.name, 'job_title': e.job_title,
        'department': e.department.name if e.department else '',
        'contract': e.contract, 'start_date': e.start_date.isoformat(),
        'end_date': e.end_date.isoformat() if e.end_date else '',
        'tin': e.tin, 'nssf_number': e.nssf_number, 'student_loan_number': e.student_loan_number,
        'pay_method': e.pay_method, 'bank_name': e.bank_name, 'bank_account': e.bank_account,
        'mobile_number': e.mobile_number,
    }


def _warn(level, text, **values):
    return {'level': level, 'text': text, 'values': values}


def _work_out(run, employee, typed, settings, rates, sdl_applies):
    """One payslip, not saved."""
    start, end = first_day(run.month), last_day(run.month)
    from_day = max(start, employee.start_date)
    to_day = min(end, employee.end_date or end)
    warnings = []
    basis, salaries = _salaries(employee, from_day, to_day) if from_day <= to_day else ('MONTHLY', [])
    employed = (to_day - from_day).days + 1 if from_day <= to_day else 0
    if basis is None:
        warnings.append(_warn('stop', 'No salary is recorded for this month.'))
        basis = 'MONTHLY'
    elif employed > sum(days for _a, days in salaries):
        # the first day was put earlier, or the kind of pay changes within the month
        warnings.append(_warn('stop', 'There is no salary for {days} days of this month. Enter the salary from the first day on.',
                              days=str(employed - sum(days for _a, days in salaries))))
    elif basis != 'MONTHLY' and employed and typed.units is None:
        warnings.append(_warn('stop', 'Enter the days worked (0 when there were none).' if basis == 'DAILY'
                              else 'Enter the hours worked (0 when there were none).'))
    in_shillings, unused = Shillings(run), Shillings(run)
    salaries = [((in_shillings if basis == 'MONTHLY' or s is salaries[-1][0] else unused)(   # by day or hour only the last counts
        s, code='BASIC', name='', basis=basis, days=days), days) for s, days in salaries]
    items = [Item(i.name, i.kind, in_shillings(i, code={'EARNING': 'ALLOWANCE'}.get(i.kind, i.kind), name=i.name), i.taxable,
                  i.pensionable, i.once) for i in _items(employee, run, employed)]
    loans = [x for x in employee.loans.all() if x.first_month <= start and x.balance > 0]
    pay = Pay(
        basis=basis, salaries=salaries, month_days=(end - start).days + 1, units=typed.units or ZERO,
        absent_days=typed.absent_days if basis == 'MONTHLY' else ZERO, overtime_hours=typed.overtime_hours,
        overtime_multiplier=typed.overtime_multiplier or settings.overtime_multiplier,
        service_charge=typed.service_charge,
        items=items,
        advances=[Advance(x.pk, x.name, x.instalment, x.balance) for x in loans],
        working_days=settings.working_days, working_hours=settings.working_hours,
        resident=employee.is_resident, secondary=employee.secondary_employment, in_pension=employee.in_pension,
        student_loan=employee.student_loan, sdl_applies=sdl_applies,
    )
    lines, figures, short = work_out(pay, rates)

    salary = salaries[-1][0] if salaries else None
    if basis != 'MONTHLY' and len({a for a, _d in salaries}) > 1:
        warnings.append(_warn('check', 'The pay per day or hour changed in this month. Everything is paid at the new amount.'))
    if figures['net'] < 0:
        warnings.append(_warn('stop', 'The deductions are more than the pay.'))
    if figures['gross'] == 0:
        warnings.append(_warn('check', 'There is nothing to pay.'))
    if short:
        warnings.append(_warn('check', 'The pay is too small for the whole advance instalment; the rest stays owed.'))
    if salary is not None and settings.minimum_wage:
        monthly = {'MONTHLY': salary, 'DAILY': salary * settings.working_days,
                   'HOURLY': salary * settings.working_hours}[basis]
        if monthly < settings.minimum_wage:
            warnings.append(_warn('check', 'The salary is below the minimum wage in the settings.'))
    missing = [label for label, ok in (
        ('TIN', employee.tin or not figures['paye']),
        (word(rates.get('place', ''), 'NSSF number'), employee.nssf_number or not employee.in_pension),
        (word(rates.get('place', ''), 'HESLB number'), employee.student_loan_number or not employee.student_loan),
        ('bank account', employee.bank_account or employee.pay_method != 'BANK'),
        ('mobile money number', employee.mobile_number or employee.pay_method != 'MOBILE')) if not ok]
    if missing:
        warnings.append(_warn('check', 'Missing: {what}.', what=', '.join(missing)))
    if employee.end_date and start <= employee.end_date <= end:
        taken = {x['advance']: Decimal(x['amount']) for x in lines if 'advance' in x}
        owed = [x for x in employee.loans.all() if x.balance - taken.get(x.pk, ZERO) > 0]
        if owed:
            warnings.append(_warn('check', 'This is the last month and an advance is not paid back.'))

    inputs = {
        'basis': basis, 'salary': str(salary) if salary is not None else '', 'days_employed': employed,
        'month_days': pay.month_days, 'units': str(typed.units) if typed.units is not None else '',
        'absent_days': str(pay.absent_days), 'overtime_hours': str(pay.overtime_hours),
        'overtime_multiplier': str(pay.overtime_multiplier), 'service_charge': str(pay.service_charge),
        'resident': pay.resident, 'secondary': pay.secondary, 'in_pension': pay.in_pension,
        'student_loan': pay.student_loan, **({'agreed': in_shillings.agreed} if in_shillings.agreed else {}),
    }
    person = _person(employee)
    return Payslip(run=run, employee=employee, person=person, inputs=inputs, lines=lines, warnings=warnings,
                   department=person['department'], **figures)


def work_out_run(run):
    """Everything a calculation gives, nothing saved: (rate set, rates, settings, sdl applies, payslips)."""
    check_currency(run.property)
    month = first_day(run.month)
    rate_set = rates_for(run.property, month)
    if rate_set is None:
        raise PayrollError(f'There are no statutory rates for {month_name(month)}. Enter them first.', 'no_rates')
    if for_another_place(run.property, rate_set):
        raise PayrollError(OTHER_PLACE, 'rates_place', 409)
    settings, rates = settings_of(run.property), rate_set.snapshot()
    people = employees_of(run)
    typed = {i.employee_id: i for i in run.inputs.all()}
    sdl = settings.sdl == 'ALWAYS' or (settings.sdl == 'AUTO' and len(people) >= rate_set.sdl_min_employees)
    slips = [_work_out(run, e, typed.get(e.pk) or RunInput(run=run, employee=e), settings, rates, sdl) for e in people]
    return rate_set, rates, settings.snapshot(), sdl, slips


def totals_of(slips):
    return {'employees': len(slips),
            **{f: str(sum((getattr(s, f) for s in slips), ZERO).quantize(Decimal('0.01'))) for f in Payslip.FIGURES}}


# (a run calculated before there was a health fund has no sums of it)
NO_HEALTH = {'health_employee': '0.00', 'health_employer': '0.00'}


def _fingerprint(slips):
    """What must be the same for two calculations to be the same."""
    return [(s.employee_id, s.person, s.lines, s.warnings,
             {k: str(Decimal(v).normalize()) if k in ('units', 'salary', 'absent_days', 'overtime_hours',
                                                     'overtime_multiplier', 'service_charge') and v != '' else v
              for k, v in s.inputs.items()},
             [Decimal(getattr(s, f)) for f in Payslip.FIGURES]) for s in sorted(slips, key=lambda s: s.employee_id)]


def _plain(value):
    """Rates and settings without trailing zeros, so '10' and '10.00' are the same."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    try:
        return value if isinstance(value, (bool, int)) or value is None else str(Decimal(value).normalize())
    except ArithmeticError:
        return value


def is_outdated(run, worked=None):
    """Whether a calculation now would give something else than what is saved."""
    try:
        _set, rates, settings, sdl, slips = worked or work_out_run(run)
    except PayrollError:
        return True
    # the totals too: the payslip of a deleted employee is gone, his pay is still in them
    return (totals_of(slips) != {**NO_HEALTH, **run.totals} or _fingerprint(slips) != _fingerprint(run.slips.all()) or _plain(rates) != _plain(run.rates)
            or _plain(settings) != _plain(run.settings) or sdl != run.sdl_applies)


@transaction.atomic
def calculate(prop, pk, user):
    _lock_property(prop)
    run = locked_run(prop, pk)
    _open(run)
    check_currency(prop)
    seed_if_needed(prop)
    rate_set, rates, settings, sdl, slips = work_out_run(run)
    if not slips:
        raise PayrollError(f'Nobody works in {month_name(run.month)}. Add the employees first.', 'no_employees')
    run.slips.all().delete()
    Payslip.objects.bulk_create(slips)
    run.rate_set, run.rates, run.settings, run.sdl_applies = rate_set, rates, settings, sdl
    run.totals = totals_of(slips)
    run.status = PayRun.Status.CALCULATED
    run.calculated_by, run.calculated_by_name, run.calculated_at = user, name_of(user), timezone.now()
    run.save()
    _event(run, 'CALCULATED', user)
    return run


def seed_if_needed(prop):
    if not RateSet.objects.filter(property=prop).exists():
        seed_rates(prop)


@transaction.atomic
def approve(prop, pk, user):
    """Fix the run. The advances taken back in it are booked now."""
    _lock_property(prop)
    run = locked_run(prop, pk)
    if run.is_final:
        raise PayrollError(f'The pay run of {month_name(run.month)} is already approved.', 'already_approved', 409)
    if run.status != PayRun.Status.CALCULATED:
        raise PayrollError('Calculate the pay run first.', 'not_calculated', 409)
    # nobody can take an instalment, or pay one by hand, while this is going on
    list(StaffLoan.objects.select_for_update(of=('self',), no_key=True).filter(employee__property=prop).values_list('pk', flat=True))
    if is_outdated(run):
        raise PayrollError('Something changed since the calculation (a salary, an advance, the hours or the rates). '
                           'Calculate again and check the new figures.', 'outdated', 409)
    slips = list(run.slips.all())
    stopped = [s.person['name'] for s in slips if any(w['level'] == 'stop' for w in s.warnings)]
    if stopped:
        names = ', '.join(stopped[:5]) + ('…' if len(stopped) > 5 else '')
        raise PayrollError(f'First put right: {names}.', 'stopped', 409)
    if run.rate_set.confirmed_at is None:
        raise PayrollError('The owner must check and confirm the statutory rates before this pay run can be approved.',
                           'rates_not_confirmed', 409)
    for slip in slips:
        for line in slip.lines:
            if 'advance' in line:
                LoanRepayment.objects.create(loan_id=line['advance'], run=run, amount=Decimal(line['amount']),
                                             by=user, by_name=name_of(user))
    run.status = PayRun.Status.APPROVED
    run.approved_by, run.approved_by_name, run.approved_at = user, name_of(user), timezone.now()
    run.save(update_fields=['status', 'approved_by', 'approved_by_name', 'approved_at'])
    _event(run, 'APPROVED', user)
    return run


@transaction.atomic
def mark_paid(prop, pk, user, *, method, reference='', paid_on=None):
    """Write down that the money was sent. Nothing is sent from here."""
    run = locked_run(prop, pk)
    if run.status == PayRun.Status.PAID:
        raise PayrollError(f'The pay run of {month_name(run.month)} is already marked as paid.', 'already_paid', 409)
    if run.status != PayRun.Status.APPROVED:
        raise PayrollError('Only an approved pay run can be marked as paid.', 'not_approved', 409)
    run.status = PayRun.Status.PAID
    run.paid_by, run.paid_by_name, run.paid_at = user, name_of(user), timezone.now()
    run.paid_on, run.paid_method, run.paid_reference = paid_on or property_today(prop), method, reference
    run.save(update_fields=['status', 'paid_by', 'paid_by_name', 'paid_at', 'paid_on', 'paid_method', 'paid_reference'])
    _event(run, 'PAID', user)
    return run


@transaction.atomic
def reopen(prop, pk, user, reason):
    """Back to a calculation, only while nothing was paid and no later month builds on it."""
    _lock_property(prop)
    run = locked_run(prop, pk)
    if run.status == PayRun.Status.PAID:
        raise PayrollError('This pay run is paid. Put a mistake right with a correction in a later month.', 'already_paid', 409)
    if run.status != PayRun.Status.APPROVED:
        raise PayrollError('This pay run is not approved.', 'not_approved', 409)
    if PayRun.objects.filter(property=prop, month__gt=run.month, status__in=PayRun.FINAL).exists():
        raise PayrollError('A later month is already approved. Put a mistake right with a correction in a later month.',
                           'later_approved', 409)
    run.repayments.all().delete()
    run.status = PayRun.Status.CALCULATED
    run.approved_by, run.approved_by_name, run.approved_at = None, '', None
    run.save(update_fields=['status', 'approved_by', 'approved_by_name', 'approved_at'])
    _event(run, 'REOPENED', user, reason)
    return run


@transaction.atomic
def delete_run(prop, pk):
    run = locked_run(prop, pk)
    _open(run)
    run.delete()


def _typed(run):
    """Figures typed after a calculation: it has to be done again."""
    if run.status != PayRun.Status.DRAFT:
        run.status = PayRun.Status.DRAFT
        run.save(update_fields=['status'])


@transaction.atomic
def save_inputs(prop, pk, rows):
    """rows: [{employee, units, overtime_hours, ...}] for people in this run."""
    run = locked_run(prop, pk)
    _open(run)
    people = {e.pk for e in employees_of(run)}
    for row in rows:
        values = dict(row)
        employee_id = values.pop('employee')
        if employee_id not in people:
            raise PayrollError('This employee is not part of the pay run.', 'not_found', 404)
        RunInput.objects.update_or_create(run=run, employee_id=employee_id, defaults=values)
    _typed(run)
    return run


@transaction.atomic
def share_service_charge(prop, pk, total):
    """Split an amount over everybody in the run by the days employed; the last shillings go to the first in the list."""
    run = locked_run(prop, pk)
    _open(run)
    start, end = first_day(run.month), last_day(run.month)
    days = {}
    for e in employees_of(run):
        days[e.pk] = max(0, (min(end, e.end_date or end) - max(start, e.start_date)).days + 1)
    worked = sum(days.values())
    if not worked:
        raise PayrollError('Nobody works in this month.', 'no_employees')
    shares = {pk_: Decimal(int(total * d / worked)) for pk_, d in days.items()}
    rest = int(total - sum(shares.values()))
    for pk_ in [p for p, d in days.items() if d][:rest]:
        shares[pk_] += 1
    for pk_, amount in shares.items():
        RunInput.objects.update_or_create(run=run, employee_id=pk_, defaults={'service_charge': amount})
    _typed(run)
    return run


# ── single payments ──

def refuse_fixed_month(employee, last_month):
    """An allowance, deduction or correction that ends in an approved month would never be paid."""
    if last_month and PayRun.objects.filter(
            property=employee.property_id, month=last_month, status__in=PayRun.FINAL).exists():
        raise PayrollError(f'The pay of {month_name(last_month)} is already approved. Choose a later month.', 'month_approved')


# ── advances ──────────────────────────────────────────────────────────────────

@transaction.atomic
def repay_by_hand(prop, pk, *, amount, note, user):
    loan = StaffLoan.objects.select_for_update(of=('self',), no_key=True).filter(employee__property=prop, pk=pk).first()
    if loan is None:
        raise PayrollError('This advance does not exist.', 'not_found', 404)
    if amount > loan.balance:
        raise PayrollError('This is more than what is still owed.', 'too_much')
    LoanRepayment.objects.create(loan=loan, amount=amount, note=note, by=user, by_name=name_of(user))
    return loan
