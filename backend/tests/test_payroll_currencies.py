"""
Salaries agreed in another currency: the rate of the month, the shillings it gives (each case
worked out by hand), what the payslip says, and that the hotel's own currency plays no part.

Rates of the tests (mainland, as suggested): NSSF 10 % + 10 %, WCF 0.5 %; PAYE 8 % over 270,000,
20,000 + 20 % over 520,000, 68,000 + 25 % over 760,000, 128,000 + 30 % over 1,000,000.
"""
import json
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.accounts.models import ActivityLog
from apps.billing.exchange import set_rate
from apps.payroll.models import Frozen, PayItem, PayRun, Payslip, SalaryChange
from apps.properties.models import Property
from tests.test_invoice_document import pdf_text
from tests.test_payroll import DEC, NOV, OCT, Hotel

pytestmark = pytest.mark.django_db


class Dollars(Hotel):
    """A hotel whose own currency is the dollar."""

    def __init__(self, code='USH', **kw):
        super().__init__(code, currency='USD', **kw)

    def person_in(self, currency, amount, name='Asha Juma', basis='MONTHLY', **kw):
        return self.ok('post', 'employees/', {
            'name': name, 'start_date': '2026-01-01', 'tin': '1-2-3', 'nssf_number': 'N1', 'bank_name': 'CRDB',
            'bank_account': '0150', **kw, 'first_salary': {'basis': basis, 'amount': str(amount), 'currency': currency}})['id']

    def rate(self, run, rate, currency='USD', unit=None, **kw):
        return self.ok('post', f'runs/{run}/exchange-rate/', {
            'currency': currency, 'unit_currency': unit or currency, 'rate': str(rate), 'confirm': True, **kw})

    def item(self, employee, kind='EARNING', **kw):
        return self.ok('post', 'items/', {'employee': employee, 'kind': kind, 'name': 'Housing', 'first_month': OCT, **kw})['id']


@pytest.fixture
def h():
    return Dollars()


def figures(slip, *names):
    return tuple(D(getattr(slip, n)) for n in names)


# ── by hand ───────────────────────────────────────────────────────────────────

def test_a_monthly_salary_in_dollars(h):
    """1,000 x 2,600 = 2,600,000; NSSF 260,000; taxable 2,340,000; PAYE 128,000 + 30 % of 1,340,000 = 530,000."""
    e = h.person_in('USD', 1000)
    run = h.run()
    h.rate(run, 2600)
    data = h.calc(run)
    slip = h.slip(run, e)
    assert figures(slip, 'basic', 'gross', 'pension_employee', 'taxable', 'paye', 'net', 'pension_employer', 'wcf') == (
        2_600_000, 2_600_000, 260_000, 2_340_000, 530_000, 1_810_000, 260_000, 13_000)
    assert data['currency'] == 'TZS' and D(data['totals']['net']) == 1_810_000
    assert slip.inputs['agreed'] == [{'code': 'BASIC', 'name': '', 'basis': 'MONTHLY', 'days': 30, 'currency': 'USD',
                                      'amount': '1000.00', 'rate': '1 USD = 2,600 TZS', 'shillings': '2600000'}]


def test_rounded_once_half_up_before_anything_else(h):
    """333.33 x 2,587.65 = 862,541.3745 -> 862,541; half of November: 431,270.5 -> 431,271 (whole first, then the days)."""
    e = h.person_in('USD', '333.33', start_date='2026-11-16', in_pension=False)
    run = h.run()
    h.rate(run, '2587.65')
    h.calc(run)
    slip = h.slip(run, e)
    assert figures(slip, 'basic', 'paye', 'net') == (431_271, 12_902, 418_369)   # 8 % of 161,271 = 12,901.68


