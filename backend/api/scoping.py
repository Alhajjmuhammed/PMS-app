"""
Property (tenant) scoping for every DRF write.

The PMS is multi-property: a user with ``assigned_property`` must never write
data that belongs to another property. Rather than re-implementing the check
in ~50 serializers, this module is applied once to ``GenericAPIView.get_serializer``
(see apps/core/apps.py) and does two things for users bound to a property:

1. Every writable related field whose target model belongs to a property
   (directly or through its parents, e.g. Floor -> Building -> Property) gets its
   queryset restricted to that property. Sending another property's id then
   fails validation with the normal "object does not exist" error.
2. A field pointing at Property itself (``property`` / ``hotel`` / ...) is limited
   to the user's own property on create and made read-only on update, so an
   object can never be moved to another property.

Superusers are not restricted unless they work on one property through the
X-Property-Id header (api/perms.py). Users without an assigned property have no
permissions at all (api/perms.py), so they never get this far.

APIViews that build serializers by hand can call ``scope_serializer`` directly.
"""
from functools import lru_cache

from django.apps import apps
from django.db.models import Q
from rest_framework import serializers

PROPERTY_MODEL = ('properties', 'Property')
USER_MODEL = ('accounts', 'User')

# Preferred names for the FK that ties a model to its property
PROPERTY_FIELD_NAMES = ('property', 'hotel', 'home_property', 'assigned_property')

# Audit/ownership FKs that must not be used to infer a record's property
SKIP_FK_NAMES = {
    'created_by', 'modified_by', 'updated_by', 'cancelled_by', 'checked_in_by',
    'checked_out_by', 'approved_by', 'performed_by', 'posted_by', 'voided_by',
    'closed_by', 'opened_by', 'completed_by', 'reported_by', 'inspected_by',
    'user', 'assigned_to', 'manager', 'company', 'channel', 'parent',
}


# Explicit paths where the inferred one would be weaker (e.g. via guest instead
# of the reservation the record actually belongs to)
PATH_OVERRIDES = {
    'frontdesk.CheckIn': 'reservation__hotel',
    'frontdesk.CheckOut': 'check_in__reservation__hotel',
    'frontdesk.GuestMessage': 'check_in__reservation__hotel',
    'frontdesk.RoomMove': 'check_in__reservation__hotel',
    'poslink.StaySettings': 'check_in__reservation__hotel',
    'accounts.StaffProfile': 'user__assigned_property',
    'rates.DateRate': 'room_type__hotel',
}

# Models whose rows with a NULL property must NOT be shared across properties
STRICT_NULL = {'guests.Guest'}


def _is(model, label):
    return (model._meta.app_label, model.__name__) == label


@lru_cache(maxsize=None)
def property_path(model):
    """
    ORM lookup path from ``model`` to properties.Property, or None if the model
    is global (e.g. Channel, Company). Breadth-first over forward FKs, depth <= 3.
    """
    property_model = apps.get_model(*PROPERTY_MODEL)
    if model is property_model:
        return 'pk'
    if model._meta.label in PATH_OVERRIDES:
        return PATH_OVERRIDES[model._meta.label]

    def fks(m):
        out = [f for f in m._meta.get_fields()
               if getattr(f, 'many_to_one', False) or getattr(f, 'one_to_one', False)]
        out = [f for f in out if f.concrete and f.related_model is not None]
        # preferred names first, so 'property' wins over a longer path
        out.sort(key=lambda f: (f.name not in PROPERTY_FIELD_NAMES, f.name))
        return out

    frontier = [(model, '')]
    for _depth in range(3):
        nxt = []
        for m, prefix in frontier:
            for f in fks(m):
                path = f'{prefix}{f.name}'
                if f.related_model is property_model:
                    # Users are owned via assigned_property only
                    if _is(m, USER_MODEL) and f.name != 'assigned_property':
                        continue
                    return path
            for f in fks(m):
                if f.name in SKIP_FK_NAMES or _is(f.related_model, USER_MODEL):
                    continue
                if f.related_model is property_model:
                    continue
                nxt.append((f.related_model, f'{prefix}{f.name}__'))
        frontier = nxt
    return None


def _user_property(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return None
    if user.is_superuser:
        # A system admin working on one property (X-Property-Id, see api/perms.py)
        # is held to it like its staff; otherwise unrestricted.
        if getattr(user, '_acting_property_id', None):
            return getattr(user, 'assigned_property', None)
        return None
    return getattr(user, 'assigned_property', None)


def _companies_for(model, prop):
    """
    Companies are shared rows without a property. A hotel may use the ones it already works
    with and new ones nobody uses yet; naming any id would show the customers of others.
    """
    ours, used = Q(), Q()
    for rel in model._meta.related_objects:
        path = property_path(rel.related_model)
        if path is None:
            continue
        rows = rel.related_model._base_manager.filter(**{f'{rel.field.name}__isnull': False})
        ours |= Q(pk__in=rows.filter(**{path: prop}).values(rel.field.name))
        used |= Q(pk__in=rows.values(rel.field.name))
    return ours | ~used


def _scope_related(field, prop, is_update):
    """Restrict one related field in place."""
    target = field.child_relation if isinstance(field, serializers.ManyRelatedField) else field
    qs = getattr(target, 'queryset', None)
    if qs is None:
        return
    model = qs.model
    property_model = apps.get_model(*PROPERTY_MODEL)
    if model is property_model:
        if is_update and not isinstance(field, serializers.ManyRelatedField):
            field.read_only = True
        else:
            target.queryset = qs.filter(pk=prop.pk)
        return
    if model._meta.label == 'guests.Company':
        target.queryset = qs.filter(_companies_for(model, prop))
        return
    path = property_path(model)
    if path is None:
        return
    condition = Q(**{path: prop})
    # Rows that are global by design (direct, nullable property FK - e.g. shared
    # report/notification templates, users without a property) stay selectable.
    first_hop = model._meta.get_field(path.split('__')[0])
    if '__' not in path and first_hop.null and model._meta.label not in STRICT_NULL:
        condition |= Q(**{f'{path}__isnull': True})
    target.queryset = qs.filter(condition)


def scope_serializer(serializer, request):
    """Apply property scoping to a (possibly many=True) serializer instance."""
    prop = _user_property(request)
    if prop is None:
        return serializer
    inner = serializer.child if isinstance(serializer, serializers.ListSerializer) else serializer
    if not isinstance(inner, serializers.Serializer):
        return serializer
    is_update = getattr(serializer, 'instance', None) is not None
    for field in inner.fields.values():
        if field.read_only:
            continue
        if isinstance(field, (serializers.RelatedField, serializers.ManyRelatedField)):
            _scope_related(field, prop, is_update)
    return serializer


def install():
    """Wrap GenericAPIView.get_serializer once (idempotent)."""
    from rest_framework.generics import GenericAPIView

    if getattr(GenericAPIView.get_serializer, '_property_scoped', False):
        return
    original = GenericAPIView.get_serializer

    def get_serializer(self, *args, **kwargs):
        serializer = original(self, *args, **kwargs)
        request = getattr(self, 'request', None)
        if request is not None and request.method not in ('GET', 'HEAD', 'OPTIONS'):
            scope_serializer(serializer, request)
        return serializer

    get_serializer._property_scoped = True
    GenericAPIView.get_serializer = get_serializer
