"""
Guest ID documents, registration cards and signatures must not be public:
random stored names, URLs that point at an authenticated, property-scoped
download view (not /media/), and nginx X-Accel-Redirect in production.
"""
import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.frontdesk.models import CheckIn
from apps.guests.models import GuestDocument
from apps.guests.storage import protected_media_storage

from tests.test_fixes_billing_frontdesk_pos import make_hotel, client_for

PDF = b'%PDF-1.4 fake passport scan'


@pytest.fixture(autouse=True)
def media_root(tmp_path, settings):
    settings.MEDIA_ROOT = str(tmp_path)
    return tmp_path


@pytest.fixture
def a(db):
    return make_hotel('AAA')


@pytest.fixture
def b(db):
    return make_hotel('BBB')


def _doc(hotel_data, name='passport John Smith AB123.pdf'):
    doc = GuestDocument(guest=hotel_data['guest'], document_type='PASSPORT', document_number='AB123')
    doc.document_file.save(name, ContentFile(PDF), save=True)
    return doc


def _checkin(hotel_data):
    ci = CheckIn.objects.create(
        reservation=hotel_data['res'], room=hotel_data['room'], guest=hotel_data['guest'],
        expected_check_out=hotel_data['res'].check_out_date,
        registration_number=f"REG-{hotel_data['hotel'].code}")
    ci.registration_card.save('card John Smith.pdf', ContentFile(PDF), save=False)
    ci.signature.save('sig.png', ContentFile(b'\x89PNG fake'), save=False)
    ci.save()
    return ci


def _path(url):
    # DRF returns absolute URLs; the test client wants the path
    return url.split('testserver', 1)[-1]


def test_upload_gets_random_name_and_protected_url(a):
    c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
    upload = SimpleUploadedFile('passport John Smith AB123.pdf', PDF, content_type='application/pdf')
    resp = c.post('/api/v1/guests/documents/', {
        'guest': a['guest'].id, 'document_type': 'PASSPORT', 'document_number': 'AB123',
        'document_file': upload,
    }, format='multipart')
    assert resp.status_code == 201, resp.data
    doc = GuestDocument.objects.get(pk=resp.data['id'])
    assert doc.document_file.name.startswith('guest_documents/')
    assert 'John' not in doc.document_file.name and 'AB123' not in doc.document_file.name
    assert doc.document_file.name.endswith('.pdf')
    url = resp.data['document_file']
    assert '/media/' not in url
    assert '/api/v1/guests/files/guest_documents/' in url


def test_document_served_to_own_property_via_x_accel(a, settings):
    settings.DEBUG = False
    doc = _doc(a)
    c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
    detail = c.get(f'/api/v1/guests/documents/{doc.id}/')
    assert detail.status_code == 200
    resp = c.get(_path(detail.data['document_file']))
    assert resp.status_code == 200
    assert resp['X-Accel-Redirect'] == '/protected-media/' + doc.document_file.name
    assert resp['Content-Type'] == 'application/pdf'
    assert resp['X-Content-Type-Options'] == 'nosniff'


def test_document_streamed_by_django_in_debug(a, settings):
    settings.DEBUG = True
    doc = _doc(a)
    c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
    resp = c.get(f'/api/v1/guests/files/{doc.document_file.name}')
    assert resp.status_code == 200
    assert b''.join(resp.streaming_content) == PDF
    assert 'X-Accel-Redirect' not in resp


def test_other_property_cannot_download_document(a, b):
    doc = _doc(b)
    c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
    assert c.get(f'/api/v1/guests/files/{doc.document_file.name}').status_code == 404


def test_anonymous_cannot_download_document(a):
    doc = _doc(a)
    resp = APIClient().get(f'/api/v1/guests/files/{doc.document_file.name}')
    assert resp.status_code in (401, 403)


@pytest.mark.parametrize('role', ['HOUSEKEEPING', 'MAINTENANCE', 'POS_STAFF', 'ACCOUNTANT'])
def test_non_front_office_roles_cannot_download(a, role):
    doc = _doc(a)
    c, _ = client_for(a['hotel'], f'{role.lower()}@a.example.com', role)
    assert c.get(f'/api/v1/guests/files/{doc.document_file.name}').status_code == 403


def test_existing_file_with_old_style_name_still_works(a, media_root, settings):
    """Rows saved before this change keep their original names."""
    settings.DEBUG = True
    (media_root / 'guest_documents').mkdir()
    (media_root / 'guest_documents' / 'old passport.pdf').write_bytes(PDF)
    doc = GuestDocument.objects.create(guest=a['guest'], document_type='PASSPORT',
                                       document_number='X1', document_file='guest_documents/old passport.pdf')
    c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
    url = c.get(f'/api/v1/guests/documents/{doc.id}/').data['document_file']
    assert url.endswith('/api/v1/guests/files/guest_documents/old%20passport.pdf')
    resp = c.get(_path(url))
    assert resp.status_code == 200
    assert b''.join(resp.streaming_content) == PDF


def test_unknown_or_unrelated_paths_are_404(a, media_root):
    _doc(a)
    (media_root / 'guest_documents').mkdir(exist_ok=True)
    (media_root / 'guest_documents' / 'orphan.pdf').write_bytes(PDF)
    (media_root / 'secret.txt').write_bytes(b'x')
    c, _ = client_for(a['hotel'], 'mgr@a.example.com', 'MANAGER')
    for path in ['guest_documents/orphan.pdf',          # no DB row
                 'secret.txt',                           # not a protected folder
                 'guest_documents/../secret.txt',
                 'avatars/x.png']:
        assert c.get(f'/api/v1/guests/files/{path}').status_code == 404, path


def test_registration_card_and_signature_protected_and_scoped(a, b, settings):
    settings.DEBUG = False
    ci = _checkin(a)
    assert ci.registration_card.name.startswith('registration_cards/')
    assert 'John' not in ci.registration_card.name
    assert ci.signature.name.startswith('signatures/')
    assert ci.registration_card.url.startswith('/api/v1/guests/files/registration_cards/')
    assert ci.signature.url.startswith('/api/v1/guests/files/signatures/')

    own, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
    other, _ = client_for(b['hotel'], 'desk@b.example.com', 'FRONT_DESK')
    for f in (ci.registration_card, ci.signature):
        assert own.get(f.url).status_code == 200
        assert other.get(f.url).status_code == 404

    # Check-in API returns the protected URL (same field names as before)
    data = own.get(f'/api/v1/frontdesk/check-ins/{ci.id}/').data
    assert '/api/v1/guests/files/registration_cards/' in data['registration_card']
    assert '/api/v1/guests/files/signatures/' in data['signature']


def test_global_admin_can_download_any_property(a, b, settings):
    settings.DEBUG = False
    from django.contrib.auth import get_user_model
    admin = get_user_model().objects.create_superuser(email='root@example.com', password='x-pass-123')
    c = APIClient()
    c.force_authenticate(admin)
    doc = _doc(b)
    assert c.get(f'/api/v1/guests/files/{doc.document_file.name}').status_code == 200


def test_storage_url_never_points_at_media():
    assert not protected_media_storage.url('guest_documents/a.pdf').startswith('/media/')
