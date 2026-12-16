"""
Money figures in reports need reports.financial (Dec 2026).

Reports open to reports.view (dashboard, daily, summary, occupancy, statistics, generated
reports...) also carry revenue, ADR, RevPAR and payment totals. For people without
reports.financial those values are answered as null - the keys stay, so the web and
mobile screens keep working and simply show no amount.

    class MyReport(FinancialRedactionMixin, APIView): ...   # redacts every 2xx answer
"""
from rest_framework.exceptions import ValidationError
from rest_framework.generics import GenericAPIView

from api.perms import has_perm

FINANCIAL_PERMISSION = 'reports.financial'

# Keys holding money (or money derived) figures anywhere in a report answer.
FINANCIAL_KEYS = frozenset({
    'revenue', 'revenue_today', 'total_revenue', 'room_revenue', 'fb_revenue', 'other_revenue',
    'total_room_revenue', 'adr', 'revpar', 'avg_adr', 'avg_revpar', 'payments_collected',
    'total_payments', 'total_amount', 'tax_amount', 'base_avg_revenue', 'forecasted_revenue',
    'total_forecasted', 'total_revenue_this_month', 'payments_by_currency', 'received_by_currency',
    'money_received', 'money_received_today', 'restaurant_charged', 'received_with_restaurant',
})


def may_see_financial(user):
    return has_perm(user, FINANCIAL_PERMISSION)


def mixed_currencies(user):
    """
    Whether a report for this person would add amounts of different currencies: a system
    admin who has not chosen a hotel gets the figures of all of them together.
    """
    from apps.properties.models import Property
    return user.assigned_property is None and Property.objects.order_by().values('currency').distinct().count() > 1


def refuse_mixed(user):
    if mixed_currencies(user):
        raise ValidationError({'error': 'Choose a property first.', 'code': 'mixed_currencies'})


def redact(data):
    """A copy of data with every FINANCIAL_KEYS value set to None (dicts / lists, any depth)."""
    if isinstance(data, dict):
        return {k: (None if k in FINANCIAL_KEYS else redact(v)) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [redact(v) for v in data]
    return data


def redact_for(user, data):
    return data if may_see_financial(user) else redact(data)


class FinancialRedactionMixin:
    """
    Answers 2xx data with the money figures nulled for users without reports.financial, and
    where they would be a sum over hotels of different currencies (lists are per hotel).
    """

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        data = getattr(response, 'data', None)
        if data is not None and 200 <= response.status_code < 300 and isinstance(data, (dict, list)):
            sums = request.method == 'GET' and not isinstance(self, GenericAPIView)
            if not may_see_financial(request.user) or (sums and mixed_currencies(request.user)):
                response.data = redact(data)   # finalize_response runs before rendering
        return response
