"""
Notifications Models
"""

from django.db import models
from django.utils.translation import gettext_lazy as _


class NotificationTemplate(models.Model):
    """Notification/email template."""
    
    class TemplateType(models.TextChoices):
        EMAIL = 'EMAIL', _('Email')
        SMS = 'SMS', _('SMS')
        PUSH = 'PUSH', _('Push Notification')
        IN_APP = 'IN_APP', _('In-App')
    
    class TriggerEvent(models.TextChoices):
        RESERVATION_CREATED = 'RESERVATION_CREATED', _('Reservation Created')
        RESERVATION_CONFIRMED = 'RESERVATION_CONFIRMED', _('Reservation Confirmed')
        RESERVATION_CANCELLED = 'RESERVATION_CANCELLED', _('Reservation Cancelled')
        CHECK_IN = 'CHECK_IN', _('Check-In')
        CHECK_OUT = 'CHECK_OUT', _('Check-Out')
        PRE_ARRIVAL = 'PRE_ARRIVAL', _('Pre-Arrival')
        POST_STAY = 'POST_STAY', _('Post-Stay Feedback')
        PAYMENT_RECEIVED = 'PAYMENT_RECEIVED', _('Payment Received')
        INVOICE_GENERATED = 'INVOICE_GENERATED', _('Invoice Generated')
        HOUSEKEEPING_COMPLETE = 'HOUSEKEEPING_COMPLETE', _('Housekeeping Complete')
        MAINTENANCE_ASSIGNED = 'MAINTENANCE_ASSIGNED', _('Maintenance Assigned')
        MAINTENANCE_COMPLETE = 'MAINTENANCE_COMPLETE', _('Maintenance Complete')
        CUSTOM = 'CUSTOM', _('Custom')
    
    property = models.ForeignKey('properties.Property', on_delete=models.CASCADE, null=True, blank=True, related_name='notification_templates')
    name = models.CharField(_('name'), max_length=100)
    template_type = models.CharField(_('type'), max_length=20, choices=TemplateType.choices)
    trigger_event = models.CharField(_('trigger event'), max_length=50, choices=TriggerEvent.choices, blank=True)
    
    subject = models.CharField(_('subject'), max_length=255, blank=True)
    body = models.TextField(_('body'))
    
    # For emails
    html_body = models.TextField(_('HTML body'), blank=True)
    
    is_active = models.BooleanField(_('active'), default=True)
    
    class Meta:
        verbose_name = _('notification template')
        verbose_name_plural = _('notification templates')
    
    def __str__(self):
        return f"{self.name} ({self.get_template_type_display()})"


class Notification(models.Model):
    """User notification."""
    
    class Priority(models.TextChoices):
        LOW = 'LOW', _('Low')
        NORMAL = 'NORMAL', _('Normal')
        HIGH = 'HIGH', _('High')
        URGENT = 'URGENT', _('Urgent')
    
    user = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='notifications')
    # The hotel the notification is about. Somebody who moved to another hotel no longer
    # sees it. NULL: rows from before this field and messages of the system admin.
    property = models.ForeignKey(
        'properties.Property', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # What happened (apps/notifications/events.py KINDS); '' for messages typed by hand.
    kind = models.CharField(_('kind'), max_length=40, blank=True)
    # Sending to the phone: '' nothing to send, else PENDING -> SENDING -> SENT / FAILED.
    push_status = models.CharField(_('push status'), max_length=10, blank=True)
    # One event is told to one person once, however often its task runs.
    dedupe_key = models.CharField(max_length=120, null=True, blank=True)
    
    title = models.CharField(_('title'), max_length=255)
    message = models.TextField(_('message'))
    link = models.CharField(_('link'), max_length=255, blank=True)
    
    priority = models.CharField(_('priority'), max_length=20, choices=Priority.choices, default=Priority.NORMAL)
    
    is_read = models.BooleanField(_('read'), default=False)
    read_at = models.DateTimeField(_('read at'), null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name = _('notification')
        verbose_name_plural = _('notifications')
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['user', 'dedupe_key'], name='notification_once_per_event'),
        ]
        indexes = [models.Index(fields=['push_status', 'created_at'], name='notif_push_waiting_idx')]
    
    def __str__(self):
        return f"{self.title} - {self.user.email}"


