"""
The connection with a separate restaurant POS ("charge to room").

Nothing here does anything until the system admin gives the hotel the plan "all in one",
a POS is connected with a one-time code, and the hotel switches charging to rooms on.
The rules are in services.py, the wire format in signing.py, client.py and
api/v1/poslink/signed_views.py.
"""
import builtins
import secrets
import uuid

from django.db import models


def new_link_id():
    return uuid.uuid4().hex


def new_key():
    return secrets.token_urlsafe(32)


class LinkSettings(models.Model):
    """What the hotel itself decides about charges from the restaurant. No row: all off."""

    class ReceiptBy(models.TextChoices):
        RESTAURANT = 'restaurant', 'Restaurant'
        HOTEL = 'hotel', 'Hotel'

    property = models.OneToOneField('properties.Property', on_delete=models.CASCADE, related_name='pos_link_settings')
    enabled = models.BooleanField(default=False)
    stay_limit = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)   # empty: no limit
    receipt_by = models.CharField(max_length=10, choices=ReceiptBy.choices, default=ReceiptBy.RESTAURANT)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.property_id}: {"on" if self.enabled else "off"}'


class PosLink(models.Model):
    """
    One restaurant POS of a hotel. The keys sign every call in both directions; they are
    needed in clear for that and are never logged or shown (the one-time code excepted).

      pending_key   made for a code that was not used yet; works for connect/ only
      key           in use since connected_at
      old_key       replaced by a newer code: still settles open charges until old_key_until
    """
    property = models.ForeignKey('properties.Property', on_delete=models.CASCADE, related_name='pos_links')
    link_id = models.CharField(max_length=32, unique=True, default=new_link_id, editable=False)
    pending_key = models.CharField(max_length=64, blank=True, default='', editable=False)
    pending_until = models.DateTimeField(null=True, blank=True)
    key = models.CharField(max_length=64, blank=True, default='', editable=False)
    repeat_until = models.DateTimeField(null=True, blank=True)   # the POS may repeat connect/ (answer lost)
    old_key = models.CharField(max_length=64, blank=True, default='', editable=False)
    old_key_until = models.DateTimeField(null=True, blank=True)

    base_url = models.CharField(max_length=300, blank=True, default='')
    name = models.CharField(max_length=120, blank=True, default='')
    currency = models.CharField(max_length=3, blank=True, default='')
    timezone = models.CharField(max_length=50, blank=True, default='')

    connected_at = models.DateTimeField(null=True, blank=True)
    disconnected_at = models.DateTimeField(null=True, blank=True)
    last_call_at = models.DateTimeField(null=True, blank=True)   # the POS called us
    # What the POS last learned about our side: 'on', or why it is off (services.why_off). Empty: nothing yet.
    told_state = models.CharField(max_length=20, blank=True, default='', editable=False)
    tell_at = models.DateTimeField(null=True, blank=True, editable=False)   # not told again before this time
    tell_tries = models.PositiveSmallIntegerField(default=0, editable=False)
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return self.name or f'Restaurant {self.pk}'

    @builtins.property   # the field of this name hides it here
    def is_connected(self):
        return bool(self.key and self.connected_at and not self.disconnected_at)


class StaySettings(models.Model):
    """What was agreed with one guest. No row: the hotel's settings."""
    check_in = models.OneToOneField('frontdesk.CheckIn', on_delete=models.CASCADE, related_name='pos_link_settings')
    no_charges = models.BooleanField(default=False)
    limit = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)   # empty: the hotel's
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.check_in_id}'


def new_token():
    return secrets.token_urlsafe(24)


class LinkedStay(models.Model):
    """The name one POS has for one stay: it cannot be guessed and means nothing to another POS."""
    link = models.ForeignKey(PosLink, on_delete=models.CASCADE, related_name='stays')
    check_in = models.ForeignKey('frontdesk.CheckIn', on_delete=models.CASCADE, related_name='pos_stays')
    token = models.CharField(max_length=40, unique=True, default=new_token, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    # Telling the POS that the guest has left (best effort, tried again for a day).
    ended_at = models.DateTimeField(null=True, blank=True)
    told_at = models.DateTimeField(null=True, blank=True)
    tries = models.PositiveSmallIntegerField(default=0)
    next_try_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['link', 'check_in'], name='uniq_pos_link_stay')]

    def __str__(self):
        return f'{self.link_id}/{self.check_in_id}'


class RoomCharge(models.Model):
    """
    One charge the POS sent, known by the key the POS made for it. The money is in the
    folio lines; this row keeps what they came from and the answer that was given, so the
    same key always gets the same answer.

    BURNED: the POS took back a charge that never arrived. The key is used up, so a late
    copy of the charge cannot be posted.
    """
    class State(models.TextChoices):
        POSTED = 'posted', 'On the bill'
        REVERSED = 'reversed', 'Taken back'
        BURNED = 'burned', 'Never arrived'

    link = models.ForeignKey(PosLink, on_delete=models.CASCADE, related_name='charges')
    key = models.CharField(max_length=64)
    state = models.CharField(max_length=10, choices=State.choices, default=State.POSTED)
    sent = models.JSONField(default=dict)      # what was compared when the key comes again
    answer = models.JSONField(default=dict)

    check_in = models.ForeignKey('frontdesk.CheckIn', on_delete=models.SET_NULL, null=True, related_name='pos_charges')
    folio = models.ForeignKey('billing.Folio', on_delete=models.SET_NULL, null=True, related_name='pos_charges')
    # RESTRICT: a line on the bill cannot be deleted behind the restaurant's back (Django admin)
    folio_charge = models.OneToOneField('billing.FolioCharge', on_delete=models.RESTRICT, null=True,
                                        related_name='pos_charge')
    reversal = models.OneToOneField('billing.FolioCharge', on_delete=models.RESTRICT, null=True,
                                    related_name='pos_reversal')
    room = models.CharField(max_length=20, blank=True, default='')
    guest = models.CharField(max_length=120, blank=True, default='')

    amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)      # as the POS sent it
    net = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, blank=True, default='')
    amount_posted = models.DecimalField(max_digits=12, decimal_places=2, default=0)   # the hotel's currency
    currency_posted = models.CharField(max_length=3, blank=True, default='')
    rate = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    rate_text = models.CharField(max_length=60, blank=True, default='')

    order_number = models.CharField(max_length=60, blank=True, default='')
    order_ref = models.CharField(max_length=100, blank=True, default='')
    description = models.CharField(max_length=200, blank=True, default='')
    outlet = models.CharField(max_length=100, blank=True, default='')
    cashier = models.CharField(max_length=100, blank=True, default='')
    sold_at = models.DateTimeField(null=True, blank=True)
    lines = models.JSONField(default=list, blank=True)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    reversed_at = models.DateTimeField(null=True, blank=True)
    reversed_by = models.CharField(max_length=100, blank=True, default='')
    reverse_reason = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [models.UniqueConstraint(fields=['link', 'key'], name='uniq_pos_charge_key')]

    def __str__(self):
        return f'{self.order_number or self.key}: {self.amount_posted}'


class OrderCopy(models.Model):
    """The restaurant order behind a charge, as text for the reception (order_copy.py). No amount is taken from it."""
    charge = models.OneToOneField(RoomCharge, on_delete=models.CASCADE, related_name='order_copy')
    data = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.charge_id}'
