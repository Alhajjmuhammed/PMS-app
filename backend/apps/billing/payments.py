"""
Taking money on a folio: the one place where payments are made.

Every path (folio page, invoice, check-out screen, mobile app) goes through
``take_payment`` so the same checks apply everywhere. The folio row is locked while
a payment is checked and saved.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from .models import Folio, Invoice, Payment


class PaymentError(ValueError):
    """The payment cannot be recorded. ``code`` is for programs, the text for people."""

    def __init__(self, message, code='PAYMENT_REFUSED', status=400, **extra):
        super().__init__(message)
        self.code = code
        self.status = status
        self.extra = extra

    def body(self):
        return {'error': str(self), 'code': self.code, **self.extra}


def money(value):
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


def folio_property(folio):
    """The hotel a folio belongs to (a folio without a reservation: the guest's hotel)."""
    if folio.reservation_id:
        return folio.reservation.hotel
    return folio.guest.home_property if folio.guest_id else None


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
    for invoice in Invoice.objects.filter(folio_id=folio.pk).exclude(status=Invoice.Status.CANCELLED):
        if paid > 0 and paid >= invoice.total:
            status = Invoice.Status.PAID
        elif invoice.status == Invoice.Status.PAID:
            status = Invoice.Status.ISSUED   # a payment was taken back
        else:
            continue
        if status != invoice.status:
            invoice.status = status
            invoice.save(update_fields=['status'])


@transaction.atomic
def take_payment(folio, *, amount, method, reference='', card_last_four='', notes='', user=None, key=None):
    """
    Record a payment staff received. Returns the Payment.
    ``key``: idempotency key; a second call with it returns the first payment
    (``payment.replayed`` is True) and records nothing.
    Raises PaymentError (a ValueError) or FolioClosedError.
    """
    from .services import FolioClosedError

    amount = money(amount)
    reference = (reference or '').strip()
    lock_folio(folio)

    # Before any other check: the first try may have settled the bill or closed the folio.
    earlier = replay_of(Payment.objects.filter(folio=folio), key, amount=amount, payment_method=method,
                        reference=reference)
    if earlier:
        return earlier

    if folio.status != Folio.Status.OPEN:
        raise FolioClosedError(f'Cannot add payments to closed folio {folio.folio_number}')
    if amount <= 0:
        raise PaymentError('Payment amount must be greater than zero', 'INVALID_AMOUNT')
    check_reference(method, reference)

    payment = Payment.objects.create(
        folio=folio, payment_method=method, amount=amount, reference=reference,
        card_last_four=card_last_four or '', notes=notes or '', received_by=user,
        idempotency_key=key or None,
    )
    sync_invoices(folio)
    return payment
