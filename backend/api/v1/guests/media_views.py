"""
Authenticated download of sensitive guest files.

GET /api/v1/guests/files/<name>   (e.g. files/guest_documents/3f2a....pdf)

Guest ID documents, registration cards and signatures are not served by the
public /media/ location (nginx denies those folders). Their URLs, as returned
by every serializer, point here instead (apps/guests/storage.py).

The file is only served when it belongs to a record the user can see:
  * guest_documents/    -> GuestDocument whose guest is at the user's property
  * registration_cards/ -> CheckIn whose reservation is at the user's property
  * signatures/

Users without an assigned property (global admins) and superusers see all,
matching the rest of the API. Anything else is a 404.

In production the bytes are sent by nginx via X-Accel-Redirect to an
``internal`` location (deploy/nginx/pms.conf: /protected-media/). When
settings.DEBUG is True (or PROTECTED_MEDIA_X_ACCEL is False) Django streams
the file itself.
"""
import mimetypes
import posixpath
from urllib.parse import quote

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from api.permissions import IsFrontDeskOrAbove
from apps.guests.storage import (
    GUEST_DOCUMENTS_DIR, PROTECTED_PREFIXES, REGISTRATION_CARDS_DIR, SIGNATURES_DIR,
    protected_media_storage,
)

# nginx internal location that maps to MEDIA_ROOT (see deploy/nginx/pms.conf)
X_ACCEL_PREFIX = '/protected-media/'

# Types a browser may show inline; everything else is a download.
INLINE_TYPES = {'application/pdf', 'image/jpeg', 'image/png', 'image/gif', 'image/webp'}


def _clean_name(name):
    name = (name or '').replace('\\', '/')
    if not name or name.startswith('/') or '\x00' in name:
        return None
    if posixpath.normpath(name) != name or '..' in name.split('/'):
        return None
    if name.split('/', 1)[0] not in PROTECTED_PREFIXES:
        return None
    return name


def _user_can_access(user, name):
    prop = None if user.is_superuser else getattr(user, 'assigned_property', None)
    folder = name.split('/', 1)[0]

    if folder == GUEST_DOCUMENTS_DIR:
        from apps.guests.models import GuestDocument
        qs = GuestDocument.objects.filter(document_file=name)
        if prop is not None:
            qs = qs.filter(guest__home_property=prop)
        return qs.exists()

    if folder in (REGISTRATION_CARDS_DIR, SIGNATURES_DIR):
        from apps.frontdesk.models import CheckIn
        field = 'registration_card' if folder == REGISTRATION_CARDS_DIR else 'signature'
        qs = CheckIn.objects.filter(**{field: name})
        if prop is not None:
            qs = qs.filter(reservation__hotel=prop)
        return qs.exists()

    return False


class ProtectedMediaView(APIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]

    def get(self, request, name):
        name = _clean_name(name)
        if name is None or not _user_can_access(request.user, name):
            raise Http404
        if not protected_media_storage.exists(name):
            raise Http404

        content_type = mimetypes.guess_type(name)[0] or 'application/octet-stream'
        disposition = 'inline' if content_type in INLINE_TYPES else 'attachment'
        filename = posixpath.basename(name)

        use_x_accel = getattr(settings, 'PROTECTED_MEDIA_X_ACCEL', not settings.DEBUG)
        if use_x_accel:
            response = HttpResponse(content_type=content_type)
            response['X-Accel-Redirect'] = X_ACCEL_PREFIX + quote(name)
        else:
            response = FileResponse(protected_media_storage.open(name, 'rb'), content_type=content_type)

        response['Content-Disposition'] = f'{disposition}; filename="{filename}"'
        response['X-Content-Type-Options'] = 'nosniff'
        response['Content-Security-Policy'] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
        response['Cache-Control'] = 'private, no-store'
        return response
