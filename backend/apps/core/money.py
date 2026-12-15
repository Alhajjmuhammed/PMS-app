"""
How money is written in documents, messages and logs.

Every amount belongs to one property and is in that property's currency
(Property.currency, the only place the currency is set). Only the text is rounded,
never a stored or calculated amount.
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Shown without decimals (same list as web/src/lib/format.ts and mobile/src/utils/format.ts).
NO_DECIMALS = frozenset({'TZS', 'UGX', 'RWF', 'BIF', 'KMF', 'JPY', 'KRW', 'VND', 'CLP', 'XAF', 'XOF'})


def property_currency(prop):
    """ISO code of the property's currency, '' when there is no property."""
    return (getattr(prop, 'currency', '') or '').strip().upper()


def format_money(amount, currency=''):
    """'TZS 150,000', 'USD 10.50'; just the number when the currency is not known."""
    try:
        value = Decimal(str(amount if amount is not None else 0))
    except InvalidOperation:
        value = Decimal('0')
    currency = (currency or '').upper()
    # A remainder below one shilling is written out: "TZS 0.44" still owed is not "TZS 0".
    whole = currency in NO_DECIMALS and not 0 < abs(value) < 1
    value = value.quantize(Decimal('1') if whole else Decimal('0.01'), rounding=ROUND_HALF_UP)
    sign = '-' if value < 0 else ''
    label = f'{currency} ' if currency else ''
    return f'{sign}{label}{abs(value):,}'


def money(amount, prop):
    """An amount of this property."""
    return format_money(amount, property_currency(prop))
