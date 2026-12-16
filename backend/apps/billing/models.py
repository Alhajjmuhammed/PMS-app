"""
Billing Models for Hotel PMS
"""

from decimal import Decimal

from django.db import models, transaction
from django.utils.translation import gettext_lazy as _
from django.utils import timezone
import uuid


class Folio(models.Model):
    """Guest folio/bill."""
    
    class FolioType(models.TextChoices):
        GUEST = 'GUEST', _('Guest Folio')
        MASTER = 'MASTER', _('Master Folio')
        GROUP = 'GROUP', _('Group Folio')
        COMPANY = 'COMPANY', _('Company Folio')
    
    class Status(models.TextChoices):
        OPEN = 'OPEN', _('Open')
        CLOSED = 'CLOSED', _('Closed')
        SETTLED = 'SETTLED', _('Settled')
    
    folio_number = models.CharField(_('folio number'), max_length=50, unique=True)
    folio_type = models.CharField(_('type'), max_length=20, choices=FolioType.choices, default=FolioType.GUEST)
    status = models.CharField(_('status'), max_length=20, choices=Status.choices, default=Status.OPEN)
    
    # Links
    reservation = models.OneToOneField('reservations.Reservation', on_delete=models.CASCADE, related_name='folio', null=True, blank=True)
    guest = models.ForeignKey('guests.Guest', on_delete=models.PROTECT, related_name='folios')
    company = models.ForeignKey('guests.Company', on_delete=models.SET_NULL, null=True, blank=True, related_name='folios')
    
    # Dates
    open_date = models.DateField(_('open date'), default=timezone.localdate)
    close_date = models.DateField(_('close date'), null=True, blank=True)
    
    # Amounts
    total_charges = models.DecimalField(_('total charges'), max_digits=12, decimal_places=2, default=0)
    total_payments = models.DecimalField(_('total payments'), max_digits=12, decimal_places=2, default=0)
    total_taxes = models.DecimalField(_('total taxes'), max_digits=12, decimal_places=2, default=0)
    
    # Billing
    billing_address = models.TextField(_('billing address'), blank=True)
    
    # Closure tracking
    closed_at = models.DateTimeField(_('closed at'), null=True, blank=True)
    closed_by = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='closed_folios'
    )

    notes = models.TextField(_('notes'), blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = _('folio')
        verbose_name_plural = _('folios')
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.folio_number} - {self.guest}"
    
    @property
    def hotel(self):
        """The hotel this folio belongs to (a folio without a booking: the guest's home property)."""
        if self.reservation_id:
            return self.reservation.hotel
        return self.guest.home_property if self.guest_id else None

    @property
    def balance(self):
        return self.total_charges + self.total_taxes - self.total_payments
    
    def recalculate_totals(self):
        """
        Work the totals out again from the charges and the completed payments
        (voided, failed and pending payments do not count). The folio row is locked
        so that two charges / payments saved at the same moment both count.
        """
        with transaction.atomic():
            # no_key: a new charge / payment row only needs the folio to keep existing
            list(Folio.objects.select_for_update(no_key=True).filter(pk=self.pk).values_list('pk', flat=True))
            charges = list(FolioCharge.objects.filter(folio_id=self.pk).values_list('amount', 'tax_amount'))
            payments = Payment.objects.filter(folio_id=self.pk, status=Payment.Status.COMPLETED)
            self.total_charges = sum((amount for amount, _tax in charges), Decimal('0'))
            self.total_taxes = sum((tax for _amount, tax in charges), Decimal('0'))
            self.total_payments = sum(payments.values_list('amount', flat=True), Decimal('0'))
            self.save(update_fields=['total_charges', 'total_taxes', 'total_payments', 'updated_at'])


# Category of the one charge code for what a connected restaurant charged to a room
# (apps/poslink). Not a choice in the lists: such a line is the restaurant's sale, so it is
# no revenue of the hotel, and the hotel's taxes and discounts do not touch it.
RESTAURANT_CATEGORY = 'RESTAURANT'


