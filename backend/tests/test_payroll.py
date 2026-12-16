"""Payroll through the API: pay runs, advances, rates, who may see what, payslips, lists."""
import csv
import io
import json
import logging
from datetime import date
from decimal import Decimal as D
from pathlib import Path
from unittest import mock

import pytest
from django.db import transaction
from django.db.models.query import QuerySet

from apps.accounts.models import ActivityLog, CustomRole
from apps.payroll import services
from apps.payroll.models import Employee, Frozen, LoanRepayment, PayItem, PayRun, Payslip, RateSet, StaffLoan
from apps.payroll.payslip_sw import TEXTS
from apps.payroll.reports import safe_cell
from apps.properties.models import Property
from tests.test_fixes_billing_frontdesk_pos import client_for
from tests.test_invoice_document import pdf_text

pytestmark = pytest.mark.django_db
B = '/api/v1/payroll/'
OCT, NOV, DEC = '2026-10-01', '2026-11-01', '2026-12-01'


class Hotel:
    """A hotel in shillings, with its owner signed in."""

    def __init__(self, code, rates=True, **kw):
        self.prop = Property.objects.create(**{
            'name': f'Hotel {code}', 'code': code, 'address': 'Plot 1', 'city': 'Moshi', 'country': 'Tanzania',
            'currency': 'TZS', 'disabled_modules': [], **kw})
        self.c, self.owner = client_for(self.prop, f'owner@{code.lower()}.test', 'ADMIN')
        if rates:
            services.confirm_rates(self.prop, self.owner)

    def person(self, role, email=None):
        return client_for(self.prop, email or f'{role.lower()}{Employee.objects.count()}@{self.prop.code.lower()}.test', role)

    def ok(self, method, path, data=None, status=(200, 201)):
        r = getattr(self.c, method)(B + path, data, format='json')
        assert r.status_code in status, r.content
        return r.data

    def refused(self, method, path, data=None, code=None, status=409):
        r = getattr(self.c, method)(B + path, data, format='json')
        assert r.status_code == status, r.content
        assert code is None or r.data.get('code') == code, r.data
        return r.data

    def employee(self, name='Asha Juma', salary=600_000, start='2026-01-01', basis='MONTHLY', **kw):
        return self.ok('post', 'employees/', {
            'name': name, 'start_date': start, 'tin': '1-2-3', 'nssf_number': 'N1', 'bank_name': 'CRDB',
            'bank_account': '0150', **kw, 'first_salary': {'basis': basis, 'amount': str(salary)}})['id']

    def run(self, month=NOV):
        return self.ok('post', 'runs/', {'month': month})['id']

    def calc(self, run):
        return self.ok('post', f'runs/{run}/calculate/')

    def approved(self, month=NOV):
        run = self.run(month)
        self.calc(run)
        self.ok('post', f'runs/{run}/approve/')
        return run

    def slip(self, run, employee):
        return Payslip.objects.get(run=run, employee=employee)


@pytest.fixture
def h():
    return Hotel('PAY')


# ── from draft to paid ────────────────────────────────────────────────────────

def test_a_month_from_start_to_paid(h):
    asha, juma = h.employee(), h.employee('Juma Ally', 1_200_000, student_loan=True, student_loan_number='S1')
    run = h.run()
    data = h.calc(run)
    assert data['status'] == 'CALCULATED' and not data['outdated'] and data['calculated_by_name'] == 'A B'
    slips = {s['employee']: s for s in data['slips']}
    # 600,000 - 60,000 NSSF; taxable 540,000: 20,000 + 20% of 20,000
    assert (D(slips[asha]['paye']), D(slips[asha]['net'])) == (24_000, 516_000)
    assert D(slips[juma]['net']) == 748_000
    for field in Payslip.FIGURES:
        assert D(data['totals'][field]) == sum(D(s[field]) for s in data['slips'])
    data = h.ok('post', f'runs/{run}/approve/')
    assert (data['status'], data['approved_by_name'], data['may_reopen']) == ('APPROVED', 'A B', True)
    data = h.ok('post', f'runs/{run}/paid/', {'method': 'CRDB', 'reference': 'B-77', 'paid_on': '2026-11-30'})
    assert (data['status'], data['paid_reference'], data['paid_on']) == ('PAID', 'B-77', '2026-11-30')
    assert [e['action'] for e in data['events']] == ['CREATED', 'CALCULATED', 'APPROVED', 'PAID']


def test_one_run_per_month(h):
    h.run()
    h.refused('post', 'runs/', {'month': '2026-11-17'}, 'run_exists')
    assert PayRun.objects.count() == 1


