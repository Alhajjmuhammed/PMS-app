"""
Taking, voiding and refunding money on a folio: the one place where it happens.

Every path (folio page, invoice, check-out screen, mobile app) goes through
``take_payment`` so the same checks apply everywhere. The folio row is locked while
a payment is checked and saved.

  void    the payment was recorded by mistake: the row stays, marked VOIDED, and no
          longer counts anywhere (folio, shift, reports of the day it was taken).
  refund  money was given back: a new payment row with a negative amount, dated now,
          by the person who paid it out. The first payment stays as it was.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from apps.core.money import format_money, property_currency

from .exchange import amount_due, convert, current_rate, folio_due, round_to_unit, second_currency, to_base, to_second, unit_of
from .models import CashierShift, Folio, Invoice, Payment


class PaymentError(ValueError):
    """The payment cannot be recorded. ``code`` is for programs, the text for people."""

    def __init__(self, message, code='PAYMENT_REFUSED', status=400, **extra):
        super().__init__(message)
        self.code = code
        self.status = status
        self.extra = extra

    def body(self):
        return {'error': str(self), 'code': self.code, **self.extra}


def to_cents(value):
    """A Decimal with two places, the way amounts are stored."""
    return Decimal(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def lock_folio(folio):
    """
    Lock the folio row for the rest of the transaction and refresh ``folio`` from it
    (the same object, so callers see the new values).
    """
    list(Folio.objects.select_for_update(no_key=True).filter(pk=folio.pk).values_list('pk', flat=True))
    folio.refresh_from_db()
    return folio


def hold_shift(user):
    """
    Wait for a closing of this person's shift, and keep it from being closed until the
    payment is saved: money is then either in the shift that was counted or after it.
    Last lock before the payment is created.
    """
    if user is not None:
        list(CashierShift.objects.select_for_update(no_key=True).filter(
            user=user, shift_end__isnull=True).order_by('pk').values_list('pk', flat=True))


def method_label(method):
    return dict(Payment.PaymentMethod.choices).get(method, method)


def replay_of(queryset, key, **same):
    """
    The record already made with this idempotency key, or None. ``same`` are the
    details of the new request: the same key for something else is a mistake of the
    app and is refused rather than answered with the wrong payment.
    Call it with the folio (or account) locked.
    """
    if not key:
        return None
    found = queryset.filter(idempotency_key=key).first()
    if found is None:
        return None
    different = [name for name, value in same.items() if getattr(found, name) != value]
    if different:
        raise PaymentError('This request was already used for another entry. Check the list before trying again.',
                           'IDEMPOTENCY_KEY_REUSED', 409, existing_id=found.pk)
    found.replayed = True
    return found


def check_reference(method, reference):
    """Mobile money and vouchers are worthless without their number."""
    if method in Payment.REFERENCE_REQUIRED and not reference:
        if method == 'VOUCHER':
            message = 'Enter the voucher number in the reference field.'
        else:
            message = f'Enter the {method_label(method)} transaction reference (from the confirmation SMS).'
        raise PaymentError(message, 'REFERENCE_REQUIRED', field='reference_number')


def sync_invoices(folio):
    """Bring the status of the folio's invoices in line with what has been paid."""
    paid = folio.total_payments
    unit = unit_of(property_currency(folio.hotel))
    for invoice in Invoice.objects.filter(folio_id=folio.pk).exclude(status=Invoice.Status.CANCELLED):
        if paid > 0 and invoice.total - paid < unit:
            status = Invoice.Status.PAID
        elif invoice.status == Invoice.Status.PAID:
            status = Invoice.Status.ISSUED   # a payment was taken back
        else:
            continue
        if status != invoice.status:
            invoice.status = status
            invoice.save(update_fields=['status'])


def settle_state(folio, user=None):
    """
    Open or closed must match the money: a closed folio with money open on either
    side is opened again (so it can be paid or refunded); the folio of a guest who
    has left is closed once nothing is open any more. A leftover too small to pay is
    not open money.
    """
    due = folio_due(folio)
    if folio.status == Folio.Status.CLOSED and due != 0:
        folio.status = Folio.Status.OPEN
        folio.closed_at = folio.closed_by = folio.close_date = None
    elif (folio.status == Folio.Status.OPEN and due == 0 and folio.reservation_id
            and folio.reservation.status == 'CHECKED_OUT'):
        mark_closed(folio, user)
        return
    else:
        return
    folio.save(update_fields=['status', 'closed_at', 'closed_by', 'close_date', 'updated_at'])


