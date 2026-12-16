from datetime import timedelta
from decimal import Decimal

from django.core.validators import RegexValidator
from rest_framework import serializers

from api.v1.billing.exchange_views import RateSerializer
from apps.billing.exchange import known_currency, unit_of
from apps.core.business_date import property_today
from apps.payroll.models import (
    CURRENCY, Employee, PayItem, PayrollSettings, PayRun, PayRunEvent, Payslip, RateSet, RunInput, SalaryChange, StaffLoan,
)
from apps.payroll.services import first_day, month_name

_number = RegexValidator(r'^[A-Za-z0-9][A-Za-z0-9 ./-]*$', 'Use only letters, numbers, spaces, ".", "-" and "/".')
MAX = Decimal('999999999')


def shillings(minimum=0, **kw):
    """Whole shillings."""
    return serializers.DecimalField(max_digits=12, decimal_places=0, min_value=Decimal(minimum), max_value=MAX, **kw)


def rate(**kw):
    return serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal('0'), max_value=Decimal('100'), **kw)


class MonthField(serializers.DateField):
    """Any day of a month (or "2026-11"), kept as its first day."""

    def to_internal_value(self, value):
        if isinstance(value, str) and len(value) == 7:
            value += '-01'
        return first_day(super().to_internal_value(value))


class SettingsSerializer(serializers.ModelSerializer):
    working_days = serializers.DecimalField(max_digits=4, decimal_places=1, min_value=Decimal('1'), max_value=Decimal('31'))
    working_hours = serializers.DecimalField(max_digits=5, decimal_places=1, min_value=Decimal('1'), max_value=Decimal('400'))
    overtime_multiplier = serializers.DecimalField(max_digits=4, decimal_places=2, min_value=Decimal('1'), max_value=Decimal('5'))
    minimum_wage = shillings(allow_null=True, required=False)

    class Meta:
        model = PayrollSettings
        fields = ['working_days', 'working_hours', 'overtime_multiplier', 'minimum_wage', 'sdl']


class BandSerializer(serializers.Serializer):
    over = shillings()
    rate = rate()


class RateSetSerializer(serializers.ModelSerializer):
    valid_from = MonthField()
    bands = BandSerializer(many=True)
    nonresident_rate = rate()
    secondary_rate = rate()
    pension_employee_rate = rate()
    pension_employer_rate = rate()
    sdl_rate = rate()
    wcf_rate = rate()
    student_loan_rate = rate()
    sdl_min_employees = serializers.IntegerField(min_value=0, max_value=10000)
    nonresident_after_pension = serializers.BooleanField()
    wcf_fixed_only = serializers.BooleanField()
    health_employee_rate = rate(required=False)
    health_employer_rate = rate(required=False)

    class Meta:
        model = RateSet
        fields = ['id', 'valid_from', *RateSet.FIGURES, 'note', 'created_by_name', 'created_at', 'confirmed_by_name',
                  'confirmed_at', 'place']
        read_only_fields = ['place', 'created_by_name', 'created_at', 'confirmed_by_name', 'confirmed_at']

    def validate_bands(self, bands):
        if not 1 <= len(bands) <= 12:
            raise serializers.ValidationError('Enter between 1 and 12 tax bands.')
        starts = [b['over'] for b in bands]
        if starts[0] != 0 or starts != sorted(set(starts)):
            raise serializers.ValidationError('The first tax band starts at 0 and each next one at a higher amount.')
        return [{'over': f"{b['over']:f}", 'rate': f"{b['rate'].normalize():f}"} for b in bands]


class AgreedSerializer(serializers.Serializer):
    """An amount with the currency it is agreed in: whole shillings, or with cents where the currency has them."""
    currency = serializers.CharField(max_length=3, required=False, default=CURRENCY)

    def validate_currency(self, value):
        value = value.strip().upper() or CURRENCY
        if not known_currency(value):
            raise serializers.ValidationError('Choose a currency from the list.')
        return value

    def validate(self, attrs):
        now = {f: attrs.get(f, getattr(self.instance, f, None)) for f in ('amount', 'currency')}
        if now['amount'] % unit_of(now['currency']):
            raise serializers.ValidationError({'amount': 'Enter a whole amount, without cents.'})
        return attrs

    def to_representation(self, row):
        data = super().to_representation(row)
        data['amount'] = f'{row.amount:.{-unit_of(row.currency).as_tuple().exponent}f}'
        return data


def agreed(minimum):
    return serializers.DecimalField(max_digits=12, decimal_places=2, min_value=minimum, max_value=MAX)