def test_dollars_per_day_and_euros_per_hour(h):
    """22 x (15.50 x 2,600 = 40,300) = 886,600; 160 x (3.25 x 3,010.5 = 9,784.125 -> 9,784) = 1,565,440."""
    day = h.person_in('USD', '15.50', 'Day', 'DAILY', in_pension=False)
    hour = h.person_in('EUR', '3.25', 'Hour', 'HOURLY', in_pension=False)
    run = h.run()
    h.rate(run, 2600)
    h.rate(run, '3010.5', 'EUR')
    h.ok('put', f'runs/{run}/inputs/', {'rows': [{'employee': day, 'units': '22'}, {'employee': hour, 'units': '160'}]})
    h.calc(run)
    # 68,000 + 25 % of 126,600 = 99,650; 128,000 + 30 % of 565,440 = 297,632
    assert figures(h.slip(run, day), 'gross', 'paye', 'net') == (886_600, 99_650, 786_950)
    assert figures(h.slip(run, hour), 'gross', 'paye', 'net') == (1_565_440, 297_632, 1_267_808)
    assert h.slip(run, day).lines[0]['note']['rate'] == '40,300'


def test_allowance_deduction_and_correction_each_in_its_currency(h):
    """
    Salary TZS 600,000; housing USD 120 = 312,000; a deduction of GBP 10 = 34,250; a correction of
    USD -20.25 = -52,650. Gross 859,350; NSSF 85,935; taxable 773,415; PAYE 68,000 + 25 % of 13,415 = 71,354.
    """
    e = h.employee()
    h.item(e, amount='120', currency='USD')
    h.item(e, 'DEDUCTION', name='Uniform', amount='10', currency='GBP')
    h.item(e, 'ADJUSTMENT', name='October', amount='-20.25', currency='USD', first_month=NOV, reason='too much')
    run = h.run()
    h.rate(run, 2600)
    h.rate(run, 3425, 'GBP')
    h.calc(run)
    assert figures(h.slip(run, e), 'gross', 'pension_employee', 'taxable', 'paye', 'other_deductions', 'net') == (
        859_350, 85_935, 773_415, 71_354, 34_250, 667_811)


def test_a_raise_and_a_new_currency_in_the_middle_of_a_month(h):
    """TZS 900,000 for 10 days and USD 600 (1,560,000) for 20: 300,000 + 1,040,000 = 1,340,000."""
    e = h.employee(salary=900_000, in_pension=False)
    h.ok('post', f'employees/{e}/salary/', {'basis': 'MONTHLY', 'amount': '600', 'currency': 'USD', 'valid_from': '2026-11-11'})
    run = h.run()
    h.rate(run, 2600)
    h.calc(run)
    assert figures(h.slip(run, e), 'basic', 'paye', 'net') == (1_340_000, 230_000, 1_110_000)
    doc = h.ok('get', f'payslips/{h.slip(run, e).pk}/')
    assert [(x['amount'], x['shillings'], x['note'], x['values']) for x in doc['agreed']] == [
        ('600.00', '1560000', '{days} of {total} days', {'days': '20', 'total': '30'})]


def test_service_charge_and_advances_are_shillings(h):
    """USD 500 = 1,300,000 + 50,001 service charge - an advance of 100,000. PAYE on 1,350,001: 128,000 + 105,000."""
    e = h.person_in('USD', 500, in_pension=False)
    h.ok('post', 'advances/', {'employee': e, 'name': 'Advance', 'amount': '300000', 'instalment': '100000',
                               'given_on': OCT, 'first_month': OCT})
    run = h.run()
    h.rate(run, 2600)
    h.ok('post', f'runs/{run}/service-charge/', {'total': '50001'})
    h.calc(run)
    assert figures(h.slip(run, e), 'gross', 'paye', 'advances', 'net') == (1_350_001, 233_000, 100_000, 1_017_001)


def test_a_currency_worth_less_than_the_shilling(h):
    """1 TZS = 1.44 UGX: 1,440,000 / 1.44 = 1,000,000."""
    e = h.person_in('UGX', 1_440_000, in_pension=False)
    run = h.run()
    assert h.ok('get', f'runs/{run}/')['exchange'][0]['unit'] == 'TZS'
    h.rate(run, '1.44', 'UGX', 'TZS')
    h.calc(run)
    assert figures(h.slip(run, e), 'gross', 'paye') == (1_000_000, 128_000)


# ── the rate of the month ─────────────────────────────────────────────────────

