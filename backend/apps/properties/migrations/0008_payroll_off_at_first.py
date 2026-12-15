"""Payroll is off at every hotel until the system admin switches it on (Modules page)."""
from django.db import migrations, models

import apps.properties.models


def switch_off(apps, schema_editor):
    Property = apps.get_model('properties', 'Property')
    for hotel in Property.objects.all():
        modules = hotel.disabled_modules or []
        if 'payroll' not in modules:
            Property.objects.filter(pk=hotel.pk).update(disabled_modules=sorted([*modules, 'payroll']))


class Migration(migrations.Migration):

    dependencies = [
        ('properties', '0007_default_timezone_dar'),
    ]

    operations = [
        migrations.AlterField(
            model_name='property',
            name='disabled_modules',
            field=models.JSONField(blank=True, default=apps.properties.models.off_at_first, verbose_name='disabled modules'),
        ),
        migrations.RunPython(switch_off, migrations.RunPython.noop),
    ]
