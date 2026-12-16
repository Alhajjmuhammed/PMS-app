"""
Where a hotel is, and what things are called there. On the Tanzanian mainland the hotel deals
with the TRA (EFD / VFD receipts), NSSF and WCF; in Zanzibar with the ZRA (VFMS receipts) and
ZSSF. An owner may have hotels in both, so it is a setting of each hotel.

``''``: nobody has chosen yet (hotels from before the setting). Everything then works, and is
called, as on the mainland, as it always was.

Papers keep the place they were issued with (Invoice.place, FiscalReceipt.place, the rates of
a pay run), so a later change of the setting never renames them.
"""
from django.db import models


class Place(models.TextChoices):
    MAINLAND = 'MAINLAND', 'Tanzania mainland'
    ZANZIBAR = 'ZANZIBAR', 'Zanzibar'
    OTHER = 'OTHER', 'Another country'


# islands, and places that are nowhere else
_ZANZIBAR = ('zanzibar', 'unguja', 'pemba', 'stone town', 'nungwi', 'kendwa', 'matemwe', 'kiwengwa', 'jambiani',
             'chake chake', 'mji mkongwe')


def in_zanzibar(text):
    return any(word in text.lower() for word in _ZANZIBAR)


def suggested_place(prop):
    """A guess from the address for the person who chooses; '' without one. Never saved by itself."""
    if in_zanzibar(' '.join((prop.country or '', prop.state or '', prop.city or '', prop.address or ''))):
        return Place.ZANZIBAR.value
    country = (prop.country or '').strip()
    if not country:
        return ''
    if 'tanzania' in country.lower() or country.upper() in ('TZ', 'TZA'):
        return Place.MAINLAND.value
    return Place.OTHER.value


def rules_of(place):
    """The place whose rules count: not chosen is the mainland."""
    return place or Place.MAINLAND.value


# The English words that differ. An entry is the whole text, because the Swahili ones are whole
# texts too (apps/billing/invoice_sw.py, apps/payroll/payslip_sw.py and the sw.json of the apps).
NOT_FISCAL = 'This is not a fiscal receipt.'
_WORDS = {
    Place.ZANZIBAR.value: {
        'TRA receipt': 'ZRA receipt', 'TRA receipt no.:': 'ZRA (VFMS) receipt no.:',
        NOT_FISCAL: 'This is not a ZRA (VFMS) fiscal receipt.',
        'Restaurant charges: fiscal receipt issued by the restaurant.':
            'Restaurant charges: ZRA (VFMS) receipt issued by the restaurant.',
        'Restaurant charges: fiscal receipt issued by the hotel.':
            'Restaurant charges: ZRA (VFMS) receipt issued by the hotel.',
        'NSSF': 'ZSSF', 'NSSF no.': 'ZSSF no.', 'NSSF no.:': 'ZSSF no.:', 'NSSF number': 'ZSSF number',
        'NSSF employee': 'ZSSF employee', 'NSSF employer': 'ZSSF employer',
    },
    Place.OTHER.value: {
        'TRA receipt': 'Fiscal receipt', 'TRA receipt no.:': 'Fiscal receipt no.:',
        NOT_FISCAL: 'This document is not a fiscal receipt.',
        'Restaurant charges: fiscal receipt issued by the restaurant.':
            'The restaurant gives the fiscal receipt for its charges.',
        'Restaurant charges: fiscal receipt issued by the hotel.':
            'The hotel gives the fiscal receipt for the restaurant charges.',
        'TIN:': 'Tax number:', 'VRN:': 'VAT number:',
        'NSSF': 'Pension fund', 'NSSF no.': 'Pension fund no.', 'NSSF no.:': 'Pension fund no.:',
        'NSSF number': 'pension fund number', 'NSSF employee': 'Pension, employee', 'NSSF employer': 'Pension, employer',
        'SDL': 'Skills levy', 'WCF': 'Work injury insurance', 'HESLB': 'Student loan', 'HESLB no.': 'Student loan no.',
        'HESLB no.:': 'Student loan no.:', 'HESLB number': 'Student loan number', 'HESLB (student loan)': 'Student loan',
    },
}


def word(place, text):
    """What this is called in the hotel's place: word('ZANZIBAR', 'NSSF') -> 'ZSSF'."""
    return _WORDS.get(place, {}).get(text, text)