class EmailLog(models.Model):
    """
    Every email the hotel sends (or could not send). The row is written first and is
    the queue: apps/notifications/mailer.py sends the PENDING ones in the background.
    """
    
    class Status(models.TextChoices):
        PENDING = 'PENDING', _('Waiting to be sent')
        SENDING = 'SENDING', _('Being sent')
        SENT = 'SENT', _('Sent')
        FAILED = 'FAILED', _('Failed')
        BOUNCED = 'BOUNCED', _('Bounced')
        NO_ADDRESS = 'NO_ADDRESS', _('No email address')
        NOT_CONFIGURED = 'NOT_SET_UP', _('Email is not set up')
        REPLACED = 'REPLACED', _('Not needed any more')

    class Kind(models.TextChoices):
        BOOKING_CONFIRMED = 'BOOKING_CONFIRMED', _('Booking confirmation')
        BOOKING_CHANGED = 'BOOKING_CHANGED', _('Booking changed')
        BOOKING_CANCELLED = 'BOOKING_CANCELLED', _('Booking cancelled')
        ARRIVAL_REMINDER = 'ARRIVAL_REMINDER', _('Arrival reminder')
    
    template = models.ForeignKey(NotificationTemplate, on_delete=models.SET_NULL, null=True, blank=True)
    # Property the email was sent for; used to scope the log API. NULL for
    # rows created before this field existed (visible to global admins only).
    property = models.ForeignKey(
        'properties.Property', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='email_logs', verbose_name=_('property'),
    )
    
    # Emails to guests about a booking (apps/notifications/guest_email.py); '' = others.
    kind = models.CharField(_('kind'), max_length=30, choices=Kind.choices, blank=True)
    # Dates and rooms the email is about, to see whether the guest knows them already.
    fingerprint = models.CharField(max_length=64, blank=True)
    requested_by = models.ForeignKey(
        'accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        help_text=_('Who pressed "Send again"; empty when sent by itself'))
    attempts = models.PositiveSmallIntegerField(default=0)
    next_try_at = models.DateTimeField(null=True, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)

    to_email = models.EmailField(_('to'), blank=True)
    cc_email = models.EmailField(_('CC'), blank=True)
    subject = models.CharField(_('subject'), max_length=255)
    body = models.TextField(_('body'))
    
    status = models.CharField(_('status'), max_length=20, choices=Status.choices, default=Status.PENDING)
    error_message = models.TextField(_('error'), blank=True)
    
    sent_at = models.DateTimeField(_('sent at'), null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    # Link to related object
    related_object_type = models.CharField(_('object type'), max_length=50, blank=True)
    related_object_id = models.PositiveIntegerField(_('object ID'), null=True, blank=True)
    
    class Meta:
        verbose_name = _('email log')
        verbose_name_plural = _('email logs')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['related_object_type', 'related_object_id'], name='emaillog_related_idx'),
            models.Index(fields=['status', 'next_try_at'], name='emaillog_waiting_idx'),
        ]
    
    def __str__(self):
        return f"{self.to_email} - {self.subject}"


class Alert(models.Model):
    """System alert/notification."""
    
    class AlertType(models.TextChoices):
        INFO = 'INFO', _('Information')
        WARNING = 'WARNING', _('Warning')
        ERROR = 'ERROR', _('Error')
        SUCCESS = 'SUCCESS', _('Success')
    
    property = models.ForeignKey('properties.Property', on_delete=models.CASCADE, null=True, blank=True, related_name='alerts')
    
    alert_type = models.CharField(_('type'), max_length=20, choices=AlertType.choices, default=AlertType.INFO)
    title = models.CharField(_('title'), max_length=255)
    message = models.TextField(_('message'))
    
    # Target roles
    target_roles = models.JSONField(_('target roles'), default=list)
    
    is_active = models.BooleanField(_('active'), default=True)
    expires_at = models.DateTimeField(_('expires at'), null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True)
    
    class Meta:
        verbose_name = _('alert')
        verbose_name_plural = _('alerts')
        ordering = ['-created_at']
    
    def __str__(self):
        return self.title