def mark_closed(folio, user=None):
    from apps.core.business_date import property_today
    folio.status = Folio.Status.CLOSED
    folio.closed_at = timezone.now()
    folio.closed_by = user
    folio.close_date = property_today(folio.hotel)
    folio.save(update_fields=['status', 'closed_at', 'closed_by', 'close_date', 'updated_at'])


def _after_change(folio, user):
    sync_invoices(folio)
    settle_state(folio, user)


def clean_reason(reason):
    reason = reason.strip() if isinstance(reason, str) else ''
    if not reason:
        raise PaymentError('Enter a reason.', 'REASON_REQUIRED', field='reason')
    return reason[:255]


def _check_not_more_than_balance(folio, amount, what):
    """Points and company debt pay what is owed, never a deposit."""
    if amount - folio.balance >= unit_of(property_currency(folio.hotel)):   # up to the rounded balance
        owed = max(folio_due(folio), Decimal('0'))
        raise PaymentError(f'{what} can only pay what is owed on the folio ({format_money(owed, property_currency(folio.hotel))}).',
                           'MORE_THAN_BALANCE', field='amount', balance=f'{owed:.2f}')


def check_whole_units(amount, currency, field='amount'):
    if amount != round_to_unit(amount, currency):
        raise PaymentError(f'{currency} has no decimals. Enter a whole amount.', 'NO_DECIMALS', field=field)


def rate_in_force(folio, currency, rate_id):
    """
    The hotel's rate for a payment in ``currency``. ``rate_id`` is the rate the person
    saw: with another one in force now the payment is refused with the new amount.
    """
    prop = folio.hotel
    due = folio_due(folio)
    rate = current_rate(prop)
    if rate is None or rate.second_currency != currency:
        raise PaymentError(
            f'This hotel does not take payments in {currency}. The guest owes '
            f'{format_money(max(due, Decimal("0")), property_currency(prop))}.', 'CURRENCY_NOT_ACCEPTED', 409, field='currency',
            amount_due=f'{due:.2f}')
    if rate_id != rate.pk:
        second = second_currency(prop, balance=due)
        owed = format_money(max(Decimal(second['balance']), Decimal('0')), currency)
        raise PaymentError(
            f'The exchange rate has changed: {rate}. The guest now owes {owed}. Check the amount and save again.',
            'RATE_CHANGED', 409, field='amount', second_currency=second, amount_due=f'{due:.2f}')
    return rate


