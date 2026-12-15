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
from apps.core.money import money
from .models import ChargeCode, Folio, FolioCharge, Invoice, InvoiceCounter, Payment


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
        posted_by = None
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
            
        Returns:
            The created FolioCharge instance
            
        Raises:
            FolioClosedError: If the folio is closed
        """
        if folio.status == 'CLOSED':
            raise FolioClosedError(f"Cannot add charges to closed folio {folio.folio_number}")
        
        # Calculate amount
        amount = unit_price * quantity
        
        # Create the charge
        charge = FolioCharge.objects.create(
            folio=folio,
            charge_code=charge_code,
            description=description or charge_code.name,
            quantity=quantity,
            unit_price=unit_price,
            amount=amount,
            posted_by=posted_by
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
        if folio.status == 'CLOSED':
            raise FolioClosedError(f"Cannot add payments to closed folio {folio.folio_number}")
        
        if amount <= 0:
            raise ValueError("Payment amount must be greater than zero")
        
        # Create the payment
        payment = Payment.objects.create(
            folio=folio,
            payment_method=payment_method,
            amount=amount,
            reference=reference_number,
            card_last_four=card_last_four,
            received_by=received_by
        )
        
        # Keep folio totals in sync so callers see correct balance
        folio.recalculate_totals()
        
        return payment
    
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
            InsufficientBalanceError: If folio has outstanding balance
            FolioClosedError: If folio is already closed
        """
        if folio.status == 'CLOSED':
            raise FolioClosedError(f"Folio {folio.folio_number} is already closed")
        
        # Check if balance is positive (guest still owes money)
        if folio.balance > 0:
            raise InsufficientBalanceError(
                f"Cannot close folio {folio.folio_number} with outstanding balance {money(folio.balance, folio.hotel)}"
            )
        
        # Close the folio
        folio.status = 'CLOSED'
        folio.closed_at = timezone.now()
        folio.closed_by = closed_by
        folio.save()
        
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
        payments = folio.payments.all()
        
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
        received_by = None
    ):
        """
        Process a payment for an invoice.
        
        Args:
            invoice: The invoice to pay
            amount: Payment amount
            payment_method: Payment method
            reference_number: Optional reference number
            received_by: User receiving payment
            
        Returns:
            Tuple of (Payment, updated Invoice)
            
        Raises:
            ValueError: If amount is invalid
        """
        if amount <= 0:
            raise ValueError("Payment amount must be greater than zero")
        if invoice.folio.status != Folio.Status.OPEN:
            raise ValueError("Payments can only be added to an open folio")
        
        # Create payment record
        payment = Payment.objects.create(
            folio=invoice.folio,
            payment_method=payment_method,
            amount=amount,
            reference=reference_number,
            received_by=received_by
        )
        
        # Update invoice status
        invoice.folio.recalculate_totals()
        total_paid = invoice.folio.total_payments
        
        if total_paid >= invoice.total:
            invoice.status = 'PAID'
        elif invoice.status == 'DRAFT':
            invoice.status = 'ISSUED'
        
        invoice.save()
        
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
    """Post one night for one reservation room. Returns the charge, or None if already posted."""
    charge_code = charge_code or get_room_charge_code()
    if room_night_posted(folio, res_room, night, charge_code):
        return None
    return FolioCharge.objects.create(
        folio=folio,
        charge_code=charge_code,
        description=room_night_description(res_room, night),
        unit_price=res_room.rate_per_night or Decimal('0'),
        quantity=1,
        charge_date=night,
        reference=room_night_reference(res_room, night),
        posted_by=posted_by,
    )
