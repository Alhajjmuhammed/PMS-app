"""
Payroll API. Every object is looked up inside the hotel of the signed-in person; the
audit log says what was done to whom, never an amount.
"""
from django.db import transaction
from django.http import HttpResponse
from rest_framework import exceptions
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.audit import audit
from api.idempotency import send_once
from api.perms import HasPerm, PermissionDenied, has_perm, is_full_editor
from apps.accounts.models import User
from apps.billing.exchange import convert, odd_rate, rate_text
from apps.billing.models import ExchangeRate
from apps.core.business_date import property_today
from apps.core.money import format_money, property_currency
from apps.payroll import reports, services
from apps.payroll.defaults import CERTAINTY
from apps.payroll.documents import build_payslip, render_payslips
from apps.payroll.models import CURRENCY, Employee, PayItem, PayrollSettings, PayRun, Payslip, RateSet, RunInput, StaffLoan
from apps.payroll.services import PayrollError, first_day, month_name
from apps.properties.models import Department

from . import serializers as s


class PayrollView(APIView):
    permission_classes = [IsAuthenticated, HasPerm]

    @property
    def prop(self):
        prop = self.request.user.assigned_property
        if prop is None:
            raise exceptions.ValidationError({'detail': 'Choose a property first.'})
        return prop

    def handle_exception(self, exc):
        if isinstance(exc, PayrollError):
            from rest_framework.views import set_rollback
            set_rollback()
            return Response({'error': exc.message, 'code': exc.code}, status=exc.status)
        return super().handle_exception(exc)

    def read(self, serializer, **kw):
        out = serializer(data=self.request.data, context={'request': self.request, 'property': self.prop}, **kw)
        out.is_valid(raise_exception=True)
        return out

    def one(self, queryset, pk):
        found = queryset.filter(pk=pk).first()
        if found is None:
            raise exceptions.NotFound()
        return found

    def loan(self, pk):
        """The advance that an earlier try of the same request has made or changed."""
        row = StaffLoan.objects.filter(pk=pk, employee__property=self.prop).first()
        return row and s.LoanSerializer(row).data

    def log(self, action, text, target=None):
        audit(self.request, action, f'Payroll: {text}', target=target, prop=self.prop)

    def ask_about_approved(self, start, employee=None):
        """
        An approved month does not change, so a first day in one pays nothing for it. Saved
        only with ``confirm`` after the person has read that.
        """
        if start is None or employee and start == employee.start_date or self.request.data.get('confirm') is True:
            return
        last = PayRun.objects.filter(property=self.prop, month__gte=first_day(start), status__in=PayRun.FINAL).order_by(
            '-month').first()
        if last is None:
            return
        if employee:
            text = (f'Pay is already approved up to {month_name(last.month)} and stays as it is: the new first day changes '
                    'no approved payslip.')
        else:
            text = (f'Pay is already approved up to {month_name(last.month)}, so this employee is not in it. Days worked until '
                    'then are not paid by themselves: after saving, add what is owed as a single payment under '
                    '"Allowances and deductions".')
        raise PayrollError(text, 'approved_month', 409)

    def must_be_owner(self, message):
        if not is_full_editor(self.request.user, self.prop.pk):
            raise PermissionDenied(None, message)


# ── settings and rates ────────────────────────────────────────────────────────

class SettingsView(PayrollView):
    required_perms = {'GET': 'payroll.view', 'PATCH': 'payroll.rates'}

    def get(self, request):
        return Response(s.SettingsSerializer(services.settings_of(self.prop)).data)

    @transaction.atomic
    def patch(self, request):
        PayrollSettings.objects.get_or_create(property=self.prop)
        row = PayrollSettings.objects.select_for_update(no_key=True).get(property=self.prop)
        data = self.read(s.SettingsSerializer, instance=row, partial=True)
        data.save()
        self.log('UPDATE', 'settings changed', row)
        return Response(data.data)