def test_each_step_once_and_in_order(h):
    h.employee()
    run = h.run()
    h.refused('post', f'runs/{run}/approve/', code='not_calculated')
    h.calc(run)
    h.refused('post', f'runs/{run}/paid/', {'method': 'x'}, 'not_approved')
    h.refused('get', f'runs/{run}/payments/', code='not_approved')
    h.ok('post', f'runs/{run}/approve/')
    h.refused('post', f'runs/{run}/approve/', code='already_approved')
    h.ok('post', f'runs/{run}/paid/', {'method': 'x', 'reference': 'first'})
    h.refused('post', f'runs/{run}/paid/', {'method': 'y', 'reference': 'second'}, 'already_paid')
    assert PayRun.objects.get().paid_reference == 'first'


def test_approve_and_pay_lock_the_run(h):
    """Two people pressing the button together: the second one waits for the first and is refused."""
    h.employee()
    run = h.run()
    h.calc(run)
    original, locked = QuerySet.select_for_update, []

    def spy(self, *args, **kw):
        locked.append(self.model.__name__)
        return original(self, *args, **kw)

    for path, body in (('approve', None), ('paid', {'method': 'x'})):
        locked.clear()
        with mock.patch.object(QuerySet, 'select_for_update', spy):
            h.ok('post', f'runs/{run}/{path}/', body)
        assert 'PayRun' in locked
        assert path == 'paid' or 'StaffLoan' in locked


def test_an_approved_run_cannot_be_changed(h):
    e = h.employee()
    run = h.approved()
    before = list(Payslip.objects.filter(run=run).values())
    for method, path, body in (('post', 'calculate/', None), ('delete', '', None),
                               ('put', 'inputs/', {'rows': [{'employee': e, 'overtime_hours': '9'}]}),
                               ('post', 'service-charge/', {'total': '1000'})):
        h.refused(method, f'runs/{run}/{path}', body, 'run_approved')
    slip, row = h.slip(run, e), PayRun.objects.get(pk=run)
    slip.net = D(1)
    with pytest.raises(Frozen):
        slip.save()
    with pytest.raises(Frozen):
        slip.delete()
    row.totals = {}
    with pytest.raises(Frozen):
        row.save()
    with pytest.raises(Frozen):
        row.save(update_fields=['totals'])
    with pytest.raises(Frozen):
        row.delete()
    # neither a new rate, a new name nor another bank account touches the old payslip
    h.ok('post', 'rates/', {**rates_body(), 'valid_from': NOV, 'secondary_rate': '1'})
    h.ok('patch', f'employees/{e}/', {'name': 'New Name', 'bank_account': '999'})
    assert list(Payslip.objects.filter(run=run).values()) == before
    assert PayRun.objects.get(pk=run).rates['secondary_rate'] == '30.00'
    h.refused('delete', f'employees/{e}/', status=400, code='in_use')


@pytest.mark.parametrize('change', ['salary', 'item', 'advance', 'rates', 'settings', 'employee'])
def test_figures_that_are_no_longer_right_are_not_approved(h, change):
    e = h.employee()
    run = h.run()
    h.calc(run)
    if change == 'salary':
        h.ok('post', f'employees/{e}/salary/', {'basis': 'MONTHLY', 'amount': '700000', 'valid_from': NOV})
    elif change == 'item':
        h.ok('post', 'items/', {'employee': e, 'kind': 'EARNING', 'name': 'Food', 'amount': '10000', 'first_month': NOV})
    elif change == 'advance':
        h.ok('post', 'advances/', {'employee': e, 'amount': '50000', 'instalment': '50000', 'given_on': NOV, 'first_month': NOV})
    elif change == 'rates':
        h.ok('post', 'rates/', {**rates_body(), 'valid_from': NOV, 'wcf_rate': '1'})
    elif change == 'settings':
        h.ok('patch', 'settings/', {'sdl': 'ALWAYS'})
    else:
        h.employee('Late Entry')
    assert h.ok('get', f'runs/{run}/')['outdated']
    h.refused('post', f'runs/{run}/approve/', code='outdated')
    h.calc(run)
    if change == 'rates':
        h.refused('post', f'runs/{run}/approve/', code='rates_not_confirmed')
        h.ok('post', f"rates/{RateSet.objects.order_by('-pk').first().pk}/confirm/")
    h.ok('post', f'runs/{run}/approve/')


def test_typing_hours_after_the_calculation_needs_a_new_one(h):
    e = h.employee(salary=390_000)
    run = h.run()
    h.calc(run)
    data = h.ok('put', f'runs/{run}/inputs/', {'rows': [{'employee': e, 'overtime_hours': '10', 'absent_days': '1'}]})
    assert data['status'] == 'DRAFT'
    h.calc(run)
    # 390,000 - 15,000 for a day + 10 x 2,000 x 1.5
    assert h.slip(run, e).gross == 405_000
    h.ok('patch', 'settings/', {'overtime_multiplier': '2'})
    h.calc(run)
    assert h.slip(run, e).gross == 415_000
    h.refused('put', f'runs/{run}/inputs/', {'rows': [{'employee': 999999}]}, status=404)


