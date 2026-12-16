"""Payroll looked at by somebody who did not write it."""
from datetime import date
from decimal import Decimal as D

import pytest

from apps.payroll.models import Employee, PayRun, Payslip, StaffLoan
from tests.test_fixes_billing_frontdesk_pos import client_for
from tests.test_payroll import B, NOV, OCT, Hotel

pytestmark = pytest.mark.django_db


@pytest.fixture
def h():
    return Hotel('PF')


def test_deleting_an_employee_needs_a_new_calculation(h):
    """The totals of the run still had the deleted person's pay in them."""
    h.employee()
    mistake = h.employee('Juma Ally', 1_200_000)
    run = h.run()
    h.calc(run)
    h.ok('delete', f'employees/{mistake}/', status=(204,))
    assert h.ok('get', f'runs/{run}/')['outdated']
    h.refused('post', f'runs/{run}/approve/', code='outdated')
    h.calc(run)
    data = h.ok('post', f'runs/{run}/approve/')
    assert data['totals']['employees'] == 1
    assert D(data['totals']['net']) == sum(D(s['net']) for s in data['slips'])


def test_deleting_an_employee_with_typed_hours_is_no_crash(h):
    h.employee()
    mistake = h.employee('Juma Ally', 20_000, basis='DAILY')
    run = h.run()
    h.ok('put', f'runs/{run}/inputs/', {'rows': [{'employee': mistake, 'units': '3'}]})
    h.calc(run)
    r = h.c.delete(f'{B}employees/{mistake}/')
    assert r.status_code == 204, r.content


@pytest.mark.parametrize('kind,amount', [('EARNING', '50000'), ('DEDUCTION', '50000'), ('ADJUSTMENT', '-20000')])
def test_a_single_payment_for_an_approved_month_is_refused(h, kind, amount):
    """It would never be paid, and nobody would be told."""
    asha = h.employee()
    h.approved(OCT)
    body = {'employee': asha, 'kind': kind, 'name': 'Bonus', 'amount': amount, 'reason': 'x',
            'first_month': OCT, 'last_month': OCT}
    r = h.c.post(B + 'items/', body, format='json')
    assert r.status_code == 400, r.content
    h.ok('post', 'items/', {**body, 'first_month': NOV, 'last_month': NOV})


def test_advance_is_never_taken_twice_for_a_month_worked_out_again(h):
    asha = h.employee()
    loan = h.ok('post', 'advances/', {'employee': asha, 'name': 'Advance', 'amount': '100000', 'instalment': '40000',
                                      'given_on': '2026-10-05', 'first_month': OCT})['id']
    run = h.approved(OCT)
    h.ok('post', f'runs/{run}/reopen/', {'reason': 'hours'})
    h.calc(run)
    h.ok('post', f'runs/{run}/approve/')
    assert StaffLoan.objects.get(pk=loan).balance == 60_000
    h.approved(NOV)
    assert StaffLoan.objects.get(pk=loan).balance == 20_000
    h.refused('post', f'advances/{loan}/repay/', {'amount': '20001', 'note': 'cash'}, status=400)