def test_no_rate_no_calculation(h):
    h.person_in('USD', 1000)
    run = h.run()
    answer = h.refused('post', f'runs/{run}/calculate/', code='no_exchange_rate', status=400)
    assert answer['error'] == 'Enter the exchange rate of November 2026 for USD first.'
    assert h.ok('get', f'runs/{run}/')['exchange'] == [{
        'currency': 'USD', 'unit': 'USD', 'rate': None, 'text': None, 'by_name': None, 'at': None, 'suggestion': None}]


def test_an_old_rate_is_offered_and_never_used(h):
    """From October, then a newer one the hotel typed for its guests; November still has no rate."""
    h.person_in('USD', 1000)
    october = h.run(OCT)
    h.rate(october, 2500)
    h.calc(october)
    h.ok('post', f'runs/{october}/approve/')
    run = h.run()
    h.refused('post', f'runs/{run}/calculate/', code='no_exchange_rate', status=400)
    offer = h.ok('get', f'runs/{run}/')['exchange'][0]['suggestion']
    assert (offer['text'], offer['pay_run']) == ('1 USD = 2,500 TZS', 'October 2026')
    set_rate(h.prop, second_currency='TZS', unit_currency='USD', rate=D('2610'), user=h.owner)
    offer = h.ok('get', f'runs/{run}/')['exchange'][0]['suggestion']
    assert (offer['rate'], offer['unit'], offer['pay_run']) == ('2610', 'USD', '')
    h.refused('post', f'runs/{run}/calculate/', code='no_exchange_rate', status=400)


@pytest.mark.parametrize('rate,last,reason', [
    ('2600', None, 'first_rate'), ('26000', None, 'unusual_rate'), ('260', None, 'unusual_rate'),
    ('2700', '2600', None), ('3200', '2600', 'far_rate'), ('26000', '2600', 'far_rate')])
def test_a_first_unusual_or_far_rate_is_asked_about(h, rate, last, reason):
    h.person_in('USD', 1000)
    if last:
        h.rate(h.run(OCT), last)
    run = h.run()
    body = {'currency': 'USD', 'unit_currency': 'USD', 'rate': rate}
    if reason is None:
        h.ok('post', f'runs/{run}/exchange-rate/', body)
        return
    question = h.refused('post', f'runs/{run}/exchange-rate/', body, 'confirm_rate')
    assert question['reason'] == reason and PayRun.objects.get(pk=run).exchange_rates == {}
    assert question['examples'] == [{'agreed': 'USD 1,000.00', 'paid': f'TZS {int(rate) * 1000:,}'}]
    h.ok('post', f'runs/{run}/exchange-rate/', {**body, 'confirm': True})
    assert PayRun.objects.get(pk=run).exchange_rates['USD']['rate'] == rate


def test_a_changed_rate_needs_a_new_calculation_and_the_approval_fixes_it(h):
    e = h.person_in('USD', 1000)
    run = h.run()
    h.rate(run, 2600)
    h.calc(run)
    assert h.rate(run, 2600)['status'] == 'CALCULATED'   # the same again changes nothing
    assert h.rate(run, 2700)['status'] == 'DRAFT'
    h.refused('post', f'runs/{run}/approve/', code='not_calculated')
    h.calc(run)
    data = h.ok('post', f'runs/{run}/approve/')
    assert data['exchange'][0]['text'] == '1 USD = 2,700 TZS' and data['exchange'][0]['by_name'] == 'A B'
    h.refused('post', f'runs/{run}/exchange-rate/', {'currency': 'USD', 'unit_currency': 'USD', 'rate': '2800'}, 'run_approved')
    fixed = PayRun.objects.get(pk=run)
    fixed.exchange_rates = {}
    with pytest.raises(Frozen):
        fixed.save()
    h.ok('post', f'runs/{run}/reopen/', {'reason': 'wrong rate'})
    h.rate(run, 2800)
    h.calc(run)
    assert h.slip(run, e).gross == 2_800_000
    assert [x['reason'] for x in h.ok('get', f'runs/{run}/')['events'] if x['action'] == 'RATE'] == [
        '1 USD = 2,600 TZS', '1 USD = 2,700 TZS', '1 USD = 2,800 TZS']


