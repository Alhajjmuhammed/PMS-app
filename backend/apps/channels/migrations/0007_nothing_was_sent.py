"""
Until now "sync" only wrote rows that said "sent" and set a "last sync" time; nothing ever
went to a booking site. Say so in the stored data too, or the screens would keep claiming it.
"""
from django.db import migrations
from django.db.models import Count
from django.db.models.functions import Lower

TEXT = 'This was never sent to the booking site: the system was not connected to it.'


def forwards(apps, schema_editor):
    PropertyChannel = apps.get_model('channels', 'PropertyChannel')
    SyncLog = apps.get_model('channels', 'SyncLog')
    PropertyChannel.objects.filter(last_sync__isnull=False).update(last_sync=None)
    for name in ('AvailabilityUpdate', 'RateUpdate'):
        apps.get_model('channels', name).objects.filter(status__in=['PENDING', 'SENT', 'CONFIRMED']).update(
            status='NOT_SENT', sent_at=None, error_message=TEXT)
    SyncLog.objects.update(status=Lower('status'))
    SyncLog.objects.filter(type__in=['rates', 'availability']).update(
        status='not_connected', message=TEXT, error_details=TEXT, records_synced=0)
    # The hotel of an old row is certain only when a single hotel uses that booking site.
    single = PropertyChannel.objects.values('channel').annotate(n=Count('id')).filter(n=1).values_list(
        'channel', flat=True)
    for pk, channel in PropertyChannel.objects.filter(channel__in=list(single)).values_list('pk', 'channel'):
        SyncLog.objects.filter(channel=channel, property_channel=None).update(property_channel=pk)


class Migration(migrations.Migration):
    dependencies = [('channels', '0006_honest_sync_log')]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