class ChargeCode(models.Model):
    """Charge codes for billing."""
    
    class ChargeCategory(models.TextChoices):
        ROOM = 'ROOM', _('Room Charge')
        FOOD = 'FOOD', _('Food & Beverage')
        MINIBAR = 'MINIBAR', _('Minibar')
        LAUNDRY = 'LAUNDRY', _('Laundry')
        TELEPHONE = 'TELEPHONE', _('Telephone')
        PARKING = 'PARKING', _('Parking')
        SPA = 'SPA', _('Spa & Wellness')
        OTHER = 'OTHER', _('Other')
    
    code = models.CharField(_('code'), max_length=20, unique=True)
    name = models.CharField(_('name'), max_length=100)
    category = models.CharField(_('category'), max_length=20, choices=ChargeCategory.choices)
    default_amount = models.DecimalField(_('default amount'), max_digits=10, decimal_places=2, default=0)
    is_taxable = models.BooleanField(_('taxable'), default=True)
    is_active = models.BooleanField(_('active'), default=True)
    
    class Meta:
        verbose_name = _('charge code')
        verbose_name_plural = _('charge codes')
        ordering = ['category', 'name']
    
    def __str__(self):
        return f"{self.code} - {self.name}"


class FolioCharge(models.Model):
    """Individual charges on a folio."""
    
    folio = models.ForeignKey(Folio, on_delete=models.CASCADE, related_name='charges')
    charge_code = models.ForeignKey(ChargeCode, on_delete=models.PROTECT)
    
    description = models.CharField(_('description'), max_length=200)
    quantity = models.DecimalField(_('quantity'), max_digits=8, decimal_places=2, default=1)
    # wide enough for shillings: a discount or the tax of a large bill is one line
    unit_price = models.DecimalField(_('unit price'), max_digits=14, decimal_places=2)
    amount = models.DecimalField(_('amount'), max_digits=14, decimal_places=2)
    tax_amount = models.DecimalField(_('tax amount'), max_digits=14, decimal_places=2, default=0)
    
    # What tax_amount consists of, as it was when it was charged; see taxes.py. []: not written down.
    tax_parts = models.JSONField(default=list, blank=True, editable=False)
    
    charge_date = models.DateField(_('charge date'), default=timezone.localdate)
    reference = models.CharField(_('reference'), max_length=100, blank=True)
    
    is_posted = models.BooleanField(_('posted'), default=True)
    posted_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True)
    posted_at = models.DateTimeField(auto_now_add=True)

    # Lines of a discount (negative amounts) and of its cancellation.
    discount = models.ForeignKey('billing.FolioDiscount', on_delete=models.RESTRICT, null=True, blank=True,
                                 related_name='lines', editable=False)

    # The opposite line of a charge that was posted by mistake; the mistake stays on the bill.
    void_of = models.OneToOneField('self', on_delete=models.RESTRICT, null=True, blank=True,
                                   related_name='voided_by_line', editable=False)
    void_reason = models.CharField(_('void reason'), max_length=255, blank=True, editable=False)

    # As on Payment: the same charge sent again after a dropped connection is posted once.
    idempotency_key = models.CharField(_('idempotency key'), max_length=64, null=True, blank=True, editable=False)
    
    class Meta:
        verbose_name = _('folio charge')
        verbose_name_plural = _('folio charges')
        ordering = ['-charge_date', '-posted_at']
        constraints = [
            models.UniqueConstraint(fields=['folio', 'idempotency_key'], name='uniq_charge_idempotency_key'),
        ]
    
    booked_room = None   # the ReservationRoom of a room night that is being posted

    def __str__(self):
        return f"{self.folio.folio_number} - {self.description}: {self.amount}"
    
    def save(self, *args, keep_tax_amount=False, **kwargs):
        """
        ``keep_tax_amount=True`` keeps the tax_amount set by the caller (e.g. a
        POS order whose tax was already worked out per item) instead of
        recomputing it from the property's TaxConfiguration.
        """
        self.amount = self.quantity * self.unit_price

        # Auto-compute tax from the property's TaxConfiguration when the
        # charge code is marked as taxable.  The category decides which
        # tax rows apply (room vs. services): see taxes.py.
        try:
            if not keep_tax_amount and self.charge_code_id and self.charge_code.is_taxable:
                prop = None
                if self.folio_id:
                    if self.folio.reservation_id:
                        prop = self.folio.reservation.hotel
                    if prop is None and self.folio.guest_id:
                        prop = getattr(self.folio.guest, 'home_property', None)
                if prop:
                    from .taxes import TaxTable, guests_of
                    table = TaxTable(prop, self.charge_code.category == 'ROOM')
                    keep = [p for p in self.tax_parts if 'persons' in p]
                    # a room night (services.post_room_night) knows which booked room it is for
                    guests = guests_of(self.booked_room) if table.per_person and self.booked_room and not keep else None
                    # half up, as in the quote (PricingService.room_tax)
                    self.tax_amount, parts = table.work_out(self.amount, guests, keep)
                    if prop.location or any('persons' in p for p in parts):
                        self.tax_parts = parts
        except Exception:
            pass  # Never crash a charge save over tax lookup

        super().save(*args, **kwargs)
        self.folio.recalculate_totals()