class RatesView(PayrollView):
    """The rate sets, newest first; for a hotel without any the suggestion (id null, not saved)."""
    required_perms = {'GET': 'payroll.view', 'POST': 'payroll.rates'}

    def get(self, request):
        rows = list(RateSet.objects.filter(property=self.prop))
        suggested = services.suggested_sets(self.prop)
        now = services.rates_for(self.prop, first_day(property_today(self.prop)))
        return Response({
            'current': now.pk if now else None,
            'results': s.RateSetSerializer(rows or suggested, many=True).data,
            # the hotel was put somewhere else since: what would be suggested for its new place
            'other_place': bool(now and services.for_another_place(self.prop, now)),
            'suggested': s.RateSetSerializer(suggested, many=True).data if rows else [],
            'certainty': [{'what': what, 'level': level, 'why': why}
                          for what, level, why in CERTAINTY.get(self.prop.location, ())],
            'may_confirm': is_full_editor(request.user, self.prop.pk) and has_perm(request.user, 'payroll.rates'),
        })

    def post(self, request):
        data = self.read(s.RateSetSerializer)
        row = data.save(property=self.prop, place=self.prop.location, created_by=request.user,
                        created_by_name=services.name_of(request.user))
        self.log('CREATE', f'statutory rates from {month_name(row.valid_from)} saved', row)
        return Response(s.RateSetSerializer(row).data, status=201)


class ConfirmRatesView(PayrollView):
    """The owner says the figures were checked. Without an id: the suggested ones, which are saved now."""
    required_perms = {'POST': 'payroll.rates'}

    def post(self, request, pk=None):
        self.must_be_owner('Only the owner can confirm the statutory rates.')
        row = services.confirm_rates(self.prop, request.user, pk)
        self.log('UPDATE', f'statutory rates from {month_name(row.valid_from)} confirmed', row)
        return Response(s.RateSetSerializer(row).data)


# ── employees ─────────────────────────────────────────────────────────────────

class OptionsView(PayrollView):
    """Departments and staff accounts to choose from on the employee form."""
    required_perms = {'GET': 'payroll.employees'}

    def get(self, request):
        people = User.objects.filter(assigned_property=self.prop, is_active=True, is_superuser=False).exclude(role='GUEST')
        return Response({
            'departments': list(Department.objects.filter(property=self.prop, is_active=True).values('id', 'name')),
            'users': [{'id': u.pk, 'name': u.get_full_name()} for u in people.order_by('first_name', 'last_name')],
        })


class EmployeesView(PayrollView):
    required_perms = {'GET': 'payroll.view', 'POST': 'payroll.employees'}

    def rows(self):
        return Employee.objects.filter(property=self.prop).select_related('department', 'user').prefetch_related('salaries')

    def get(self, request):
        return Response(s.EmployeeSerializer(self.rows(), many=True, context={'property': self.prop}).data)

    def post(self, request):
        """The person and the first salary together, so nobody is added without pay by accident."""
        data = self.read(s.EmployeeSerializer)
        self.ask_about_approved(data.validated_data['start_date'])
        pay = s.SalarySerializer(data={'valid_from': data.validated_data['start_date'].isoformat(),
                                       **(request.data.get('first_salary') or {})})
        try:
            pay.is_valid(raise_exception=True)
        except exceptions.ValidationError as exc:
            raise exceptions.ValidationError({'salary': next(iter(exc.detail.values()))})
        with transaction.atomic():
            employee = data.save(property=self.prop)
            services.change_salary(employee, user=request.user, **pay.validated_data)
            self.log('CREATE', f'employee {employee.name} added', employee)
        return Response(_employee(employee, self.prop), status=201)


def _employee(employee, prop):
    employee = Employee.objects.select_related('department', 'user').prefetch_related(
        'salaries', 'items', 'loans__repayments__run').get(pk=employee.pk)
    return {
        **s.EmployeeSerializer(employee, context={'property': prop}).data,
        'salaries': s.SalarySerializer(employee.salaries.all(), many=True).data,
        'items': s.ItemSerializer(employee.items.all(), many=True).data,
        'loans': s.LoanSerializer(employee.loans.all(), many=True).data,
    }


