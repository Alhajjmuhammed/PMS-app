"""
Replays every server call of the mobile app (mobile/src/utils/appCalls.json) for every
kind of person, against real records, the way the app makes it (same URL, method, body,
X-Property-Id for the system admin).

For each person the test reads /auth/me (what the app decides from) and checks, per call:
  - the app would make the call (its "gate" holds)  -> the server answers with one of the
    expected statuses (never 403 / 404 / 405 / 500: route, method, fields and record rules
    of the app match the server);
  - the server rule does not hold                     -> 403 (and the app hides it);
  - the server would allow a primary call the app hides -> only with a written reason
    (gate_extra), so the app never hides by accident what a person may do.
It also checks that the endpoint permission written in the file is the one the server
enforces (api/endpoint_perms.py / required_perms).

The mobile side of the same file (gates = SCREEN_PERMS / ACTION_PERMS / record rules)
is checked by mobile/src/utils/__tests__/appCalls.test.ts.
"""
import json
import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from django.urls import resolve
from rest_framework.test import APIClient

from api.perms import view_policy
from apps.accounts.models import CustomRole, User
from apps.billing.models import Folio, Invoice
from apps.frontdesk.models import CheckIn
from apps.guests.models import Guest
from apps.housekeeping.models import HousekeepingTask
from apps.maintenance.models import MaintenanceRequest
from apps.notifications.models import Notification
from apps.payroll.models import Employee, PayRun, Payslip
from apps.poslink.models import PosLink, RoomCharge
from apps.pos.models import MenuCategory, MenuItem, Outlet, POSOrder
from apps.properties.models import Property
from apps.reservations.models import Booking, Reservation, ReservationRoom
from apps.rooms.models import Room, RoomType

CALLS_FILE = Path(__file__).resolve().parents[2] / 'mobile' / 'src' / 'utils' / 'appCalls.json'

pytestmark = pytest.mark.skipif(not CALLS_FILE.exists(), reason='mobile app sources not present')

CALLS = json.loads(CALLS_FILE.read_text())['calls'] if CALLS_FILE.exists() else []

