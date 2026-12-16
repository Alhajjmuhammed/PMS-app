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

from apps.core.money import NO_DECIMALS, property_currency

from .models import ExchangeRate, Folio

ZERO = Decimal('0')
CENT = Decimal('0.01')


def unit_of(currency):
    """The smallest amount that can be paid."""
    return Decimal('1') if currency in NO_DECIMALS else CENT


def round_to_unit(amount, currency):
    return Decimal(amount).quantize(unit_of(currency), rounding=ROUND_HALF_UP)


def amount_due(balance, currency):
    """What can really be paid (or given back, below zero) of a balance."""
    if abs(balance) < unit_of(currency):
        return ZERO
    return round_to_unit(balance, currency)


def folio_due(folio):
    """The folio's balance without a leftover that is too small to pay."""
    return amount_due(folio.balance, property_currency(folio.hotel))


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


# About what one US dollar is worth (2026). Only to notice a rate that cannot be meant: the wrong
# way round, or a zero too many. The rate itself is always the one the hotel types.
_PER_DOLLAR = dict(
    USD=1, EUR=.87, GBP=.76, CHF=.82, AUD=1.52, CAD=1.39, SGD=1.3, NZD=1.7, JPY=152, CNY=7.1,
    INR=88, AED=3.67, SAR=3.75, QAR=3.64, OMR=.385, KWD=.307, BHD=.377, MYR=4.2, HKD=7.8,
    TZS=2500, KES=129, UGX=3600, RWF=1450, BIF=2950, ZAR=17.5, NGN=1480, GHS=11, ETB=150,
    MZN=64, ZMW=23, MWK=1735, MUR=46, SCR=14, EGP=48, MAD=9.2, KMF=427, XAF=570, XOF=570,
    KRW=1440, VND=26200, CLP=940, THB=32.5, TRY=42, SEK=9.5, NOK=10.1, DKK=6.5,
)


def usual_rate(rate, unit_currency, other):
    """'' when the rate may well be meant, else about what it usually is ("1 USD = 2,500 TZS")."""
    if unit_currency not in _PER_DOLLAR or other not in _PER_DOLLAR:
        return ''
    usual = Decimal(_PER_DOLLAR[other] / _PER_DOLLAR[unit_currency])
    if Decimal('0.5') < rate / usual < 2:
        return ''
    if usual < 1:
        unit_currency, other, usual = other, unit_currency, 1 / usual
    return rate_text(usual.quantize(Decimal('1') if usual >= 100 else Decimal('0.01')), unit_currency, other)


def known_currency(code):
    """Whether a wrong rate of this currency would be noticed (usual_rate)."""
    return code in _PER_DOLLAR


def usual_unit(currency, other):
    """The "1" of a rate between the two: the currency that is worth more, so the rate is never below 1."""
    return other if _PER_DOLLAR.get(currency, 1) > _PER_DOLLAR.get(other, 1) else currency


# More than this away from the last rate of the same two currencies has to be confirmed
FAR = Decimal('0.2')


def odd_rate(rate, unit, other, last=None, first='Check the rate before it is used for payments.'):
    """
    None, or (code, text, usual rate) when somebody has to look at "1 unit = rate other" again
    before it is saved: the first rate of the two currencies, or one far from ``last`` (a rate
    with ``rate`` and ``unit_currency``, shown as its text).
    """
    new = rate_text(rate, unit, other)
    if last is None:
        usual = usual_rate(rate, unit, other)
        if usual:
            return 'unusual_rate', f'{new} is far from the usual rate (about {usual}). Is it right?', usual
        return 'first_rate', first, ''
    old = last.rate if last.unit_currency == unit else 1 / last.rate
    if abs(rate / old - 1) <= FAR:
        return None
    if abs(rate * old - 1) <= FAR:
        return 'far_rate', f'This rate is the last one ({last}) turned round.', ''
    return 'far_rate', f'The new rate is very different from the last one ({last}).', ''


def current_rate(prop, at=None):
    """The ExchangeRate in force (``at``: at that moment), or None when the hotel takes only its own currency."""
    if prop is None:
        return None
    rates = ExchangeRate.objects.filter(property=prop)
    if at is not None:
        rates = rates.filter(created_at__lte=at)
    last = rates.order_by('-pk').first()
    # A rate typed for another property currency means nothing any more.
    if last is None or not last.second_currency or last.base_currency != property_currency(prop):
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
    base = property_currency(prop)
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


def second_currency(prop, at=None, **amounts):
    """
    The second currency for a screen or document, None when the hotel has none:
    ``amounts`` are base amounts, given back converted under the same names.
    """
    rate = current_rate(prop, at)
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
      second      None, or the second currency with its rate, ``total`` and ``balance``;
                  a closed folio keeps the rate of the moment it was closed, so a bill
                  printed again later shows the same amounts
      payments    {payment id: what was received} of the payments in another currency,
                  each with its own rate; also when the hotel no longer takes it
    """
    prop = folio.hotel
    due = folio_due(folio)
    closed = folio.status == Folio.Status.CLOSED
    received = {p.pk: payment_received(p) for p in folio.payments.all()}
    return {
        'currency': property_currency(prop),
        'amount_due': f'{due:.2f}',
        'second': None if closed and not folio.closed_at else second_currency(
            prop, at=folio.closed_at if closed else None,
            total=folio.total_charges + folio.total_taxes, balance=due),
        'payments': {pk: data for pk, data in received.items() if data},
    }
