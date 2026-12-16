"""
Payroll of one hotel: employees, what they earn, the monthly pay run and its payslips.

Salaries are sensitive: nothing here is registered in the Django admin, written to the
logs or put in an audit text.

A pay run and everything in it is in TZS, whatever the currency of the hotel: that is what
tax and contributions are counted in. Only a salary, an allowance, a deduction or a correction
(SalaryChange, PayItem) may be agreed in another currency; it becomes shillings with the rate
typed for that month (PayRun.exchange_rates, see services.Shillings). Advances, the service
charge and the minimum wage are always in TZS.

What is fixed and what is not:
  - SalaryChange, RateSet and PayRunEvent are only ever added to: they are the history;
  - a payslip and its run are frozen once the run is approved. The run keeps the rates and
    settings it was worked out with, the payslip the person's details, inputs and lines.
"""
from decimal import Decimal

from django.db import models
from django.db.models import Q

ZERO = Decimal('0')
CURRENCY = 'TZS'
computed = property   # models here have a field named property


class Frozen(Exception):
    """Somebody tried to change an approved pay run or payslip."""


def _amount(**kw):
    return models.DecimalField(max_digits=14, decimal_places=2, **kw)


def _agreed_in():
    return models.CharField('currency it is agreed in', max_length=3, default=CURRENCY)


class PayrollSettings(models.Model):
    """How this hotel counts; nothing statutory (that is RateSet)."""

    class Sdl(models.TextChoices):
        AUTO = 'AUTO', 'From the number of employees'
        ALWAYS = 'ALWAYS', 'Always'
        NEVER = 'NEVER', 'Never (exempt)'

    property = models.OneToOneField('properties.Property', on_delete=models.CASCADE, related_name='payroll_settings')
    # A month of work: an unpaid day is 1/working_days of the salary, an hour of overtime 1/hours.
    working_days = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal('26'))
    working_hours = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal('195'))
    overtime_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal('1.5'))
    # A salary below this (per month) is a warning; empty: not checked.
    minimum_wage = _amount(null=True, blank=True)
    sdl = models.CharField(max_length=10, choices=Sdl.choices, default=Sdl.AUTO)

    def snapshot(self):
        return {f: str(getattr(self, f)) if getattr(self, f) is not None else None
                for f in ('working_days', 'working_hours', 'overtime_multiplier', 'minimum_wage', 'sdl')}