class EmployeeView(PayrollView):
    required_perms = {'GET': 'payroll.view', 'PATCH': 'payroll.employees', 'DELETE': 'payroll.employees'}

    def found(self, pk):
        return self.one(Employee.objects.filter(property=self.prop), pk)

    def get(self, request, pk):
        return Response(_employee(self.found(pk), self.prop))

    def patch(self, request, pk):
        employee = self.found(pk)
        data = self.read(s.EmployeeSerializer, instance=employee, partial=True)
        self.ask_about_approved(data.validated_data.get('start_date'), employee)
        data.save()
        self.log('UPDATE', f'employee {employee.name} changed', employee)
        return Response(_employee(employee, self.prop))

    @transaction.atomic
    def delete(self, request, pk):
        """Only somebody added by mistake; with payslips or advances he stays (give a last day instead)."""
        services._lock_property(self.prop)   # not while a run is being approved
        employee = self.found(pk)
        name = employee.name
        # figures of a run that is not approved yet are not a reason to keep him
        for rows in (Payslip, RunInput):
            rows.objects.filter(employee=employee).exclude(run__status__in=PayRun.FINAL).delete()
        employee.delete()
        self.log('DELETE', f'employee {name} deleted')
        return Response(status=204)


class SalaryView(PayrollView):
    required_perms = {'POST': 'payroll.employees'}

    def post(self, request, pk):
        employee = self.one(Employee.objects.filter(property=self.prop), pk)
        data = self.read(s.SalarySerializer).validated_data
        services.change_salary(employee, user=request.user, **data)
        self.log('UPDATE', f'salary of {employee.name} changed', employee)
        return Response(_employee(employee, self.prop), status=201)


class ItemsView(PayrollView):
    required_perms = {'GET': 'payroll.view', 'POST': 'payroll.employees'}

    def get(self, request):
        rows = PayItem.objects.filter(employee__property=self.prop).select_related('employee')
        return Response(s.ItemSerializer(rows, many=True).data)

    def post(self, request):
        data = self.read(s.ItemSerializer)
        services.refuse_fixed_month(data.validated_data['employee'], data.validated_data.get('last_month'))
        row = data.save(by=request.user, by_name=services.name_of(request.user))
        self.log('CREATE', f'{row.get_kind_display().lower()} for {row.employee.name} added', row)
        return Response(s.ItemSerializer(row).data, status=201)


class ItemView(PayrollView):
    required_perms = {'PATCH': 'payroll.employees', 'DELETE': 'payroll.employees'}

    def found(self, pk):
        return self.one(PayItem.objects.filter(employee__property=self.prop).select_related('employee'), pk)

    def patch(self, request, pk):
        row = self.found(pk)
        data = self.read(s.ItemSerializer, instance=row, partial=True)
        new = {'first_month': row.first_month, 'last_month': row.last_month, **data.validated_data}
        if new['first_month'] == new['last_month']:   # (a monthly one may well be stopped after an approved month)
            services.refuse_fixed_month(row.employee, new['last_month'])
        data.save()
        self.log('UPDATE', f'{row.get_kind_display().lower()} of {row.employee.name} changed', row)
        return Response(data.data)

    def delete(self, request, pk):
        row = self.found(pk)
        self.log('DELETE', f'{row.get_kind_display().lower()} of {row.employee.name} removed', row)
        row.delete()
        return Response(status=204)


class LoansView(PayrollView):
    required_perms = {'GET': 'payroll.view', 'POST': 'payroll.employees'}

    def get(self, request):
        rows = StaffLoan.objects.filter(employee__property=self.prop).select_related('employee').prefetch_related(
            'repayments__run')
        return Response(s.LoanSerializer(rows, many=True).data)

    def post(self, request):
        return send_once(request, 'advance', self.prop, self._create, self.loan)

    def _create(self):
        request = self.request
        data = self.read(s.LoanSerializer)
        row = data.save(by=request.user, by_name=services.name_of(request.user))
        self.log('CREATE', f'advance for {row.employee.name} added', row)
        return Response(s.LoanSerializer(row).data, status=201)


