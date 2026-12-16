"""
Payroll of a hotel in Zanzibar. The payslips are worked out by hand in the comments, in
shillings; tax bands per month: 8% over 270,000, 20% over 520,000, 25% over 760,000,
30% over 1,000,000. So the tax on 520,000 is 20,000, on 760,000 68,000, on 1,000,000 128,000.
"""
from decimal import Decimal as D

import pytest

from apps.payroll import services
from apps.payroll.calc import Item, Pay, work_out
from apps.payroll.defaults import ZANZIBAR
from apps.payroll.models import PayRun, Payslip, RateSet
from apps.properties.models import Property
from tests.test_invoice_document import pdf_text
from tests.test_payroll import DEC, NOV, Hotel

pytestmark = pytest.mark.django_db
JUNE, JULY = '2026-06-01', '2026-07-01'


def zanzibar(code='ZNZ', **kw):
    return Hotel(code, rates=False, **{'city': 'Nungwi', 'location': 'ZANZIBAR', **kw})


def move(h, place):
    """The setting is changed (the signed-in user of the test holds the hotel, so he gets the new one)."""
    Property.objects.filter(pk=h.prop.pk).update(location=place)
    h.owner.assigned_property.refresh_from_db()


@pytest.fixture
def z():
    h = zanzibar()
    services.confirm_rates(h.prop, h.owner)
    return h


def slip(month=1_000_000, items=(), **kw):
    rates = {**ZANZIBAR, 'place': 'ZANZIBAR', **kw.pop('rates', {})}
    pay = Pay(salaries=[(D(month), 30)], items=[Item(*i) for i in items], sdl_applies=True, **kw)
    lines, figures, _short = work_out(pay, rates)
    return lines, {k: int(v) for k, v in figures.items()}


def has(figures, **wanted):
    assert {k: figures[k] for k in wanted} == wanted


# ── payslips by hand ──────────────────────────────────────────────────────────

def test_1_basic_pay_only():
    """
    600,000. ZSSF 7% 42,000. Taxed 558,000: 20,000 + 20% of 38,000 (7,600) = 27,600.
    Net 600,000 - 42,000 - 27,600 = 530,400. Employer: ZSSF 14% 84,000, SDL 3% 18,000, no WCF.
    """
    lines, f = slip(600_000)
    has(f, gross=600_000, pension_employee=42_000, taxable=558_000, paye=27_600, net=530_400, total_deductions=69_600,
        pension_employer=84_000, sdl=18_000, wcf=0, wcf_base=0, health_employee=0, health_employer=0)
    assert [x['code'] for x in lines if x['group'] == 'employer'] == ['PENSION', 'SDL']


def test_2_allowance_and_service_charge_on_gross_pay():
    """
    1,500,000 + housing 300,000 + service charge 120,000 = 1,920,000. ZSSF 7% 134,400.
    Taxed 1,785,600: 128,000 + 30% of 785,600 (235,680) = 363,680.
    Net 1,920,000 - 134,400 - 363,680 = 1,421,920. Employer: ZSSF 268,800, SDL 57,600.
    """
    _, f = slip(1_500_000, [('Housing', 'EARNING', D(300_000))], service_charge=D(120_000))
    has(f, gross=1_920_000, pension_base=1_920_000, pension_employee=134_400, taxable=1_785_600, paye=363_680,
        net=1_421_920, pension_employer=268_800, sdl=57_600)


def test_3_the_same_with_zssf_on_basic_pay():
    """
    ZSSF 7% of 1,500,000 = 105,000. Taxed 1,815,000: 128,000 + 30% of 815,000 (244,500) = 372,500.
    Net 1,920,000 - 105,000 - 372,500 = 1,442,500. Employer: ZSSF 14% of 1,500,000 = 210,000; SDL as before.
    """
    _, f = slip(1_500_000, [('Housing', 'EARNING', D(300_000))], service_charge=D(120_000), rates={'pension_base': 'BASIC'})
    has(f, gross=1_920_000, pension_base=1_500_000, pension_employee=105_000, taxable=1_815_000, paye=372_500,
        net=1_442_500, pension_employer=210_000, sdl=57_600)


