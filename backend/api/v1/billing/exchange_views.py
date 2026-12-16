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
from apps.billing.exchange import convert, current_rate, rate_text, set_rate, usual_rate
from apps.billing.models import ExchangeRate
from apps.core.money import format_money, property_currency
from apps.properties.currency import room_prices
from apps.properties.models import Property

from .serializers import person_name


class RateSerializer(serializers.Serializer):
    """
    {"second_currency": "TZS", "unit_currency": "USD", "rate": "2500"}: 1 USD = 2,500 TZS.
    {"second_currency": ""}: take only the property's currency.
    A first rate and one far from the last need "confirm": true (409 confirm_rate without it).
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


# More than this away from the last rate of the same two currencies has to be confirmed
FAR = Decimal('0.2')


def rate_question(prop, data):
    """
    None, or what has to be confirmed before this rate is saved: the first rate of two
    currencies, or one far from the last. With amounts, because a rate that is upside
    down looks harmless as a number.
    """
    base, second = property_currency(prop), data['second_currency']
    if not second:
        return None
    unit, rate, usual = data['unit_currency'], data['rate'], ''
    new = rate_text(rate, unit, second if unit == base else base)
    last = ExchangeRate.objects.filter(property=prop, base_currency=base, second_currency=second).first()
    if last is None:
        code, text = 'first_rate', 'Check the rate before it is used for payments.'
        usual = usual_rate(rate, unit, second if unit == base else base)
        if usual:
            code, text = 'unusual_rate', f'{new} is far from the usual rate (about {usual}). Is it right?'
    else:
        old = last.rate if last.unit_currency == unit else 1 / last.rate
        if abs(rate / old - 1) <= FAR:
            return None
        code, text = 'far_rate', f'The new rate is very different from the last one ({last}).'
        if abs(rate * old - 1) <= FAR:
            text = f'This rate is the last one ({last}) turned round.'
    prices = room_prices(prop, limit=2)
    example = [
        {'owed': format_money(price, base), 'paid': format_money(convert(price, rate, unit, second), second)}
        for _name, price in prices] or [
        {'owed': format_money(100, base), 'paid': format_money(convert(100, rate, unit, second), second)}]
    return {'error': text, 'code': 'confirm_rate', 'reason': code, 'last': str(last) if last else None,
            'usual': usual or None, 'new': new, 'examples': example}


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
    were already taken: they keep the rate they were taken at. The first rate and one far
    from the last are answered with 409 and examples; send them again with "confirm": true.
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
        question = None if request.data.get('confirm') is True else rate_question(prop, serializer.validated_data)
        if question:
            return Response(question, status=status.HTTP_409_CONFLICT)
        before = current_rate(prop)
        entry, changed = set_rate(prop, user=request.user, **serializer.validated_data)
        if changed:
            old = str(before) if before else 'off'
            audit(request, 'UPDATE', f'Exchange rate of {prop.name}: {old} -> {entry}', target=entry, prop=prop,
                  extra={'before': old, 'after': str(entry)})
        return Response(rate_page(prop))
