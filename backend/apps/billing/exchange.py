"""
Currencies of a hotel: rounding, what is really owed, and the second accepted currency.

Charges, totals and balances are always in the property's own currency. A hotel may
also take payments in one second currency at a rate it types itself (ExchangeRate).
What was received is kept on the payment together with the rate used, so a later rate
never changes an old payment.

Rounding, the same everywhere:
  - an amount is rounded half up to the smallest unit of its currency (1 for TZS, 0.01
    for USD), once, after the conversion;
  - a balance smaller than that unit is nothing: nobody can pay TZS 0.44;
  - whoever pays exactly the second-currency balance that is shown has paid the whole
    bill, whatever the rounding left over.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from .models import ExchangeRate

ZERO = Decimal('0')
CENT = Decimal('0.01')
# Currencies without decimals (the same list as the web and mobile display).
NO_DECIMALS = frozenset({'TZS', 'UGX', 'RWF', 'BIF', 'KMF', 'JPY', 'KRW', 'VND', 'CLP', 'XAF', 'XOF'})


def folio_property(folio):
    """The hotel a folio belongs to (a folio without a reservation: the guest's hotel)."""
    if folio.reservation_id:
        return folio.reservation.hotel
    return folio.guest.home_property if folio.guest_id else None


def currency_of(prop):
    """The currency of the hotel's charges and balances ('' without a hotel)."""
    return (getattr(prop, 'currency', '') or '').strip().upper()


def unit_of(currency):
    """The smallest amount that can be paid."""
    return Decimal('1') if currency in NO_DECIMALS else CENT


def round_to_unit(amount, currency):
    return Decimal(amount).quantize(unit_of(currency), rounding=ROUND_HALF_UP)


def as_text(amount, currency):
    """'TZS 250,000', 'USD 100.00' for messages."""
    return f'{currency} {round_to_unit(amount, currency):,}'.strip()


def amount_due(balance, currency):
    """What can really be paid (or given back, below zero) of a balance."""
    if abs(balance) < unit_of(currency):
        return ZERO
    return round_to_unit(balance, currency)


def folio_due(folio):
    """The folio's balance without a leftover that is too small to pay."""
    return amount_due(folio.balance, currency_of(folio_property(folio)))


def convert(amount, rate, unit_currency, to):
    """
    ``amount`` in the other currency of the rate ("1 unit_currency = rate other"),
    rounded to the smallest unit of ``to``.
    """
    value = Decimal(amount) / rate if to == unit_currency else Decimal(amount) * rate
    return round_to_unit(value, to)


def rate_text(rate, unit_currency, other):
    """'1 USD = 2,500 TZS'"""
    number = f'{Decimal(rate):,.6f}'.rstrip('0').rstrip('.')
    return f'1 {unit_currency} = {number} {other}'


def current_rate(prop):
    """The ExchangeRate in force, or None when the hotel takes only its own currency."""
    if prop is None:
        return None
    last = ExchangeRate.objects.filter(property=prop).order_by('-pk').first()
    # A rate typed for another property currency means nothing any more.
    if last is None or not last.second_currency or last.base_currency != currency_of(prop):
        return None
    return last


def to_second(amount, rate):
    return convert(amount, rate.rate, rate.unit_currency, rate.second_currency)


def to_base(received, rate, balance=ZERO):
    """
    What a received second-currency amount pays. Exactly the balance shown in that
    currency pays the whole ``balance``, so no cents are left and none are too much.
    """
    due = amount_due(balance, rate.base_currency)
    if due > 0 and received == to_second(due, rate):
        return balance
    return convert(received, rate.rate, rate.unit_currency, rate.base_currency)


@transaction.atomic
def set_rate(prop, *, second_currency='', unit_currency='', rate=None, user=None):
    """
    Put a rate in force, or take only the property's currency (second_currency '').
    Returns (the entry in force, changed); the earlier entries stay as the history.
    """
    list(type(prop).objects.select_for_update(no_key=True).filter(pk=prop.pk).values_list('pk', flat=True))
    base = currency_of(prop)
    now = current_rate(prop)
    if not second_currency:
        if now is None:
            return None, False
        unit_currency, rate = '', None
    elif now and (now.second_currency, now.unit_currency, now.rate) == (second_currency, unit_currency, rate):
        return now, False
    return ExchangeRate.objects.create(
        property=prop, base_currency=base, second_currency=second_currency, unit_currency=unit_currency, rate=rate,
        created_by=user), True


def second_currency(prop, **amounts):
    """
    The second currency for a screen or document, None when the hotel has none:
    ``amounts`` are base amounts, given back converted under the same names.
    """
    rate = current_rate(prop)
    if rate is None:
        return None
    return {
        'currency': rate.second_currency, 'rate_id': rate.pk, 'rate': f'{rate.rate:f}',
        'unit_currency': rate.unit_currency, 'rate_text': str(rate),
        'decimals': 0 if rate.second_currency in NO_DECIMALS else 2,
        **{name: f'{to_second(value, rate):.2f}' for name, value in amounts.items()},
    }


def payment_received(payment):
    """What was really handed over for a payment in the second currency, else None."""
    if not payment.received_currency:
        return None
    return {
        'currency': payment.received_currency, 'amount': f'{payment.received_amount:.2f}',
        'rate': f'{payment.exchange_rate:f}', 'unit_currency': payment.exchange_rate_unit,
        'rate_text': payment.exchange_rate_text,
    }


def folio_currencies(folio):
    """
    Everything a bill needs to show two currencies, in one place (folio page, invoice,
    PDF):
      currency    the property's currency
      amount_due  the balance without a leftover too small to pay
      second      None, or the second currency with its rate, ``total`` and ``balance``
      payments    {payment id: what was received} of the payments in another currency,
                  each with its own rate; also when the hotel no longer takes it
    """
    prop = folio_property(folio)
    due = folio_due(folio)
    received = {p.pk: payment_received(p) for p in folio.payments.all()}
    return {
        'currency': currency_of(prop),
        'amount_due': f'{due:.2f}',
        'second': second_currency(prop, total=folio.total_charges + folio.total_taxes, balance=due),
        'payments': {pk: data for pk, data in received.items() if data},
    }