class LoanView(PayrollView):
    required_perms = {'PATCH': 'payroll.employees', 'DELETE': 'payroll.employees'}

    def found(self, pk):
        return self.one(StaffLoan.objects.select_for_update(of=('self',), no_key=True).filter(employee__property=self.prop), pk)

    @transaction.atomic
    def patch(self, request, pk):
        row = self.found(pk)
        row.instalment = self.read(s.InstalmentSerializer).validated_data['instalment']
        row.save(update_fields=['instalment'])
        self.log('UPDATE', f'instalment of {row.employee.name} changed', row)
        return Response(s.LoanSerializer(row).data)

    @transaction.atomic
    def delete(self, request, pk):
        row = self.found(pk)
        if row.repayments.exists():
            raise PayrollError('Something was already paid back on this advance, so it cannot be deleted.', 'in_use')
        self.log('DELETE', f'advance of {row.employee.name} deleted', row)
        row.delete()
        return Response(status=204)


class RepayView(PayrollView):
    """Money paid back in cash, or written off: it lowers what is still owed."""
    required_perms = {'POST': 'payroll.employees'}

    def post(self, request, pk):
        return send_once(request, 'repayment', self.prop, lambda: self._repay(request, pk), self.loan)

    def _repay(self, request, pk):
        data = self.read(s.RepaySerializer).validated_data
        row = services.repay_by_hand(self.prop, pk, user=request.user, **data)
        self.log('UPDATE', f'repayment of {row.employee.name} recorded', row)
        row = StaffLoan.objects.get(pk=row.pk)
        return Response(s.LoanSerializer(row).data, status=201)


# ── pay runs ──────────────────────────────────────────────────────────────────

def run_data(run, prop, user):
    """A run with everybody in it: what was typed, and the figures once calculated."""
    run.property = prop
    people = [] if run.is_final else services.employees_of(run)
    blockers = []
    if not run.is_final:
        rates = services.rates_for(prop, first_day(run.month))
        if rates and rates.confirmed_at is None or not rates and not RateSet.objects.filter(property=prop).exists():
            blockers.append('The owner must check and confirm the statutory rates before this pay run can be approved.')
        if rates and services.for_another_place(prop, rates):
            blockers.append(services.OTHER_PLACE)
    return {
        **s.RunSerializer(run).data,
        'outdated': run.status == 'CALCULATED' and services.is_outdated(run),
        'blockers': blockers,
        'exchange': services.exchange_of(run, people), 'hotel_currency': property_currency(prop),
        'may_reopen': run.status == PayRun.Status.APPROVED and is_full_editor(user, prop.pk) and has_perm(user, 'payroll.approve'),
        'people': [{'employee': e.pk, 'name': e.name, 'number': e.number,
                    'basis': (services._salaries(e, max(first_day(run.month), e.start_date), services.last_day(run.month))[0]
                              or 'MONTHLY')} for e in people],
        'inputs': s.InputRowSerializer(run.inputs.all(), many=True).data,
        'slips': s.SlipSerializer(sorted(run.slips.all(), key=lambda x: x.person.get('name', '').lower()), many=True).data,
        'events': s.EventSerializer(run.events.all(), many=True).data,
    }


class RunsView(PayrollView):
    required_perms = {'GET': 'payroll.view', 'POST': 'payroll.run'}

    def get(self, request):
        return Response(s.RunSerializer(PayRun.objects.filter(property=self.prop), many=True).data)

    def post(self, request):
        run = services.create_run(self.prop, self.read(s.NewRunSerializer).validated_data['month'], request.user)
        self.log('CREATE', f'pay run {month_name(run.month)} started', run)
        return Response(run_data(run, self.prop, request.user), status=201)


class _RunView(PayrollView):
    def found(self, pk):
        return self.one(PayRun.objects.filter(property=self.prop), pk)

    def answer(self, run):
        return Response(run_data(self.found(run.pk), self.prop, self.request.user))


