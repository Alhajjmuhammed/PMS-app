"""The hotel's taxes: what can be set up where it is, and what was charged in a period."""
from datetime import timedelta

from django.http import HttpResponse
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.params import parse_date
from api.perms import HasPerm
from apps.billing.documents import tax_breakdown
from apps.billing.models import RESTAURANT_CATEGORY, FolioCharge
from apps.billing.reporting import _of_property
from apps.core.business_date import property_today
from apps.core.money import property_currency
from apps.payroll.reports import safe_cell
from apps.properties.tax_suggestions import advice


class _TaxView(APIView):
    permission_classes = [IsAuthenticated, HasPerm]

    @property
    def prop(self):
        prop = self.request.user.assigned_property
        if prop is None:
            raise ValidationError({'detail': 'Choose a property first.'})
        return prop


class TaxAdviceView(_TaxView):
    """Taxes to add where the hotel is (an offer, nothing is saved), and warnings about those it has."""
    required_perms = {'GET': 'property.view'}

    def get(self, request):
        return Response(advice(self.prop))


class TaxListView(_TaxView):
    """
    Each tax charged on the bills between ?start_date= and ?end_date= (default: this month), by
    the date of the charges, less discounts and voided charges; ?file=csv. Not what connected
    restaurants charged. A working list, not a tax return.
    """
    required_perms = {'GET': 'reports.financial'}

    def get(self, request):
        prop = self.prop
        end = parse_date(request.query_params, 'end_date', default=property_today(prop))
        start = parse_date(request.query_params, 'start_date', default=end.replace(day=1))
        if start > end:
            raise ValidationError({'detail': 'The start date is after the end date.'})
        if end - start > timedelta(days=366):
            raise ValidationError({'detail': 'Choose a period of at most one year.'})
        charges = FolioCharge.objects.filter(_of_property(prop), charge_date__range=(start, end)).exclude(
            charge_code__category=RESTAURANT_CATEGORY).select_related('charge_code').order_by('charge_date', 'pk')
        taxes = [t for t in prop.taxes.all() if t.is_active]
        rows = [{'name': t['name'], 'rate': t['rate'], 'taxable': f"{t['taxable']:.2f}", 'amount': f"{t['amount']:.2f}",
                 'guest_nights': t['detail']['values']['count'] if 'detail' in t else ''}
                for t in tax_breakdown(charges, taxes)]
        data = {
            'start_date': start.isoformat(), 'end_date': end.isoformat(), 'currency': property_currency(prop), 'results': rows,
            'charges_total': f'{sum((c.amount for c in charges), 0):.2f}',
            'tax_total': f'{sum((c.tax_amount for c in charges), 0):.2f}',
        }
        return self.csv(data) if request.query_params.get('file') == 'csv' else Response(data)

    def csv(self, data):
        import csv
        response = HttpResponse('﻿', content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="taxes_{data["start_date"]}_{data["end_date"]}.csv"'
        write = csv.writer(response).writerow
        write(['Tax', 'Rate (%)', 'Charges', 'Guest nights', 'Tax charged', 'Currency'])
        for r in data['results']:
            write([safe_cell(r['name']), r['rate'] or '', r['taxable'] if not r['guest_nights'] else '', r['guest_nights'],
                   r['amount'], data['currency']])
        write(['Total', '', data['charges_total'], '', data['tax_total'], data['currency']])
        return response