class SalarySerializer(AgreedSerializer, serializers.ModelSerializer):
    amount = agreed(Decimal('0.01'))

    class Meta:
        model = SalaryChange
        fields = ['id', 'basis', 'amount', 'currency', 'valid_from', 'reason', 'by_name', 'at']
        read_only_fields = ['by_name', 'at']


class EmployeeSerializer(serializers.ModelSerializer):
    number = serializers.CharField(max_length=30, required=False, allow_blank=True, validators=[_number])
    bank_account = serializers.CharField(max_length=40, required=False, allow_blank=True, validators=[_number])
    tin = serializers.CharField(max_length=30, required=False, allow_blank=True, validators=[_number])
    nssf_number = serializers.CharField(max_length=30, required=False, allow_blank=True, validators=[_number])
    student_loan_number = serializers.CharField(max_length=40, required=False, allow_blank=True, validators=[_number])
    department_name = serializers.CharField(source='department.name', read_only=True, default='')
    user_email = serializers.CharField(source='user.email', read_only=True, default='')
    is_active = serializers.SerializerMethodField()
    salary = serializers.SerializerMethodField()

    class Meta:
        model = Employee
        fields = ['id', 'number', 'name', 'job_title', 'department', 'department_name', 'user', 'user_email', 'contract',
                  'start_date', 'end_date', 'pay_method', 'bank_name', 'bank_account', 'mobile_number', 'tin',
                  'nssf_number', 'in_pension', 'student_loan', 'student_loan_number', 'is_resident',
                  'secondary_employment', 'is_active', 'salary']

    @property
    def prop(self):
        return self.context['property']

    def get_is_active(self, e):
        return e.end_date is None or e.end_date >= property_today(self.prop)

    def get_salary(self, e):
        """The salary now (or the first one, when it starts later)."""
        today, rows = property_today(self.prop), list(e.salaries.all())
        now = next((s for s in rows if s.valid_from <= today), rows[-1] if rows else None)
        return SalarySerializer(now).data if now else None

    def validate_user(self, user):
        if user is None:
            return None
        if user.assigned_property_id != self.prop.pk or user.is_superuser or user.role == 'GUEST':
            raise serializers.ValidationError('This account does not belong to the staff of this property.')
        if Employee.objects.filter(property=self.prop, user=user).exclude(pk=getattr(self.instance, 'pk', None)).exists():
            raise serializers.ValidationError('This account is already linked to another employee.')
        return user

    def validate_department(self, department):
        if department is not None and department.property_id != self.prop.pk:
            raise serializers.ValidationError('This department does not belong to this property.')
        return department

    def validate_number(self, value):
        value = value.strip()
        if value and Employee.objects.filter(property=self.prop, number=value).exclude(
                pk=getattr(self.instance, 'pk', None)).exists():
            raise serializers.ValidationError('Another employee has this staff number.')
        return value

    def validate_mobile_number(self, value):
        digits = value.replace(' ', '').replace('-', '').lstrip('+')
        if digits and not (digits.isascii() and digits.isdigit() and 9 <= len(digits) <= 15):
            raise serializers.ValidationError('Enter the number with digits only, for example 0712345678.')
        return digits

    def validate(self, attrs):
        start = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        if start and end and end < start:
            raise serializers.ValidationError({'end_date': 'The last day is before the first day.'})
        if self.instance is None or 'number' in attrs:
            attrs['number'] = attrs.get('number') or (self.instance.number if self.instance else self.next_number())
        return attrs

    def next_number(self):
        used = set(Employee.objects.filter(property=self.prop).values_list('number', flat=True))
        n = len(used) + 1
        while f'{n:03d}' in used:
            n += 1
        return f'{n:03d}'


class ItemSerializer(AgreedSerializer, serializers.ModelSerializer):
    amount = agreed(-MAX)
    first_month = MonthField()
    last_month = MonthField(allow_null=True, required=False)
    employee_name = serializers.CharField(source='employee.name', read_only=True)

    class Meta:
        model = PayItem
        fields = ['id', 'employee', 'employee_name', 'kind', 'name', 'amount', 'currency', 'taxable', 'pensionable', 'first_month',
                  'last_month', 'reason', 'by_name', 'at']
        read_only_fields = ['by_name', 'at']

    def validate_employee(self, employee):
        if employee.property_id != self.context['property'].pk:
            raise serializers.ValidationError('This employee does not exist.')
        if self.instance and self.instance.employee_id != employee.pk:
            raise serializers.ValidationError('This cannot be moved to another employee.')
        return employee

    def validate(self, attrs):
        attrs = super().validate(attrs)

        def now(field):
            return attrs.get(field, getattr(self.instance, field, None))
        if now('last_month') and now('last_month') < now('first_month'):
            raise serializers.ValidationError({'last_month': 'The last month is before the first month.'})
        if now('amount') == 0:
            raise serializers.ValidationError({'amount': 'Enter an amount.'})
        if now('kind') == 'ADJUSTMENT':
            if not (now('reason') or '').strip():
                raise serializers.ValidationError({'reason': 'Write which month is corrected and why.'})
            attrs['last_month'] = now('first_month')
        elif now('amount') < 0:
            raise serializers.ValidationError({'amount': 'Enter an amount above zero.'})
        return attrs


