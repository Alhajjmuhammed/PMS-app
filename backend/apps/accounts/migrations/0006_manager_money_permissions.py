"""
New permissions (Dec 2026): void / refund payments, give discounts, check out with an
unpaid bill. Managers have them by default; a property that saved its own list of
manager permissions has that list instead of the defaults, so the new codes are added
to it - only where its managers already take payments / check guests out.
"""
from django.db import migrations

NEW = {
    'billing.payment': ('billing.void', 'billing.refund', 'billing.discount'),
    'frontdesk.checkout': ('frontdesk.checkout_unpaid',),
}


def add_codes(apps, schema_editor):
    RolePermissionSet = apps.get_model('accounts', 'RolePermissionSet')
    for row in RolePermissionSet.objects.filter(role_code='MANAGER'):
        have = list(row.permissions or [])
        extra = [new for needed, codes in NEW.items() if needed in have for new in codes if new not in have]
        if extra:
            row.permissions = sorted(have + extra)
            row.save(update_fields=['permissions'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0005_roles_permissions_audit'),
    ]

    operations = [
        migrations.RunPython(add_codes, migrations.RunPython.noop),
    ]
