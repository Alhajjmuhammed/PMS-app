"""
Billing Business Logic Services

This module contains the core business logic for billing operations.
Separating business logic from views improves testability and maintainability.
"""

import uuid
from decimal import Decimal
from typing import Dict, Any, Optional
from django.utils import timezone
from django.db import transaction
from django.db.models import F
from apps.core.money import money, property_currency
from .models import ChargeCode, Folio, FolioCharge, Invoice, InvoiceCounter, Payment


# What the totals of a folio can hold
MAX_BILL = Decimal('9999999999.99')


class BillingServiceError(Exception):
    """Base exception for billing service errors."""


class FolioClosedError(BillingServiceError):
    """Raised when attempting to modify a closed folio."""


class InsufficientBalanceError(BillingServiceError):
    """Raised when folio has outstanding balance."""


class BillingService:
    """Service class for billing operations."""
    
    @staticmethod
    @transaction.atomic
    def add_charge_to_folio(
        folio: Folio,
        charge_code: ChargeCode,
        unit_price: Decimal,
        quantity: int = 1,
        description: Optional[str] = None,
        posted_by = None,
        key: Optional[str] = None
    ) -> FolioCharge:
        """
        Add a charge to a folio.
        
        Args:
            folio: The folio to add the charge to
            charge_code: The charge code to use
            unit_price: Price per unit
            quantity: Number of units (default: 1)
            description: Optional description (defaults to charge_code name)
            posted_by: User posting the charge
            key: Idempotency key of the app; a retry returns the first charge
            
        Returns:
            The created FolioCharge instance
            
        Raises:
            FolioClosedError: If the folio is closed
            PaymentError: The bill would become too large, or the key was used for something else
        """
        from .payments import PaymentError, lock_folio, replay_of
        lock_folio(folio)
        earlier = replay_of(FolioCharge.objects.filter(folio=folio), key, charge_code_id=charge_code.pk,
                            unit_price=unit_price, quantity=quantity)
        if earlier:
            return earlier
        if folio.status == 'CLOSED':
            raise FolioClosedError(f"Cannot add charges to closed folio {folio.folio_number}")
        
        # Calculate amount
        amount = unit_price * quantity
        if folio.total_charges + folio.total_taxes + amount * 2 > MAX_BILL:
            raise PaymentError('This amount is too large.', 'INVALID_AMOUNT', field='unit_price')
        
        # Create the charge
        charge = FolioCharge.objects.create(
            folio=folio,
            charge_code=charge_code,
            description=description or charge_code.name,
            quantity=quantity,
            unit_price=unit_price,
            amount=amount,
            posted_by=posted_by,
            idempotency_key=key or None
        )
        
        # Keep folio totals in sync so callers see correct values
        folio.recalculate_totals()
        
        return charge
    
    @staticmethod
    @transaction.atomic
    def add_payment_to_folio(
        folio: Folio,
        amount: Decimal,
        payment_method: str,
        reference_number: str = '',
        card_last_four: str = '',
        received_by = None
    ) -> Payment:
        """
        Add a payment to a folio.
        
        Args:
            folio: The folio to add payment to
            amount: Payment amount
            payment_method: Payment method (CASH, CREDIT_CARD, etc.)
            reference_number: Optional reference/transaction number
            card_last_four: Last 4 digits of card (if card payment)
            received_by: User receiving the payment
            
        Returns:
            The created Payment instance
            
        Raises:
            FolioClosedError: If the folio is closed
            ValueError: If amount is invalid
        """
        from .payments import take_payment
        return take_payment(folio, amount=amount, method=payment_method, reference=reference_number,
                            card_last_four=card_last_four, user=received_by)
    
    @staticmethod
    @transaction.atomic
    def close_folio(folio: Folio, closed_by = None) -> Folio:
        """
        Close a folio.
        
        Args:
            folio: The folio to close
            closed_by: User closing the folio
            
        Returns:
            The updated Folio instance
            
        Raises:
            InsufficientBalanceError: If money is open on either side
            FolioClosedError: If folio is already closed
        """
        from .exchange import folio_due
        from .payments import lock_folio, mark_closed
        lock_folio(folio)
        if folio.status == 'CLOSED':
            raise FolioClosedError(f"Folio {folio.folio_number} is already closed")
        
        due = folio_due(folio)   # a leftover too small to pay does not keep the folio open
        if due > 0:
            raise InsufficientBalanceError(
                f"Cannot close folio {folio.folio_number} with outstanding balance {money(due, folio.hotel)}"
            )
        if due < 0:
            raise InsufficientBalanceError(
                f"The hotel owes the guest {money(-due, folio.hotel)} on folio {folio.folio_number}. "
                "Refund it before closing the folio."
            )
        
        mark_closed(folio, closed_by)
        
        return folio
    
    @staticmethod
    def calculate_folio_totals(folio: Folio) -> Dict[str, Decimal]:
        """
        Calculate folio totals without saving.
        
        Args:
            folio: The folio to calculate totals for
            
        Returns:
            Dictionary with total_charges, total_payments, total_taxes, and balance
        """
        charges = folio.charges.all()
        payments = folio.payments.filter(status=Payment.Status.COMPLETED)
        
        total_charges = sum((charge.amount for charge in charges), Decimal('0'))
        total_payments = sum((payment.amount for payment in payments), Decimal('0'))
        total_taxes = Decimal('0')  # Implement tax calculation logic as needed
        balance = total_charges + total_taxes - total_payments
        
        return {
            'total_charges': total_charges,
            'total_payments': total_payments,
            'total_taxes': total_taxes,
            'balance': balance
        }
    
    @staticmethod
    def get_folio_summary(folio: Folio) -> Dict[str, Any]:
        """
        Get a complete summary of a folio.
        
        Args:
            folio: The folio to summarize
            
        Returns:
            Dictionary with folio details, charges, payments, and totals
        """
        charges = list(folio.charges.select_related('charge_code').all())
        payments = list(folio.payments.all())
        
        return {
            'folio_number': folio.folio_number,
            'status': folio.status,
            'guest': {
                'name': f"{folio.guest.first_name} {folio.guest.last_name}",
                'email': folio.guest.email
            } if folio.guest else None,
            'charges': [
                {
                    'date': charge.charge_date,
                    'description': charge.description,
                    'quantity': charge.quantity,
                    'unit_price': charge.unit_price,
                    'amount': charge.amount
                }
                for charge in charges
            ],
            'payments': [
                {
                    'date': payment.payment_date,
                    'method': payment.payment_method,
                    'amount': payment.amount,
                    'reference': payment.reference
                }
                for payment in payments
            ],
            'totals': {
                'charges': folio.total_charges,
                'payments': folio.total_payments,
                'taxes': folio.total_taxes,
                'balance': folio.balance
            }
        }


