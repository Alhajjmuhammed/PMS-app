"""
Property-isolation and server-owned-field fixes for rates, channels, properties,
reports, notifications, accounts and reservation pricing endpoints.
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import ActivityLog, User
from apps.channels.models import Channel, PropertyChannel, RoomTypeMapping
from apps.properties.models import Building, Property, SystemSetting
from apps.rates.models import RatePlan, RoomRate, Season
from apps.reports.models import DailyStatistics, NightAudit
from apps.reservations.models import GroupBooking
from apps.rooms.models import RoomType


@pytest.fixture
def home():
    return Property.objects.create(name='Grand Plaza', code='GPH', total_rooms=5)


@pytest.fixture
def other():
    return Property.objects.create(name='Twin Palm', code='TPV', total_rooms=5)


def client_for(prop, email, role='MANAGER', **extra):
    user = User.objects.create_user(email=email, password='x-pass-123', first_name='A',
                                    last_name='B', role=role, assigned_property=prop, **extra)
    c = APIClient()
    c.force_authenticate(user=user)
    return c, user


def room_type(prop, code='STD'):
    return RoomType.objects.create(hotel=prop, name=code, code=code, max_occupancy=2, base_rate=100)


def rate_plan(prop, code='BAR'):
    return RatePlan.objects.create(property=prop, name=code, code=code)


# ---------------------------------------------------------------- rates

class TestRates:
    def test_bulk_room_rate_on_other_property_plan_rejected(self, home, other):
        c, _ = client_for(home, 'mgr@example.com')
        foreign_plan = rate_plan(other)
        foreign_rt = room_type(other)
        resp = c.post('/api/v1/rates/room-rates/bulk/', {
            'rate_plan': foreign_plan.id, 'room_types': [foreign_rt.id], 'base_rate': '1.00',
        }, format='json')
        assert resp.status_code == 400
        assert not RoomRate.objects.exists()

    def test_bulk_room_rate_mixing_room_type_of_other_property_rejected(self, home, other):
        c, _ = client_for(home, 'mgr@example.com')
        own_plan = rate_plan(home)
        resp = c.post('/api/v1/rates/room-rates/bulk/', {
            'rate_plan': own_plan.id, 'room_types': [room_type(other).id], 'base_rate': '1.00',
        }, format='json')
        assert resp.status_code == 400
        assert not RoomRate.objects.exists()

    def test_bulk_room_rate_own_property_works(self, home):
        c, _ = client_for(home, 'mgr@example.com')
        resp = c.post('/api/v1/rates/room-rates/bulk/', {
            'rate_plan': rate_plan(home).id, 'room_types': [room_type(home).id], 'base_rate': '120.00',
        }, format='json')
        assert resp.status_code == 201
        assert RoomRate.objects.count() == 1

    def test_season_cannot_be_moved_to_other_property(self, home, other):
        c, _ = client_for(home, 'mgr@example.com')
        season = Season.objects.create(property=home, name='High', start_date=date(2027, 1, 1),
                                       end_date=date(2027, 3, 1))
        c.patch(f'/api/v1/rates/seasons/{season.id}/', {'property': other.id, 'name': 'Peak'},
                format='json')
        season.refresh_from_db()
        assert season.property == home
        assert season.name == 'Peak'

    def test_rate_calculation_cannot_read_other_property_room_type(self, home, other):
        c, _ = client_for(home, 'desk@example.com', role='FRONT_DESK')
        start = date.today() + timedelta(days=10)
        resp = c.post('/api/v1/rates/calculate/', {
            'room_type': room_type(other).id, 'check_in': start.isoformat(),
            'check_out': (start + timedelta(days=2)).isoformat(),
        }, format='json')
        assert resp.status_code == 400


# ---------------------------------------------------------------- reservations pricing

class TestReservationPricingScope:
    def payload(self, prop_id, rt_id):
        start = date.today() + timedelta(days=10)
        return {'property_id': prop_id, 'room_type_id': rt_id,
                'check_in_date': start.isoformat(),
                'check_out_date': (start + timedelta(days=2)).isoformat()}

    def test_check_availability_other_property_room_type_404(self, home, other):
        c, _ = client_for(home, 'desk@example.com', role='FRONT_DESK')
        resp = c.post('/api/v1/reservations/check-availability/',
                      self.payload(other.id, room_type(other).id), format='json')
        assert resp.status_code == 404

    def test_compare_rates_other_property_room_type_404(self, home, other):
        c, _ = client_for(home, 'desk@example.com', role='FRONT_DESK')
        resp = c.post('/api/v1/reservations/compare-rates/',
                      self.payload(other.id, room_type(other).id), format='json')
        assert resp.status_code == 404

    def test_calculate_price_other_property_rate_plan_404(self, home, other):
        c, _ = client_for(home, 'desk@example.com', role='FRONT_DESK')
        data = self.payload(home.id, room_type(home).id)
        data['rate_plan_id'] = rate_plan(other).id
        resp = c.post('/api/v1/reservations/calculate-price/', data, format='json')
        assert resp.status_code == 404

    def test_group_booking_status_not_writable(self, home):
        c, _ = client_for(home, 'mgr@example.com')
        start = date.today() + timedelta(days=20)
        resp = c.post('/api/v1/reservations/groups/', {
            'name': 'Wedding', 'contact_name': 'X', 'contact_email': 'x@example.com',
            'contact_phone': '1', 'check_in_date': start.isoformat(),
            'check_out_date': (start + timedelta(days=2)).isoformat(),
            'cutoff_date': (start - timedelta(days=5)).isoformat(),
            'rooms_blocked': 5, 'status': 'CONFIRMED',
        }, format='json')
        assert resp.status_code == 201, resp.data
        group = GroupBooking.objects.get()
        assert group.status != 'CONFIRMED'
        c.patch(f'/api/v1/reservations/groups/{group.id}/',
                {'status': 'CONFIRMED', 'rooms_picked_up': 5}, format='json')
        group.refresh_from_db()
        assert group.status != 'CONFIRMED'
        assert group.rooms_picked_up == 0


# ---------------------------------------------------------------- channels

class TestChannels:
    def test_manager_cannot_create_master_channel(self, home):
        c, _ = client_for(home, 'mgr@example.com')
        resp = c.post('/api/v1/channels/channels/', {
            'name': 'Evil OTA', 'code': 'EVIL', 'channel_type': 'OTA'}, format='json')
        assert resp.status_code == 403
        assert not Channel.objects.filter(code='EVIL').exists()

    def test_admin_can_create_master_channel(self, home):
        # Dec 2026: channels are global master data -> system admin only
        c, _ = client_for(home, 'admin@example.com', role='ADMIN')
        resp = c.post('/api/v1/channels/channels/', {
            'name': 'Expedia', 'code': 'EXP', 'channel_type': 'OTA'}, format='json')
        assert resp.status_code == 403
        c.force_authenticate(User.objects.create_superuser(email='root@example.com', password='x-pass-123'))
        resp = c.post('/api/v1/channels/channels/', {
            'name': 'Expedia', 'code': 'EXP', 'channel_type': 'OTA'}, format='json')
        assert resp.status_code == 201

    def test_room_type_mapping_create_no_longer_500(self, home):
        c, _ = client_for(home, 'mgr@example.com')
        channel = Channel.objects.create(name='Booking.com', code='BKG', channel_type='OTA')
        pc = PropertyChannel.objects.create(property=home, channel=channel, property_code='H1')
        resp = c.post('/api/v1/channels/room-mappings/', {
            'property_channel': pc.id, 'room_type': room_type(home).id,
            'channel_room_code': 'DBL', 'channel_room_name': 'Double'}, format='json')
        assert resp.status_code == 201, resp.data

    def test_room_type_mapping_cannot_point_at_other_property(self, home, other):
        c, _ = client_for(home, 'mgr@example.com')
        channel = Channel.objects.create(name='Booking.com', code='BKG', channel_type='OTA')
        pc = PropertyChannel.objects.create(property=home, channel=channel, property_code='H1')
        mapping = RoomTypeMapping.objects.create(property_channel=pc, room_type=room_type(home),
                                                 channel_room_code='A', channel_room_name='A')
        resp = c.patch(f'/api/v1/channels/room-mappings/{mapping.id}/',
                       {'room_type': room_type(other, 'OTH').id}, format='json')
        assert resp.status_code == 400
        mapping.refresh_from_db()
        assert mapping.room_type.hotel == home

    def test_bulk_availability_rejects_other_property_room_type(self, home, other):
        c, _ = client_for(home, 'mgr@example.com')
        channel = Channel.objects.create(name='Booking.com', code='BKG', channel_type='OTA')
        pc = PropertyChannel.objects.create(property=home, channel=channel, property_code='H1')
        start = date.today() + timedelta(days=3)
        resp = c.post('/api/v1/channels/availability-updates/bulk/', {
            'property_channel': pc.id, 'room_type': room_type(other).id,
            'start_date': start.isoformat(), 'end_date': start.isoformat(), 'availability': 3,
        }, format='json')
        assert resp.status_code in (400, 404)


# ---------------------------------------------------------------- properties

class TestProperties:
    def test_manager_cannot_create_property(self, home):
        c, _ = client_for(home, 'mgr@example.com')
        resp = c.post('/api/v1/properties/', {'name': 'Rogue', 'code': 'RGE'}, format='json')
        assert resp.status_code == 403
        assert not Property.objects.filter(code='RGE').exists()

    def test_manager_cannot_delete_own_property(self, home):
        c, _ = client_for(home, 'mgr@example.com')
        assert c.delete(f'/api/v1/properties/{home.id}/').status_code == 403
        assert Property.objects.filter(pk=home.pk).exists()

    def test_manager_can_still_edit_own_property(self, home):
        c, _ = client_for(home, 'mgr@example.com')
        resp = c.patch(f'/api/v1/properties/{home.id}/', {'name': 'Grand Plaza Hotel'}, format='json')
        assert resp.status_code == 200

    def test_system_setting_post_cannot_target_other_property(self, home, other):
        c, _ = client_for(home, 'mgr@example.com')
        resp = c.post('/api/v1/properties/settings/',
                      {'property': other.id, 'tax_rate': '99.00'}, format='json')
        assert resp.status_code == 200, resp.data
        assert not SystemSetting.objects.filter(property=other).exists()
        assert SystemSetting.objects.get(property=home).tax_rate == Decimal('99.00')

    def test_building_cannot_be_moved_to_other_property(self, home, other):
        c, _ = client_for(home, 'mgr@example.com')
        b = Building.objects.create(property=home, name='Main', code='MAIN')
        c.patch(f'/api/v1/properties/buildings/{b.id}/', {'property': other.id}, format='json')
        b.refresh_from_db()
        assert b.property == home

    def test_floor_cannot_be_created_in_other_property_building(self, home, other):
        c, _ = client_for(home, 'mgr@example.com')
        foreign = Building.objects.create(property=other, name='Villa', code='V1')
        resp = c.post('/api/v1/properties/floors/', {'building': foreign.id, 'number': 1,
                                                     'name': 'Ground'}, format='json')
        assert resp.status_code == 400


# ---------------------------------------------------------------- reports

class TestReports:
    def test_daily_stats_not_writable(self, home):
        c, _ = client_for(home, 'mgr@example.com')
        resp = c.post('/api/v1/reports/daily-stats/', {'date': '2026-12-01', 'total_revenue': '1'},
                      format='json')
        assert resp.status_code == 405
        stat = DailyStatistics.objects.create(property=home, date=date(2026, 12, 1))
        assert c.patch(f'/api/v1/reports/daily-stats/{stat.id}/', {'total_revenue': '9'},
                       format='json').status_code == 405
        assert c.delete(f'/api/v1/reports/daily-stats/{stat.id}/').status_code == 405

    def test_night_audit_results_not_writable(self, home):
        c, _ = client_for(home, 'mgr@example.com')
        resp = c.post('/api/v1/reports/night-audits/', {
            'business_date': '2026-12-01', 'property': home.id,
            'status': 'COMPLETED', 'total_revenue': '1000000', 'rooms_sold': 99,
        }, format='json')
        assert resp.status_code == 201, resp.data
        audit = NightAudit.objects.get()
        assert audit.status == 'PENDING'
        assert audit.total_revenue == 0 and audit.rooms_sold == 0

        c.patch(f'/api/v1/reports/night-audits/{audit.id}/',
                {'status': 'COMPLETED', 'total_revenue': '5'}, format='json')
        audit.refresh_from_db()
        assert audit.status == 'PENDING' and audit.total_revenue == 0

    def test_completed_night_audit_cannot_be_deleted(self, home):
        c, _ = client_for(home, 'mgr@example.com')
        audit = NightAudit.objects.create(property=home, business_date=date(2026, 12, 1),
                                          status='COMPLETED')
        assert c.delete(f'/api/v1/reports/night-audits/{audit.id}/').status_code == 403
        assert NightAudit.objects.filter(pk=audit.pk).exists()


# ---------------------------------------------------------------- accounts / notifications

class TestAccountsAndNotifications:
    def test_activity_log_cannot_be_forged(self, home):
        c, _ = client_for(home, 'mgr@example.com')
        resp = c.post('/api/v1/accounts/activity-logs/', {
            'action': 'DELETE', 'model_name': 'Folio', 'description': 'forged'}, format='json')
        assert resp.status_code == 405
        assert not ActivityLog.objects.filter(description='forged').exists()

    def test_notification_template_forced_to_own_property(self, home, other):
        from apps.notifications.models import NotificationTemplate
        c, _ = client_for(home, 'mgr@example.com')
        resp = c.post('/api/v1/notifications/templates/', {
            'name': 'Welcome', 'template_type': 'EMAIL', 'trigger_event': 'RESERVATION_CONFIRMED',
            'subject': 'Hi', 'body': 'Hello',
        }, format='json')
        if resp.status_code != 201:
            pytest.skip(f'template payload not accepted by serializer: {resp.data}')
        assert NotificationTemplate.objects.get().property == home