# Custom roles (permission combinations no built-in role has)
CUSTOM = {
    'CUSTOM_CHECKIN_ONLY': ['frontdesk.checkin'],
    'CUSTOM_DESK_LIGHT': ['frontdesk.view', 'maintenance.report'],
    'CUSTOM_HK_SUPERVISOR': ['housekeeping.supervise', 'housekeeping.work', 'rooms.view'],
    'CUSTOM_HK_PLANNER': ['housekeeping.tasks'],
    'CUSTOM_AUDITOR': ['reports.view', 'billing.view', 'reservations.view'],
    'CUSTOM_TECH_LEAD': ['maintenance.assign'],
    'CUSTOM_CASHIER': ['billing.payment', 'cashier.shift', 'pos.order'],
    'CUSTOM_BOOKER': ['reservations.create'],
}
BUILT_IN = ['ADMIN', 'MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'MAINTENANCE', 'ACCOUNTANT', 'POS_STAFF', 'GUEST']
# Owner and manager of a property where the system admin switched modules off
LITE_OFF = ['pos', 'billing', 'maintenance', 'reports']
PEOPLE = ['SUPERUSER'] + BUILT_IN + list(CUSTOM) + ['LITE_ADMIN', 'LITE_MANAGER', 'LITE_SUPERUSER']


def holds(rule, perms):
    if rule == 'AUTH':
        return True
    if isinstance(rule, str):
        return rule in perms
    if 'any' in rule:
        return any(holds(r, perms) for r in rule['any'])
    return all(holds(r, perms) for r in rule['all'])


def codes_of(rule):
    if rule == 'AUTH':
        return set()
    if isinstance(rule, str):
        return {rule}
    out = set()
    for r in rule.get('any', []) + rule.get('all', []):
        out |= codes_of(r)
    return out


@pytest.fixture(autouse=True)
def _fresh_cache():
    from django.core.cache import cache
    cache.clear()
    yield
    cache.clear()


def _user(prop, email, role, **kw):
    return User.objects.create_user(email=email, password='old-pass-123', first_name=email.split('@')[0],
                                    last_name='T', role=role, assigned_property=prop, **kw)


def _person(kind):
    """(user, property his data lives in, extra request headers)"""
    home = Property.objects.create(name='Home', code='HOME', total_rooms=3, disabled_modules=[])
    if kind == 'SUPERUSER':
        root = User.objects.create_superuser(email='root@home.test', password='old-pass-123')
        return root, home, {'HTTP_X_PROPERTY_ID': str(home.pk)}
    if kind == 'LITE_SUPERUSER':
        # the system admin working on a property with modules off: he keeps every
        # permission (he switches modules), the app shows him everything, nothing errors
        lite = Property.objects.create(name='Lite', code='LITE', total_rooms=3, disabled_modules=LITE_OFF)
        root = User.objects.create_superuser(email='root@lite.test', password='old-pass-123')
        return root, lite, {'HTTP_X_PROPERTY_ID': str(lite.pk)}
    if kind.startswith('LITE_'):
        lite = Property.objects.create(name='Lite', code='LITE', total_rooms=3, disabled_modules=LITE_OFF)
        return _user(lite, f'{kind.lower()}@lite.test', kind[len('LITE_'):]), lite, {}
    if kind in CUSTOM:
        cr = CustomRole.objects.create(property=home, name=kind.title(), base_role='FRONT_DESK',
                                       permissions=CUSTOM[kind])
        return _user(home, f'{kind.lower()}@home.test', 'FRONT_DESK', custom_role=cr), home, {}
    return _user(home, f'{kind.lower()}@home.test', kind), home, {}


def _records(prop, me):
    """The records the calls of appCalls.json point at ({placeholder} -> id)."""
    today = date.today()
    d = lambda n: today + timedelta(days=n)  # noqa: E731
    other = _user(prop, f'other.{prop.code.lower()}@x.test', 'HOUSEKEEPING')
    tech = _user(prop, f'tech.{prop.code.lower()}@x.test', 'MAINTENANCE')
    rt = RoomType.objects.create(hotel=prop, name='Standard', code='STD', max_occupancy=2, base_rate=100)
    room = Room.objects.create(hotel=prop, room_type=rt, room_number='101', status='VC', is_active=True)
    room_free = Room.objects.create(hotel=prop, room_type=rt, room_number='102', status='VC', is_active=True)
    room_used = Room.objects.create(hotel=prop, room_type=rt, room_number='103', status='OC', is_active=True)
    guest = Guest.objects.create(first_name='Ann', last_name='Guest', phone='1', email='ann@example.com',
                                 home_property=prop)
    guest_spare = Guest.objects.create(first_name='Spare', last_name='Guest', phone='2', home_property=prop)

    def res(status, start, nights, room_obj=None):
        r = Reservation.objects.create(hotel=prop, guest=guest, status=status, check_in_date=d(start),
                                       check_out_date=d(start + nights), adults=2)
        ReservationRoom.objects.create(reservation=r, room_type=rt, room=room_obj, rate_per_night=100,
                                       total_rate=100 * nights)
        return r

    res_pending = res('PENDING', 30, 2)
    res_cancel = res('CONFIRMED', 40, 1)
    res_edit = res('CONFIRMED', 50, 2)
    res_confirmed = res('CONFIRMED', 0, 2)
    res_checked_in = res('CHECKED_IN', -1, 2, room_used)
    CheckIn.objects.create(reservation=res_checked_in, room=room_used, guest=guest,
                           expected_check_out=res_checked_in.check_out_date, registration_number='REG-1')

    folio = Folio.objects.create(folio_number=f'F-{prop.code}-1', reservation=res_edit, guest=guest)
    invoice = Invoice.objects.create(invoice_number=f'INV-{prop.code}-1', folio=folio, bill_to_name='Ann',
                                     total=Decimal('50'), status='ISSUED')
    folio_zero = Folio.objects.create(folio_number=f'F-{prop.code}-2', reservation=res_cancel, guest=guest)

    room_charge = RoomCharge.objects.create(link=PosLink.objects.create(property=prop, name='Grill'), key='key-00001',
                                            folio=folio, room='101', order_number='ORD-1', amount=Decimal('5'))

    def hk(status, assigned=None, created=None):
        return HousekeepingTask.objects.create(room=room, task_type='CHECKOUT', status=status,
                                               assigned_to=assigned, created_by=created or other)

    def mt(status, assigned=None, reported=None):
        return MaintenanceRequest.objects.create(
            property=prop, room=room, title='Broken lamp', description='Lamp', status=status,
            request_number=f'MR-{prop.code}-{MaintenanceRequest.objects.count() + 1}',
            assigned_to=assigned, reported_by=reported or other)

    outlet = Outlet.objects.create(property=prop, name='Bar', code='BAR', outlet_type='BAR')
    cat = MenuCategory.objects.create(outlet=outlet, name='Drinks')
    item = MenuItem.objects.create(category=cat, name='Juice', price=Decimal('5'))
    order = POSOrder.objects.create(order_number=f'POS-{prop.code}-1', outlet=outlet, status='OPEN')
    run = PayRun.objects.create(property=prop, month=date(2026, 11, 1), currency='TZS')
    mine = Employee.objects.create(property=prop, user=me, number='001', name='Me', start_date=date(2026, 1, 1))
    slip = Payslip.objects.create(run=run, employee=mine, person={'name': 'Me'}, lines=[], gross=10, net=10)
    PayRun.objects.filter(pk=run.pk).update(status='PAID', paid_on=today)
    note = Notification.objects.create(user=me, title='Hello', message='Welcome')

    booking = Booking.objects.create(hotel=prop, guest=guest, code=f'BK-{prop.code}')
    Reservation.objects.filter(pk__in=[res_pending.pk, res_edit.pk]).update(booking=booking)

    return {
        'booking': booking.pk,
        'property': prop.pk, 'room_type': rt.pk, 'room': room.pk, 'room_free': room_free.pk,
        'guest': guest.pk, 'guest_spare': guest_spare.pk,
        'res_pending': res_pending.pk, 'res_cancel': res_cancel.pk, 'res_edit': res_edit.pk,
        'res_confirmed': res_confirmed.pk, 'res_checked_in': res_checked_in.pk,
        'folio': folio.pk, 'folio_zero': folio_zero.pk, 'invoice': invoice.pk, 'room_charge': room_charge.pk,
        'hk_pool': hk('PENDING').pk, 'hk_other_pending': hk('PENDING', other).pk,
        'hk_mine_pending': hk('PENDING', me).pk, 'hk_mine_progress': hk('IN_PROGRESS', me).pk,
        'hk_mine_progress2': hk('IN_PROGRESS', me).pk, 'hk_mine_progress3': hk('IN_PROGRESS', me).pk,
        'hk_other_progress': hk('IN_PROGRESS', other).pk,
        'mt_pool': mt('PENDING').pk, 'mt_pool2': mt('PENDING').pk, 'mt_assign': mt('PENDING').pk,
        'mt_other_assigned': mt('ASSIGNED', tech).pk, 'mt_mine_progress': mt('IN_PROGRESS', me).pk,
        'mt_other_progress': mt('IN_PROGRESS', tech).pk, 'tech': tech.pk,
        'outlet': outlet.pk, 'menu_item': item.pk, 'pos_order': order.pk, 'notification': note.pk, 'payslip': slip.pk,
        'today': today.isoformat(), 'in_2_days': d(2).isoformat(), 'in_10_days': d(10).isoformat(),
        'in_12_days': d(12).isoformat(), 'month_ago': d(-29).isoformat(),
    }


def _fill(value, recs):
    if isinstance(value, str):
        if value.startswith('{') and value.endswith('}') and value[1:-1] in recs:
            return recs[value[1:-1]]
        for key, v in recs.items():
            value = value.replace('{%s}' % key, str(v))
        return value
    if isinstance(value, list):
        return [_fill(v, recs) for v in value]
    if isinstance(value, dict):
        return {k: _fill(v, recs) for k, v in value.items()}
    return value


def test_calls_file_is_complete():
    assert len(CALLS) > 60
    ids = [c['id'] for c in CALLS]
    assert len(ids) == len(set(ids))
    for c in CALLS:
        assert c['method'] in ('GET', 'POST', 'PATCH', 'PUT', 'DELETE'), c['id']
        assert c['path'].startswith('/') and c['path'].split('?')[0].endswith('/'), c['id']
        assert c['ok'] and 403 not in c['ok'], c['id']


@pytest.mark.parametrize('call', CALLS, ids=[c['id'] for c in CALLS])
def test_endpoint_rule_is_the_one_the_server_enforces(call):
    """The `server` rule of each call (its endpoint part) is the endpoint's policy."""
    path = '/api/v1' + call['path'].split('?')[0]
    path = re.sub(r'\{[a-z_0-9]+\}', '987654', path)
    match = resolve(path)
    cls = getattr(match.func, 'cls', None) or getattr(match.func, 'view_class', None)
    view = cls()
    actions = getattr(match.func, 'actions', None)
    if actions:
        assert call['method'].lower() in actions, f"{call['id']}: method not routed"
        view.action = actions[call['method'].lower()]
    else:
        assert hasattr(view, call['method'].lower()), f"{call['id']}: {cls.__name__} has no {call['method']}"
    view.kwargs = match.kwargs
    policy = view_policy(view, call['method'])
    from api.endpoint_perms import AUTH
    server = call['server']
    # record variants: {"all": [<endpoint code>, <record-rule code>]}
    endpoint_codes = set(server['all'][:1]) if isinstance(server, dict) and 'all' in server else codes_of(server)
    if policy == AUTH:
        assert server == 'AUTH', call['id']
    else:
        expected = {policy} if isinstance(policy, str) else set(policy)
        assert endpoint_codes == expected, f"{call['id']}: server {server} vs endpoint policy {policy}"


@pytest.mark.parametrize('kind', PEOPLE)
def test_app_calls_per_person(kind):
    me, prop, headers = _person(kind)
    recs = _records(prop, me)
    client = APIClient()
    client.force_authenticate(user=me)

    profile = client.get('/api/v1/auth/me/', **headers)
    assert profile.status_code == 200
    perms = set(profile.data['permissions'])
    if kind in ('SUPERUSER', 'LITE_SUPERUSER'):
        assert profile.data['acting_property']['id'] == prop.pk
        assert profile.data['is_system_admin'] is True
    elif kind.startswith('LITE_'):
        assert not any(p.split('.')[0] in LITE_OFF for p in perms)
        assert not set(profile.data['modules']) & set(LITE_OFF)

    problems = []
    for call in CALLS:
        url = '/api/v1' + _fill(call['path'], recs)
        body = _fill(call.get('body'), recs)
        send = getattr(client, call['method'].lower())
        resp = send(url, body, format='json', **headers) if body is not None else send(url, **headers)
        gate = holds(call['gate'], perms)
        server = holds(call['server'], perms)
        status = resp.status_code
        detail = getattr(resp, 'data', None)
        if gate and status not in call['ok']:
            problems.append(f"{call['id']}: app makes it, server said {status} {detail!r:.300}")
        if not server and status != 403:
            problems.append(f"{call['id']}: server rule not held, expected 403, got {status}")
        if server and not gate and call.get('primary') and not call.get('gate_extra'):
            problems.append(f"{call['id']}: server allows it but the app hides it")
        if status >= 500 or status in (404, 405):
            problems.append(f"{call['id']}: {status}")
    assert not problems, f'{kind}:\n' + '\n'.join(problems)


def test_bills_of_one_booking():
    """The app shows the bills of a booking: only those, and each row says which booking it is of."""
    me, prop, headers = _person('FRONT_DESK')
    recs = _records(prop, me)
    client = APIClient()
    client.force_authenticate(user=me)
    rows = client.get(f"/api/v1/billing/folios/?reservation={recs['res_edit']}", **headers).data['results']
    assert [(r['id'], r['reservation']) for r in rows] == [(recs['folio'], recs['res_edit'])]
    other = Property.objects.create(name='Away', code='AWAY', total_rooms=3)
    away = Folio.objects.create(folio_number='F-AWAY', guest=Guest.objects.create(
        first_name='B', last_name='B', phone='9', home_property=other), reservation=None)
    assert client.get(f'/api/v1/billing/folios/{away.pk}/export/', **headers).status_code == 404