class FolioDiscount(models.Model):
    """
    A discount given on a folio: who gave it, when and why. The money is in its
    charge lines (FolioCharge.discount), so folio totals, invoices and revenue
    reports count it once, as less revenue. See apps/billing/adjustments.py.
    """

    class DiscountType(models.TextChoices):
        PERCENT = 'PERCENT', _('Percent')
        AMOUNT = 'AMOUNT', _('Amount')

    folio = models.ForeignKey(Folio, on_delete=models.CASCADE, related_name='discounts')
    discount_type = models.CharField(_('type'), max_length=10, choices=DiscountType.choices)
    value = models.DecimalField(_('value'), max_digits=12, decimal_places=2)
    amount = models.DecimalField(_('amount before tax'), max_digits=12, decimal_places=2)
    tax_amount = models.DecimalField(_('tax taken off'), max_digits=12, decimal_places=2, default=0)
    reason = models.CharField(_('reason'), max_length=255)
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(_('cancelled at'), null=True, blank=True)
    cancelled_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='+')
    cancel_reason = models.CharField(_('cancel reason'), max_length=255, blank=True)
    idempotency_key = models.CharField(_('idempotency key'), max_length=64, null=True, blank=True, editable=False)

    class Meta:
        verbose_name = _('folio discount')
        verbose_name_plural = _('folio discounts')
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['folio', 'idempotency_key'], name='uniq_discount_idempotency_key'),
        ]

    def __str__(self):
        return f"{self.folio_id}: -{self.amount}"


class CompanyAccount(models.Model):
    """
    A company that may pay this hotel later ("city ledger"). Bills put on the account
    are Payments with method CITY_LEDGER; what the company pays is a
    CompanySettlement. The balance is worked out from those (apps/billing/company_accounts.py).
    """
    property = models.ForeignKey('properties.Property', on_delete=models.CASCADE, related_name='company_accounts')
    company = models.ForeignKey('guests.Company', on_delete=models.PROTECT, related_name='accounts')
    credit_limit = models.DecimalField(_('credit limit'), max_digits=14, decimal_places=2, null=True, blank=True,
                                       help_text=_('The most the company may owe. Empty: no limit.'))
    is_active = models.BooleanField(_('active'), default=True)
    notes = models.TextField(_('notes'), blank=True)
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _('company account')
        verbose_name_plural = _('company accounts')
        ordering = ['company__name']
        constraints = [
            models.UniqueConstraint(fields=['property', 'company'], name='uniq_company_account'),
        ]

    def __str__(self):
        return f"{self.company} ({self.property_id})"