class SMSLog(models.Model):
    """SMS sending log."""
    
    class Status(models.TextChoices):
        PENDING = 'PENDING', _('Pending')
        SENT = 'SENT', _('Sent')
        DELIVERED = 'DELIVERED', _('Delivered')
        FAILED = 'FAILED', _('Failed')
    
    # Property the SMS was sent for; used to scope the log API. NULL for rows
    # created before this field existed (visible to global admins only).
    property = models.ForeignKey(
        'properties.Property', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='sms_logs', verbose_name=_('property'),
    )
    to_number = models.CharField(_('to'), max_length=20)
    message = models.TextField(_('message'))
    
    status = models.CharField(_('status'), max_length=20, choices=Status.choices, default=Status.PENDING)
    provider_message_id = models.CharField(_('message ID'), max_length=100, blank=True)
    error_message = models.TextField(_('error'), blank=True)
    
    sent_at = models.DateTimeField(_('sent at'), null=True, blank=True)
    delivered_at = models.DateTimeField(_('delivered at'), null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name = _('SMS log')
        verbose_name_plural = _('SMS logs')
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.to_number} - {self.status}"


class PushDeviceToken(models.Model):
    """Push notification device token."""
    
    class Platform(models.TextChoices):
        IOS = 'IOS', _('iOS')
        ANDROID = 'ANDROID', _('Android')
        WEB = 'WEB', _('Web')
    
    user = models.ForeignKey('accounts.User', on_delete=models.CASCADE, related_name='push_devices')
    token = models.CharField(_('device token'), max_length=255, unique=True)
    platform = models.CharField(_('platform'), max_length=20, choices=Platform.choices)
    device_name = models.CharField(_('device name'), max_length=100, blank=True)
    
    is_active = models.BooleanField(_('active'), default=True)
    last_used = models.DateTimeField(_('last used'), auto_now=True)
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    
    class Meta:
        verbose_name = _('push device token')
        verbose_name_plural = _('push device tokens')
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.user.email} - {self.get_platform_display()} - {self.token[:20]}..."


class PushTicket(models.Model):
    """
    What the push service answered for one message. The real result (the "receipt") is
    asked for later; it tells which phones no longer have the app.
    """
    ticket_id = models.CharField(max_length=100, unique=True)
    device = models.ForeignKey(PushDeviceToken, on_delete=models.CASCADE, related_name='tickets')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return self.ticket_id


class NotificationPreference(models.Model):
    """What a staff member does not want to be told (kinds of apps/notifications/events.py)."""
    user = models.OneToOneField('accounts.User', on_delete=models.CASCADE, related_name='notification_preference')
    muted = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.user_id}: {len(self.muted)} off'


class GuestEmailSettings(models.Model):
    """Which emails a hotel sends to its guests. No row: the defaults below."""
    property = models.OneToOneField(
        'properties.Property', on_delete=models.CASCADE, related_name='guest_email_settings')
    on_confirmed = models.BooleanField(_('when a booking is confirmed'), default=True)
    on_changed = models.BooleanField(_('when dates or rooms change'), default=True)
    on_cancelled = models.BooleanField(_('when a booking is cancelled'), default=True)
    reminder = models.BooleanField(_('the day before arrival'), default=False)
    channel_guests = models.BooleanField(_('also guests from booking sites'), default=True)
    # for guests without a language of their own (Guest.language)
    language = models.CharField(_('language'), max_length=5, default='en',
                                choices=[('en', 'English'), ('sw', 'Kiswahili')])
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _('guest email settings')
        verbose_name_plural = _('guest email settings')

    def __str__(self):
        return f'Guest emails of {self.property_id}'