@transaction.atomic
def take_payment(folio, *, amount, method, reference='', card_last_four='', notes='', user=None, key=None,
                 company_account=None, currency='', rate_id=None, stay_total=None):
    """
    Record a payment staff received. Returns the Payment.
    ``currency``: the currency ``amount`` was received in when that is the hotel's second
    currency, with ``rate_id``, the ExchangeRate the person was shown. What it pays of
    the bill is worked out here, never by the app.
    ``stay_total``: a walk-in pays before all nights are on the bill: the sum he was told.
    Exactly that in the second currency pays exactly that sum, as it does for a balance.
    ``key``: idempotency key; a second call with it returns the first payment
    (``payment.replayed`` is True) and records nothing.
    ``company_account``: the CompanyAccount that owes a CITY_LEDGER payment.
    Raises PaymentError (a ValueError) or FolioClosedError.
    """
    from .services import FolioClosedError

    amount = to_cents(amount)
    reference = (reference or '').strip()
    lock_folio(folio)
    currency = (currency or '').strip().upper()
    if currency == property_currency(folio.hotel):
        currency = ''
    received = {'received_currency': currency, 'received_amount' if currency else 'amount': amount}

    # Before any other check: the first try may have settled the bill or closed the folio,
    # and the rate may have changed since.
    earlier = replay_of(Payment.objects.filter(folio=folio), key, payment_method=method, reference=reference,
                        **received)
    if earlier:
        return earlier

    if folio.status != Folio.Status.OPEN:
        raise FolioClosedError(f'Cannot add payments to closed folio {folio.folio_number}')
    if amount <= 0:
        raise PaymentError('Payment amount must be greater than zero', 'INVALID_AMOUNT')
    check_reference(method, reference)
    if currency:
        if method in Payment.NOT_MONEY:
            raise PaymentError(f'A {method_label(method)} payment can only be entered in '
                               f'{property_currency(folio.hotel)}.', 'CURRENCY_METHOD', field='currency')
        check_whole_units(amount, currency)
        rate = rate_in_force(folio, currency, rate_id)
        received.update(exchange_rate=rate.rate, exchange_rate_unit=rate.unit_currency, exchange_rate_text=str(rate))
        told = stay_total and amount == to_second(stay_total, rate)
        amount = to_base(amount, rate, stay_total if told else folio.balance)
        if amount <= 0:
            raise PaymentError(f'This amount is worth less than {format_money(unit_of(rate.base_currency), rate.base_currency)}'
                               '.', 'INVALID_AMOUNT', field='amount')
    received['amount'] = amount
    if folio.total_payments + amount >= Decimal('1e10'):
        raise PaymentError('This amount is too large.', 'INVALID_AMOUNT', field='amount')

    points = 0
    if method == Payment.PaymentMethod.CITY_LEDGER:
        from .company_accounts import check_may_owe
        check_may_owe(company_account, folio, amount)
        _check_not_more_than_balance(folio, amount, 'A company account')
    else:
        company_account = None
    if method == Payment.PaymentMethod.LOYALTY_POINTS:
        from .loyalty import points_for, take_points
        _check_not_more_than_balance(folio, amount, 'Loyalty points')
        points = points_for(folio, amount)

    hold_shift(user)
    payment = Payment.objects.create(
        folio=folio, payment_method=method, reference=reference, **received,
        card_last_four=card_last_four or '', notes=notes or '', received_by=user,
        idempotency_key=key or None, company_account=company_account, loyalty_points=points,
    )
    if points:
        take_points(folio, points, f'Paid on bill {folio.folio_number}', payment, user)
    _after_change(folio, user)
    return payment


def _locked_payment(payment):
    folio = lock_folio(payment.folio)
    payment.refresh_from_db()
    payment.folio = folio
    return folio


def refundable_amount(payment):
    """What is left of a payment that can still be given back."""
    if payment.status != Payment.Status.COMPLETED or payment.amount <= 0:
        return Decimal('0')
    back = sum((r.amount for r in payment.refunds.all() if r.status == Payment.Status.COMPLETED), Decimal('0'))
    return payment.amount + back


def refundable_received(payment):
    """The same in the currency the money was received in (None: the property's currency)."""
    if not payment.received_currency:
        return None
    if payment.status != Payment.Status.COMPLETED or payment.amount <= 0:
        return Decimal('0')
    back = sum((r.received_amount for r in payment.refunds.all() if r.status == Payment.Status.COMPLETED), Decimal('0'))
    return payment.received_amount + back


def _refund_of_second_currency(payment, received, left):
    """
    What giving ``received`` back is in the property's currency, at the payment's own
    rate. The last refund takes all that is left, so both sides end at zero together.
    """
    currency = payment.received_currency
    check_whole_units(received, currency)
    left_received = refundable_received(payment)
    if received > left_received:
        raise PaymentError(f'At most {format_money(left_received, currency)} of this payment can still be refunded.',
                           'REFUND_TOO_HIGH', field='amount', refundable=f'{left_received:.2f}')
    if received == left_received:
        return left
    base = property_currency(payment.folio.hotel)
    unit = unit_of(base)
    amount = min(convert(received, payment.exchange_rate, payment.exchange_rate_unit, base), left - unit)
    if amount <= 0:
        raise PaymentError('This is too small to refund on its own. Refund the whole payment.', 'INVALID_AMOUNT',
                           field='amount')
    return amount