class ExchangeRate(models.Model):
    """
    The rate at which a hotel takes payments in a second currency: "1 unit_currency =
    rate of the other one". Entries are only added, never changed: the last one is in
    force and the ones before are the history. second_currency '' = switched off.
    See apps/billing/exchange.py.
    """
    property = models.ForeignKey('properties.Property', on_delete=models.CASCADE, related_name='exchange_rates')
    base_currency = models.CharField(_('property currency'), max_length=3)
    second_currency = models.CharField(_('second currency'), max_length=3, blank=True)
    unit_currency = models.CharField(_('currency of the 1'), max_length=3, blank=True)
    rate = models.DecimalField(_('rate'), max_digits=18, decimal_places=6, null=True, blank=True)
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _('exchange rate')
        verbose_name_plural = _('exchange rates')
        ordering = ['-id']
        constraints = [
            models.CheckConstraint(
                check=models.Q(second_currency='', rate__isnull=True)
                | (~models.Q(second_currency='') & models.Q(rate__gt=0)),
                name='exchange_rate_positive'),
        ]

    def __str__(self):
        if not self.second_currency:
            return 'off'
        from .exchange import rate_text
        other = self.second_currency if self.unit_currency == self.base_currency else self.base_currency
        return rate_text(self.rate, self.unit_currency, other)


class Payment(models.Model):
    """
    Payments on a folio. Take, void and refund them through apps/billing/payments.py.

    A refund is a payment of its own with a negative amount that points to the
    payment it gives back (refund_of); the first payment stays as it was. Only
    COMPLETED rows count.
    """
    
    class PaymentMethod(models.TextChoices):
        CASH = 'CASH', _('Cash')
        CREDIT_CARD = 'CREDIT_CARD', _('Credit Card')
        DEBIT_CARD = 'DEBIT_CARD', _('Debit Card')
        BANK_TRANSFER = 'BANK_TRANSFER', _('Bank Transfer')
        # Mobile money the guest sent and staff received: recorded with the transaction
        # reference. The system does not collect the money itself.
        M_PESA = 'M_PESA', _('M-Pesa')
        TIGO_PESA = 'TIGO_PESA', _('Mixx by Yas (Tigo Pesa)')
        AIRTEL_MONEY = 'AIRTEL_MONEY', _('Airtel Money')
        HALOPESA = 'HALOPESA', _('HaloPesa')
        CITY_LEDGER = 'CITY_LEDGER', _('City Ledger')
        VOUCHER = 'VOUCHER', _('Voucher')
        LOYALTY_POINTS = 'LOYALTY', _('Loyalty Points')
    
    class Status(models.TextChoices):
        PENDING = 'PENDING', _('Pending')
        COMPLETED = 'COMPLETED', _('Completed')
        FAILED = 'FAILED', _('Failed')
        REFUNDED = 'REFUNDED', _('Refunded')
        VOIDED = 'VOIDED', _('Voided')
    
    MOBILE_MONEY = ('M_PESA', 'TIGO_PESA', 'AIRTEL_MONEY', 'HALOPESA')
    # These must carry the transaction / voucher number.
    REFERENCE_REQUIRED = MOBILE_MONEY + ('VOUCHER',)
    # These settle the bill without money coming in: not part of cash / money received figures.
    NOT_MONEY = ('CITY_LEDGER', 'VOUCHER', 'LOYALTY')

    payment_number = models.CharField(_('payment number'), max_length=50, unique=True)
    folio = models.ForeignKey(Folio, on_delete=models.CASCADE, related_name='payments')
    
    payment_method = models.CharField(_('method'), max_length=20, choices=PaymentMethod.choices)
    amount = models.DecimalField(_('amount'), max_digits=12, decimal_places=2)
    status = models.CharField(_('status'), max_length=20, choices=Status.choices, default=Status.COMPLETED)
    
    # Card details (for reference)
    card_type = models.CharField(_('card type'), max_length=50, blank=True)
    card_last_four = models.CharField(_('card last 4'), max_length=4, blank=True)
    authorization_code = models.CharField(_('auth code'), max_length=50, blank=True)
    
    reference = models.CharField(_('reference'), max_length=100, blank=True)
    notes = models.TextField(_('notes'), blank=True)
    
    payment_date = models.DateTimeField(_('payment date'), default=timezone.now)
    received_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True)

    # Made by the app for one payment and sent again when it retries after a dropped
    # connection, so that the payment is recorded once. Empty for older apps.
    idempotency_key = models.CharField(_('idempotency key'), max_length=64, null=True, blank=True, editable=False)

    # CITY_LEDGER: the company account that owes the amount. LOYALTY: the points taken
    # from the guest (negative on a refund: points given back).
    company_account = models.ForeignKey('billing.CompanyAccount', on_delete=models.RESTRICT, null=True, blank=True,
                                        related_name='bills')
    loyalty_points = models.IntegerField(_('loyalty points used'), default=0)

    # Received in the hotel's second currency: what was handed over and the rate used
    # ("1 exchange_rate_unit = exchange_rate"). ``amount`` is always in the property's
    # currency. Empty for a payment in the property's currency.
    received_currency = models.CharField(_('received currency'), max_length=3, blank=True, default='')
    received_amount = models.DecimalField(_('received amount'), max_digits=14, decimal_places=2, null=True, blank=True)
    exchange_rate = models.DecimalField(_('exchange rate'), max_digits=18, decimal_places=6, null=True, blank=True)
    exchange_rate_unit = models.CharField(_('currency of the 1'), max_length=3, blank=True, default='')
    exchange_rate_text = models.CharField(_('exchange rate text'), max_length=60, blank=True, default='')

    refund_of = models.ForeignKey('self', on_delete=models.RESTRICT, null=True, blank=True, related_name='refunds')
    refund_reason = models.CharField(_('refund reason'), max_length=255, blank=True)
    voided_at = models.DateTimeField(_('voided at'), null=True, blank=True)
    voided_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name='+')
    void_reason = models.CharField(_('void reason'), max_length=255, blank=True)
    
    class Meta:
        verbose_name = _('payment')
        verbose_name_plural = _('payments')
        ordering = ['-payment_date']
        constraints = [
            models.UniqueConstraint(fields=['folio', 'idempotency_key'], name='uniq_payment_idempotency_key'),
            models.CheckConstraint(
                check=models.Q(received_currency='', received_amount__isnull=True, exchange_rate__isnull=True)
                | (~models.Q(received_currency='') & models.Q(received_amount__isnull=False, exchange_rate__gt=0)),
                name='payment_received_complete'),
        ]
    
    def __str__(self):
        return f"{self.payment_number} - {self.amount}"
    
    def save(self, *args, **kwargs):
        if not self.payment_number:
            self.payment_number = f"PAY-{uuid.uuid4().hex[:8].upper()}"
        super().save(*args, **kwargs)
        self.folio.recalculate_totals()