def test_4_low_pay_with_the_health_fund():
    """
    300,000. ZSSF 21,000. Taxed 279,000: 8% of 9,000 = 720. Net 278,280.
    With ZHSF 3.5% = 10,500 from both sides, which leaves the tax as it is: net 267,780.
    """
    _, f = slip(300_000)
    has(f, pension_employee=21_000, taxable=279_000, paye=720, net=278_280, sdl=9_000)
    lines, f = slip(300_000, rates={'health_on': True})
    has(f, taxable=279_000, paye=720, health_employee=10_500, net=267_780, health_employer=10_500, total_deductions=32_220)
    assert [x['code'] for x in lines if x['group'] == 'deduction'] == ['PENSION', 'PAYE', 'HEALTH']


def test_5_unpaid_days_and_overtime():
    """
    520,000 of 26 days; 2 days unpaid: 40,000 off = 480,000. Overtime 10 hours: 520,000 / 195 x 10 x 1.5
    = 40,000. Gross 520,000. On gross: ZSSF 36,400, taxed 483,600: 8% of 213,600 = 17,088, net 466,512.
    On basic (480,000): ZSSF 33,600, taxed 486,400: 8% of 216,400 = 17,312, net 469,088.
    """
    kw = {'absent_days': D(2), 'overtime_hours': D(10)}
    has(slip(520_000, **kw)[1], basic=480_000, gross=520_000, pension_employee=36_400, paye=17_088, net=466_512)
    has(slip(520_000, rates={'pension_base': 'BASIC'}, **kw)[1],
        pension_base=480_000, pension_employee=33_600, paye=17_312, net=469_088, pension_employer=67_200)


def test_6_not_a_tax_resident():
    """2,000,000. ZSSF 140,000. PAYE 15% of all 2,000,000 = 300,000. Net 1,560,000. SDL 60,000."""
    has(slip(2_000_000, resident=False)[1], pension_employee=140_000, paye=300_000, net=1_560_000, sdl=60_000)


def test_7_no_zssf_member_pays_the_health_fund_all_the_same():
    """400,000 without ZSSF: taxed 400,000: 8% of 130,000 = 10,400. ZHSF 14,000. Net 375,600."""
    has(slip(400_000, in_pension=False, rates={'health_on': True})[1],
        pension_employee=0, pension_employer=0, paye=10_400, health_employee=14_000, net=375_600)


def test_a_correction_of_basic_pay_counts_for_zssf_on_basic_pay():
    """500,000 + 100,000 short last month: ZSSF 7% of 600,000; a correction that does not count leaves 500,000."""
    basic = {'pension_base': 'BASIC'}
    has(slip(500_000, [('October', 'ADJUSTMENT', D(100_000))], rates=basic)[1], pension_base=600_000, pension_employee=42_000)
    has(slip(500_000, [('October', 'ADJUSTMENT', D(100_000), True, False)], rates=basic)[1], pension_base=500_000)
    has(slip(100_000, [('October', 'ADJUSTMENT', D(-200_000))], rates=basic)[1], pension_base=0, pension_employee=0)


# ── suggestion and confirmation ───────────────────────────────────────────────

def test_the_suggestion_must_be_confirmed_and_says_how_sure_it_is():
    h = zanzibar()
    page = h.ok('get', 'rates/')
    assert [(r['id'], r['valid_from'], D(r['sdl_rate']), r['place']) for r in page['results']] == [
        (None, JULY, 3, 'ZANZIBAR'), (None, '2025-07-01', 4, 'ZANZIBAR')]
    first = page['results'][0]
    assert (D(first['pension_employee_rate']), D(first['pension_employer_rate']), D(first['wcf_rate']),
            first['sdl_min_employees'], first['health_on'], D(first['health_employee_rate'])) == (7, 14, 0, 4, False, D('3.5'))
    sure = {x['what']: x['level'] for x in page['certainty']}
    assert sure['PAYE'] == 'GUIDE' and sure['ZSSF'] == sure['ZHSF (health fund)'] == 'UNCLEAR'
    assert 'OFFICIAL' not in sure.values()       # nothing for Zanzibar was read on an official page
    assert not RateSet.objects.exists()          # looking saves nothing
    h.employee()
    run = h.run()
    h.calc(run)
    h.refused('post', f'runs/{run}/approve/', code='rates_not_confirmed')
    h.ok('post', f"rates/{RateSet.objects.get(valid_from=JULY).pk}/confirm/")
    assert h.ok('post', f'runs/{run}/approve/')['status'] == 'APPROVED'


