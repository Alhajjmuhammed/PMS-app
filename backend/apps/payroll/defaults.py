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

Zanzibar (ZANZIBAR): everything comes from private guides read on 16 December 2026 (BAC
2026/27, PaySpace, Zatra), nothing from an official page, so each figure says how sure it
is (CERTAINTY). In another country no figures are suggested.
"""
from datetime import date

from apps.properties.places import Place, in_zanzibar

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


# The same income tax as on the mainland; own pension fund and SDL; no WCF. SDL was 4% before.
SDL_CHANGED = date(2026, 7, 1)
ZANZIBAR = {
    **MAINLAND, 'pension_employee_rate': '7', 'pension_employer_rate': '14', 'sdl_rate': '3', 'sdl_min_employees': 4,
    'wcf_rate': '0', 'health_on': False, 'health_employee_rate': '3.5', 'health_employer_rate': '3.5',
}

# [(what, how sure, why)], shown next to the suggestion. How sure:
OFFICIAL, GUIDE, UNCLEAR = 'OFFICIAL', 'GUIDE', 'UNCLEAR'   # official page / private guides agree / ask first
CERTAINTY = {
    Place.MAINLAND.value: [
        ('PAYE', OFFICIAL, 'Tax bands, non-residents and second employment: from the pages of the TRA.'),
        ('NSSF', OFFICIAL, '10% and 10%: from the page of the NSSF.'),
        ('SDL', OFFICIAL, '3.5% from 10 employees: from the pages of the TRA.'),
        ('WCF', OFFICIAL, '0.5%: from the page of the WCF.'),
        ('HESLB', UNCLEAR, '15% of basic pay: seen only in a search result, not on the page of the HESLB itself.'),
    ],
    Place.ZANZIBAR.value: [
        ('PAYE', GUIDE, 'The same tax bands as on the mainland, and paid to the TRA in Zanzibar too.'),
        ('ZSSF', UNCLEAR, '7% from the employee and 14% from the employer, according to private guides. The Act of 2005 '
                          'says 5% and 10%; the later change was not seen.'),
        ('Pay that counts for the ZSSF', UNCLEAR, 'It is not clear whether the ZSSF is worked out on basic pay or on gross '
                                                  'pay. Gross pay is filled in.'),
        ('SDL', GUIDE, '3% from 1 July 2026, 4% before.'),
        ('SDL from this number of employees', UNCLEAR, 'Most guides say from 4 employees, one says from 5.'),
        ('ZHSF (health fund)', UNCLEAR, '3.5% and 3.5%. It is not clear whether private employers must pay it, so it is '
                                        'switched off.'),
        ('WCF', GUIDE, 'The WCF is for the mainland only, so nothing is worked out.'),
        ('HESLB', UNCLEAR, '15% as on the mainland, only for staff who have such a loan.'),
    ],
}


def suggestions(prop):
    """[(valid from, note, figures)] to start with, the newest first; [] where nothing can be suggested."""
    if prop.location == Place.ZANZIBAR:
        return [(SDL_CHANGED, 'Suggested rates, Zanzibar', ZANZIBAR),
                (VALID_FROM, 'Suggested rates, Zanzibar', {**ZANZIBAR, 'sdl_rate': '4'})]
    if prop.location == Place.OTHER:
        return []
    figures = MAINLAND if prop.location else suggestion(prop)
    return [(VALID_FROM, 'Suggested rates, Tanzania mainland', figures)] if figures else []


def suggestion(prop):
    """For a hotel whose place nobody has chosen: the mainland figures, or None where its address says they would be wrong."""
    place = ' '.join((prop.country or '', prop.state or '', prop.city or '', prop.address or '')).lower()
    if in_zanzibar(place):
        return None
    if 'tanzania' not in (prop.country or '').lower() and (prop.country or '').strip().upper() not in ('', 'TZ', 'TZA'):
        return None
    return MAINLAND
