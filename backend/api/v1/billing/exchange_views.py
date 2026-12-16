"""The second currency a hotel takes payments in, and its exchange rate."""
import re
from decimal import Decimal

from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.audit import audit
from api.perms import HasPerm
from apps.billing.exchange import current_rate, doubt, rate_text, set_rate
from apps.billing.models import ExchangeRate
from apps.core.money import property_currency
from apps.properties.models import Property

from .serializers import person_name


class RateSerializer(serializers.Serializer):
    """
    {"second_currency": "TZS", "unit_currency": "USD", "rate": "2500"}: 1 USD = 2,500 TZS.
    {"second_currency": ""}: take only the property's currency.
    A rate that looks like a mistake needs "confirm": true (409 RATE_CHECK without it).
    """
    second_currency = serializers.CharField(allow_blank=True, max_length=3)
    unit_currency = serializers.CharField(required=False, allow_blank=True, max_length=3)
    rate = serializers.DecimalField(max_digits=18, decimal_places=6, required=False, allow_null=True)

    def validate(self, data):
        base = self.context['base']
        second = data['second_currency'].upper()
        if not second:
            return {'second_currency': ''}
        if not re.fullmatch(r'[A-Z]{3}', second):
            raise serializers.ValidationError({'second_currency': 'Choose a currency, for example USD.'})
        if second == base:
            raise serializers.ValidationError(
                {'second_currency': f'{base} is already the currency of the hotel. Choose another one.'})
        unit = (data.get('unit_currency') or '').upper()
        if unit not in (base, second):
            raise serializers.ValidationError({'unit_currency': f'Choose {base} or {second}.'})
        rate = data.get('rate')
        if rate is None or rate <= 0:
            raise serializers.ValidationError({'rate': 'Enter a rate greater than zero.'})
        other = second if unit == base else base
        # Below 1 the digits after the point would carry the whole rate: too easy to get wrong.
        if rate < 1:
            turned = rate_text((Decimal('1') / rate).quantize(Decimal('0.0001')), other, unit)
            raise serializers.ValidationError(
                {'rate': f'Enter the rate the other way round, for example {turned}.'})
        if rate > 1_000_000:
            raise serializers.ValidationError({'rate': 'This rate is too high.'})
        return {'second_currency': second, 'unit_currency': unit, 'rate': rate}


def rate_data(entry):
    if entry is None:
        return None
    return {
        'id': entry.pk, 'base_currency': entry.base_currency, 'second_currency': entry.second_currency,
        'unit_currency': entry.unit_currency, 'rate': None if entry.rate is None else f'{entry.rate:f}',
        'text': str(entry), 'set_by': person_name(entry.created_by), 'set_at': entry.created_at,
    }


def rate_page(prop):
    """The rate in force (null: only the hotel's currency) and the last 100 changes, newest first."""
    entries = list(ExchangeRate.objects.filter(property=prop).select_related('created_by')[:101])
    history = []
    for i, entry in enumerate(entries[:100]):
        before = entries[i + 1] if i + 1 < len(entries) else None
        history.append({**rate_data(entry), 'before': str(before) if before else 'off'})
    return {'currency': property_currency(prop), 'current': rate_data(current_rate(prop)), 'history': history}


class ExchangeRateView(APIView):
    """
    GET the rate and its history, POST a new one. A change never touches payments that
    were already taken: they keep the rate they were taken at.
    """
    permission_classes = [IsAuthenticated, HasPerm]

    def _property(self, request, pk):
        mine = Property.objects.all() if request.user.is_superuser else Property.objects.filter(
            pk=request.user.assigned_property_id)
        return get_object_or_404(mine, pk=pk)

    def get(self, request, pk):
        return Response(rate_page(self._property(request, pk)))

    def post(self, request, pk):
        prop = self._property(request, pk)
        if not property_currency(prop):
            return Response({'error': 'Set the currency of the hotel first.'}, status=status.HTTP_400_BAD_REQUEST)
        serializer = RateSerializer(data=request.data, context={'base': property_currency(prop)})
        serializer.is_valid(raise_exception=True)
        before, data = current_rate(prop), serializer.validated_data
        if data['second_currency'] and request.data.get('confirm') is not True:
            base, unit = property_currency(prop), data['unit_currency']
            other = data['second_currency'] if unit == base else base
            found = doubt(data['rate'], unit, other, before)
            if found:
                kind, compared = found
                new = rate_text(data['rate'], unit, other)
                return Response({
                    'code': 'RATE_CHECK', 'kind': kind, 'rate': new, 'compared': compared,
                    'error': f'The new rate is very different: {compared} → {new}. Is it right?' if kind == 'changed' else
                             f'{new} is far from the usual rate (about {compared}). Is it right?',
                }, status=status.HTTP_409_CONFLICT)
        entry, changed = set_rate(prop, user=request.user, **data)
        if changed:
            old = str(before) if before else 'off'
            audit(request, 'UPDATE', f'Exchange rate of {prop.name}: {old} -> {entry}', target=entry, prop=prop,
                  extra={'before': old, 'after': str(entry)})
        return Response(rate_page(prop))