class RateSet(models.Model):
    """
    The statutory rates from one month on. Never changed: saving other figures for the
    same month adds a newer row, which then counts. Rates are percentages.
    """
    FIGURES = ('bands', 'nonresident_rate', 'nonresident_after_pension', 'secondary_rate',
               'pension_employee_rate', 'pension_employer_rate', 'sdl_rate', 'sdl_min_employees',
               'wcf_rate', 'wcf_fixed_only', 'student_loan_rate', 'pension_base', 'health_on',
               'health_employee_rate', 'health_employer_rate')

    class PensionBase(models.TextChoices):
        GROSS = 'GROSS', 'All pay that counts for the pension fund'
        BASIC = 'BASIC', 'Basic pay only'

    property = models.ForeignKey('properties.Property', on_delete=models.CASCADE, related_name='payroll_rates')
    valid_from = models.DateField()   # the first day of a month
    # [{"over": "270000", "rate": "8"}, ...]: the rate on the part of monthly taxable pay over the amount
    bands = models.JSONField(default=list)
    nonresident_rate = models.DecimalField(max_digits=5, decimal_places=2)
    # Whether the pension contribution is taken off before the non-resident tax.
    nonresident_after_pension = models.BooleanField(default=False)
    secondary_rate = models.DecimalField(max_digits=5, decimal_places=2)
    pension_employee_rate = models.DecimalField(max_digits=5, decimal_places=2)
    pension_employer_rate = models.DecimalField(max_digits=5, decimal_places=2)
    sdl_rate = models.DecimalField(max_digits=5, decimal_places=2)
    sdl_min_employees = models.PositiveIntegerField()
    wcf_rate = models.DecimalField(max_digits=5, decimal_places=2)
    # WCF counts the basic salary and the allowances paid every month, not overtime or one-off pay.
    wcf_fixed_only = models.BooleanField(default=True)
    student_loan_rate = models.DecimalField(max_digits=5, decimal_places=2)   # HESLB, of basic pay
    pension_base = models.CharField(max_length=5, choices=PensionBase.choices, default=PensionBase.GROSS)
    # A health fund paid by both sides (ZHSF in Zanzibar). Off until the owner switches it on.
    health_on = models.BooleanField(default=False)
    health_employee_rate = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO)
    health_employer_rate = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO)
    note = models.CharField(max_length=300, blank=True)
    # Where the hotel was when they were entered (apps/properties/places.py): rates of the
    # mainland are never used for a hotel that is set to Zanzibar, nor the other way round.
    place = models.CharField(max_length=10, blank=True, default='', editable=False)

    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    created_by_name = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # The owner checked these figures with his accountant: needed to approve a run.
    confirmed_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    confirmed_by_name = models.CharField(max_length=200, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-valid_from', '-id']

    def snapshot(self):
        out = {f: getattr(self, f) for f in self.FIGURES}
        # What differs from the mainland is written down only when it is used, so a run that was
        # calculated before these figures existed is still the same calculation.
        if not self.health_on:
            for f in ('health_on', 'health_employee_rate', 'health_employer_rate'):
                del out[f]
        if self.pension_base == self.PensionBase.GROSS:
            del out['pension_base']
        if self.place:
            out['place'] = self.place
        return {**{k: str(v) if isinstance(v, Decimal) else v for k, v in out.items()},
                'id': self.pk, 'valid_from': self.valid_from.isoformat()}


class Employee(models.Model):
    """Somebody the hotel pays. Needs no account in the system; with one he can see his own payslips."""

    class Contract(models.TextChoices):
        PERMANENT = 'PERMANENT', 'Permanent'
        FIXED_TERM = 'FIXED_TERM', 'Fixed term'
        CASUAL = 'CASUAL', 'Casual'

    class PayMethod(models.TextChoices):
        BANK = 'BANK', 'Bank transfer'
        MOBILE = 'MOBILE', 'Mobile money'
        CASH = 'CASH', 'Cash'

    property = models.ForeignKey('properties.Property', on_delete=models.CASCADE, related_name='employees')
    user = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    number = models.CharField('staff number', max_length=30)
    name = models.CharField(max_length=150)
    job_title = models.CharField(max_length=100, blank=True)
    department = models.ForeignKey('properties.Department', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    contract = models.CharField(max_length=12, choices=Contract.choices, default=Contract.PERMANENT)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)   # the last working day
    pay_method = models.CharField(max_length=10, choices=PayMethod.choices, default=PayMethod.BANK)
    bank_name = models.CharField(max_length=100, blank=True)
    bank_account = models.CharField(max_length=40, blank=True)
    mobile_number = models.CharField(max_length=20, blank=True)
    tin = models.CharField('TIN', max_length=30, blank=True)
    nssf_number = models.CharField('NSSF number', max_length=30, blank=True)
    in_pension = models.BooleanField('NSSF member', default=True)
    student_loan = models.BooleanField('repays a HESLB loan', default=False)
    student_loan_number = models.CharField('HESLB number', max_length=40, blank=True)
    is_resident = models.BooleanField('tax resident', default=True)
    secondary_employment = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name', 'id']
        verbose_name = 'employee'
        verbose_name_plural = 'employees'
        constraints = [
            models.UniqueConstraint(fields=['property', 'number'], name='payroll_employee_number'),
            models.UniqueConstraint(fields=['property', 'user'], condition=Q(user__isnull=False),
                                    name='payroll_employee_user'),
        ]

    def __str__(self):
        return self.name


class SalaryChange(models.Model):
    """A salary from a day on (history; never changed)."""

    class Basis(models.TextChoices):
        MONTHLY = 'MONTHLY', 'Per month'
        DAILY = 'DAILY', 'Per day'
        HOURLY = 'HOURLY', 'Per hour'

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='salaries')
    basis = models.CharField(max_length=10, choices=Basis.choices, default=Basis.MONTHLY)
    amount = _amount()
    currency = _agreed_in()
    valid_from = models.DateField()
    reason = models.CharField(max_length=200, blank=True)
    by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    by_name = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-valid_from', '-id']


