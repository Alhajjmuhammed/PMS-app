"""
The hotel's side of the connection with a restaurant POS: the plan and the connections (the
system admin), the hotel's settings, one guest's settings, the statement.

For a hotel without the plan these pages do not exist (404), whoever asks.
"""
import csv
from io import StringIO

from django.http import Http404, HttpResponse
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.audit import audit
from api.endpoint_perms import SUPERUSER
from api.perms import HasPerm, has_perm, is_system_admin
from api.v1.permissions.views import _property
from apps.billing.exchange import current_rate
from apps.billing.invoice_sw import translator
from apps.core.business_date import property_today, property_tz
from apps.core.money import property_currency
from apps.frontdesk.models import CheckIn
from apps.poslink import client, order_copy, order_pdf, services
from apps.poslink.models import LinkSettings, PosLink, RoomCharge, StaySettings
from apps.poslink.services import LinkRefused, amount_text
from apps.properties.models import Property


class _StaffView(APIView):
    permission_classes = [IsAuthenticated, HasPerm]

    def handle_exception(self, exc):
        if isinstance(exc, LinkRefused):
            response = Response(exc.body(), status=exc.status)
            response.exception = True
            return response
        return super().handle_exception(exc)

    def hotel(self, request):
        """The hotel worked on; 404 without the plan, and for its staff before a restaurant is connected."""
        prop = _property(request)
        if prop is None or prop.plan != Property.Plan.ALL_IN_ONE:
            raise Http404
        if not is_system_admin(request.user) and not services.feature_on(prop):
            raise Http404
        return prop

    def link(self, request, pk):
        return get_object_or_404(PosLink.objects.select_related('property'), pk=pk, property=self.hotel(request))


# ── the system admin: plan and connections ───────────────────────────────────

class PlanView(_StaffView):
    """GET the hotel's plan; PUT {"plan", "confirm"}. Not shown to anybody else."""
    required_perms = {'GET': SUPERUSER, 'PUT': SUPERUSER}

    def answer(self, prop):
        return Response({
            'property': {'id': prop.pk, 'name': prop.name}, 'plan': prop.plan,
            'plans': [{'value': v, 'label': str(label)} for v, label in Property.Plan.choices],
            'small_pos': services.small_pos(prop),
            'connected': sum(link.is_connected for link in prop.pos_links.all()),
        })

    def get(self, request):
        return self.answer(_property(request))

    def put(self, request):
        prop = _property(request)
        before = services.set_plan(prop, request.data.get('plan'), confirm=request.data.get('confirm') is True)
        prop.refresh_from_db()
        if before != prop.plan:
            audit(request, 'UPDATE', f'Plan of {prop.name}: {before or "not chosen"} -> {prop.plan}', target=prop,
                  prop=prop, extra={'before': before, 'after': prop.plan})
        return self.answer(prop)


def link_info(link):
    state = 'connected' if link.is_connected else 'disconnected' if link.disconnected_at else 'waiting'
    return {
        'id': link.pk, 'name': link.name, 'state': state, 'address': link.base_url, 'currency': link.currency,
        'connected_at': link.connected_at, 'disconnected_at': link.disconnected_at, 'last_call_at': link.last_call_at,
        'code_until': link.pending_until,
    }


def _code_answer(link, code):
    response = Response({'link': link_info(link), 'code': code, 'valid_until': link.pending_until}, status=201)
    response['Cache-Control'] = 'no-store'
    return response


class LinkCreateView(_StaffView):
    """A code for a new restaurant. It is in this one answer only: no other answer or log holds it."""
    required_perms = {'POST': SUPERUSER}

    def post(self, request):
        link, code = services.make_code(self.hotel(request), request.user)
        audit(request, 'CREATE', 'Code made to connect a restaurant', target=link, prop=link.property)
        return _code_answer(link, code)


class LinkCodeView(_StaffView):
    """A new code for the same connection: the key in use changes when the code is used."""
    required_perms = {'POST': SUPERUSER}

    def post(self, request, pk):
        link = self.link(request, pk)
        link, code = services.make_code(link.property, request.user, link)
        audit(request, 'UPDATE', f'New code made for {link}', target=link, prop=link.property)
        return _code_answer(link, code)


class LinkDisconnectView(_StaffView):
    """
    End a connection. Charges the restaurant still waits for, or a restaurant that cannot be
    asked, have to be confirmed ({"confirm": true}).
    """
    required_perms = {'POST': SUPERUSER}

    def post(self, request, pk):
        link = self.link(request, pk)
        waiting, asked = services.waiting_charges(link) if link.is_connected else ([], True)
        if (waiting or not asked) and request.data.get('confirm') is not True:
            raise LinkRefused(
                'The restaurant still waits for an answer for some charges.' if waiting else
                'The restaurant system could not be asked whether charges are still open.',
                'CONFIRM', waiting=waiting, asked=asked)
        link = services.disconnect(link)
        audit(request, 'UPDATE', f'Restaurant disconnected: {link}', target=link, prop=link.property,
              extra={'waiting': waiting, 'asked': asked})
        return Response({'link': link_info(link), 'waiting': waiting, 'asked': asked})