def next_invoice_number(hotel):
    """
    The hotel's next invoice number: INV-<hotel code>-000001, 000002, ...

    The counter row stays locked until the surrounding transaction ends, so two
    invoices never get the same number and a failed one leaves no gap. Invoices made
    before this (random numbers) keep theirs.
    """
    if hotel is None:
        return f'INV-{uuid.uuid4().hex[:8].upper()}'
    with transaction.atomic():
        InvoiceCounter.objects.get_or_create(property=hotel)
        counter = InvoiceCounter.objects.filter(property=hotel)
        while True:
            counter.update(last_number=F('last_number') + 1)
            number = f"INV-{hotel.code}-{counter.values_list('last_number', flat=True).get():06d}"
            if not Invoice.objects.filter(invoice_number=number).exists():
                return number


class InvoiceService:
    """Service class for invoice operations."""
    
    @staticmethod
    @transaction.atomic
    def process_invoice_payment(
        invoice,
        amount: Decimal,
        payment_method: str,
        reference_number: str = '',
        received_by = None,
        key: Optional[str] = None,
        company_account=None,
        currency: str = '',
        rate_id: Optional[int] = None
    ):
        """
        Process a payment for an invoice.
        
        Args:
            invoice: The invoice to pay
            amount: Payment amount
            payment_method: Payment method
            reference_number: Optional reference number
            received_by: User receiving payment
            key: Idempotency key of the app; a retry returns the first payment
            company_account: The CompanyAccount that owes a CITY_LEDGER payment
            currency, rate_id: for an amount in the hotel's second currency (take_payment)
            
        Returns:
            Tuple of (Payment, updated Invoice)
            
        Raises:
            ValueError: If amount is invalid
        """
        from .payments import take_payment
        payment = take_payment(invoice.folio, amount=amount, method=payment_method,
                               reference=reference_number, user=received_by, key=key,
                               company_account=company_account, currency=currency, rate_id=rate_id)
        invoice.refresh_from_db(fields=['status'])
        if invoice.status == Invoice.Status.DRAFT and payment.status == Payment.Status.COMPLETED:
            invoice.status = Invoice.Status.ISSUED
            invoice.save(update_fields=['status'])
        
        return payment, invoice


# Convenience functions for backward compatibility and simpler imports
def add_charge_to_folio(*args, **kwargs):
    """Convenience function - delegates to BillingService."""
    return BillingService.add_charge_to_folio(*args, **kwargs)


def add_payment_to_folio(*args, **kwargs):
    """Convenience function - delegates to BillingService."""
    return BillingService.add_payment_to_folio(*args, **kwargs)


def close_folio(*args, **kwargs):
    """Convenience function - delegates to BillingService."""
    return BillingService.close_folio(*args, **kwargs)


def process_invoice_payment(*args, **kwargs):
    """Convenience function - delegates to InvoiceService."""
    return InvoiceService.process_invoice_payment(*args, **kwargs)


