"""
Uniqueness per property (Dec 2026).

Many models are unique per property (unique_together = ['hotel', 'code'] ...), but the
property FK is read-only in the API - the view sets it on save - so DRF's own
UniqueTogetherValidator never runs and a duplicate reached the database as a 500.

    class MySerializer(PropertyUniqueMixin, serializers.ModelSerializer): ...

checks every unique_together set that includes the property FK against the property the
record belongs to (the instance's on update, the user's on create) and answers a normal
400 field error. api/exceptions.py still maps a unique IntegrityError to 400 as a safety net.
"""
from rest_framework import serializers

from api.scoping import PROPERTY_FIELD_NAMES


def _property_field(model):
    names = {f.name for f in model._meta.get_fields()}
    return next((n for n in PROPERTY_FIELD_NAMES if n in names), None)


class PropertyUniqueMixin:
    def validate(self, attrs):
        attrs = super().validate(attrs)
        model = self.Meta.model
        prop_field = _property_field(model)
        if prop_field is None:
            return attrs
        instance = getattr(self, 'instance', None)
        if prop_field in attrs:
            prop = attrs[prop_field]
        elif instance is not None:
            prop = getattr(instance, prop_field)
        else:
            request = self.context.get('request')
            prop = getattr(getattr(request, 'user', None), 'assigned_property', None)
        if prop is None:
            return attrs

        for together in model._meta.unique_together:
            if prop_field not in together:
                continue
            others = [f for f in together if f != prop_field]
            if instance is not None and prop_field not in attrs and not any(f in attrs for f in others):
                continue   # nothing in this set changes
            lookup = {prop_field: prop}
            for f in others:
                if f in attrs:
                    lookup[f] = attrs[f]
                elif instance is not None:
                    lookup[f] = getattr(instance, f)
                else:
                    break   # not sent: the model default / required-field check handles it
            else:
                qs = model._default_manager.filter(**lookup)
                if instance is not None:
                    qs = qs.exclude(pk=instance.pk)
                if qs.exists():
                    label = ', '.join(str(model._meta.get_field(f).verbose_name) for f in others)
                    raise serializers.ValidationError(
                        {others[0]: [f'A {model._meta.verbose_name} with this {label} already exists for this property.']},
                        code='unique',
                    )
        return attrs