class PayItem(models.Model):
    """An allowance or deduction of one employee, every month or once; also corrections of an earlier run."""

    class Kind(models.TextChoices):
        EARNING = 'EARNING', 'Allowance'
        DEDUCTION = 'DEDUCTION', 'Deduction'
        # Pay of an earlier month put right: may be below zero, counts like pay of this month.
        ADJUSTMENT = 'ADJUSTMENT', 'Correction of an earlier month'

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='items')
    kind = models.CharField(max_length=12, choices=Kind.choices)
    name = models.CharField(max_length=100)
    amount = _amount()
    currency = _agreed_in()
    taxable = models.BooleanField(default=True)
    pensionable = models.BooleanField(default=True)
    first_month = models.DateField()                          # the first day of a month
    last_month = models.DateField(null=True, blank=True)      # None: until further notice
    reason = models.CharField(max_length=300, blank=True)
    by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    by_name = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']

    @property
    def once(self):
        return self.last_month == self.first_month


class StaffLoan(models.Model):
    """A salary advance or loan in TZS, taken back in instalments until nothing is left."""

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='loans')
    name = models.CharField(max_length=100, default='Salary advance')
    amount = _amount()
    instalment = _amount()
    given_on = models.DateField()
    first_month = models.DateField()
    by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    by_name = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        verbose_name = 'salary advance'
        verbose_name_plural = 'salary advances'

    @property
    def balance(self):
        return self.amount - sum((r.amount for r in self.repayments.all()), ZERO)


class PayRun(models.Model):
    """The pay of one month. One per hotel and month, one payslip per employee in it."""

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        CALCULATED = 'CALCULATED', 'Calculated'
        APPROVED = 'APPROVED', 'Approved'
        PAID = 'PAID', 'Paid'

    FINAL = ('APPROVED', 'PAID')
    # What may still be written on an approved run: approving, paying, reopening.
    LIFECYCLE = frozenset({'status', 'approved_by', 'approved_by_name', 'approved_at', 'paid_by', 'paid_by_name',
                           'paid_at', 'paid_on', 'paid_method', 'paid_reference'})

    property = models.ForeignKey('properties.Property', on_delete=models.PROTECT, related_name='pay_runs')
    month = models.DateField()   # its first day
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    currency = models.CharField(max_length=3)   # always TZS
    # {"USD": {"rate": "2600", "unit": "USD", "by_name": ..., "at": ...}}: what one ``unit`` was
    # worth when the salaries of this month were turned into shillings. Fixed with the run.
    exchange_rates = models.JSONField(default=dict, blank=True)
    # What it was worked out with: copies, so a later change of rates or settings changes nothing here.
    rate_set = models.ForeignKey(RateSet, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    rates = models.JSONField(default=dict, blank=True)
    settings = models.JSONField(default=dict, blank=True)
    sdl_applies = models.BooleanField(default=False)
    totals = models.JSONField(default=dict, blank=True)
    calculated_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    calculated_by_name = models.CharField(max_length=200, blank=True)
    calculated_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    approved_by_name = models.CharField(max_length=200, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    paid_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    paid_by_name = models.CharField(max_length=200, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    paid_on = models.DateField(null=True, blank=True)
    paid_method = models.CharField(max_length=50, blank=True)
    paid_reference = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-month']
        verbose_name = 'pay run'
        verbose_name_plural = 'pay runs'
        constraints = [models.UniqueConstraint(fields=['property', 'month'], name='payroll_one_run_per_month')]

    @computed
    def place(self):
        """Whose names the payslips of this run have (apps/properties/places.py)."""
        return self.rates.get('place', '')

    @computed
    def is_final(self):
        return self.status in self.FINAL

    def save(self, *args, **kwargs):
        if self.pk and PayRun.objects.filter(pk=self.pk, status__in=self.FINAL).exists():
            if not set(kwargs.get('update_fields') or ['*']) <= self.LIFECYCLE:
                raise Frozen('An approved pay run cannot be changed.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if PayRun.objects.filter(pk=self.pk, status__in=self.FINAL).exists():
            raise Frozen('An approved pay run cannot be deleted.')
        return super().delete(*args, **kwargs)


class RunInput(models.Model):
    """What was typed for one employee in one run. Empty: nothing typed."""

    run = models.ForeignKey(PayRun, on_delete=models.CASCADE, related_name='inputs')
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='+')
    # Days or hours worked, for people paid by the day or the hour.
    units = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    overtime_hours = models.DecimalField(max_digits=6, decimal_places=2, default=ZERO)
    overtime_multiplier = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)
    absent_days = models.DecimalField(max_digits=4, decimal_places=1, default=ZERO)
    service_charge = _amount(default=ZERO)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['run', 'employee'], name='payroll_one_input_per_employee')]


