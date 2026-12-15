from django.contrib import admin
from .models import (
    NotificationTemplate, Notification, EmailLog, Alert, SMSLog, PushDeviceToken, GuestEmailSettings,
)


@admin.register(NotificationTemplate)
class NotificationTemplateAdmin(admin.ModelAdmin):
    list_display = ('name', 'template_type', 'trigger_event', 'is_active')
    list_filter = ('template_type', 'trigger_event', 'is_active')


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'priority', 'is_read', 'push_status', 'created_at')
    list_filter = ('priority', 'is_read', 'push_status')


@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    list_display = ('to_email', 'subject', 'kind', 'status', 'sent_at', 'created_at')
    list_filter = ('status', 'kind')
    search_fields = ('to_email', 'subject')


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ('title', 'alert_type', 'property', 'is_active', 'expires_at')
    list_filter = ('alert_type', 'is_active')


@admin.register(SMSLog)
class SMSLogAdmin(admin.ModelAdmin):
    list_display = ('to_number', 'status', 'sent_at', 'created_at')
    list_filter = ('status',)


@admin.register(PushDeviceToken)
class PushDeviceTokenAdmin(admin.ModelAdmin):
    list_display = ('user', 'platform', 'device_name', 'is_active', 'last_used', 'created_at')
    list_filter = ('platform', 'is_active')
    search_fields = ('user__email', 'device_name', 'token')


@admin.register(GuestEmailSettings)
class GuestEmailSettingsAdmin(admin.ModelAdmin):
    list_display = ('property', 'on_confirmed', 'on_changed', 'on_cancelled', 'reminder', 'channel_guests')
