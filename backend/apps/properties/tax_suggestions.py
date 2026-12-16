"""
Taxes a hotel can start with, by where it is: only an offer the owner looks at and adds, never
used by themselves. And what looks wrong in the taxes it has.

Zanzibar, read on 16 December 2026 on the pages and notices of the ZRA: VAT 15%; hotel levy 12%
of the chargeable value, for hotels below the VAT threshold of TZS 100,000,000 a year, so one or
the other; infrastructure tax USD 1 to 5 per person and day by star class (USD 10 under water).
No table with the amount of each class was found, so none is filled in.
"""
import re

from .models import TaxConfiguration
from .places import Place

Kind = TaxConfiguration.Kind
INFRASTRUCTURE_TAX = 'USD 1 to 5'   # the law itself is in dollars, whatever the hotel's currency is
VAT_RATE = {Place.ZANZIBAR.value: 15, Place.MAINLAND.value: 18}


def _tax(kind, name, rate, why, **extra):
    return {'kind': kind.value, 'code': {'INFRASTRUCTURE': 'INFRA'}.get(kind.value, kind.value), 'name': name, 'rate': rate,
            'is_percentage': True, 'per_person': False, 'currency': '', 'applies_to_room': True,
            'applies_to_services': True, **extra, 'why': why}


SUGGESTIONS = {
    Place.MAINLAND.value: [
        _tax(Kind.VAT, 'VAT', '18', 'For a hotel that is registered for VAT. Ask your accountant.'),
    ],
    Place.ZANZIBAR.value: [
        _tax(Kind.VAT, 'VAT', '15', 'For a hotel above the VAT threshold (TZS 100,000,000 of sales a year). Then no hotel levy.'),
        _tax(Kind.LEVY, 'Hotel levy', '12', 'For a small hotel below the VAT threshold, in place of VAT. It is filled in for rooms '
             'only; ask your accountant about other sales.', applies_to_services=False),
        _tax(Kind.INFRASTRUCTURE, 'Infrastructure tax', '', 'For each guest and night, in US dollars: 1 to 5 by star class. Ask your '
             'accountant for the amount of your hotel, and whether children count.', is_percentage=False, per_person=True,
             currency=INFRASTRUCTURE_TAX[:3], applies_to_services=False),
    ],
}


def kind_of(tax):
    """The known tax this is; one typed by the hotel itself is recognised by its name."""
    if tax.kind or not tax.is_percentage:
        return tax.kind
    name = f'{tax.name} {tax.code}'.lower()
    if re.search(r'\bvat\b|ongezeko la thamani', name):
        return Kind.VAT.value
    return Kind.LEVY.value if re.search(r'hotel levy|tozo ya hoteli', name) else ''


BOTH = 'VAT and hotel levy are both switched on. A hotel has to charge one or the other, never both. Switch one of them off.'
NO_RATE = '{name}: there is no exchange rate from {currency}, so it is not charged. Set the exchange rate.'
OTHER_VAT = 'VAT is {rate}% here, but the general rate where this hotel is, is {usual}%. Ask your accountant.'


def warnings(prop):
    """[{text, values}] about the active taxes."""
    from apps.billing.taxes import conversion, number
    taxes = [t for t in prop.taxes.all() if t.is_active]
    kinds = {kind_of(t) for t in taxes}
    out = []
    if {Kind.VAT.value, Kind.LEVY.value} <= kinds:
        out.append({'text': BOTH, 'values': {}})
    for t in taxes:
        if t.per_person and conversion(t, prop) is None:
            out.append({'text': NO_RATE, 'values': {'name': t.name, 'currency': t.currency}})
        usual = VAT_RATE.get(prop.location)
        if usual and kind_of(t) == Kind.VAT and t.rate != usual:
            out.append({'text': OTHER_VAT, 'values': {'rate': number(t.rate), 'usual': str(usual)}})
    return out


def advice(prop):
    """For the settings page: what can be added, and what looks wrong."""
    have = {kind_of(t) for t in prop.taxes.all()}
    either = {Kind.VAT.value, Kind.LEVY.value}
    if any(t.is_active and kind_of(t) in either for t in prop.taxes.all()):
        have |= either   # one or the other, never both
    return {
        'location': prop.location, 'star_rating': prop.star_rating,
        'suggestions': [s for s in SUGGESTIONS.get(prop.location, ()) if s['kind'] not in have],
        'warnings': warnings(prop),
    }