class LoanSerializer(serializers.ModelSerializer):
    amount = shillings(minimum=1)
    instalment = shillings(minimum=1)
    first_month = MonthField()
    employee_name = serializers.CharField(source='employee.name', read_only=True)
    balance = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    repayments = serializers.SerializerMethodField()

    class Meta:
        model = StaffLoan
        fields = ['id', 'employee', 'employee_name', 'name', 'amount', 'instalment', 'given_on', 'first_month', 'balance',
                  'repayments', 'by_name', 'at']
        read_only_fields = ['by_name', 'at']

    def get_repayments(self, loan):
        return [{'amount': str(r.amount), 'month': month_name(r.run.month) if r.run else '', 'note': r.note,
                 'by_name': r.by_name, 'at': r.at.isoformat()} for r in loan.repayments.all()]

    def validate_employee(self, employee):
        if employee.property_id != self.context['property'].pk:
            raise serializers.ValidationError('This employee does not exist.')
        return employee

    def validate(self, attrs):
        if attrs['instalment'] > attrs['amount']:
            raise serializers.ValidationError({'instalment': 'The instalment is more than the advance.'})
        return attrs


class InstalmentSerializer(serializers.Serializer):
    """The only thing that changes on an advance: how fast it is taken back."""
    instalment = shillings(minimum=1)


class RepaySerializer(serializers.Serializer):
    amount = shillings(minimum=1)
    note = serializers.CharField(max_length=200)


class RunInputSerializer(serializers.Serializer):
    employee = serializers.IntegerField(min_value=1)
    units = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=Decimal('0'), max_value=Decimal('744'),
                                     allow_null=True, required=False)
    overtime_hours = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=Decimal('0'),
                                              max_value=Decimal('400'), required=False)
    overtime_multiplier = serializers.DecimalField(max_digits=4, decimal_places=2, min_value=Decimal('1'),
                                                   max_value=Decimal('5'), allow_null=True, required=False)
    absent_days = serializers.DecimalField(max_digits=4, decimal_places=1, min_value=Decimal('0'), max_value=Decimal('31'),
                                           required=False)
    service_charge = shillings(required=False)


class NewRunSerializer(serializers.Serializer):
    month = MonthField()


class MonthRateSerializer(RateSerializer):
    """{"currency": "USD", "unit_currency": "USD", "rate": "2600"}: 1 USD = 2,600 TZS."""
    def to_internal_value(self, data):
        if not hasattr(data, 'get') or not data.get('currency'):
            raise serializers.ValidationError({'currency': ['This field is required.']})
        return super().to_internal_value({'second_currency': data['currency'], 'unit_currency': data.get('unit_currency'),
                                          'rate': data.get('rate')})


class TotalSerializer(serializers.Serializer):
    total = shillings()


class PaySerializer(serializers.Serializer):
    method = serializers.CharField(max_length=50)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    paid_on = serializers.DateField(required=False, allow_null=True, default=None)

    def validate_paid_on(self, value):
        if value and value > property_today(self.context['property']) + timedelta(days=1):
            raise serializers.ValidationError('This date is in the future.')
        return value


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class RunSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayRun
        fields = ['id', 'month', 'status', 'currency', 'sdl_applies', 'totals', 'place', 'calculated_by_name', 'calculated_at',
                  'approved_by_name', 'approved_at', 'paid_by_name', 'paid_at', 'paid_on', 'paid_method', 'paid_reference']


class SlipSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    number = serializers.SerializerMethodField()

    class Meta:
        model = Payslip
        fields = ['id', 'employee', 'name', 'number', 'department', 'warnings', *Payslip.FIGURES]

    def get_name(self, slip):
        return slip.person.get('name', '')

    def get_number(self, slip):
        return slip.person.get('number', '')


class InputRowSerializer(serializers.ModelSerializer):
    class Meta:
        model = RunInput
        fields = ['employee', 'units', 'overtime_hours', 'overtime_multiplier', 'absent_days', 'service_charge']


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayRunEvent
        fields = ['action', 'reason', 'by_name', 'at']
