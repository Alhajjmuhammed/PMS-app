"""
The rates a hotel on the Tanzanian mainland starts with. They are only a suggestion:
the owner must confirm them before the first approval, and changes them on the rates
page when the law changes (RateSet). Never used in a calculation from here.

Read on 15 December 2026:
  PAYE, non-resident 15%, second employment 30%, SDL 3.5% from 10 employees:
      tra.go.tz (income tax for individuals; taxation of employment income; skills
      development levy; Taxes and Duties at a Glance 2025/26)
  NSSF 20% of gross pay, at most half of it from the employee:
      nssf.go.tz (rate of contributions)
  WCF 0.5% of basic pay and fixed monthly allowances:
      wcf.go.tz (contributions)
  HESLB 15% of basic pay:
      heslb.go.tz (seen only as a search extract, the page did not open)

Zanzibar has its own SDL and pension fund: no figures are suggested there.
"""
from datetime import date

VALID_FROM = date(2025, 7, 1)
MAINLAND = {
    'bands': [
        {'over': '0', 'rate': '0'},
        {'over': '270000', 'rate': '8'},
        {'over': '520000', 'rate': '20'},
        {'over': '760000', 'rate': '25'},
        {'over': '1000000', 'rate': '30'},
    ],
    'nonresident_rate': '15', 'nonresident_after_pension': False, 'secondary_rate': '30',
    'pension_employee_rate': '10', 'pension_employer_rate': '10',
    'sdl_rate': '3.5', 'sdl_min_employees': 10,
    'wcf_rate': '0.5', 'wcf_fixed_only': True, 'student_loan_rate': '15',
}


def suggestion(prop):
    """The figures to start with, or None where the mainland ones would be wrong."""
    place = ' '.join((prop.country or '', prop.state or '', prop.city or '', prop.address or '')).lower()
    if any(word in place for word in ('zanzibar', 'unguja', 'pemba')):
        return None
    if 'tanzania' not in (prop.country or '').lower() and (prop.country or '').strip().upper() not in ('', 'TZ', 'TZA'):
        return None
    return MAINLAND