# ── the hotel ────────────────────────────────────────────────────────────────

class SettingsSerializer(serializers.ModelSerializer):
    stay_limit = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, allow_null=True, required=False)

    class Meta:
        model = LinkSettings
        fields = ['enabled', 'stay_limit', 'receipt_by']


class OverviewView(_StaffView):
    """The connected restaurants and the hotel's own settings."""
    required_perms = {'GET': 'property.settings', 'PATCH': 'property.settings'}

    def answer(self, request, prop):
        rate = current_rate(prop)
        return Response({
            'settings': SettingsSerializer(services.settings_of(prop)).data,
            'currency': property_currency(prop), 'second_currency': rate.second_currency if rate else None,
            'links': [link_info(link) for link in prop.pos_links.all()],
            'off_because': services.hotel_off(prop),
            'can_connect': is_system_admin(request.user),
            'can_see_statement': has_perm(request.user, 'billing.view'),
        })

    def get(self, request):
        return self.answer(request, self.hotel(request))

    def patch(self, request):
        prop = self.hotel(request)
        row, _made = LinkSettings.objects.get_or_create(property=prop)
        data = SettingsSerializer(row, data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        before = {f: getattr(row, f) for f in data.validated_data}
        row = data.save()
        changes = {f: [str(before[f]), str(getattr(row, f))] for f in before if before[f] != getattr(row, f)}
        if changes:
            audit(request, 'UPDATE', 'Charges to rooms changed: ' + ', '.join(sorted(changes)), target=row, prop=prop,
                  extra={'changes': changes})
        return self.answer(request, prop)


class LinkTestView(_StaffView):
    required_perms = {'POST': 'property.settings'}

    def post(self, request, pk):
        link = self.link(request, pk)
        if not link.is_connected:
            raise LinkRefused('This restaurant is not connected.', 'LINK_OFF')
        return Response(services.test_link(link))


class StaySerializer(serializers.ModelSerializer):
    limit = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, allow_null=True, required=False)

    class Meta:
        model = StaySettings
        fields = ['no_charges', 'limit']