class Payslip(models.Model):
    """One employee's pay of one run, with everything needed to print and explain it later."""

    run = models.ForeignKey(PayRun, on_delete=models.CASCADE, related_name='slips')
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='slips')
    person = models.JSONField(default=dict)     # name, job, bank ... as they were
    inputs = models.JSONField(default=dict)     # salary, days, hours
    lines = models.JSONField(default=list)      # see calc.py
    warnings = models.JSONField(default=list)
    department = models.CharField(max_length=100, blank=True)

    basic = _amount(default=ZERO)               # after unpaid absence; what HESLB is worked out on
    gross = _amount(default=ZERO)
    pension_base = _amount(default=ZERO)
    wcf_base = _amount(default=ZERO)
    taxable = _amount(default=ZERO)
    paye = _amount(default=ZERO)
    pension_employee = _amount(default=ZERO)
    pension_employer = _amount(default=ZERO)
    student_loan = _amount(default=ZERO)
    advances = _amount(default=ZERO)
    other_deductions = _amount(default=ZERO)
    total_deductions = _amount(default=ZERO)
    net = _amount(default=ZERO)
    sdl = _amount(default=ZERO)
    wcf = _amount(default=ZERO)
    health_employee = _amount(default=ZERO)
    health_employer = _amount(default=ZERO)

    FIGURES = ('basic', 'gross', 'pension_base', 'wcf_base', 'taxable', 'paye', 'pension_employee', 'pension_employer',
               'student_loan', 'advances', 'other_deductions', 'total_deductions', 'net', 'sdl', 'wcf',
               'health_employee', 'health_employer')

    class Meta:
        ordering = ['id']
        verbose_name = 'payslip'
        verbose_name_plural = 'payslips'
        constraints = [models.UniqueConstraint(fields=['run', 'employee'], name='payroll_one_slip_per_employee')]

    def _check(self):
        if PayRun.objects.filter(pk=self.run_id, status__in=PayRun.FINAL).exists():
            raise Frozen('A payslip of an approved pay run cannot be changed.')

    def save(self, *args, **kwargs):
        self._check()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        self._check()
        return super().delete(*args, **kwargs)


class LoanRepayment(models.Model):
    """Money that came back on an advance: from an approved pay run, or paid by hand."""

    loan = models.ForeignKey(StaffLoan, on_delete=models.CASCADE, related_name='repayments')
    run = models.ForeignKey(PayRun, on_delete=models.PROTECT, null=True, blank=True, related_name='repayments')
    amount = _amount()
    note = models.CharField(max_length=200, blank=True)
    by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    by_name = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        constraints = [models.UniqueConstraint(fields=['loan', 'run'], condition=Q(run__isnull=False),
                                               name='payroll_one_repayment_per_run')]


class PayRunEvent(models.Model):
    """Who did what with a run, and why (no amounts). Never changed."""

    run = models.ForeignKey(PayRun, on_delete=models.CASCADE, related_name='events')
    action = models.CharField(max_length=20)
    reason = models.CharField(max_length=300, blank=True)
    by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    by_name = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