class CompanySettlement(models.Model):
    """Money a company paid for what it owes on its account."""
    account = models.ForeignKey(CompanyAccount, on_delete=models.CASCADE, related_name='settlements')
    amount = models.DecimalField(_('amount'), max_digits=12, decimal_places=2)
    payment_method = models.CharField(_('method'), max_length=20, choices=Payment.PaymentMethod.choices)
    reference = models.CharField(_('reference'), max_length=100, blank=True)
    notes = models.CharField(_('notes'), max_length=500, blank=True)
    status = models.CharField(_('status'), max_length=20, choices=Payment.Status.choices,
                              default=Payment.Status.COMPLETED)
    payment_date = models.DateTimeField(_('payment date'), default=timezone.now)
    received_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    voided_at = models.DateTimeField(_('voided at'), null=True, blank=True)
    voided_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name='+')
    void_reason = models.CharField(_('void reason'), max_length=255, blank=True)
    idempotency_key = models.CharField(_('idempotency key'), max_length=64, null=True, blank=True, editable=False)

    class Meta:
        verbose_name = _('company settlement')
        verbose_name_plural = _('company settlements')
        ordering = ['-payment_date', '-id']
        constraints = [
            models.UniqueConstraint(fields=['account', 'idempotency_key'], name='uniq_settlement_idempotency_key'),
        ]

    def __str__(self):
        return f"{self.account}: {self.amount}"


