"""
Email/SMS logs contain guest contact details and message bodies; managers of
one property must not read another property's logs.
"""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.notifications.models import EmailLog, NotificationTemplate, SMSLog
from apps.properties.models import Property

User = get_user_model()


def _client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def setup(db):
    a = Property.objects.create(name='Hotel A', code='LOGA')
    b = Property.objects.create(name='Hotel B', code='LOGB')
    mgr_a = User.objects.create_user(email='mgr@a.example.com', password='x-pass-123',
                                     role='MANAGER', assigned_property=a)
    mgr_b = User.objects.create_user(email='mgr@b.example.com', password='x-pass-123',
                                     role='MANAGER', assigned_property=b)
    tpl_b = NotificationTemplate.objects.create(property=b, name='B confirm', template_type='EMAIL', body='x')
    return {
        'a': a, 'b': b, 'mgr_a': mgr_a, 'mgr_b': mgr_b,
        'email_a': EmailLog.objects.create(property=a, to_email='guest@a.example.com', subject='A', body='a'),
        'email_b': EmailLog.objects.create(property=b, to_email='guest@b.example.com', subject='B', body='b'),
        # legacy row (no property) attributable through its template
        'email_b_legacy': EmailLog.objects.create(template=tpl_b, to_email='old@b.example.com', subject='B old', body='b'),
        # legacy row with no way to tell the property
        'email_orphan': EmailLog.objects.create(to_email='x@example.com', subject='?', body='?'),
        'sms_a': SMSLog.objects.create(property=a, to_number='+111', message='a'),
        'sms_b': SMSLog.objects.create(property=b, to_number='+222', message='b'),
        'sms_orphan': SMSLog.objects.create(to_number='+333', message='?'),
    }


def _ids(resp):
    data = resp.data
    return {row['id'] for row in (data['results'] if isinstance(data, dict) and 'results' in data else data)}


def test_email_log_list_scoped_to_property(setup):
    s = setup
    resp = _client(s['mgr_a']).get('/api/v1/notifications/emails/')
    assert resp.status_code == 200
    assert _ids(resp) == {s['email_a'].id}

    resp = _client(s['mgr_b']).get('/api/v1/notifications/emails/')
    assert _ids(resp) == {s['email_b'].id, s['email_b_legacy'].id}


def test_email_log_detail_other_property_404(setup):
    s = setup
    c = _client(s['mgr_a'])
    assert c.get(f"/api/v1/notifications/emails/{s['email_b'].id}/").status_code == 404
    assert c.get(f"/api/v1/notifications/emails/{s['email_b_legacy'].id}/").status_code == 404
    assert c.get(f"/api/v1/notifications/emails/{s['email_orphan'].id}/").status_code == 404
    assert c.get(f"/api/v1/notifications/emails/{s['email_a'].id}/").status_code == 200


def test_sms_log_scoped_to_property(setup):
    s = setup
    c = _client(s['mgr_a'])
    assert _ids(c.get('/api/v1/notifications/sms/')) == {s['sms_a'].id}
    assert c.get(f"/api/v1/notifications/sms/{s['sms_b'].id}/").status_code == 404
    assert c.get(f"/api/v1/notifications/sms/{s['sms_orphan'].id}/").status_code == 404


def test_created_logs_get_property_and_stay_visible(setup):
    s = setup
    c = _client(s['mgr_a'])
    resp = c.post('/api/v1/notifications/emails/', {'to_email': 'n@a.example.com', 'subject': 'Hi', 'body': 'b'},
                  format='json')
    assert resp.status_code == 201, resp.data
    log = EmailLog.objects.get(to_email='n@a.example.com')
    assert log.property == s['a']
    assert log.id in _ids(c.get('/api/v1/notifications/emails/'))
    assert log.id not in _ids(_client(s['mgr_b']).get('/api/v1/notifications/emails/'))

    resp = c.post('/api/v1/notifications/sms/', {'to_number': '+15550009999', 'message': 'hi'}, format='json')
    assert resp.status_code == 201, resp.data
    assert SMSLog.objects.get(to_number='+15550009999').property == s['a']


def test_global_admin_sees_everything(setup):
    root = User.objects.create_superuser(email='root@example.com', password='x-pass-123')
    c = _client(root)
    assert len(_ids(c.get('/api/v1/notifications/emails/'))) == 4
    assert len(_ids(c.get('/api/v1/notifications/sms/'))) == 3