def test_reopening(h):
    e = h.employee()
    h.ok('post', 'advances/', {'employee': e, 'amount': '90000', 'instalment': '30000', 'given_on': OCT, 'first_month': OCT})
    october = h.approved(OCT)
    assert StaffLoan.objects.get().balance == 60_000
    assert h.c.post(f'{B}runs/{october}/reopen/', {}, format='json').status_code == 400     # a reason is needed
    data = h.ok('post', f'runs/{october}/reopen/', {'reason': 'Wrong hours'})
    assert data['status'] == 'CALCULATED' and data['events'][-1]['reason'] == 'Wrong hours'
    assert StaffLoan.objects.get().balance == 90_000 and not LoanRepayment.objects.exists()
    h.ok('post', f'runs/{october}/approve/')
    november = h.approved(NOV)
    h.refused('post', f'runs/{october}/reopen/', {'reason': 'x'}, 'later_approved')
    h.ok('post', f'runs/{november}/paid/', {'method': 'Cash'})
    h.refused('post', f'runs/{november}/reopen/', {'reason': 'x'}, 'already_paid')


def test_only_the_owner_reopens_and_confirms(h):
    h.employee()
    run = h.approved()
    role = CustomRole.objects.create(property=h.prop, name='Deputy', base_role='MANAGER',
                                     permissions=['payroll.approve', 'payroll.rates'])
    c, user = h.person('MANAGER')
    user.custom_role = role
    user.save()
    for path, body in ((f'runs/{run}/reopen/', {'reason': 'x'}), (f'rates/{RateSet.objects.get().pk}/confirm/', {})):
        r = c.post(B + path, body, format='json')
        assert r.status_code == 403 and 'Only the owner' in r.data['detail']
    assert PayRun.objects.get().status == 'APPROVED'


def test_what_stops_an_approval(h):
    h.employee('No Days', 10_000, basis='DAILY')
    poor = h.employee('Too Little', 100_000)
    h.ok('post', 'items/', {'employee': poor, 'kind': 'DEDUCTION', 'name': 'Damage', 'amount': '200000', 'first_month': NOV})
    run = h.run()
    warnings = {s['name']: [w['level'] for w in s['warnings']] for s in h.calc(run)['slips']}
    assert 'stop' in warnings['No Days'] and 'stop' in warnings['Too Little']
    assert 'No Days' in h.refused('post', f'runs/{run}/approve/', code='stopped')['error']


def test_warnings_that_only_ask_to_look(h):
    h.ok('patch', 'settings/', {'minimum_wage': '200000'})
    h.employee('Incomplete', 150_000, tin='', nssf_number='', bank_account='', student_loan=True)
    run = h.run()
    texts = [w['text'].format(**w['values']) for w in h.calc(run)['slips'][0]['warnings']]
    assert 'The salary is below the minimum wage in the settings.' in texts
    assert 'Missing: NSSF number, HESLB number, bank account.' in texts     # no tax, so no TIN asked for
    h.ok('post', f'runs/{run}/approve/')


# ── people, salaries ──────────────────────────────────────────────────────────

def test_joiners_and_leavers(h):
    joins = h.employee('Joins', 600_000, '2026-11-16')
    leaves = h.employee('Leaves', 600_000, end_date='2026-11-10')
    gone = h.employee('Gone', end_date='2026-10-31')
    h.employee('Comes Later', start='2026-12-01')
    run = h.run()
    h.calc(run)
    assert {s.employee_id: s.gross for s in Payslip.objects.filter(run=run)} == {joins: 300_000, leaves: 200_000}
    # what was still owed to somebody who left is paid with a correction
    h.ok('post', 'items/', {'employee': gone, 'kind': 'ADJUSTMENT', 'name': 'Overtime October', 'amount': '45000',
                            'first_month': NOV, 'reason': 'Forgotten in October'})
    h.calc(run)
    assert h.slip(run, gone).gross == 45_000


def test_salary_history(h):
    e = h.employee()
    h.ok('post', f'employees/{e}/salary/', {'basis': 'MONTHLY', 'amount': '900000', 'valid_from': '2026-11-11', 'reason': 'Raise'})
    run = h.approved()
    assert h.slip(run, e).gross == 800_000     # 10 days at 600,000 and 20 at 900,000
    h.refused('post', f'employees/{e}/salary/', {'basis': 'MONTHLY', 'amount': '1', 'valid_from': '2026-11-30'},
              'month_approved', status=400)
    h.refused('post', f'employees/{e}/salary/', {'basis': 'DAILY', 'amount': '1', 'valid_from': '2026-12-05'}, 'basis', status=400)
    data = h.ok('get', f'employees/{e}/')
    assert [(s['amount'], s['valid_from'], s['by_name']) for s in data['salaries']] == [
        ('900000', '2026-11-11', 'A B'), ('600000', '2026-01-01', 'A B')]