@transaction.atomic
def void_payment(payment, *, reason, user=None):
    """Take back a payment (or refund) that was recorded by mistake."""
    reason = clean_reason(reason)
    folio = _locked_payment(payment)
    if payment.status == Payment.Status.VOIDED:
        raise PaymentError('This payment is already voided.', 'ALREADY_VOIDED', 409)
    if payment.status != Payment.Status.COMPLETED:
        raise PaymentError('Only a completed payment can be voided.', 'NOT_VOIDABLE')
    if payment.refunds.filter(status=Payment.Status.COMPLETED).exists():
        raise PaymentError('Money of this payment was already refunded. Void the refund first.', 'HAS_REFUNDS')
    if payment.loyalty_points:
        from .loyalty import give_back_points, take_points
        text = f'Payment {payment.payment_number} voided'
        if payment.loyalty_points > 0:
            give_back_points(folio, payment.loyalty_points, text, payment, user)
        else:   # a refund that was a mistake: the points are used again
            take_points(folio, -payment.loyalty_points, text, payment, user)
    payment.status = Payment.Status.VOIDED
    payment.voided_at = timezone.now()
    payment.voided_by = user
    payment.void_reason = reason
    payment.save()
    _after_change(folio, user)
    return payment


@transaction.atomic
def refund_payment(payment, *, amount, reason, method=None, reference='', user=None, key=None, currency=''):
    """
    Give money of a payment back. Returns the refund (a Payment with a negative amount).
    Never more than what is left of the payment. A payment received in the second
    currency is given back in that currency, at the rate it was taken at: ``currency``
    must then name it, so that nobody enters the amount in the wrong one.
    """
    folio = _locked_payment(payment)
    amount = to_cents(amount)
    method = method or payment.payment_method
    reference = (reference or '').strip()

    if payment.payment_method in Payment.NOT_MONEY:
        if method != payment.payment_method:
            raise PaymentError(f'A {method_label(payment.payment_method)} payment can only be given back the same '
                               'way: no money was received for it.', 'REFUND_METHOD')
        reference = reference or payment.reference
    elif method in Payment.NOT_MONEY:
        raise PaymentError('Choose how the money is given back (cash, card, bank or mobile money).',
                           'REFUND_METHOD')

    currency = (currency or '').strip().upper()
    mine = payment.received_currency or property_currency(folio.hotel)
    if currency != mine and (currency or payment.received_currency):
        raise PaymentError(f'This payment was received in {mine}. Enter the refund in {mine}.', 'REFUND_CURRENCY',
                           field='currency', currency=mine)
    received = {'received_currency': payment.received_currency,
                'received_amount' if payment.received_currency else 'amount': -amount}

    earlier = replay_of(Payment.objects.filter(folio=folio), key, payment_method=method, refund_of_id=payment.pk,
                        **received)
    if earlier:
        return earlier

    reason = clean_reason(reason)
    if payment.refund_of_id:
        raise PaymentError('This is a refund. Void it if it was a mistake.', 'NOT_REFUNDABLE')
    if payment.status != Payment.Status.COMPLETED:
        raise PaymentError('Only a completed payment can be refunded.', 'NOT_REFUNDABLE')
    if amount <= 0:
        raise PaymentError('The refund must be greater than zero.', 'INVALID_AMOUNT', field='amount')
    left = refundable_amount(payment)
    if payment.received_currency:
        amount = _refund_of_second_currency(payment, amount, left)
        received.update(exchange_rate=payment.exchange_rate, exchange_rate_unit=payment.exchange_rate_unit,
                        exchange_rate_text=payment.exchange_rate_text)
    received['amount'] = -amount
    if amount > left:
        raise PaymentError(f'At most {format_money(left, property_currency(payment.folio.hotel))} of this payment can still '
                           'be refunded.', 'REFUND_TOO_HIGH', field='amount', refundable=str(left))
    check_reference(method, reference)

    points = 0
    if payment.loyalty_points:
        # the same share of the points; the last refund gives back all that is left
        given = -sum(r.loyalty_points for r in payment.refunds.filter(status=Payment.Status.COMPLETED))
        points = int(payment.loyalty_points * (payment.amount - left + amount) / payment.amount) - given

    hold_shift(user)
    refund = Payment.objects.create(
        folio=folio, payment_method=method, reference=reference, refund_of=payment, **received,
        refund_reason=reason, received_by=user, idempotency_key=key or None,
        company_account=payment.company_account, loyalty_points=-points,
    )
    if points:
        from .loyalty import give_back_points
        give_back_points(folio, points, f'Payment {payment.payment_number} refunded', refund, user)
    _after_change(folio, user)
    return refund
