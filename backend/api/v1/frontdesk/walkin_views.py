"""Walk-in guests: what they can have now, and checking one in with one request."""
from decimal import Decimal

from django.db import transaction
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.idempotency import send_once
from api.perms import HasPerm, require_perm
from apps.billing.payments import PaymentError
from apps.core.money import property_currency
from apps.frontdesk.models import CheckIn
from apps.frontdesk.services import FrontDeskError
from apps.frontdesk.walkin import MAX_NIGHTS, walk_in, walk_in_choices
from api.v1.billing.serializers import AddPaymentSerializer
from api.v1.guests.serializers import GuestCreateSerializer

PEOPLE = {'min_value': 0, 'max_value': 50}


class StaySerializer(serializers.Serializer):
    nights = serializers.IntegerField(min_value=1, max_value=MAX_NIGHTS)
    adults = serializers.IntegerField(**{**PEOPLE, 'min_value': 1}, default=1)
    children = serializers.IntegerField(**PEOPLE, default=0)
    # Agreed at the desk, for every night, before tax; empty: the hotel's price
    rate = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0'), required=False,
                                    allow_null=True, default=None)

    def validate(self, data):
        if data['rate'] is not None and data['rate'] * data['nights'] > Decimal('9999999999.99'):
            raise serializers.ValidationError({'rate': 'This amount is too large.'})
        return data


class WalkInSerializer(StaySerializer):
    guest_id = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    guest = GuestCreateSerializer(required=False, allow_null=True)
    # There is a guest with this phone number, and this is really somebody else
    same_phone_ok = serializers.BooleanField(default=False)
    room_id = serializers.IntegerField(min_value=1)
    dirty_ok = serializers.BooleanField(default=False)
    id_type = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    id_number = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True, default='')
    # The total with tax the guest was told
    expected_total = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    payment = AddPaymentSerializer(required=False, allow_null=True)

    def validate(self, data):
        data = super().validate(data)
        if bool(data.get('guest_id')) == bool(data.get('guest')):
            raise serializers.ValidationError({'guest': 'Choose a guest or enter a new one.'})
        return data


def _answer(check_in):
    reservation = check_in.reservation
    folio = getattr(reservation, 'folio', None)
    return {
        'id': check_in.pk, 'reservation_id': reservation.pk, 'confirmation_number': reservation.confirmation_number,
        'guest_id': check_in.guest_id, 'guest_name': f'{check_in.guest.first_name} {check_in.guest.last_name}'.strip(),
        'room_number': check_in.room.room_number, 'check_out_date': reservation.check_out_date,
        'folio_id': folio.pk if folio else None, 'folio_number': folio.folio_number if folio else None,
        'currency': property_currency(reservation.hotel),
        'paid': f'{folio.total_payments:.2f}' if folio else '0.00',
    }


class WalkInCheckInView(APIView):
    """
    GET ?nights=&adults=&children=&rate=: the room types, their price for this stay and
    the free rooms. POST: guest, booking, room, bill and (optional) payment at once, or
    nothing at all. Send an idempotency key: a second press answers with the same stay.
    """
    permission_classes = [IsAuthenticated, HasPerm]

    def _hotel(self, request):
        if request.user.assigned_property is None:
            raise serializers.ValidationError({'detail': 'Choose a property first.'})
        return request.user.assigned_property

    def get(self, request):
        hotel = self._hotel(request)
        query = {k: v for k, v in request.query_params.items() if v != ''}
        stay = StaySerializer(data=query)
        stay.is_valid(raise_exception=True)
        return Response(walk_in_choices(hotel, **stay.validated_data))

    def post(self, request):
        hotel = self._hotel(request)
        require_perm(request, 'reservations.create')   # it is a booking too
        serializer = WalkInSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        payment = data.pop('payment', None)
        if payment:
            require_perm(request, 'billing.payment')
            payment = {
                'amount': payment['amount'], 'method': payment['payment_method'],
                'reference': payment.get('reference_number', ''), 'card_last_four': payment.get('card_last_four', ''),
                'notes': payment.get('notes', ''), 'currency': payment.get('currency', ''),
                'rate_id': payment.get('rate_id')}

        def make():
            try:
                with transaction.atomic():   # a refused payment takes the check-in back too
                    check_in, _folio, _paid = walk_in(hotel, request.user, new_guest=data.pop('guest', None),
                                                      payment=payment, **data)
            except (FrontDeskError, PaymentError) as e:
                return Response(e.body(), status=e.status)
            return Response(_answer(CheckIn.objects.select_related('reservation__hotel', 'guest', 'room').get(
                pk=check_in.pk)), status=status.HTTP_201_CREATED)

        def again(pk):
            found = CheckIn.objects.select_related('reservation__hotel', 'guest', 'room').filter(
                pk=pk, reservation__hotel=hotel).first()
            return found and _answer(found)

        return send_once(request, 'walk_in', hotel, make, again)