@pytest.mark.parametrize('role', ['MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'MAINTENANCE', 'POS_STAFF', 'ACCOUNTANT', 'ADMIN'])
def test_nobody_of_another_hotel_reaches_anything(h, role):
    asha = h.employee()
    item = h.ok('post', 'items/', {'employee': asha, 'kind': 'EARNING', 'name': 'Food', 'amount': '5', 'first_month': NOV})['id']
    loan = h.ok('post', 'advances/', {'employee': asha, 'name': 'A', 'amount': '10', 'instalment': '5',
                                      'given_on': '2026-10-05', 'first_month': NOV})['id']
    run = h.approved()
    slip = Payslip.objects.get(run=run).pk
    other = Hotel('PG')
    c, _ = client_for(other.prop, f'{role.lower()}@pg.test', role)
    for method, path, body in (
            ('get', f'employees/{asha}/', None), ('patch', f'employees/{asha}/', {'name': 'X'}), ('delete', f'employees/{asha}/', None),
            ('post', f'employees/{asha}/salary/', {'amount': '5', 'valid_from': '2026-12-01', 'basis': 'MONTHLY'}),
            ('patch', f'items/{item}/', {'amount': '9'}), ('delete', f'items/{item}/', None),
            ('patch', f'advances/{loan}/', {'instalment': '1'}), ('post', f'advances/{loan}/repay/', {'amount': '1', 'note': 'x'}),
            ('delete', f'advances/{loan}/', None), ('get', f'runs/{run}/', None), ('delete', f'runs/{run}/', None),
            ('post', f'runs/{run}/calculate/', None), ('post', f'runs/{run}/paid/', {'method': 'x'}),
            ('post', f'runs/{run}/reopen/', {'reason': 'x'}), ('get', f'runs/{run}/payments/', None),
            ('get', f'runs/{run}/payslips/', None), ('get', f'payslips/{slip}/', None), ('get', f'payslips/{slip}/pdf/', None),
            ('get', f'my-payslips/{slip}/', None), ('get', f'my-payslips/{slip}/pdf/', None),
            ('post', 'items/', {'employee': asha, 'kind': 'EARNING', 'name': 'x', 'amount': '5', 'first_month': NOV}),
            ('post', 'advances/', {'employee': asha, 'name': 'x', 'amount': '5', 'instalment': '5', 'given_on': NOV, 'first_month': NOV})):
        r = getattr(c, method)(B + path, body, format='json')
        assert r.status_code in (400, 403, 404), (method, path, r.status_code)
        assert b'Asha' not in r.content
    assert Employee.objects.get(pk=asha).name == 'Asha Juma' and PayRun.objects.get(pk=run).status == 'APPROVED'


def test_a_manager_cannot_reach_the_salaries_through_somebody_who_may(h):
    """Not by a new password or e-mail of the accountant, nor by giving himself the permission."""
    h.employee()
    acc, accountant = h.person('ACCOUNTANT')
    assert acc.get(B + 'employees/').status_code == 200
    m, manager = h.person('MANAGER', 'boss@pf.test')
    assert m.get(B + 'employees/').status_code == 403
    old = (accountant.password, accountant.email)
    tries = {}
    for body in ({'password': 'New-pass-12345', 'confirm_password': 'New-pass-12345'}, {'email': 'boss2@pf.test'}):
        tries[tuple(body)] = m.patch(f'/api/v1/auth/users/{accountant.pk}/', body, format='json').status_code
    accountant.refresh_from_db()
    assert (accountant.password, accountant.email) == old, tries
    for body in ({'role': 'ACCOUNTANT'}, {'role': 'ADMIN'}):
        m.patch(f'/api/v1/auth/users/{manager.pk}/', body, format='json')
        manager.refresh_from_db()
        assert manager.role == 'MANAGER'
    r = m.post('/api/v1/auth/users/', {'email': 'n@pf.test', 'password': 'New-pass-12345', 'first_name': 'N', 'last_name': 'N',
                                           'confirm_password': 'New-pass-12345', 'role': 'ACCOUNTANT'}, format='json')
    assert set(tries.values()) == {403} and r.status_code == 403, (tries, r.data)


def test_a_person_cannot_link_a_colleagues_pay_to_his_own_account(h):
    asha = h.employee()
    c, user = h.person('FRONT_DESK')
    assert c.patch(f'{B}employees/{asha}/', {'user': user.pk}, format='json').status_code == 403
    assert 'results' not in str(c.get(B + 'my-payslips/').data)


def test_figures_are_whole_shillings(h):
    asha = h.employee(salary=333_333, start='2026-11-12')
    h.ok('post', 'items/', {'employee': asha, 'kind': 'EARNING', 'name': 'Transport', 'amount': '33333', 'first_month': NOV})
    run = h.run()
    h.ok('put', f'runs/{run}/inputs/', {'rows': [{'employee': asha, 'overtime_hours': '3.33', 'absent_days': '1.5'}]})
    h.calc(run)
    slip = h.slip(run, asha)
    for f in Payslip.FIGURES:
        assert getattr(slip, f) == getattr(slip, f).to_integral_value(), f
    assert slip.gross - slip.total_deductions == slip.net
    assert date(2026, 11, 12) == slip.employee.start_date


def warned(data, level):
    return [(w['level'], w['text']) for s in data['slips'] for w in s['warnings'] if w['level'] == level]


def test_days_without_a_salary_stop_the_approval(h):
    """The first day put earlier: those days were left out of the pay without a word."""
    asha = h.employee(start='2026-11-16')
    h.ok('patch', f'employees/{asha}/', {'start_date': '2026-11-01'})
    run = h.run()
    data = h.calc(run)
    assert data['slips'][0]['warnings'][0]['values'] == {'days': '15'}
    h.refused('post', f'runs/{run}/approve/', code='stopped')
    h.ok('post', f'employees/{asha}/salary/', {'basis': 'MONTHLY', 'amount': '600000', 'valid_from': '2026-11-01'})
    data = h.calc(run)
    assert not warned(data, 'stop') and D(data['slips'][0]['basic']) == 600_000


def test_a_kind_of_pay_changed_under_a_later_salary_stops_the_approval(h):
    asha = h.employee()
    h.ok('post', f'employees/{asha}/salary/', {'basis': 'MONTHLY', 'amount': '700000', 'valid_from': '2026-11-15'})
    h.ok('post', f'employees/{asha}/salary/', {'basis': 'DAILY', 'amount': '30000', 'valid_from': '2026-11-01'})
    assert warned(h.calc(h.run()), 'stop')


def test_a_rise_per_day_within_the_month_is_pointed_out(h):
    asha = h.employee(basis='DAILY', salary=10_000)
    h.ok('post', f'employees/{asha}/salary/', {'basis': 'DAILY', 'amount': '20000', 'valid_from': '2026-11-16'})
    run = h.run()
    h.ok('put', f'runs/{run}/inputs/', {'rows': [{'employee': asha, 'units': '20'}]})
    data = h.calc(run)
    assert not warned(data, 'stop') and any('new amount' in t for _l, t in warned(data, 'check'))
    h.ok('post', f'runs/{run}/approve/')
