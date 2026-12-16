"""
Regression tests for billing / front desk / POS security and correctness fixes:
cross-property writes, server-computed money fields, room status checks,
invoice numbering and POS post-to-room tax.
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.billing.models import ChargeCode, Folio, FolioCharge, Invoice
from apps.frontdesk.models import CheckIn
from apps.guests.models import Guest
from apps.pos.models import MenuCategory, MenuItem, Outlet, POSOrder
from apps.properties.models import Property, TaxConfiguration
from apps.reservations.models import Reservation, ReservationRoom
from apps.rooms.models import Room, RoomType


def make_hotel(code):
    hotel = Property.objects.create(name=f'Hotel {code}', code=code, total_rooms=5)
    rt = RoomType.objects.create(hotel=hotel, name='Standard', code='STD',
                                 max_occupancy=2, base_rate=100)
    room = Room.objects.create(hotel=hotel, room_type=rt, room_number='101',
                               status='VC', is_active=True)
    room2 = Room.objects.create(hotel=hotel, room_type=rt, room_number='102',
                                status='VC', is_active=True)
    guest = Guest.objects.create(first_name='Ann', last_name=code, phone='1',
                                 email=f'ann@{code.lower()}.example.com', home_property=hotel)
    res = Reservation.objects.create(
        hotel=hotel, guest=guest, status='CONFIRMED',
        check_in_date=date.today(), check_out_date=date.today() + timedelta(days=2))
    ReservationRoom.objects.create(reservation=res, room_type=rt, rate_per_night=100,
                                   total_rate=200)
    return {'hotel': hotel, 'rt': rt, 'room': room, 'room2': room2, 'guest': guest, 'res': res}


def client_for(hotel, email, role='MANAGER'):
    user = User.objects.create_user(email=email, password='x-pass-123', first_name='A',
                                    last_name='B', role=role, assigned_property=hotel)
    c = APIClient()
    c.force_authenticate(user=user)
    return c, user


@pytest.fixture
def a():
    return make_hotel('AAA')


@pytest.fixture
def b():
    return make_hotel('BBB')


def check_in_payload(h):
    return {
        'reservation': h['res'].id, 'room': h['room'].id, 'guest': h['guest'].id,
        'expected_check_out': h['res'].check_out_date.isoformat(),
    }


class TestCheckIn:
    URL = '/api/v1/frontdesk/check-ins/'

    def test_check_in_own_property_works(self, a):
        c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        resp = c.post(self.URL, check_in_payload(a), format='json')
        assert resp.status_code == 201, resp.data
        a['room'].refresh_from_db()
        assert a['room'].status == 'OC'

    def test_cannot_check_in_other_property_reservation(self, a, b):
        c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        resp = c.post(self.URL, check_in_payload(b), format='json')
        assert resp.status_code == 400
        b['res'].refresh_from_db()
        b['room'].refresh_from_db()
        assert b['res'].status == 'CONFIRMED'
        assert b['room'].status == 'VC'

    def test_cannot_mix_room_and_reservation_of_different_properties(self, a, b):
        c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        payload = check_in_payload(a)
        payload['room'] = b['room'].id
        assert c.post(self.URL, payload, format='json').status_code == 400

    @pytest.mark.parametrize('status', ['OC', 'OD', 'OOO', 'OOS'])
    def test_unavailable_room_is_rejected(self, a, status):
        Room.objects.filter(pk=a['room'].pk).update(status=status)
        c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        assert c.post(self.URL, check_in_payload(a), format='json').status_code == 400

    def test_check_in_cannot_be_deleted(self, a):
        c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        ci = c.post(self.URL, check_in_payload(a), format='json').data
        assert c.delete(f"{self.URL}{ci['id']}/").status_code == 405
        assert CheckIn.objects.filter(pk=ci['id']).exists()

    def test_room_cannot_be_repointed_on_update(self, a):
        c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        ci = c.post(self.URL, check_in_payload(a), format='json').data
        resp = c.patch(f"{self.URL}{ci['id']}/", {'room': a['room2'].id}, format='json')
        assert resp.status_code == 400


class TestCheckOut:
    URL = '/api/v1/frontdesk/check-outs/'

    def _checked_in(self, h):
        return CheckIn.objects.create(
            reservation=h['res'], room=h['room'], guest=h['guest'],
            expected_check_out=h['res'].check_out_date, registration_number=f"REG-{h['hotel'].code}")

    def test_cannot_check_out_other_property_guest(self, a, b):
        ci = self._checked_in(b)
        c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        resp = c.post(self.URL, {'check_in': ci.id}, format='json')
        assert resp.status_code == 400
        b['room'].refresh_from_db()
        assert b['room'].status == 'VC'

    def test_money_comes_from_folio_not_client(self, a):
        ci = self._checked_in(a)
        folio = Folio.objects.create(folio_number='F-T1', reservation=a['res'], guest=a['guest'])
        code = ChargeCode.objects.create(code='ROOM', name='Room', category='ROOM', is_taxable=False)
        FolioCharge.objects.create(folio=folio, charge_code=code, description='Night',
                                   unit_price=Decimal('150'), quantity=1)
        c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        Reservation.objects.filter(pk=a['res'].pk).update(status='CHECKED_IN')
        body = {'check_in': ci.id, 'total_charges': '0', 'balance': '0'}
        resp = c.post(self.URL, body, format='json')
        assert resp.status_code == 409 and resp.data['amount'] == '150.00'   # a debt is not let go
        c, _ = client_for(a['hotel'], 'boss@a.example.com', 'MANAGER')
        resp = c.post(self.URL, {**body, 'allow_unpaid': True, 'reason': 'Pays later'}, format='json')
        assert resp.status_code == 201, resp.data
        assert Decimal(resp.data['total_charges']) == Decimal('150')
        assert Decimal(resp.data['balance']) == Decimal('150')

    def test_legacy_checkout_twice_is_rejected(self, a):
        ci = self._checked_in(a)
        Reservation.objects.filter(pk=a['res'].pk).update(status='CHECKED_IN')
        c, _ = client_for(a['hotel'], 'desk@a.example.com', 'FRONT_DESK')
        first = c.post('/api/v1/frontdesk/check-out/', {'check_in_id': ci.id}, format='json')
        assert first.status_code == 201, first.data
        again = c.post('/api/v1/frontdesk/check-out/', {'check_in_id': ci.id}, format='json')
        assert again.status_code == 400


class TestFolioAndInvoice:
    def test_folio_totals_and_status_cannot_be_patched(self, a):
        folio = Folio.objects.create(folio_number='F-T2', reservation=a['res'], guest=a['guest'],
                                     total_charges=Decimal('300'))
        c, _ = client_for(a['hotel'], 'acct@a.example.com', 'ACCOUNTANT')
        c.patch(f'/api/v1/billing/folios/{folio.id}/', {
            'total_charges': '0', 'total_payments': '9999', 'status': 'CLOSED'},
            format='json')
        folio.refresh_from_db()
        assert folio.total_charges == Decimal('300')
        assert folio.total_payments == Decimal('0')
        assert folio.status == 'OPEN'

    def test_invoice_numbers_unique_and_totals_from_folio(self, a):
        folio = Folio.objects.create(folio_number='F-T3', reservation=a['res'], guest=a['guest'])
        code = ChargeCode.objects.create(code='SPA', name='Spa', category='SPA', is_taxable=False)
        FolioCharge.objects.create(folio=folio, charge_code=code, description='Massage',
                                   unit_price=Decimal('80'), quantity=1)
        c, _ = client_for(a['hotel'], 'acct@a.example.com', 'ACCOUNTANT')
        body = {'folio': folio.id, 'bill_to_name': 'Ann', 'total': '1.00', 'status': 'PAID'}
        r1 = c.post('/api/v1/billing/invoices/', body, format='json')
        r2 = c.post('/api/v1/billing/invoices/', {**body, 'bill_to_name': 'Ann Ltd'}, format='json')
        assert r1.status_code == 201 and r2.status_code == 201, (r1.data, r2.data)
        assert r1.data['invoice_number'] != r2.data['invoice_number']
        assert r1.data['invoice_number'].startswith('INV-AAA-')
        assert Decimal(r1.data['total']) == Decimal('80')
        assert r1.data['status'] == 'DRAFT'

    def test_invoice_for_other_property_folio_rejected(self, a, b):
        folio = Folio.objects.create(folio_number='F-T4', reservation=b['res'], guest=b['guest'])
        c, _ = client_for(a['hotel'], 'acct@a.example.com', 'ACCOUNTANT')
        resp = c.post('/api/v1/billing/invoices/', {'folio': folio.id, 'bill_to_name': 'X'},
                      format='json')
        assert resp.status_code == 404

    def test_invoice_pay_bad_input_is_400(self, a):
        folio = Folio.objects.create(folio_number='F-T5', reservation=a['res'], guest=a['guest'])
        inv = Invoice.objects.create(invoice_number='INV-X1', folio=folio, bill_to_name='Ann',
                                     total=Decimal('50'))
        c, _ = client_for(a['hotel'], 'acct@a.example.com', 'ACCOUNTANT')
        url = f'/api/v1/billing/invoices/{inv.id}/pay/'
        assert c.post(url, {'amount': 'abc'}, format='json').status_code == 400
        assert c.post(url, {'amount': '-5'}, format='json').status_code == 400
        assert c.post(url, {'amount': '10', 'payment_method': 'BITCOIN'},
                      format='json').status_code == 400
        assert c.post(url, {'amount': '10', 'payment_method': 'CASH'},
                      format='json').status_code == 200

    def test_only_admin_can_change_charge_codes(self, a):
        mgr, _ = client_for(a['hotel'], 'mgr@a.example.com', 'MANAGER')
        assert mgr.post('/api/v1/billing/charge-codes/', {
            'code': 'MINI', 'name': 'Minibar', 'category': 'MINIBAR'}, format='json').status_code == 403
        assert mgr.get('/api/v1/billing/charge-codes/').status_code == 200
        # Dec 2026: charge codes are global master data -> system admin only
        adm, _ = client_for(a['hotel'], 'adm@a.example.com', 'ADMIN')
        assert adm.post('/api/v1/billing/charge-codes/', {
            'code': 'MINI', 'name': 'Minibar', 'category': 'MINIBAR'}, format='json').status_code == 403
        root = APIClient()
        root.force_authenticate(User.objects.create_superuser(email='root@a.example.com', password='x-pass-123'))
        assert root.post('/api/v1/billing/charge-codes/', {
            'code': 'MINI', 'name': 'Minibar', 'category': 'MINIBAR'}, format='json').status_code == 201


class TestPOS:
    def _menu(self, hotel):
        outlet = Outlet.objects.create(property=hotel, name='Bar', code='BAR', outlet_type='BAR')
        cat = MenuCategory.objects.create(outlet=outlet, name='Drinks')
        item = MenuItem.objects.create(category=cat, name='Juice', price=Decimal('50'),
                                       is_taxable=True)
        return outlet, item

    def test_order_with_other_property_check_in_rejected(self, a, b):
        ci_b = CheckIn.objects.create(reservation=b['res'], room=b['room'], guest=b['guest'],
                                      expected_check_out=b['res'].check_out_date,
                                      registration_number='REG-B')
        outlet, item = self._menu(a['hotel'])
        c, _ = client_for(a['hotel'], 'pos@a.example.com', 'POS_STAFF')
        resp = c.post('/api/v1/pos/orders/', {
            'outlet': outlet.id, 'check_in': ci_b.id,
            'items': [{'menu_item': item.id, 'quantity': 1}]}, format='json')
        assert resp.status_code == 400
        assert POSOrder.objects.count() == 0

    def test_post_to_room_charges_tax_once(self, a):
        TaxConfiguration.objects.create(property=a['hotel'], name='VAT', code='VAT', rate=10,
                                        applies_to_services=True, applies_to_room=False)
        ci = CheckIn.objects.create(reservation=a['res'], room=a['room'], guest=a['guest'],
                                    expected_check_out=a['res'].check_out_date,
                                    registration_number='REG-A')
        folio = Folio.objects.create(folio_number='F-T6', reservation=a['res'], guest=a['guest'])
        outlet, item = self._menu(a['hotel'])
        c, _ = client_for(a['hotel'], 'pos@a.example.com', 'POS_STAFF')
        order = c.post('/api/v1/pos/orders/', {
            'outlet': outlet.id, 'check_in': ci.id,
            'items': [{'menu_item': item.id, 'quantity': 2}]}, format='json')
        assert order.status_code == 201, order.data
        assert Decimal(order.data['total']) == Decimal('110')
        resp = c.post(f"/api/v1/pos/orders/{order.data['id']}/post-to-room/")
        assert resp.status_code == 200, resp.data
        folio.refresh_from_db()
        assert folio.total_charges + folio.total_taxes == Decimal('110')

    def test_order_item_price_comes_from_menu(self, a):
        outlet, item = self._menu(a['hotel'])
        order = POSOrder.objects.create(outlet=outlet)
        c, _ = client_for(a['hotel'], 'pos@a.example.com', 'POS_STAFF')
        resp = c.post('/api/v1/pos/order-items/', {
            'order': order.id, 'menu_item': item.id, 'quantity': 1, 'unit_price': '0.01'},
            format='json')
        assert resp.status_code == 201, resp.data
        order.refresh_from_db()
        assert order.subtotal == Decimal('50')

    def test_closed_order_cannot_be_deleted_or_extended(self, a):
        outlet, item = self._menu(a['hotel'])
        order = POSOrder.objects.create(outlet=outlet, status='CLOSED')
        c, _ = client_for(a['hotel'], 'mgr@a.example.com', 'MANAGER')
        assert c.delete(f'/api/v1/pos/orders/{order.id}/').status_code == 400
        resp = c.post('/api/v1/pos/order-items/', {
            'order': order.id, 'menu_item': item.id, 'quantity': 1}, format='json')
        assert resp.status_code == 400

    def test_discount_recalculates_total(self, a):
        outlet, item = self._menu(a['hotel'])
        c, _ = client_for(a['hotel'], 'pos@a.example.com', 'POS_STAFF')
        order = c.post('/api/v1/pos/orders/', {
            'outlet': outlet.id, 'items': [{'menu_item': item.id, 'quantity': 2}]},
            format='json').data
        # Dec 2026: changing the discount of an order needs pos.discount (managers)
        resp = c.patch(f"/api/v1/pos/orders/{order['id']}/", {'discount': '20'}, format='json')
        assert resp.status_code == 403
        assert resp.data['permission'] == 'pos.discount'
        mgr, _ = client_for(a['hotel'], 'mgr@a.example.com', 'MANAGER')
        resp = mgr.patch(f"/api/v1/pos/orders/{order['id']}/", {'discount': '20'}, format='json')
        assert resp.status_code == 200, resp.data
        assert POSOrder.objects.get(pk=order['id']).total == Decimal('80')

    def test_category_in_other_property_outlet_rejected(self, a, b):
        outlet_b, _ = self._menu(b['hotel'])
        # Dec 2026: creating menu categories needs pos.menu (managers by default)
        c, _ = client_for(a['hotel'], 'mgr@a.example.com', 'MANAGER')
        resp = c.post('/api/v1/pos/categories/', {'outlet': outlet_b.id, 'name': 'Hack'},
                      format='json')
        assert resp.status_code == 400