def test_monthly_and_single_items(h):
    e = h.employee()
    h.ok('post', 'items/', {'employee': e, 'kind': 'EARNING', 'name': 'Housing', 'amount': '50000', 'first_month': OCT})
    h.ok('post', 'items/', {'employee': e, 'kind': 'EARNING', 'name': 'Bonus', 'amount': '70000', 'first_month': NOV, 'last_month': NOV})
    gross = {}
    for month in (OCT, NOV, DEC):
        run = h.run(month)
        h.calc(run)
        gross[month] = h.slip(run, e).gross
    assert gross == {OCT: 650_000, NOV: 720_000, DEC: 650_000}


def test_a_correction_needs_a_reason(h):
    e = h.employee()
    body = {'employee': e, 'kind': 'ADJUSTMENT', 'name': 'October', 'amount': '-5000', 'first_month': NOV}
    assert h.c.post(B + 'items/', body, format='json').status_code == 400
    row = h.ok('post', 'items/', {**body, 'reason': 'Paid twice'})
    assert row['last_month'] == NOV
    assert h.c.post(B + 'items/', {**body, 'kind': 'EARNING'}, format='json').status_code == 400   # below zero


def test_advance_is_taken_back_until_nothing_is_left(h):
    e = h.employee()
    loan = h.ok('post', 'advances/', {'employee': e, 'amount': '100000', 'instalment': '40000', 'given_on': '2026-09-20',
                                      'first_month': OCT})['id']
    taken = []
    for month in ('2026-09-01', OCT, NOV):
        taken.append(h.slip(h.approved(month), e).advances)
    h.ok('post', f'advances/{loan}/repay/', {'amount': '5000', 'note': 'Cash'})
    h.refused('post', f'advances/{loan}/repay/', {'amount': '15001', 'note': 'x'}, 'too_much', status=400)
    taken.append(h.slip(h.approved(DEC), e).advances)
    assert taken == [0, 40_000, 40_000, 15_000]
    assert StaffLoan.objects.get().balance == 0
    h.refused('delete', f'advances/{loan}/', code='in_use', status=400)


def test_service_charge_is_shared_by_days_to_the_last_shilling(h):
    full, half = h.employee('Full'), h.employee('Half', start='2026-11-16')
    third = h.employee('Third')
    run = h.run()
    h.ok('post', f'runs/{run}/service-charge/', {'total': '100001'})
    h.calc(run)
    share = {x.employee_id: D(x.inputs['service_charge']) for x in Payslip.objects.all()}
    assert sum(share.values()) == 100_001
    assert (share[full], share[half], share[third]) == (40_001, 20_000, 40_000)


# ── rates ─────────────────────────────────────────────────────────────────────

def rates_body(**kw):
    from apps.payroll.defaults import MAINLAND
    return {**MAINLAND, 'valid_from': '2026-12-01', **kw}


def test_the_owner_confirms_before_the_first_approval():
    h = Hotel('NEW', rates=False)
    h.employee()
    shown = h.ok('get', 'rates/')
    assert shown['results'][0]['id'] is None and not RateSet.objects.exists()     # only a suggestion
    run = h.run()
    h.calc(run)
    h.refused('post', f'runs/{run}/approve/', code='rates_not_confirmed')
    row = h.ok('post', f'rates/{RateSet.objects.get().pk}/confirm/')
    assert row['confirmed_by_name'] == 'A B'
    h.ok('post', f'runs/{run}/approve/')


def test_rates_change_between_two_months(h):
    e = h.employee()
    november = h.approved(NOV)
    h.ok('post', 'rates/', rates_body(pension_employee_rate='12'))
    h.ok('post', f"rates/{RateSet.objects.order_by('-pk').first().pk}/confirm/")
    december = h.approved(DEC)
    assert (h.slip(november, e).pension_employee, h.slip(december, e).pension_employee) == (60_000, 72_000)
    assert [r['valid_from'] for r in h.ok('get', 'rates/')['results']] == ['2026-12-01', '2025-07-01']


def test_bands_must_make_sense(h):
    for bands in ([], [{'over': '5', 'rate': '1'}], [{'over': '0', 'rate': '1'}, {'over': '0', 'rate': '2'}],
                  [{'over': '0', 'rate': '101'}]):
        assert h.c.post(B + 'rates/', rates_body(bands=bands), format='json').status_code == 400


@pytest.mark.parametrize('place', [{'city': 'Stone Town, Zanzibar'}, {'country': 'Kenya'}])
def test_no_rates_are_guessed_elsewhere(place):
    h = Hotel('ZNZ', rates=False, **place)
    h.employee()
    assert h.ok('get', 'rates/')['results'] == []
    run = h.run()
    h.refused('post', f'runs/{run}/calculate/', code='no_rates', status=400)
    h.ok('post', 'rates/', rates_body(valid_from=NOV, sdl_rate='4', sdl_min_employees=4))
    h.calc(run)


