from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = 'apps.core'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        # Enforce property (tenant) scoping on every DRF write - see api/scoping.py
        from api.scoping import install
        install()
        # Permissions: forget remembered answers on changes; X-Property-Id for system admins
        from api import perms
        perms.connect_signals()
        perms.install()
