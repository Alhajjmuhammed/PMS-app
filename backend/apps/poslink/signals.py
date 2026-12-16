"""The hotel's plan, modules, switch, status or currencies were saved, on any page: connected restaurants are told."""
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.billing.models import ExchangeRate
from apps.properties.models import Property

from .models import LinkSettings


@receiver(post_save, sender=Property, dispatch_uid='poslink_property_saved')
def property_saved(sender, instance, raw=False, **_):
    if not raw:
        _tell(instance)


@receiver(post_save, sender=LinkSettings, dispatch_uid='poslink_settings_saved')
def settings_saved(sender, instance, raw=False, **_):
    if not raw:
        _tell(instance.property)


@receiver(post_save, sender=ExchangeRate, dispatch_uid='poslink_rate_saved')
def rate_saved(sender, instance, raw=False, **_):
    if not raw:
        _tell(instance.property)


def _tell(prop):
    from .services import tell_changes
    tell_changes(prop)
