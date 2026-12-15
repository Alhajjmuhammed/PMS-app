"""
Payslip arithmetic against figures worked out by hand (apps/payroll/calc.py). The rates
are the suggested mainland ones: PAYE 0 / 8 / 20 / 25 / 30% over 0 / 270,000 / 520,000 /
760,000 / 1,000,000; NSSF 10 + 10%; SDL 3.5%; WCF 0.5%; HESLB 15%.
"""
import random
from decimal import Decimal as D

import pytest

from apps.payroll.calc import Advance, Item, Pay, banded_tax, whole, work_out
from apps.payroll.defaults import MAINLAND as RATES


def month(amount, **kw):
    return Pay(salaries=[(D(amount), 30)], month_days=30, **kw)


def figures(pay, rates=RATES):
    lines, out, short = work_out(pay, rates)
    by = {g: sum(D(x['amount']) for x in lines if x['group'] == g) for g in ('earning', 'deduction', 'employer')}
    # whatever the case, the printed lines add up to the printed totals
    assert by['earning'] == out['gross'] and by['deduction'] == out['total_deductions']
    assert out['net'] == out['gross'] - out['total_deductions']
    assert by['employer'] == out['pension_employer'] + out['sdl'] + out['wcf']
    assert all(D(x['amount']) == D(x['amount']).to_integral_value() for x in lines)
    return out


@pytest.mark.parametrize('taxable,tax', [
    (0, 0), (269_999, 0), (270_000, 0),
    (270_001, 0),              # 0.08
    (270_006, 0),              # 0.48
    (270_007, 1),              # 0.56
    (519_999, 20_000),         # 19,999.92
    (520_000, 20_000),
    (520_001, 20_000),         # 20,000.2
    (520_003, 20_001),         # 20,000.6
    (759_999, 68_000),         # 67,999.8
    (760_000, 68_000),
    (760_001, 68_000),         # 68,000.25
    (760_002, 68_001),         # 68,000.5: a tie goes up
    (999_997, 127_999),        # 127,999.25
    (999_998, 128_000),        # 127,999.5: a tie goes up
    (1_000_000, 128_000),
    (1_000_001, 128_000),      # 128,000.3
    (1_000_002, 128_001),      # 128,000.6
    (2_000_000, 428_000),
])
def test_paye_at_every_band_edge(taxable, tax):
    assert banded_tax(D(taxable), RATES['bands']) == tax


def test_rounding_is_half_up():
    assert [whole(D(x)) for x in ('0.49', '0.5', '1.5', '2.5', '-0.5')] == [0, 1, 2, 3, -1]


def test_salary_in_the_top_band_with_a_student_loan():
    f = figures(month(1_200_000, student_loan=True, sdl_applies=True))
    # NSSF 120,000; taxable 1,080,000; PAYE 128,000 + 30% of 80,000; HESLB 15% of 1,200,000
    assert (f['pension_employee'], f['taxable'], f['paye'], f['student_loan']) == (120_000, 1_080_000, 152_000, 180_000)
    assert (f['total_deductions'], f['net']) == (452_000, 748_000)
    assert (f['pension_employer'], f['sdl'], f['wcf']) == (120_000, 42_000, 6_000)


def test_nothing_to_tax_at_300_000():
    f = figures(month(300_000))
    assert (f['taxable'], f['paye'], f['net'], f['sdl']) == (270_000, 0, 270_000, 0)


def test_joiner_is_paid_for_the_days_employed():
    f = figures(Pay(salaries=[(D(600_000), 15)], month_days=30,
                    items=[Item('Housing', 'EARNING', D(100_000)), Item('Uniform', 'EARNING', D(20_000), once=True)]))
    # 300,000 + half of the monthly allowance + the single one in full
    assert (f['basic'], f['gross'], f['wcf_base']) == (300_000, 370_000, 350_000)


def test_salary_raised_in_the_middle_of_the_month():
    f = figures(Pay(salaries=[(D(600_000), 10), (D(900_000), 20)], month_days=30))
    assert f['basic'] == 800_000


def test_unpaid_days_and_overtime():
    f = figures(month(520_000, absent_days=D(2), overtime_hours=D(6)))
    # a day is 520,000 / 26 = 20,000; an hour 520,000 / 195 = 2,666.67, x 6 x 1.5 = 24,000
    assert (f['basic'], f['gross']) == (480_000, 504_000)
    assert f['wcf_base'] == 480_000                 # not on overtime
    assert figures(month(520_000, absent_days=D(31)))['gross'] == 0    # never below nothing