def test_a_salary_in_a_new_currency_after_the_calculation_stops_the_approval(h):
    e = h.employee()
    run = h.run()
    h.calc(run)
    h.ok('post', f'employees/{e}/salary/', {'basis': 'MONTHLY', 'amount': '500', 'currency': 'USD', 'valid_from': '2026-11-01'})
    assert h.ok('get', f'runs/{run}/')['outdated'] is True
    h.refused('post', f'runs/{run}/approve/', code='outdated')


@pytest.mark.parametrize('body', [
    {'currency': 'USD', 'unit_currency': 'USD', 'rate': '0'}, {'currency': 'USD', 'unit_currency': 'USD', 'rate': '-1'},
    {'currency': 'USD', 'unit_currency': 'TZS', 'rate': '0.0004'}, {'currency': 'USD', 'unit_currency': 'EUR', 'rate': '2'},
    {'currency': 'USD', 'unit_currency': 'USD'}, {'currency': 'EUR', 'unit_currency': 'EUR', 'rate': '3000'},
    {'currency': 'TZS', 'unit_currency': 'TZS', 'rate': '1'}, {}])
def test_refused_rates(h, body):
    h.person_in('USD', 1000)
    run = h.run()
    h.refused('post', f'runs/{run}/exchange-rate/', {**body, 'confirm': True}, status=400)
    assert PayRun.objects.get().exchange_rates == {}


def test_the_currency_is_never_guessed(h):
    h.person_in('USD', 1000)
    run = h.run()
    for body in ({'unit_currency': 'USD', 'rate': '2600', 'confirm': True}, {'currency': '', 'unit_currency': 'USD', 'rate': '2600'}, []):
        h.refused('post', f'runs/{run}/exchange-rate/', body, status=400)
    assert PayRun.objects.get().exchange_rates == {}


def test_who_may_enter_the_rate(h):
    h.person_in('USD', 1000)
    run = h.run()
    url, body = f'/api/v1/payroll/runs/{run}/exchange-rate/', {
        'currency': 'USD', 'unit_currency': 'USD', 'rate': '2600', 'confirm': True}
    assert h.person('RECEPTIONIST')[0].post(url, body, format='json').status_code == 403
    assert Dollars('OTH').c.post(url, body, format='json').status_code == 404
    assert h.person('ACCOUNTANT')[0].post(url, body, format='json').status_code == 200
    log = ActivityLog.objects.filter(description__contains='exchange rate').get().description
    assert log.startswith('Payroll: exchange rate of pay run November 2026: 1 USD = 2,600 TZS') and '1,000' not in log


def test_too_much_for_one_payslip_is_a_message_not_a_crash(h):
    h.person_in('USD', '999999999')
    run = h.run()
    h.rate(run, 2600)
    h.refused('post', f'runs/{run}/calculate/', code='too_much', status=400)


# ── the amounts people type ───────────────────────────────────────────────────

def test_cents_only_where_the_currency_has_them(h):
    body = {'basis': 'MONTHLY', 'amount': '500.50', 'valid_from': '2026-11-01'}
    e = h.employee()
    for currency in (None, 'TZS', 'UGX'):
        h.refused('post', f'employees/{e}/salary/', {**body, **({'currency': currency} if currency else {})}, status=400)
    h.refused('post', f'employees/{e}/salary/', {**body, 'currency': 'ABC'}, status=400)
    now = h.ok('post', f'employees/{e}/salary/', {**body, 'currency': 'usd'})['salary']
    assert (now['currency'], now['amount']) == ('USD', '500.50')
    item = h.item(e, amount='10.25', currency='USD')
    h.refused('patch', f'items/{item}/', {'currency': 'TZS'}, status=400)
    assert h.ok('patch', f'items/{item}/', {'name': 'Rent'})['currency'] == 'USD'


def test_what_is_there_already_stays_in_shillings():
    """Without a currency, as an old app sends it, in a hotel of any currency."""
    h = Dollars('OLD')
    e = h.employee(salary=600_000)
    h.item(e, amount='50000')
    assert SalaryChange.objects.get().currency == PayItem.objects.get().currency == 'TZS'
    run = h.run()
    assert h.calc(run)['exchange'] == []
    assert h.slip(run, e).gross == 650_000 and 'agreed' not in h.slip(run, e).inputs