# ---------------------------------------------------------------------------
# Nightly room charges
# ---------------------------------------------------------------------------
# Each night of each booked room is posted once. The charge carries a
# reference marker "ROOMNIGHT:<reservation_room_id>:<date>" so the check-in
# posting, the automatic night audit and the manual night audit all agree on
# what has already been charged - per room, not per folio, and without other
# ROOM-coded charges (upgrades, manual adjustments) hiding a night.

ROOM_NIGHT_REF_PREFIX = 'ROOMNIGHT'


def room_night_reference(res_room, night):
    return f'{ROOM_NIGHT_REF_PREFIX}:{res_room.pk}:{night.isoformat()}'


def room_night_description(res_room, night):
    if res_room.room_id:
        label = res_room.room.room_number
    elif res_room.room_type_id:
        label = res_room.room_type.name
    else:
        label = 'Room'
    return f'Room rate for {night} - Room {label}'


def get_room_charge_code():
    charge_code, _ = ChargeCode.objects.get_or_create(
        code='ROOM',
        defaults={
            'name': 'Room Rate',
            'category': 'ROOM',
            'default_amount': Decimal('0'),
        },
    )
    return charge_code


def room_night_posted(folio, res_room, night, charge_code=None):
    """
    True if this room's charge for ``night`` is already on the folio. Charges
    posted before the reference marker existed are recognised by their exact
    standard description (and an empty reference).
    """
    from django.db.models import Q

    charge_code = charge_code or get_room_charge_code()
    return FolioCharge.objects.filter(
        folio=folio, charge_code=charge_code, charge_date=night,
    ).filter(
        Q(reference=room_night_reference(res_room, night))
        | Q(reference='', description=room_night_description(res_room, night))
    ).exists()


def post_room_night(folio, res_room, night, posted_by=None, charge_code=None):
    """
    Post one night for one reservation room. Returns the charge, or None if already posted.
    The folio is locked first: the night audit and a check-out may want to post the same night.
    """
    from apps.reservations.pricing import night_rate

    charge_code = charge_code or get_room_charge_code()
    with transaction.atomic():
        list(Folio.objects.select_for_update(no_key=True).filter(pk=folio.pk).values_list('pk', flat=True))
        if room_night_posted(folio, res_room, night, charge_code):
            return None
        charge = FolioCharge(
            folio=folio,
            charge_code=charge_code,
            description=room_night_description(res_room, night),
            unit_price=night_rate(res_room, night),
            quantity=1,
            charge_date=night,
            reference=room_night_reference(res_room, night),
            posted_by=posted_by,
        )
        charge.booked_room = res_room
        charge.save()
        return charge


def in_house_on(prop, day):
    """
    Bookings whose guest is in the house and was there in the night of ``day``: guests who
    stay longer than booked too, and somebody who came a day early; not (when the audit of
    an earlier day is made up) a guest who arrived only later.
    """
    from django.db.models import Q

    from apps.reservations.models import Reservation
    from .reporting import day_bounds
    return Reservation.objects.filter(
        Q(check_in__isnull=True, check_in_date__lte=day)
        | Q(check_in__check_in_time__lt=day_bounds(prop, day, day)[1]),
        hotel=prop, status=Reservation.Status.CHECKED_IN)


def post_audit_night(reservation, night, posted_by=None, charge_code=None):
    """
    The night audit's room charges of one booking; returns how many were posted. Looks
    again behind the folio's lock: the guest may be checking out at this moment. A closed
    folio is left alone (check-out charges the missing nights and opens it again).
    """
    from apps.reservations.models import Reservation

    with transaction.atomic():
        folio = Folio.objects.select_for_update(no_key=True).filter(reservation_id=reservation.pk).first()
        if (folio is None or folio.status == Folio.Status.CLOSED
                or not Reservation.objects.filter(pk=reservation.pk, status='CHECKED_IN').exists()):
            return 0
        return sum(post_room_night(folio, line, night, posted_by=posted_by, charge_code=charge_code) is not None
                   for line in reservation.rooms.all())


def post_no_show(folio, reservation, percent, day, posted_by=None):
    """
    Charge ``percent`` of the booking's room price to its (locked) folio. Once for a
    booking: one that was put back and is missed again is not charged twice, unless the
    first charge was voided.
    """
    from .exchange import round_to_unit
    amount = round_to_unit(reservation.total_amount * percent / 100, property_currency(reservation.hotel))
    reference = f'NOSHOW:{reservation.pk}'
    if amount <= 0 or FolioCharge.objects.filter(folio=folio, reference=reference, voided_by_line=None).exists():
        return None
    code, _ = ChargeCode.objects.get_or_create(code='NOSHOW', defaults={'name': 'No-Show Charge', 'category': 'OTHER'})
    return FolioCharge.objects.create(
        folio=folio, charge_code=code, description=f'No-show penalty for {reservation.confirmation_number}',
        unit_price=amount, quantity=1, charge_date=day, reference=reference, posted_by=posted_by)