def test_not_for_a_hotel_whose_tax_is_in_another_currency():
    h = Hotel('KES', rates=False, currency='KES', location='OTHER')
    assert 'in another country' in h.refused('post', 'runs/', {'month': NOV}, 'currency', status=400)['error']


@pytest.mark.parametrize('people,mode,applies', [(9, 'AUTO', False), (10, 'AUTO', True), (1, 'ALWAYS', True), (10, 'NEVER', False)])
def test_sdl_from_ten_employees(h, people, mode, applies):
    h.ok('patch', 'settings/', {'sdl': mode})
    for i in range(people):
        h.employee(f'Person {i}', 300_000)
    data = h.calc(h.run())
    assert D(data['totals']['sdl']) == (10_500 * people if applies else 0)


# ── who may see what ──────────────────────────────────────────────────────────

def test_managers_and_staff_see_nothing(h):
    e = h.employee()
    run = h.approved()
    slip = h.slip(run, e).pk
    for role in ('MANAGER', 'FRONT_DESK', 'POS_STAFF'):
        c, _u = h.person(role)
        for path in ('employees/', f'employees/{e}/', 'runs/', f'runs/{run}/', f'payslips/{slip}/', f'payslips/{slip}/pdf/',
                     f'runs/{run}/payslips/', 'reports/summary/', 'rates/', 'settings/', 'items/', 'advances/', 'my-payslips/', f'runs/{run}/payments/'):
            assert c.get(B + path).status_code == 403, (role, path)


def test_the_accountant_prepares_and_the_owner_approves(h):
    c, _u = h.person('ACCOUNTANT')
    h.employee()
    run = c.post(B + 'runs/', {'month': NOV}, format='json').data['id']
    assert c.post(f'{B}runs/{run}/calculate/').status_code == 200
    assert c.post(f'{B}runs/{run}/approve/').status_code == 403
    assert c.post(B + 'rates/', rates_body(), format='json').status_code == 403
    assert c.patch(B + 'settings/', {'sdl': 'NEVER'}, format='json').status_code == 403


def test_own_payslips_only(h):
    role = CustomRole.objects.create(property=h.prop, name='Own', base_role='FRONT_DESK', permissions=['payroll.own'])
    c, user = h.person('FRONT_DESK')
    user.custom_role = role
    user.save()
    mine, other = h.employee('Mine', user=user.pk), h.employee('Other')
    run = h.approved()
    assert c.get(B + 'my-payslips/').data == []            # approved, not paid yet
    h.ok('post', f'runs/{run}/paid/', {'method': 'Cash'})
    mine, other = h.slip(run, mine).pk, h.slip(run, other).pk
    assert [x['id'] for x in c.get(B + 'my-payslips/').data] == [mine]
    assert c.get(f'{B}my-payslips/{mine}/').data['employee']['name'] == 'Mine'
    assert c.get(f'{B}my-payslips/{mine}/pdf/').content.startswith(b'%PDF')
    for path in (f'my-payslips/{other}/', f'my-payslips/{other}/pdf/'):
        assert c.get(B + path).status_code == 404
    for path in (f'payslips/{mine}/', f'runs/{run}/payslips/', 'employees/', 'runs/'):
        assert c.get(B + path).status_code == 403
    # moved to another hotel with his account: the payslips stay with the first one
    elsewhere = Hotel('ELS')
    user.assigned_property = elsewhere.prop
    user.custom_role = CustomRole.objects.create(property=elsewhere.prop, name='Own', base_role='FRONT_DESK', permissions=['payroll.own'])
    user.save()
    assert c.get(B + 'my-payslips/').data == []