def test_sdl_is_4_percent_until_june_2026_and_counts_from_4_people():
    h = zanzibar()
    services.confirm_rates(h.prop, h.owner)
    for name in ('A', 'B', 'C'):
        h.employee(name, 600_000)
    three = h.calc(h.run(NOV))
    assert not three['sdl_applies'] and D(three['totals']['sdl']) == 0
    h.employee('D', 600_000)
    assert D(h.calc(h.run(JUNE))['totals']['sdl']) == 4 * 24_000
    assert D(h.calc(h.run(JULY))['totals']['sdl']) == 4 * 18_000


def test_a_month_in_zanzibar_from_rates_to_paper(z):
    asha = z.employee('Asha', 600_000, nssf_number='')
    run = z.run(NOV)
    data = z.calc(run)
    (s,) = data['slips']
    assert (D(s['net']), D(s['paye']), D(s['wcf'])) == (530_400, 27_600, 0)
    assert s['warnings'][0]['values']['what'] == 'ZSSF number'
    z.ok('post', f'runs/{run}/approve/')
    doc = z.ok('get', f"payslips/{s['id']}/")
    assert [x['label'] for x in doc['deductions']] == ['ZSSF', 'PAYE (income tax)']
    assert [x['label'] for x in doc['employer']] == ['ZSSF', 'SDL']
    assert doc['labels']['pension'] == 'ZSSF no.:'
    pdf = pdf_text(z.c.get(f"/api/v1/payroll/payslips/{s['id']}/pdf/").content)
    assert 'ZSSF' in pdf and 'NSSF' not in pdf and 'WCF' not in pdf and 'TZS 530,400' in pdf
    report = z.ok('get', f'reports/nssf/?month={NOV}')
    assert (report['title'], report['paid_to'][:16]) == ('ZSSF', 'Paid to the ZSSF')
    assert [c['label'] for c in report['columns']][1] == 'ZSSF no.'
    assert 'TRA' in z.ok('get', f'reports/paye/?month={NOV}')['paid_to']
    summary = z.ok('get', f'reports/summary/?month={NOV}')
    assert 'ZSSF employee' in [c['label'] for c in summary['columns']] and 'health_employee' not in summary['totals']
    assert z.ok('get', f'reports/wcf/?month={NOV}')['rows'] == []
    text = z.c.get(f'/api/v1/payroll/reports/nssf/?month={NOV}&file=csv').content.decode()
    assert 'ZSSF no.' in text and 'NSSF' not in text
    # the hotel moves in the settings: what is approved stays to the letter
    move(z, 'MAINLAND')
    assert z.ok('get', f"payslips/{s['id']}/") == doc
    assert z.ok('get', f'reports/nssf/?month={NOV}') == report
    assert Payslip.objects.get().employee_id == asha


def test_the_health_fund_when_switched_on(z):
    rates = {**ZANZIBAR, 'valid_from': NOV, 'health_on': True, 'sdl_min_employees': 4}
    saved = z.ok('post', 'rates/', rates)
    assert saved['health_on'] and saved['place'] == 'ZANZIBAR'
    z.ok('post', f"rates/{saved['id']}/confirm/")
    z.employee('Asha', 300_000)
    run = z.approved(NOV)
    assert D(PayRun.objects.get().totals['health_employee']) == 10_500
    report = z.ok('get', f'reports/health/?month={NOV}')
    assert (D(report['totals']['health_total']), report['rows'][0]['name']) == (21_000, 'Asha')
    assert [c['key'] for c in z.ok('get', f'reports/year/?month={NOV}')['columns']][-3:] == [
        'health_employee', 'health_employer', 'net']
    labels = [x['label'] for x in z.ok('get', f"payslips/{z.ok('get', f'runs/{run}/')['slips'][0]['id']}/")['deductions']]
    assert labels[-1] == 'ZHSF (health fund)'


