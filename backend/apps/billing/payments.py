"""
Taking money on a folio: the one place where payments are made.

Every path (folio page, invoice, check-out screen, mobile app) goes through
``take_payment`` so the same checks apply everywhere. The folio row is locked while
a payment is checked and saved.
"""
from decimal import Decimal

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
def take_payment(folio, *, amount, method, reference='', card_last_four='', notes='', user=None):
    """
    Record a payment staff received. Returns the Payment.
    Raises PaymentError (a ValueError) or FolioClosedError.
    """
    from .services import FolioClosedError

    amount = Decimal(amount)
    reference = (reference or '').strip()
    lock_folio(folio)

    if folio.status != Folio.Status.OPEN:
        raise FolioClosedError(f'Cannot add payments to closed folio {folio.folio_number}')
    if amount <= 0:
        raise PaymentError('Payment amount must be greater than zero', 'INVALID_AMOUNT')
    check_reference(method, reference)

    payment = Payment.objects.create(
        folio=folio, payment_method=method, amount=amount, reference=reference,
        card_last_four=card_last_four or '', notes=notes or '', received_by=user,
    )
    sync_invoices(folio)
    return payment