def test_hotels_are_apart(h):
    e = h.employee()
    item = h.ok('post', 'items/', {'employee': e, 'kind': 'EARNING', 'name': 'Food', 'amount': '10000', 'first_month': NOV})['id']
    loan = h.ok('post', 'advances/', {'employee': e, 'amount': '9', 'instalment': '9', 'given_on': NOV, 'first_month': NOV})['id']
    run = h.approved()
    slip, rates = h.slip(run, e).pk, RateSet.objects.get().pk
    o = Hotel('OTH', rates=False)
    before = [list(m.objects.order_by('pk').values()) for m in (Employee, PayItem, StaffLoan, PayRun, Payslip, RateSet)]
    for method, path, body in (
            ('get', f'employees/{e}/', None), ('patch', f'employees/{e}/', {'name': 'x'}), ('delete', f'employees/{e}/', None),
            ('post', f'employees/{e}/salary/', {'basis': 'MONTHLY', 'amount': '1', 'valid_from': DEC}),
            ('patch', f'items/{item}/', {'amount': '1'}), ('delete', f'items/{item}/', None),
            ('patch', f'advances/{loan}/', {'instalment': '1'}), ('delete', f'advances/{loan}/', None),
            ('post', f'advances/{loan}/repay/', {'amount': '1', 'note': 'x'}), ('get', f'runs/{run}/', None),
            ('delete', f'runs/{run}/', None), ('post', f'runs/{run}/calculate/', None), ('post', f'runs/{run}/approve/', None),
            ('put', f'runs/{run}/inputs/', {'rows': []}), ('post', f'runs/{run}/service-charge/', {'total': '1'}),
            ('post', f'runs/{run}/paid/', {'method': 'x'}), ('post', f'runs/{run}/reopen/', {'reason': 'x'}),
            ('get', f'runs/{run}/payments/', None), ('get', f'runs/{run}/payslips/', None), ('get', f'payslips/{slip}/', None), ('get', f'payslips/{slip}/pdf/', None),
            ('post', f'rates/{rates}/confirm/', None)):
        o.refused(method, path, body, status=404)
    for path in ('items/', 'advances/'):
        body = {'employee': e, 'kind': 'EARNING', 'name': 'x', 'amount': '9', 'instalment': '9', 'given_on': NOV, 'first_month': NOV}
        assert o.c.post(B + path, body, format='json').status_code == 400
    assert o.ok('get', 'employees/') == [] and o.ok('get', 'runs/') == [] and o.ok('get', 'items/') == []
    assert o.ok('get', 'reports/summary/?month=2026-11')['rows'] == []
    assert before == [list(m.objects.order_by('pk').values()) for m in (Employee, PayItem, StaffLoan, PayRun, Payslip, RateSet)]
    # an account or a department of another hotel cannot be linked
    from apps.properties.models import Department
    dep = Department.objects.create(property=h.prop, name='Kitchen', code='K')
    for extra in ({'user': h.owner.pk}, {'department': dep.pk}):
        r = o.c.post(B + 'employees/', {'name': 'x', 'start_date': NOV, 'first_salary': {'amount': '5'}, **extra}, format='json')
        assert r.status_code == 400, extra


def test_switched_off(h):
    h.employee()
    h.prop.disabled_modules = ['payroll']
    h.prop.save()
    h.owner.refresh_from_db()
    for path in ('employees/', 'runs/', 'my-payslips/', 'rates/', 'reports/year/'):
        assert h.c.get(B + path).status_code == 403


def test_no_amount_in_the_audit_log_or_the_logs(h, caplog):
    with caplog.at_level(logging.DEBUG):
        e = h.employee(salary=654_321)
        h.ok('post', f'employees/{e}/salary/', {'basis': 'MONTHLY', 'amount': '765432', 'valid_from': NOV})
        h.ok('post', 'items/', {'employee': e, 'kind': 'EARNING', 'name': 'Food', 'amount': '13579', 'first_month': NOV})
        h.ok('post', 'advances/', {'employee': e, 'amount': '24680', 'instalment': '24680', 'given_on': NOV, 'first_month': NOV})
        run = h.approved()
        h.ok('post', f'runs/{run}/paid/', {'method': 'x'})
        h.c.get(f'{B}runs/{run}/payments/?file=csv')
    slip = h.slip(run, e)
    secret = ['654321', '765432', '13579', '24680', f'{slip.net:.0f}', f'{slip.gross:.0f}', f'{slip.paye:.0f}']
    rows = [f'{a.description} {a.extra}' for a in ActivityLog.objects.all()]
    assert len(rows) >= 9
    # values bound to SQL are only written by Django's own debug logging, which is off outside development
    texts = [r.getMessage() for r in caplog.records if not r.name.startswith('django.db')]
    for text in rows + texts:
        assert not any(s in text.replace(',', '') for s in secret), text


# ── payslip and lists ─────────────────────────────────────────────────────────

def test_payslip_shows_everything_in_two_languages(h):
    e = h.employee('Asha Juma', 1_200_000, job_title='Cook', student_loan=True, student_loan_number='S9')
    h.ok('put', f'runs/{h.run()}/inputs/', {'rows': [{'employee': e, 'overtime_hours': '3'}]})
    run = PayRun.objects.get().pk
    h.calc(run)
    url = f'{B}payslips/{h.slip(run, e).pk}/'
    assert 'This pay is not approved yet.' in pdf_text(h.c.get(url + 'pdf/').content)
    h.ok('post', f'runs/{run}/approve/')
    english, swahili = (pdf_text(h.c.get(url + 'pdf/', {'lang': x}).content) for x in ('en', 'sw'))
    for text in ('PAYSLIP', 'Hotel PAY', 'November 2026', 'Asha Juma', 'Cook', 'Basic pay', 'Overtime', '3 hours x 1.5',
                 'PAYE (income tax)', 'HESLB (student loan)', 'Net pay', 'Paid by the employer', 'WCF', 'TZS 1,200,000'):
        assert text in english, text
    for text in ('HATI YA MSHAHARA', 'Novemba 2026', 'Mshahara wa msingi', 'saa 3 x 1.5', 'Malipo halisi', 'Michango ya mwajiri'):
        assert text in swahili, text
    assert 'Net pay' not in swahili and 'not approved' not in english