# ── what comes out ────────────────────────────────────────────────────────────

def test_the_payslip_shows_the_agreed_amount_the_rate_and_the_shillings(h):
    e = h.person_in('USD', 1000)
    h.item(e, amount='120.50', currency='USD')
    run = h.run()
    h.rate(run, 2600)
    h.calc(run)
    slip = h.slip(run, e)
    doc = h.ok('get', f'payslips/{slip.pk}/')
    assert doc['rates'] == ['1 USD = 2,600 TZS'] and doc['currency'] == 'TZS'
    assert [(x['label'], x['name'], x['per'], x['amount'], x['shillings']) for x in doc['agreed']] == [
        ('Basic pay', '', 'per month', '1000.00', '2600000'), ('', 'Housing', '', '120.50', '313300')]
    for lang, words in (('en', ('Agreed in another currency', 'Exchange rate:', 'per month')),
                        ('sw', ('Kiasi kilichokubaliwa kwa sarafu nyingine', 'Kiwango cha kubadilisha fedha:', 'kwa mwezi'))):
        text = pdf_text(h.c.get(f'/api/v1/payroll/payslips/{slip.pk}/pdf/', {'lang': lang}).content)
        for part in (*words, 'USD 1,000.00', 'TZS 2,600,000', 'USD 120.50', 'TZS 313,300', '1 USD = 2,600 TZS'):
            assert part in text, (lang, part)


def test_reports_and_the_payment_list_are_in_shillings_only(h):
    h.person_in('USD', 1000)
    h.employee('Juma', 600_000)
    run = h.run()
    h.rate(run, 2600)
    h.calc(run)
    h.ok('post', f'runs/{run}/approve/')
    for kind in ('summary', 'paye', 'nssf', 'departments', 'year'):
        report = h.ok('get', f'reports/{kind}/?month={NOV}')
        assert report['currency'] == 'TZS' and 'USD' not in json.dumps(report), kind
    assert D(h.ok('get', f'reports/summary/?month={NOV}')['totals']['gross']) == 3_200_000
    assert {x['currency'] for x in h.ok('get', f'runs/{run}/payments/')['results']} == {'TZS'}


def test_changing_the_hotels_currency_changes_no_pay():
    h = Hotel('CHG')
    a, b = h.employee(salary=600_000), h.employee('Juma', 600_000)
    h.ok('post', f'employees/{b}/salary/', {'basis': 'MONTHLY', 'amount': '500', 'currency': 'USD', 'valid_from': '2026-11-01'})
    first = h.approved(OCT)
    before = list(Payslip.objects.filter(run=first).order_by('pk').values())
    r = h.c.patch(f'/api/v1/properties/{h.prop.pk}/', {'currency': 'USD'}, format='json')
    assert r.status_code == 200, r.data   # nothing but salaries here, so nothing to ask
    assert Property.objects.get(pk=h.prop.pk).currency == 'USD'
    assert list(Payslip.objects.filter(run=first).order_by('pk').values()) == before
    h.prop.refresh_from_db()
    run = h.run()
    h.ok('post', f'runs/{run}/exchange-rate/', {'currency': 'USD', 'unit_currency': 'USD', 'rate': '2600', 'confirm': True})
    data = h.calc(run)
    assert data['currency'] == 'TZS' and h.slip(run, a).gross == 600_000 and h.slip(run, b).gross == 1_300_000


def test_the_newest_suggestion_counts_whatever_month_it_was_for(h):
    h.person_in('USD', 1000)
    h.rate(h.run(DEC), 2650)
    october = h.run(OCT)
    h.rate(october, 2500)
    row = PayRun.objects.get(pk=october)
    row.exchange_rates['USD']['at'] = (timezone.now() - timedelta(days=9)).isoformat()
    row.save()
    assert h.ok('get', f'runs/{h.run()}/')['exchange'][0]['suggestion']['pay_run'] == 'December 2026'
