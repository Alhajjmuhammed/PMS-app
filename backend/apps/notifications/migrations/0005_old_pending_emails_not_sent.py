from django.db import migrations


def close_old(apps, schema_editor):
    """
    Nothing ever sent the PENDING rows written before this version. They must not go out
    now, months later: the log says what is true, that they were not sent.
    """
    apps.get_model('notifications', 'EmailLog').objects.filter(status='PENDING').update(
        status='FAILED', error_message='This was never sent (older version of the system).')
    apps.get_model('notifications', 'SMSLog').objects.filter(status='PENDING').update(
        status='FAILED', error_message='This was never sent: SMS is not set up.')


class Migration(migrations.Migration):
    dependencies = [('notifications', '0004_guest_emails_push')]
    operations = [migrations.RunPython(close_old, migrations.RunPython.noop)]