def test_all_payslips_on_a_page_each(h):
    for name in ('Zawadi', 'asha', 'Juma'):
        h.employee(name)
    run = h.run()
    h.refused('get', f'runs/{run}/payslips/', code='not_calculated')
    h.calc(run)
    pdf = h.c.get(f'{B}runs/{run}/payslips/', {'lang': 'sw'}).content
    pages = [text for text in (pdf_text(b'stream' + s.split(b'stream', 1)[1] + b'endstream') for s in pdf.split(b'endstream')[:-1]) if text]
    assert pdf.count(b'/Type /Page\n') == 3
    assert len(pages) == 3 and all('HATI YA MSHAHARA' in p and 'Malipo halisi' in p for p in pages)
    assert [name in page for name, page in zip(('asha', 'Juma', 'Zawadi'), pages)] == [True] * 3


def test_payroll_is_off_until_the_system_admin_switches_it_on():
    from rest_framework.test import APIClient

    from apps.accounts.models import User
    hotel = Property.objects.create(name='Fresh', code='FRS', currency='TZS')
    owner, owner_user = client_for(hotel, 'o@frs.test', 'ADMIN')
    manager, _m = client_for(hotel, 'm@frs.test', 'MANAGER')
    _c, accountant = client_for(hotel, 'a@frs.test', 'ACCOUNTANT')
    root = APIClient()
    root.force_authenticate(User.objects.create_superuser(email='root@frs.test', password='x'))
    here = {'HTTP_X_PROPERTY_ID': str(hotel.pk)}

    def rename():
        return manager.patch(f'/api/v1/auth/users/{accountant.pk}/', {'first_name': 'New'}, format='json').status_code
    modules = '/api/v1/permissions/modules/'
    assert owner.get(B + 'runs/').status_code == 403 and 'payroll' not in owner.get('/api/v1/auth/me/').data['modules']
    assert rename() == 200                                                # nothing changes for the manager
    assert owner.put(modules, {'disabled_modules': []}, format='json').status_code == 403
    off = root.get(modules, **here).data['disabled_modules']
    assert off == ['payroll']
    assert root.put(modules, {'disabled_modules': []}, format='json', **here).status_code == 200
    owner.force_authenticate(User.objects.get(pk=owner_user.pk))
    assert owner.get(B + 'runs/').status_code == 200 and 'payroll' in owner.get('/api/v1/auth/me/').data['modules']
    manager.force_authenticate(User.objects.get(pk=_m.pk))
    assert rename() == 403                                                # the accountant sees salaries now


def test_the_update_switches_payroll_off_for_hotels_that_exist():
    from importlib import import_module

    from django.apps import apps
    Property.objects.create(name='A', code='OLD1', disabled_modules=[])
    Property.objects.create(name='B', code='OLD2', disabled_modules=['pos'])
    import_module('apps.properties.migrations.0008_payroll_off_at_first').switch_off(apps, None)
    assert [list(p.disabled_modules) for p in Property.objects.order_by('code')] == [['payroll'], ['payroll', 'pos']]


def test_payslip_words_are_those_of_the_web_page():
    web = json.loads((Path(__file__).resolve().parents[2] / 'web/src/lib/sw.json').read_text(encoding='utf-8'))
    assert {k: web.get(k) for k in TEXTS} == TEXTS


def test_every_word_of_a_payslip_has_a_translation():
    from apps.payroll import calc, documents
    import re
    notes = re.findall(r"'text': '([^']+)'", Path(calc.__file__).read_text()) + ['{days} days x {rate}', '{hours} hours x {rate}']
    words = list(documents.NAMES.values()) + [str(x) for x in Employee.PayMethod.labels] + notes
    assert [w for w in words if w not in TEXTS] == []


def rows_of(response):
    assert response.status_code == 200 and response['Content-Type'].startswith('text/csv')
    return list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))


def test_a_name_is_never_a_formula(h):
    e = h.employee('=HYPERLINK("http://x","y")', job_title='@x', bank_name='+cmd', bank_account='0150')
    h.ok('post', 'items/', {'employee': e, 'kind': 'ADJUSTMENT', 'name': 'x', 'amount': '-700000', 'first_month': NOV, 'reason': 'r'})
    h.employee('Juma', pay_method='MOBILE', mobile_number='+255 712 345 678')
    run = h.run()
    h.calc(run)
    h.ok('delete', f'items/{PayItem.objects.get().pk}/', status=(204,))
    h.calc(run)
    h.ok('post', f'runs/{run}/approve/')
    rows = rows_of(h.c.get(f'{B}runs/{run}/payments/?file=csv')) + rows_of(h.c.get(f'{B}reports/summary/?month=2026-11&file=csv'))
    cells = [c for r in rows for c in r]
    assert '\'=HYPERLINK("http://x","y")' in cells and "'+cmd" in cells and '255712345678' in cells
    assert not [c for c in cells if c[:1] in '=+-@\t\r' and c]
    assert ['516000', 'TZS'] == rows[1][5:7]