class RunView(_RunView):
    required_perms = {'GET': 'payroll.view', 'DELETE': 'payroll.run'}

    def get(self, request, pk):
        return self.answer(self.found(pk))

    def delete(self, request, pk):
        run = self.found(pk)
        services.delete_run(self.prop, pk)
        self.log('DELETE', f'pay run {month_name(run.month)} deleted')
        return Response(status=204)


class RunInputsView(_RunView):
    required_perms = {'PUT': 'payroll.run'}

    def put(self, request, pk):
        self.found(pk)
        rows = s.RunInputSerializer(data=request.data.get('rows') if hasattr(request.data, 'get') else None, many=True)
        rows.is_valid(raise_exception=True)
        run = services.save_inputs(self.prop, pk, rows.validated_data)
        self.log('UPDATE', f'days and hours of pay run {month_name(run.month)} changed', run)
        return self.answer(run)


class ServiceChargeView(_RunView):
    required_perms = {'POST': 'payroll.run'}

    def post(self, request, pk):
        self.found(pk)
        run = services.share_service_charge(self.prop, pk, self.read(s.TotalSerializer).validated_data['total'])
        self.log('UPDATE', f'service charge of pay run {month_name(run.month)} shared', run)
        return self.answer(run)


def month_rate_question(run, currency, unit, rate):
    """None, or the question before this rate is saved: the first one, an unusual one or one far from the last."""
    other = CURRENCY if unit == currency else currency
    last = services.latest_rate(run.property, currency, run)
    odd = odd_rate(rate, unit, other, last and ExchangeRate(
        second_currency=currency, base_currency=CURRENCY, unit_currency=last['unit'], rate=last['rate']),
        first='Check the rate before salaries are turned into shillings with it.')
    if odd is None:
        return None
    reason, text, usual = odd
    amount = services.currencies_of(run)[currency]
    return {'error': text, 'code': 'confirm_rate', 'reason': reason, 'last': services.rate_of(last, currency) if last else None,
            'usual': usual or None, 'new': rate_text(rate, unit, other),
            'examples': [{'agreed': format_money(amount, currency), 'paid': format_money(convert(amount, rate, unit, CURRENCY), CURRENCY)}]}


class RunRateView(_RunView):
    """What one unit of another currency is worth in this month's pay run; typed for every month again."""
    required_perms = {'POST': 'payroll.run'}

    def post(self, request, pk):
        run = self.found(pk)
        run.property = self.prop
        services._open(run)
        data = s.MonthRateSerializer(data=request.data, context={'base': CURRENCY})
        data.is_valid(raise_exception=True)
        currency, unit, rate = (data.validated_data[f] for f in ('second_currency', 'unit_currency', 'rate'))
        services.check_rate_wanted(run, currency)
        question = None if request.data.get('confirm') is True else month_rate_question(run, currency, unit, rate)
        if question:
            return Response(question, status=409)
        run, changed = services.set_exchange_rate(self.prop, pk, currency=currency, unit=unit, rate=rate, user=request.user)
        if changed:
            self.log('UPDATE', f'exchange rate of pay run {month_name(run.month)}: '
                               f'{services.rate_of(run.exchange_rates[currency], currency)}', run)
        return self.answer(run)


class CalculateView(_RunView):
    required_perms = {'POST': 'payroll.run'}

    def post(self, request, pk):
        run = services.calculate(self.prop, self.found(pk).pk, request.user)
        self.log('UPDATE', f'pay run {month_name(run.month)} calculated', run)
        return self.answer(run)


class ApproveView(_RunView):
    required_perms = {'POST': 'payroll.approve'}

    def post(self, request, pk):
        run = services.approve(self.prop, self.found(pk).pk, request.user)
        self.log('UPDATE', f'pay run {month_name(run.month)} approved', run)
        return self.answer(run)


class PaidView(_RunView):
    required_perms = {'POST': 'payroll.pay'}

    def post(self, request, pk):
        self.found(pk)
        run = services.mark_paid(self.prop, pk, request.user, **self.read(s.PaySerializer).validated_data)
        self.log('UPDATE', f'pay run {month_name(run.month)} marked as paid', run)
        return self.answer(run)


