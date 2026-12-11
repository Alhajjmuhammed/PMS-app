"""
Before / after deploying the permissions rework: list accounts that will have no
permissions (fail closed) and saved permission data that refers to unknown codes.

    python manage.py permissions_check
"""
from django.core.management.base import BaseCommand

from api.permission_registry import ALL_CODES, MODULES


class Command(BaseCommand):
    help = 'Report accounts without permissions and stale permission data.'

    def handle(self, *args, **options):
        from apps.accounts.models import CustomRole, RolePermissionSet, User
        from apps.properties.models import Property
        problems = 0
        no_prop = User.objects.filter(is_superuser=False, is_active=True, assigned_property__isnull=True) \
            .exclude(role='GUEST')
        for u in no_prop:
            problems += 1
            self.stdout.write(f'NO PROPERTY (will have no permissions): {u.email} ({u.role})')
        inactive_prop = User.objects.filter(is_active=True, assigned_property__is_active=False)
        for u in inactive_prop:
            self.stdout.write(f'property inactive (cannot sign in): {u.email}')
        for row in RolePermissionSet.objects.all():
            bad = sorted(set(row.permissions) - ALL_CODES)
            if bad:
                problems += 1
                self.stdout.write(f'role set {row.property_id}/{row.role_code}: unknown codes {bad}')
        for cr in CustomRole.objects.all():
            bad = sorted(set(cr.permissions) - ALL_CODES)
            if bad:
                problems += 1
                self.stdout.write(f'custom role {cr.pk} "{cr.name}": unknown codes {bad}')
        for p in Property.objects.all():
            bad = sorted(set(p.disabled_modules or []) - set(MODULES))
            if bad:
                problems += 1
                self.stdout.write(f'property {p.pk}: unknown disabled modules {bad}')
        self.stdout.write(self.style.SUCCESS('OK') if not problems else self.style.WARNING(f'{problems} problem(s)'))