# ── the place changes ─────────────────────────────────────────────────────────

def test_mainland_rates_are_not_used_after_the_hotel_is_set_to_zanzibar():
    h = Hotel('MOV')     # nobody has chosen a place: as on the mainland
    h.employee('Asha', 600_000)
    november = h.approved(NOV)
    before = h.ok('get', f"payslips/{h.ok('get', f'runs/{november}/')['slips'][0]['id']}/")
    december = h.run(DEC)
    h.calc(december)
    # choosing the mainland changes nothing at all
    move(h, 'MAINLAND')
    assert not h.ok('get', f'runs/{december}/')['outdated']

    move(h, 'ZANZIBAR')
    page = h.ok('get', f'runs/{december}/')
    assert page['outdated'] and any('another place' in b for b in page['blockers'])
    h.refused('post', f'runs/{december}/calculate/', code='rates_place')
    h.refused('post', f'runs/{december}/approve/', code='outdated')
    rates = h.ok('get', 'rates/')
    assert rates['other_place'] and len(rates['results']) == 1 and D(rates['suggested'][0]['pension_employer_rate']) == 14
    new = h.ok('post', 'rates/', {**rates['suggested'][0], 'valid_from': DEC})
    h.ok('post', f"rates/{new['id']}/confirm/")
    assert D(h.calc(december)['totals']['pension_employer']) == 84_000
    h.ok('post', f'runs/{december}/approve/')

    # November stays NSSF, to the letter; the year with both has general names
    assert h.ok('get', f"payslips/{before['id']}/") == before and before['deductions'][0]['label'] == 'NSSF'
    assert h.ok('get', f'reports/nssf/?month={NOV}')['title'] == 'NSSF'
    year = h.ok('get', f'reports/year/?month={DEC}')
    assert 'Pension, employee' in [c['label'] for c in year['columns']]
    assert D(year['totals']['pension_employee']) == 60_000 + 42_000
    assert RateSet.objects.count() == 2 and D(RateSet.objects.get(place='').pension_employer_rate) == 10


def test_a_run_calculated_before_the_update_is_not_outdated():
    """Runs calculated with the old program have no health sums and no place in what they saved."""
    h = Hotel('OLD')
    h.employee()
    run = h.run(NOV)
    h.calc(run)
    row = PayRun.objects.get()
    assert not {'place', 'health_on', 'pension_base', 'health_employee_rate'} & set(row.rates)
    for key in ('health_employee', 'health_employer'):
        del row.totals[key]
    row.save()
    assert not h.ok('get', f'runs/{run}/')['outdated']
    assert h.ok('post', f'runs/{run}/approve/')['status'] == 'APPROVED'


def test_another_country_gets_no_suggestion_and_neutral_words():
    h = Hotel('KEN', rates=False, country='Kenya', location='OTHER')
    assert h.ok('get', 'rates/')['results'] == []
    h.employee(nssf_number='')
    run = h.run()
    assert 'this country' in h.refused('post', f'runs/{run}/calculate/', code='no_rates', status=400)['error']
    h.ok('post', 'rates/', {**ZANZIBAR, 'valid_from': NOV})
    data = h.calc(run)
    assert data['slips'][0]['warnings'][0]['values']['what'] == 'pension fund number'
    labels = [x['label'] for x in h.ok('get', f"payslips/{data['slips'][0]['id']}/")['deductions']]
    assert labels == ['Pension fund', 'PAYE (income tax)']


def test_the_mainland_is_suggested_as_before_once_chosen():
    h = Hotel('DSM', rates=False, location='MAINLAND', city='Dar es Salaam')
    (row,) = h.ok('get', 'rates/')['results']
    assert (row['valid_from'], D(row['pension_employee_rate']), D(row['sdl_rate']), row['sdl_min_employees'],
            D(row['wcf_rate']), row['health_on']) == ('2025-07-01', 10, D('3.5'), 10, D('0.5'), False)
