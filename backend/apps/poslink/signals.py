"""The hotel's plan, modules, switch or status was saved, from whatever page: connected restaurants are told."""
from django.db.models.signals import post_save
from django.dispatch import receiver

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


def _tell(prop):
    from .services import tell_changes
    tell_changes(prop)