def test_casual_by_the_day():
    f = figures(Pay(basis='DAILY', salaries=[(D(15_000), 30)], units=D(20), overtime_hours=D(4)))
    # 300,000 + 4 x 2,000 x 1.5; NSSF 31,200; PAYE 8% of 10,800 = 864
    assert (f['gross'], f['pension_employee'], f['taxable'], f['paye'], f['net']) == (312_000, 31_200, 280_800, 864, 279_936)
    assert f['wcf'] == 1_500


def test_paid_by_the_hour():
    assert figures(Pay(basis='HOURLY', salaries=[(D(3_000), 30)], units=D('12.5')))['gross'] == 37_500


def test_non_resident_pays_one_rate_on_the_whole_pay():
    f = figures(month(2_000_000, resident=False))
    assert (f['taxable'], f['paye'], f['net']) == (2_000_000, 300_000, 1_500_000)
    after = figures(month(2_000_000, resident=False), {**RATES, 'nonresident_after_pension': True})
    assert (after['taxable'], after['paye']) == (1_800_000, 270_000)


def test_second_employment_pays_the_highest_rate():
    f = figures(month(500_000, secondary=True))
    assert (f['taxable'], f['paye'], f['net']) == (450_000, 135_000, 315_000)


def test_what_is_taxable_and_what_counts_for_the_pension():
    f = figures(month(500_000, items=[
        Item('Travel refund', 'EARNING', D(40_000), taxable=False, pensionable=False),
        Item('Housing', 'EARNING', D(100_000), taxable=True, pensionable=False),
        Item('Union', 'DEDUCTION', D(5_000))]))
    # NSSF on 500,000 = 50,000; taxable 600,000 - 50,000; PAYE 20,000 + 20% of 30,000
    assert (f['gross'], f['pension_base'], f['taxable'], f['paye']) == (640_000, 500_000, 550_000, 26_000)
    assert f['net'] == 640_000 - 50_000 - 26_000 - 5_000
    assert figures(month(500_000, in_pension=False))['pension_employee'] == 0


def test_a_correction_below_zero_lowers_tax_and_nssf():
    f = figures(month(600_000, items=[Item('October paid twice', 'ADJUSTMENT', D(-100_000))]))
    assert (f['gross'], f['pension_employee'], f['taxable'], f['paye']) == (500_000, 50_000, 450_000, 14_400)
    assert f['wcf_base'] == 600_000


def test_service_charge_is_pay():
    assert figures(month(300_000, service_charge=D(50_000)))['taxable'] == 315_000


def test_an_advance_never_makes_the_pay_negative():
    lines, f, short = work_out(month(100_000, advances=[Advance(1, 'Advance', D(50_000), D(80_000)),
                                                        Advance(2, 'Loan', D(60_000), D(500_000))]), RATES)
    assert (f['advances'], f['net'], short) == (90_000, 0, [2])
    _l, f, short = work_out(month(300_000, advances=[Advance(1, 'Advance', D(50_000), D(20_000))]), RATES)
    assert (f['advances'], short) == (20_000, [])   # the last instalment is what is left


def test_rates_come_from_outside():
    rates = {**RATES, 'bands': [{'over': '0', 'rate': '10'}], 'pension_employee_rate': '5', 'pension_employer_rate': '15',
             'sdl_rate': '4', 'wcf_rate': '1', 'wcf_fixed_only': False, 'student_loan_rate': '8'}
    f = figures(month(1_000_000, student_loan=True, sdl_applies=True, service_charge=D(100_000)), rates)
    assert (f['pension_employee'], f['pension_employer'], f['paye']) == (55_000, 165_000, 104_500)
    assert (f['sdl'], f['wcf'], f['student_loan']) == (44_000, 11_000, 80_000)


def test_any_month_ties_out():
    rnd = random.Random(7)
    for _ in range(500):
        pay = Pay(salaries=[(D(rnd.randint(1, 3_000_000)), rnd.randint(1, 31))], month_days=31,
                  absent_days=D(rnd.randint(0, 20)) / 2, overtime_hours=D(rnd.randint(0, 300)) / 7,
                  service_charge=D(rnd.randint(0, 99_999)),
                  items=[Item('a', rnd.choice(['EARNING', 'DEDUCTION', 'ADJUSTMENT']), D(rnd.randint(1, 400_000)),
                              rnd.random() < .5, rnd.random() < .5, rnd.random() < .5) for _ in range(3)],
                  advances=[Advance(1, 'x', D(rnd.randint(1, 90_000)), D(rnd.randint(1, 900_000)))],
                  resident=rnd.random() < .8, secondary=rnd.random() < .2, student_loan=rnd.random() < .5, sdl_applies=True)
        figures(pay)
