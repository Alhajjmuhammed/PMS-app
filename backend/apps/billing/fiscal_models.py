"""
Fiscal receipts (TRA on the mainland, ZRA in Zanzibar), recorded by hand.

This system does not talk to the TRA or to the ZRA's VFMS. Staff issue the fiscal receipt on
the hotel's EFD machine, VFD app or VFMS and write its number, verification code, date and time here, so it
can be printed on the invoice and paid folios without one can be found.
"""
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _


class FiscalReceipt(models.Model):
    """One receipt issued outside this system for a folio."""

    # The details somebody types over from the receipt (and may have to correct).
    DETAILS = ('receipt_number', 'verification_code', 'receipt_date', 'receipt_time', 'verification_url')

    property = models.ForeignKey('properties.Property', on_delete=models.CASCADE, related_name='fiscal_receipts')
    folio = models.ForeignKey('billing.Folio', on_delete=models.CASCADE, related_name='fiscal_receipts')
    receipt_number = models.CharField(_('receipt number'), max_length=50)
    verification_code = models.CharField(_('verification code'), max_length=50)
    # Date and time as printed on the receipt (the hotel's clock, no conversion).
    receipt_date = models.DateField(_('receipt date'))
    receipt_time = models.TimeField(_('receipt time'))
    verification_url = models.URLField(_('verification link'), max_length=300, blank=True)
    # Where the hotel was then (apps/properties/places.py): the receipt keeps its name.
    place = models.CharField(max_length=10, blank=True, default='', editable=False)
    recorded_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    recorded_at = models.DateTimeField(auto_now_add=True)
    # Recorded by mistake: not printed or counted any more, but kept with its history.
    is_removed = models.BooleanField(_('removed'), default=False)

    class Meta:
        verbose_name = _('fiscal receipt')
        verbose_name_plural = _('fiscal receipts')
        ordering = ['receipt_date', 'receipt_time', 'id']
        constraints = [
            models.UniqueConstraint(fields=['property', 'receipt_number', 'verification_code'],
                                    condition=Q(is_removed=False), name='fiscal_receipt_once_per_property'),
        ]

    def __str__(self):
        return f'{self.receipt_number} / {self.verification_code}'

    def details(self):
        return {f: str(getattr(self, f) or '') for f in self.DETAILS}


class FiscalReceiptChange(models.Model):
    """History of a fiscal receipt: who recorded, corrected or removed it. Never changed."""

    class Action(models.TextChoices):
        RECORDED = 'RECORDED', _('Recorded')
        CORRECTED = 'CORRECTED', _('Corrected')
        REMOVED = 'REMOVED', _('Removed')

    receipt = models.ForeignKey(FiscalReceipt, on_delete=models.CASCADE, related_name='changes')
    action = models.CharField(max_length=10, choices=Action.choices)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    reason = models.CharField(max_length=300, blank=True)
    by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    by_name = models.CharField(max_length=200, blank=True)   # stays when the account is deleted
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