class Invoice(models.Model):
    """Invoice generation."""
    
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', _('Draft')
        ISSUED = 'ISSUED', _('Issued')
        PAID = 'PAID', _('Paid')
        CANCELLED = 'CANCELLED', _('Cancelled')
    
    invoice_number = models.CharField(_('invoice number'), max_length=50, unique=True)
    folio = models.ForeignKey(Folio, on_delete=models.CASCADE, related_name='invoices')
    
    status = models.CharField(_('status'), max_length=20, choices=Status.choices, default=Status.DRAFT)
    invoice_date = models.DateField(_('invoice date'), default=timezone.localdate)
    due_date = models.DateField(_('due date'), null=True, blank=True)
    
    # Amounts
    subtotal = models.DecimalField(_('subtotal'), max_digits=12, decimal_places=2, default=0)
    tax_amount = models.DecimalField(_('tax amount'), max_digits=14, decimal_places=2, default=0)
    total = models.DecimalField(_('total'), max_digits=12, decimal_places=2, default=0)
    
    # Billing info
    bill_to_name = models.CharField(_('bill to name'), max_length=200)
    bill_to_address = models.TextField(_('bill to address'), blank=True)
    
    notes = models.TextField(_('notes'), blank=True)
    # Where the hotel was when the invoice was made (apps/properties/places.py): its names stay.
    place = models.CharField(max_length=10, blank=True, default='', editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name = _('invoice')
        verbose_name_plural = _('invoices')
        ordering = ['-invoice_date']
    
    def save(self, *args, **kwargs):
        if self._state.adding and self.folio_id:
            self.place = getattr(self.folio.hotel, 'location', '')
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.invoice_number}"


class InvoiceCounter(models.Model):
    """The last invoice number given out per property (services.next_invoice_number)."""

    property = models.OneToOneField('properties.Property', on_delete=models.CASCADE, related_name='invoice_counter')
    last_number = models.PositiveIntegerField(_('last number'), default=0)

    def __str__(self):
        return f'{self.property}: {self.last_number}'


class CashierShift(models.Model):
    """Cashier shift tracking."""
    
    user = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='cashier_shifts')
    property = models.ForeignKey('properties.Property', on_delete=models.CASCADE)
    
    shift_start = models.DateTimeField(_('shift start'))
    shift_end = models.DateTimeField(_('shift end'), null=True, blank=True)
    
    opening_balance = models.DecimalField(_('opening balance'), max_digits=12, decimal_places=2, default=0)
    closing_balance = models.DecimalField(_('closing balance'), max_digits=12, decimal_places=2, null=True, blank=True)
    
    total_cash_received = models.DecimalField(_('cash received'), max_digits=12, decimal_places=2, default=0)
    total_card_received = models.DecimalField(_('card received'), max_digits=12, decimal_places=2, default=0)
    total_mobile_received = models.DecimalField(_('mobile money received'), max_digits=12, decimal_places=2,
                                                default=0)
    
    # The totals above are in the property's currency and include what was received in
    # another one. That money itself, as counted: {"TZS": {"opening", "cash", "card",
    # "mobile", "cash_base", "card_base", "mobile_base", "closing", "variance"}}.
    other_currencies = models.JSONField(_('other currencies'), default=dict, blank=True)

    is_balanced = models.BooleanField(_('balanced'), null=True)
    variance = models.DecimalField(_('variance'), max_digits=14, decimal_places=2, default=0)
    
    notes = models.TextField(_('notes'), blank=True)
    
    class Meta:
        verbose_name = _('cashier shift')
        verbose_name_plural = _('cashier shifts')
        ordering = ['-shift_start']
    
    def expected_cash(self):
        """What the drawer must hold in the property's currency (cash in others is counted apart)."""
        others = sum((Decimal(d.get('cash_base', '0')) for d in self.other_currencies.values()), Decimal('0'))
        return self.opening_balance + self.total_cash_received - others

    def __str__(self):
        return f"{self.user} - {self.shift_start.date()}"


from .fiscal_models import FiscalReceipt, FiscalReceiptChange  # noqa: E402,F401
