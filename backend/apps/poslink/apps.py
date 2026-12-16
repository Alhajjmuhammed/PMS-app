from django.apps import AppConfig


class PosLinkConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.poslink'
    verbose_name = 'Restaurant POS connection'

    def ready(self):
        from . import signals  # noqa: F401
