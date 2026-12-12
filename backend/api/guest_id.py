"""
Guest ID details (owner decision, Dec 2026): a guest's ID type, ID number, ID expiry,
ID issuing country and passport number - on the guest and on the check-in record - and
the check-in's registration card are shown only to people with the permission
'guests.documents' ("Guest ID documents"). 'guests.view' alone (e.g. accountants) no
longer shows them.

What happens without 'guests.documents':
  - reading: the fields are left out of the answer (the keys are absent, not null, so
    an app never mistakes a hidden ID for a missing one);
  - searching: the guest list does not search by ID number (a hit would reveal it);
  - editing a guest / a check-in: the ID fields sent are ignored and the stored values
    stay as they are (a form without them never wipes the ID);
  - creating a guest / checking a guest in: the ID may be entered (the desk records the
    guest's ID) but is not echoed back.
People with the permission see and edit everything as before.

    from api.guest_id import GuestIdFieldsMixin, may_see_guest_id
"""
from api.perms import has_perm

PERMISSION = 'guests.documents'

# Every field that identifies the guest's ID document.
GUEST_ID_FIELDS = (
    'id_type', 'id_number', 'id_expiry', 'id_issuing_country', 'passport_number',
    'registration_card',
)


def may_see_guest_id(user):
    return has_perm(user, PERMISSION)


def _context_user(serializer):
    request = serializer.context.get('request') if hasattr(serializer, 'context') else None
    return getattr(request, 'user', None)


def strip_guest_id(data):
    """The same dict without the ID fields."""
    for name in GUEST_ID_FIELDS:
        data.pop(name, None)
    return data


class GuestIdFieldsMixin:
    """
    For serializers of models carrying guest ID fields (Guest, CheckIn). Needs the
    request in the serializer context; without one the fields are hidden (fail closed).
    """

    def _may_see_id(self):
        root = getattr(self, 'root', None) or self
        return may_see_guest_id(_context_user(root))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not self._may_see_id():
            strip_guest_id(data)
        return data

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None and not self._may_see_id():
            # An edit by someone who cannot see the ID never changes it: the fields
            # become read-only for him, so whatever he sends is ignored (and not even
            # validated).
            for name in GUEST_ID_FIELDS:
                if name in fields:
                    fields[name].read_only = True
        return fields