class StayView(_StaffView):
    """Room charges of one guest, by reservation: may he charge, how much, how much so far."""
    required_perms = {'GET': 'frontdesk.view', 'PATCH': 'frontdesk.checkin'}

    def check_in(self, request, pk):
        return get_object_or_404(CheckIn.objects.select_related('reservation__hotel'), reservation_id=pk,
                                 reservation__hotel=self.hotel(request))

    def answer(self, request, check_in):
        prop = check_in.reservation.hotel
        own = StaySettings.objects.filter(check_in=check_in).first() or StaySettings(check_in=check_in)
        hotel = services.settings_of(prop)
        return Response({
            'enabled': hotel.enabled, 'no_charges': own.no_charges, 'limit': amount_text(own.limit),
            'hotel_limit': amount_text(hotel.stay_limit), 'charged': amount_text(services.charged(check_in)),
            'limit_left': amount_text(services.limit_left(check_in)), 'currency': property_currency(prop),
            'can_change': has_perm(request.user, 'frontdesk.checkin') and self.is_here(check_in),
        })

    @staticmethod
    def is_here(check_in):
        return check_in.reservation.status == 'CHECKED_IN'

    def get(self, request, pk):
        return self.answer(request, self.check_in(request, pk))

    def patch(self, request, pk):
        check_in = self.check_in(request, pk)
        if not self.is_here(check_in):
            raise LinkRefused('The guest is not staying in the hotel.', 'NOT_IN_HOUSE')
        row, _made = StaySettings.objects.get_or_create(check_in=check_in)
        data = StaySerializer(row, data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        before = {f: getattr(row, f) for f in data.validated_data}
        row = data.save()
        changes = {f: [str(before[f]), str(getattr(row, f))] for f in before if before[f] != getattr(row, f)}
        if changes:
            audit(request, 'UPDATE', f'{check_in.reservation.confirmation_number}: charges to the room changed: '
                  + ', '.join(sorted(changes)), target=check_in, prop=check_in.reservation.hotel,
                  extra={'changes': changes})
        return self.answer(request, check_in)


# ── statement ────────────────────────────────────────────────────────────────

CSV_COLUMNS = (
    ('Date', 'at'), ('Restaurant', 'restaurant'), ('Outlet', 'outlet'), ('Order', 'order_number'), ('Room', 'room'),
    ('Guest', 'guest'), ('Folio', 'folio_number'), ('Cashier', 'cashier'), ('Amount', 'amount'),
    ('Currency', 'currency'), ('Amount on the bill', 'amount_posted'), ('Hotel currency', 'currency_posted'),
    ('Exchange rate', 'rate_text'),
    ('Status', None), ('Taken back', 'reversed_at'), ('Reason', 'reverse_reason'), ('Key', 'key'),
)


def _cell(value):
    """Text from outside must not become a formula in a spreadsheet."""
    text = '' if value is None else str(value)
    return f"'{text}" if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text


class StatementView(_StaffView):
    """Charges from the restaurants between two days, with totals; ?export=csv (&lang=sw) for a file."""
    required_perms = {'GET': 'billing.view'}

    def get(self, request):
        prop = self.hotel(request)
        params = request.query_params
        start, end = services.parse_days(params, property_today(prop))
        link = None
        if params.get('link'):
            if not params['link'].isdigit():
                raise Http404
            link = get_object_or_404(PosLink, pk=int(params['link'][:18]), property=prop)
        data = services.statement(prop, start, end, link)
        if params.get('export') == 'csv':
            return self.file(data, start, end, translator(params.get('lang')))
        return Response({**data, 'from': start.isoformat(), 'to': end.isoformat(),
                         'links': [{'id': x.pk, 'name': str(x), 'connected': x.is_connected}
                                   for x in prop.pos_links.filter(connected_at__isnull=False)]})

    def file(self, data, start, end, tr):
        out = StringIO()
        writer = csv.writer(out)
        writer.writerow([tr(title) for title, _name in CSV_COLUMNS])
        for row in data['charges']:
            writer.writerow([tr('Taken back' if row['reversed'] else 'On the bill') if name is None else _cell(row[name])
                             for _title, name in CSV_COLUMNS])
        for of in (data, *data['other_totals']):
            for title, name in (('Total', 'total'), ('Taken back', 'taken_back'), ('Total on bills', 'net_total')):
                writer.writerow([tr(title), *[''] * 9, of[name], of['currency']])
        response = HttpResponse('﻿' + out.getvalue(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="restaurant_charges_{start}_{end}.csv"'
        return response


class DifferencesView(_StaffView):
    """Compare with the restaurant's own list."""
    required_perms = {'GET': 'billing.view'}

    def get(self, request, pk):
        link = self.link(request, pk)
        start, end = services.parse_days(request.query_params, property_today(link.property), longest=92)
        if not link.is_connected:
            raise LinkRefused('This restaurant is not connected.', 'LINK_OFF')
        try:
            found = services.differences(link, start, end)
        except client.LinkError as exc:
            raise LinkRefused(
                'The restaurant system cannot send its list yet. Check the differences there.'
                if exc.status == 404 else services.trouble(link, exc), 'NO_ANSWER') from None
        return Response({**found, 'from': start.isoformat(), 'to': end.isoformat()})


# ── the order behind a charge ────────────────────────────────────────────────

def _own_charge(request, pk):
    """
    A charge on a bill of the caller's hotel, as the bills themselves (a system admin who chose no
    hotel: any). It stays readable when the hotel has no restaurant any more: so does the bill.
    """
    charges = RoomCharge.objects.exclude(state=RoomCharge.State.BURNED).select_related('link__property', 'folio')
    prop = request.user.assigned_property
    if prop or not is_system_admin(request.user):
        charges = charges.filter(link__property=prop)
    charge = charges.filter(pk=pk).first()
    if charge is None:
        raise NotFound('This restaurant order was not found.')
    return charge


class OrderView(_StaffView):
    """What the guest ordered, for one restaurant line on a bill."""
    required_perms = {'GET': 'billing.view'}

    def get(self, request, pk):
        return Response(order_copy.view(_own_charge(request, pk)))


def _printed(request, charge):
    audit(request, 'PRINT', f'Copy of restaurant order {charge.order_number} printed, room {charge.room}',
          target=charge, prop=charge.link.property, extra={'folio': charge.folio and charge.folio.folio_number})


class OrderPrintedView(_StaffView):
    """Called when somebody prints the copy: it is written to the audit log."""
    required_perms = {'POST': 'billing.view'}

    def post(self, request, pk):
        charge = _own_charge(request, pk)
        _printed(request, charge)
        return Response({'ok': True})


class OrderPdfView(_StaffView):
    """The copy as a PDF for the phone app, ?paper=a4|80mm|58mm&lang=sw. Getting it is in the audit log like printing it."""
    required_perms = {'GET': 'billing.view'}

    def get(self, request, pk):
        charge = _own_charge(request, pk)
        paper, lang = request.query_params.get('paper', 'a4'), request.query_params.get('lang', 'en')
        if paper not in order_pdf.PAPERS:
            raise ValidationError({'paper': 'Choose a paper: A4, 80 mm or 58 mm.'})
        prop = charge.link.property
        file = order_pdf.render(order_copy.view(charge), timezone.localtime(timezone=property_tz(prop)), lang, paper)
        _printed(request, charge)
        response = HttpResponse(file, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="restaurant_order_copy_{charge.pk}.pdf"'
        response['Cache-Control'] = 'no-store'
        return response
