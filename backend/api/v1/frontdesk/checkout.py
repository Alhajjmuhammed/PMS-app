"""Check-out as the API answers it: shared by the three check-out endpoints."""
from rest_framework import serializers
from rest_framework.response import Response

from api.audit import audit
from api.perms import PermissionDenied, denial_message, has_perm
from apps.core.money import money
from apps.frontdesk.models import CheckOut
from apps.frontdesk.services import FrontDeskError, check_out_bill, check_out_guest, prepare_check_out
from apps.poslink.services import NO_ANSWER, feature_on, open_at_restaurants

OVERRIDE = 'frontdesk.checkout_unpaid'


class UnpaidSerializer(serializers.Serializer):
    """Checking out a guest who still owes money, on purpose."""
    allow_unpaid = serializers.BooleanField(default=False)
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')


def refusal(error):
    return Response(error.body(), status=error.status)


def bill_response(request, reservation, prepare=False):
    """What the guest owes; ``prepare`` also charges the nights that are not posted yet."""
    try:
        bill = prepare_check_out(reservation.pk, request.user) if prepare else check_out_bill(reservation)
    except FrontDeskError as e:
        return refusal(e)
    open_there = open_at_restaurants(reservation)
    return Response({**bill, 'can_allow_unpaid': has_perm(request.user, OVERRIDE),
                     **({'restaurants': open_there} if open_there else {})})


def _restaurant_warnings(request, reservation):
    """
    Connected restaurants may still have open orders of the guest. The person at the desk
    has to confirm that ({"restaurant_checked": true}) before the guest leaves; a restaurant
    that cannot be asked never holds the guest up.
    """
    if request.data.get('restaurant_checked') is True:
        return []
    found = open_at_restaurants(reservation)
    busy = [f for f in found if f['orders'] or f['pending']]
    if busy:
        names = ', '.join(f['restaurant'] for f in busy)
        raise FrontDeskError(
            f'The restaurant ({names}) still has open orders of this guest. Settle them there first, or confirm that '
            'the guest may leave.', 'RESTAURANT_OPEN', 409, restaurants=found)
    return [{'code': 'RESTAURANT_NOT_ASKED', 'restaurant': f['restaurant'], 'message': NO_ANSWER} for f in found]


def check_out(request, reservation, **details):
    """
    Check out; returns (CheckOut, extra response fields). Raises FrontDeskError.
    The caller has checked that the reservation belongs to the user's hotel.
    """
    data = UnpaidSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    reason = None
    if data.validated_data['allow_unpaid']:
        if not has_perm(request.user, OVERRIDE):
            raise PermissionDenied(OVERRIDE, denial_message(request.user, OVERRIDE))
        reason = data.validated_data['reason'].strip()
        if not reason:
            raise FrontDeskError('Enter the reason for letting the guest leave without paying.',
                                 'REASON_REQUIRED', field='reason')
    left = CheckOut.objects.filter(check_in__reservation=reservation).exists()   # refused below
    warnings = [] if left else _restaurant_warnings(request, reservation)
    try:
        record, bill = check_out_guest(reservation.pk, request.user, unpaid_reason=reason, **details)
    except FrontDeskError as e:
        if e.code in ('UNPAID_BALANCE', 'OPEN_ORDERS'):
            e.extra['can_allow_unpaid'] = has_perm(request.user, OVERRIDE)
        raise

    if record.unpaid_amount:
        audit(request, 'UPDATE', f'{reservation.confirmation_number}: checked out with '
              f'{money(record.unpaid_amount, reservation.hotel)} '
              f'unpaid: {record.unpaid_reason}', target=record, prop=reservation.hotel,
              extra={'reservation': reservation.pk, 'amount': record.unpaid_amount, 'reason': record.unpaid_reason,
                     'folio': bill['folio_id']})
    if request.data.get('restaurant_checked') is True and feature_on(reservation.hotel):
        audit(request, 'UPDATE', f'{reservation.confirmation_number}: checked out after confirming the warning about '
              'the restaurant', target=record, prop=reservation.hotel)
    if bill and bill['credit'] != '0.00':
        warnings.append({
            'code': 'CREDIT', 'amount': bill['credit'], 'folio_id': bill['folio_id'],
            'message': f"The hotel owes the guest {money(bill['credit'], reservation.hotel)}. The folio stays open "
                       'until it is refunded.'})
    return record, {'warnings': warnings, 'unpaid_amount': f'{record.unpaid_amount:.2f}',
                    'points_earned': bill.get('points_earned', 0) if bill else 0,
                    'folio_id': bill['folio_id'] if bill else None}