@pytest.mark.parametrize('text', ['=1+1', '+1', '-1', '@SUM(A1)', '\t=1', '\r=1', ' =1', '|calc', '%x'])
def test_safe_cell(text):
    assert safe_cell(text) == "'" + text


def test_lists_add_up(h):
    from apps.properties.models import Department
    kitchen = Department.objects.create(property=h.prop, name='Kitchen', code='K').pk
    h.employee('One', 600_000, department=kitchen)
    h.employee('Two', 1_200_000, department=kitchen, student_loan=True)
    h.employee('Three', 300_000)
    h.ok('patch', 'settings/', {'sdl': 'ALWAYS'})
    h.approved(OCT)
    h.approved(NOV)
    h.calc(h.run(DEC))       # not approved: in no list
    totals = PayRun.objects.get(month=date(2026, 11, 1)).totals

    def report(kind, month='2026-11'):
        return h.ok('get', f'reports/{kind}/?month={month}')
    assert D(report('summary')['totals']['net']) == D(totals['net'])
    assert D(report('paye')['totals']['paye']) == D(totals['paye']) == 24_000 + 152_000
    assert D(report('nssf')['totals']['pension_total']) == 420_000
    assert D(report('sdl')['totals']['sdl']) == 73_500 and D(report('wcf')['totals']['wcf']) == 10_500
    assert [r['name'] for r in report('heslb')['rows']] == ['Two']
    assert [(r['name'], r['people'], D(r['gross'])) for r in report('departments')['rows']] == [
        ('Kitchen', '2', 1_800_000), ('No department', '1', 300_000)]
    year = report('year')
    assert D(year['totals']['gross']) == 4_200_000 and year['rows'][0]['months'] == '2'
    assert report('summary', '2026-12')['rows'] == []
    assert 'not an official form' in report('paye')['note']
    assert h.c.get(B + 'reports/nonsense/').status_code == 404


def test_a_refused_step_leaves_nothing_behind(h):
    """An error half way through an approval books no repayment."""
    e = h.employee()
    h.ok('post', 'advances/', {'employee': e, 'amount': '9000', 'instalment': '9000', 'given_on': NOV, 'first_month': NOV})
    run = h.run()
    h.calc(run)
    with mock.patch('apps.payroll.services._event', side_effect=RuntimeError), pytest.raises(RuntimeError), transaction.atomic():
        services.approve(h.prop, run, h.owner)
    assert PayRun.objects.get().status == 'CALCULATED' and not LoanRepayment.objects.exists()


# ── a first day in a month that is approved ───────────────────────────────────

def test_a_first_day_in_an_approved_month_asks_first(h):
    asha = h.employee()
    body = {'name': 'Late', 'start_date': '2026-10-20', 'first_salary': {'basis': 'MONTHLY', 'amount': '500000'}}
    h.ok('post', 'employees/', {**body, 'name': 'Before'})   # nothing approved yet
    run = h.approved(NOV)
    for start in ('2026-10-20', '2026-11-01', '2026-11-30'):   # also months before an approved one
        data = h.refused('post', 'employees/', {**body, 'start_date': start}, 'approved_month')
        assert 'approved up to November 2026' in data['error']
    assert Employee.objects.count() == 2
    h.ok('post', 'employees/', {**body, 'start_date': '2026-12-01'})
    late = h.ok('post', 'employees/', {**body, 'confirm': True})['id']
    assert not Payslip.objects.filter(employee=late).exists()
    # only a changed first day asks
    h.ok('patch', f'employees/{asha}/', {'start_date': '2026-01-01', 'job_title': 'Cook'})
    data = h.refused('patch', f'employees/{asha}/', {'start_date': '2026-11-10'}, 'approved_month')
    assert 'changes no approved payslip' in data['error']
    assert str(Employee.objects.get(pk=asha).start_date) == '2026-01-01'
    h.ok('patch', f'employees/{asha}/', {'start_date': '2026-11-10', 'confirm': True})
    assert Payslip.objects.get(run=run, employee=asha).person['start_date'] == '2026-01-01'


def test_another_hotel_and_an_open_run_do_not_ask(h):
    other = Hotel('PAX')
    other.employee()
    other.approved(NOV)
    h.employee()
    h.calc(h.run(NOV))
    h.employee('Juma', start='2026-11-15')