class ReopenView(_RunView):
    required_perms = {'POST': 'payroll.approve'}

    def post(self, request, pk):
        self.must_be_owner('Only the owner can reopen an approved pay run.')
        self.found(pk)
        reason = self.read(s.ReasonSerializer).validated_data['reason']
        run = services.reopen(self.prop, pk, request.user, reason)
        self.log('UPDATE', f'pay run {month_name(run.month)} reopened', run)
        return self.answer(run)


def _csv(text, name):
    response = HttpResponse(text, content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{name}.csv"'
    response['Cache-Control'] = 'no-store'
    return response


class PaymentsView(_RunView):
    """Who gets how much and where (?file=csv for the bank). Nothing is sent from here."""
    required_perms = {'GET': 'payroll.pay'}

    def get(self, request, pk):
        run = self.found(pk)
        if not run.is_final:
            raise PayrollError('The payment list is made when the pay run is approved.', 'not_approved', 409)
        if request.query_params.get('file') != 'csv':
            return Response({'results': reports.payment_rows(run), 'currency': run.currency})
        self.log('EXPORT', f'payment list {month_name(run.month)} downloaded', run)
        return _csv(reports.payments_csv(run), f'payments_{run.month:%Y_%m}')


# ── payslips ──────────────────────────────────────────────────────────────────

def _pdf(docs, request, name):
    response = HttpResponse(render_payslips(docs, request.query_params.get('lang', 'en')), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{name}.pdf"'
    response['Cache-Control'] = 'no-store'
    return response


class AllPayslipsView(_RunView):
    """Every payslip of a run as one PDF to print and hand out, one per page."""
    required_perms = {'GET': 'payroll.view'}

    def get(self, request, pk):
        run = self.found(pk)
        slips = sorted(run.slips.select_related('run__property'), key=lambda x: x.person.get('name', '').lower())
        if not slips:
            raise PayrollError('Calculate the pay run first.', 'not_calculated', 409)
        self.log('EXPORT', f'payslips {month_name(run.month)} downloaded', run)
        return _pdf([build_payslip(x) for x in slips], request, f'payslips_{run.month:%Y_%m}')


class PayslipView(PayrollView):
    required_perms = {'GET': 'payroll.view'}
    pdf = False

    def slips(self):
        return Payslip.objects.filter(run__property=self.prop).select_related('run__property')

    def get(self, request, pk):
        doc = build_payslip(self.one(self.slips(), pk))
        if not self.pdf:
            return Response(doc)
        return _pdf([doc], request, f'payslip_{doc["year"]}_{doc["month"]}_{doc["id"]}')


def own_slips(user):
    """The person's own payslips at the hotel he works for now, once they are paid."""
    return Payslip.objects.filter(
        employee__user=user, employee__property=user.assigned_property_id, run__property=user.assigned_property_id,
        run__status=PayRun.Status.PAID).select_related('run__property').order_by('-run__month')


class MyPayslipsView(PayrollView):
    required_perms = {'GET': 'payroll.own'}

    def get(self, request):
        return Response([{'id': x.pk, 'month': x.run.month.isoformat(), 'gross': str(x.gross), 'net': str(x.net),
                          'currency': x.run.currency, 'paid_on': x.run.paid_on.isoformat() if x.run.paid_on else ''}
                         for x in own_slips(request.user)])


class MyPayslipView(PayslipView):
    required_perms = {'GET': 'payroll.own'}

    def slips(self):
        return own_slips(self.request.user)


# ── reports ───────────────────────────────────────────────────────────────────

class ReportView(PayrollView):
    required_perms = {'GET': 'payroll.view'}

    def get(self, request, kind):
        if kind not in reports.KINDS:
            raise exceptions.NotFound()
        month = request.query_params.get('month')
        month = s.MonthField().run_validation(month) if month else first_day(property_today(self.prop))
        report = reports.build_report(self.prop, kind, month)
        if request.query_params.get('file') != 'csv':
            return Response(report)
        self.log('EXPORT', f'list {report["title"]} of {report["period"]} downloaded')
        return _csv(reports.report_csv(report), f'payroll_{kind}_{month:%Y_%m}')
