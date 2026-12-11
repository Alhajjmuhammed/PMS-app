"""
Storage for sensitive guest files (ID documents, registration cards, signatures).

These files must never be reachable by a guessable public /media/ URL:

* ``upload_to`` helpers give every new upload a random name (the original
  filename, which often contains the guest's name or passport number, is
  dropped; only a short safe extension is kept). The folder prefixes stay the
  same, so nginx can block them as a group.
* ``ProtectedMediaStorage.url()`` points at the authenticated, property-scoped
  API view (``api.v1.guests.media_views.ProtectedMediaView``) instead of
  /media/. Every serializer that exposes these fields therefore returns the
  protected URL without any change, and files stored under the old names keep
  working because the view looks files up by the stored name.
"""
import os
import uuid
from urllib.parse import quote

from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible

# Folder prefixes (relative to MEDIA_ROOT) that hold sensitive files.
# Keep in sync with deploy/nginx/pms.conf (direct /media/ access is denied).
GUEST_DOCUMENTS_DIR = 'guest_documents'
REGISTRATION_CARDS_DIR = 'registration_cards'
SIGNATURES_DIR = 'signatures'
PROTECTED_PREFIXES = (GUEST_DOCUMENTS_DIR, REGISTRATION_CARDS_DIR, SIGNATURES_DIR)

# URL path of the protected download view (see api/v1/guests/urls.py)
PROTECTED_MEDIA_URL = '/api/v1/guests/files/'


def _random_name(folder, filename):
    ext = os.path.splitext(filename or '')[1].lower()
    # keep only short alphanumeric extensions (".pdf", ".jpeg"); drop anything odd
    if not (2 <= len(ext) <= 6 and ext[1:].isalnum()):
        ext = ''
    return f'{folder}/{uuid.uuid4().hex}{ext}'


def guest_document_upload_to(instance, filename):
    return _random_name(GUEST_DOCUMENTS_DIR, filename)


def registration_card_upload_to(instance, filename):
    return _random_name(REGISTRATION_CARDS_DIR, filename)


def signature_upload_to(instance, filename):
    return _random_name(SIGNATURES_DIR, filename)


@deconstructible
class ProtectedMediaStorage(FileSystemStorage):
    """Files live in MEDIA_ROOT as usual; only the URL differs."""

    def url(self, name):
        if not name:
            raise ValueError('This file is not accessible via a URL.')
        return PROTECTED_MEDIA_URL + quote(str(name).replace('\\', '/').lstrip('/'))


protected_media_storage = ProtectedMediaStorage()
