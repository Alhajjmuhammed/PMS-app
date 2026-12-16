"""What a connected restaurant POS can do: the signed calls (apps/poslink, contract v1)."""
import json
import time
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.accounts.models import ActivityLog
from apps.billing.models import Folio, FolioCharge
from apps.frontdesk.services import check_out_guest, move_guest
from apps.poslink import client as link_client
from apps.poslink.models import LinkedStay, PosLink, RoomCharge, StaySettings
from apps.poslink.services import PAGE_SIZE
from apps.reservations.models import ReservationRoom

from .fake_pos import FakePos
from .money_helpers import client, make_guest, make_res, pay_url
from .poslink_helpers import STAFF, Connected, admin_client, link_on, new_code, through_django  # noqa: F401

pytestmark = pytest.mark.usefixtures('link_on')


@pytest.fixture
def c():
    with Connected() as connected:
        yield connected


# ── connecting ───────────────────────────────────────────────────────────────

def test_connect_answers_the_hotel_and_keeps_the_key_out_of_everything(c):
    assert c.link.is_connected and c.link.name == 'The Grill' and c.link.base_url == c.pos.base_url
    assert c.link.pending_key == ''
    seen = json.dumps([c.desk.get(STAFF).json(), admin_client(c.hotel).get(STAFF).json(),
                       list(ActivityLog.objects.values('description', 'extra', 'object_id'))], default=str)
    assert c.pos.key not in seen and c.pos.link_id not in seen
    status, answer = c.pos.connect_again()
    assert (status, answer) == (200, {'ok': True, 'property_name': c.hotel.name, 'currency': 'TZS',
                                      'second_currency': None})


def test_a_code_works_for_one_restaurant_only_and_not_after_a_day(c):
    status, answer = c.pos.connect_again(base_url='http://127.0.0.1:9/hotel-link/v1/')
    assert status == 401 and answer['code'] == 'UNAUTHORIZED'
    PosLink.objects.filter(pk=c.link.pk).update(repeat_until=timezone.now() - timedelta(seconds=1))
    assert c.pos.connect_again()[0] == 401
    late = FakePos(through_django)
    code = new_code(c.hotel)
    PosLink.objects.exclude(pk=c.link.pk).update(pending_until=timezone.now() - timedelta(seconds=1))
    assert late.connect(code)[0] == 401
    late.server.server_close()


def test_currency_must_fit(c):
    other = FakePos(through_django, currency='KES')
    status, answer = other.connect(new_code(c.hotel))
    assert (status, answer['code']) == (422, 'CURRENCY')
    other.currency = 'TZS'   # corrected: the code was not used up
    assert other.connect_again()[0] == 200
    other.server.server_close()


@pytest.mark.parametrize('address', [
    'https://127.0.0.1/hotel-link/v1/', 'https://10.0.0.5/x/', 'https://169.254.169.254/', 'http://pos.example.com/',
    'https://user:pw@pos.example.com/', 'https://localhost/', 'https://[::1]/', 'ftp://pos.example.com/', '', 5,
    'https://[::ffff:10.0.0.1]/', 'https://pos.example.com/\r\nX: y', 'http://127.0.0.2/', 'https://pos.example.com:x/'])
def test_only_public_addresses(c, address):
    other = FakePos(through_django)
    status, answer = other.connect(new_code(c.hotel), base_url=address)
    assert (status, answer['code']) == (400, 'INVALID')
    other.server.server_close()


def test_local_address_needs_the_setting_and_never_works_on_a_real_server(settings):
    assert link_client.clean_base_url('http://127.0.0.1:99/a') == 'http://127.0.0.1:99/a/'
    settings.EASYFIX_LINK_TESTING = False
    settings.DEBUG = False
    with pytest.raises(ValueError):
        link_client.clean_base_url('http://127.0.0.1:99/a')
    settings.DEBUG = True
    assert link_client.clean_base_url('http://127.0.0.1:99/a')
    settings.EASYFIX_LINK_ALLOW_LOCAL = False
    with pytest.raises(ValueError):
        link_client.clean_base_url('http://127.0.0.1:99/a')


def test_a_name_that_points_inside_is_not_called(monkeypatch):
    monkeypatch.setattr('socket.getaddrinfo', lambda *a, **k: [(2, 1, 6, '', ('93.184.216.34', 443)),
                                                               (2, 1, 6, '', ('10.1.1.1', 443))])
    monkeypatch.setattr('socket.create_connection', lambda *a, **k: pytest.fail('connected'))
    link = PosLink(base_url='https://pos.example.com/hotel-link/v1/', key='k')
    with pytest.raises(link_client.LinkError):
        link_client.call(link, 'GET', 'ping/')


def test_new_code_changes_the_key_when_it_is_used_and_the_old_one_settles_for_a_day(c):
    c.pos.charge(c.stay(), '5000.00')
    key, old = c.pos.last_key, c.pos.key
    code = new_code(c.hotel, c.link)
    assert c.pos.ping()[0] == 200          # not used yet: nothing changed
    assert c.pos.connect(code)[0] == 200
    assert c.pos.key != old and c.pos.ping()[0] == 200
    assert c.pos.call('GET', 'ping/', key=old)[0] == 401
    assert c.pos.call('GET', 'rooms/?q=101', key=old)[0] == 401
    assert c.pos.call('GET', f'charges/{key}/', key=old)[0] == 200
    assert c.pos.call('POST', f'charges/{key}/reverse/', {}, key=old) == (200, {'reversed': True})
    PosLink.objects.update(old_key_until=timezone.now() - timedelta(seconds=1))
    assert c.pos.call('GET', f'charges/{key}/', key=old)[0] == 401


def test_no_code_without_the_servers_address(c, settings):
    settings.EASYFIX_LINK_PUBLIC_URL = ''
    answer = admin_client(c.hotel).post(f'{STAFF}links/', {}, format='json')
    assert answer.status_code == 409 and answer.data['code'] == 'NO_PUBLIC_URL'


# ── signatures ───────────────────────────────────────────────────────────────

def test_every_bad_signature_gets_the_same_answer(c):
    body = {'stay': 'x'}
    now = int(time.time())
    bad = [
        c.pos.call('GET', 'ping/', key='wrong'), c.pos.call('GET', 'ping/', link_id='0' * 32),
        c.pos.call('GET', 'ping/', link_id=''), c.pos.call('GET', 'ping/', link_id='é'.encode().decode('latin-1')),
        c.pos.call('GET', 'ping/', stamp=now - 301), c.pos.call('GET', 'ping/', stamp=now + 320),
        c.pos.call('GET', 'ping/', stamp='soon'), c.pos.call('GET', 'ping/', stamp=''),
        c.pos.call('GET', 'ping/', headers={'X-Easyfix-Signature': ''}),
        c.pos.call('POST', 'charges/', body, signed_body=b'{"stay":"y"}'),
        c.pos.call('GET', 'rooms/?q=102', signed_path=f'{c.pos.pms_path}rooms/?q=101'),
        c.pos.call('GET', 'ping/', signed_path=f'{c.pos.pms_path}rooms/'),
    ]
    assert {(status, json.dumps(answer)) for status, answer in bad} == {
        (401, json.dumps({'error': 'This call is not signed correctly.', 'code': 'UNAUTHORIZED'}))}
    assert c.pos.call('GET', 'ping/', stamp=now - 250)[0] == 200


def test_an_old_call_sent_again_posts_nothing_new(c):
    """Within five minutes a copied call still has a good signature: the key makes it harmless."""
    sent = []

    def spy(*args):
        sent.append(args)
        return through_django(*args)
    c.pos.send = spy
    c.pos.charge(c.stay(), '5000.00')
    first = through_django(*sent[-1])
    assert first[0] == 200 and c.posted() == 1 and c.balance() == 5000
    c.pos.reverse(c.pos.last_key)
    assert through_django(*sent[-2])[0] == 200 and c.balance() == 0   # the old charge again


def test_a_copied_call_cannot_become_another_charge(c):
    """The header with the key is not signed, so the signed body names the key too."""
    sent = []

    def spy(*args):
        sent.append(args)
        return through_django(*args)
    c.pos.send = spy
    c.pos.charge(c.stay(), '5000.00')
    method, path, headers, body = sent[-1]
    status, answer = through_django(method, path, {**headers, 'Idempotency-Key': 'another-key-1'}, body)
    assert status == 400 and c.balance() == 5000 and c.posted() == 1, answer


def test_calls_are_limited(c, monkeypatch):
    from api.v1.poslink.signed_views import _PerAddress, _PerLink
    monkeypatch.setattr(_PerLink, 'THROTTLE_RATES', {'pos_link': '4/minute', 'pos_link_ip': '1000/minute'})   # connect/ was the first
    assert c.pos.call('GET', 'ping/', key='wrong')[0] == 401   # a stranger does not use up the restaurant's calls
    answers = [c.pos.ping()[0] for _ in range(4)]
    assert answers == [200, 200, 200, 429]
    assert _PerAddress.scope == 'pos_link_ip'


def test_ping_works_while_switched_off(c):
    assert c.pos.ping() == (200, {'ok': True, 'enabled': True, 'name': c.hotel.name, 'currency': 'TZS',
                                  'second_currency': None})
    c.settings.enabled = False
    c.settings.save()
    assert c.pos.ping()[1]['enabled'] is False


# ── rooms ────────────────────────────────────────────────────────────────────

def test_room_shows_only_what_the_till_needs(c):
    stay = c.stay(' 101 ')
    assert stay == {
        'stay': stay['stay'], 'room': '101', 'guest': f'Asha {c.check_in.guest.last_name[0]}.',
        'check_out': c.res.check_out_date.isoformat(), 'allowed': True, 'reason': None, 'limit_left': None,
        'currency': 'TZS'}
    assert len(stay['stay']) >= 32 and c.stay()['stay'] == stay['stay']


def test_room_must_match_exactly(c):
    room = c.h['rooms'][0]
    room.room_number = 'A-101'
    room.save()
    assert c.stay('a-101')['room'] == 'A-101'
    for q in ('101', 'A', '', 'A-1011', '%', '*', 'A-10_', '1' * 50):
        status, answer = c.pos.rooms(q)
        assert status == 200 and answer['stays'] == [] and answer['reason'], q
    assert c.pos.rooms('102')[1] == {'stays': [], 'reason': 'No guest is checked in to room 102.'}


def test_guest_who_left_or_has_not_come(c):
    make_res(c.h, rooms=(1,))
    assert c.pos.rooms('102')[1]['stays'] == []
    check_out_guest(c.res.pk, c.manager)
    assert c.pos.rooms('101')[1]['stays'] == []


def test_second_room_of_a_booking_goes_on_the_same_bill(c):
    ReservationRoom.objects.create(reservation=c.res, room_type=c.h['rt'], rate_per_night=0, total_rate=0,
                                   room=c.h['rooms'][1])
    stay = c.stay('102')
    assert stay['room'] == '102' and stay['stay'] == c.stay('101')['stay']
    assert c.pos.charge(stay, '7000.00')[0] == 201 and c.balance() == 7000


# ── a charge ─────────────────────────────────────────────────────────────────

def test_charge_is_one_gross_line_without_hotel_tax():
    with Connected(tax=18) as c:
        status, answer = c.pos.charge(c.stay(), '11800.00', net='10000.00', tax='1800.00', order='ORD-7')
        line, = c.lines()
        assert status == 201 and answer == {
            'charge': str(line.pk), 'folio': c.folio.folio_number, 'room': '101', 'guest': c.stay()['guest'],
            'amount_posted': '11800.00', 'currency_posted': 'TZS', 'rate': None}
        assert (line.description, line.amount, line.tax_amount) == (
            'Restaurant (The Grill), order ORD-7', D('11800'), 0)
        c.folio.refresh_from_db()
        assert (c.folio.total_charges, c.folio.total_taxes, c.folio.balance) == (11800, 0, 11800)
        row = RoomCharge.objects.get()
        assert (row.net, row.tax, row.cashier, row.lines[0]['name']) == (10000, 1800, 'Neema', 'Pilau')


def test_answer_lost_then_sent_again(c):
    stay = c.stay()
    status, first = c.pos.charge(stay, '5000.00')
    key = c.pos.last_key
    assert status == 201
    assert c.pos.charge(stay, '5000.00', key=key) == (200, first)
    assert c.pos.get(key) == (200, first)
    assert c.posted() == 1 and c.balance() == 5000 and len(c.lines()) == 1
    # whatever happens afterwards
    StaySettings.objects.create(check_in=c.check_in, no_charges=True)
    c.settings.enabled = False
    c.settings.save()
    assert c.pos.charge(stay, '5000.00', key=key) == (200, first)
    pay = c.desk.post(pay_url(c.folio), {'amount': '5000', 'payment_method': 'CASH'}, format='json')
    assert pay.status_code in (200, 201)
    check_out_guest(c.res.pk, c.manager)
    assert c.pos.charge(stay, '5000.00', key=key) == (200, first)


@pytest.mark.parametrize('change', [
    {'amount': '5001.00'}, {'net': '1.00'}, {'tax': '1.00'}, {'order_number': 'ORD-2'}, {'order_ref': 'z'},
    {'stay': 'another'}, {'currency': 'USD'}])
def test_same_key_for_something_else(c, change):
    stay = c.stay()
    c.pos.charge(stay, '5000.00')
    status, answer = c.pos.charge(stay, '5000.00', key=c.pos.last_key, **change)
    assert (status, answer['code']) == (409, 'KEY_REUSED') and c.balance() == 5000


def test_unimportant_changes_are_the_same_charge(c):
    stay = c.stay()
    c.pos.charge(stay, '5000.00')
    again = c.pos.charge(stay, '5000.00', key=c.pos.last_key, cashier='Juma', room='999', at=None, lines=[])
    assert again[0] == 200 and c.posted() == 1


def test_unknown_key(c):
    assert c.pos.get('never-sent-1')[1]['code'] == 'NOT_RECEIVED' and c.pos.get('never-sent-1')[0] == 404
    assert c.pos.charge(c.stay(), '5000.00', key='never-sent-1')[0] == 201   # asking does not use it up


@pytest.mark.parametrize('change', [
    {'amount': '0.00'}, {'amount': '-5.00'}, {'amount': 5000}, {'amount': '1.005'}, {'amount': 'NaN'},
    {'amount': 'Infinity'}, {'amount': '1e3000'}, {'amount': '99999999999999.00'}, {'amount': None}, {'stay': ''},
    {'stay': ['x']}, {'room': None}, {'currency': ''}, {'order_number': ''}, {'at': '2026-12-15T10:00:00'},
    {'at': '2026-13-45T10:00:00+03:00'}, {'at': 7}, {'lines': 'x'}, {'lines': [{}] * 101}, {'net': '-1.00'}, {'tax': 'x'},
    {'cashier': {'a': 1}}, {'amount': '100000000.00'}, {'outlet': 'a\x00b'}])
def test_unusable_charge(c, change):
    status, answer = c.pos.charge(c.stay(), '5000.00', **change)
    assert (status, answer['code']) == (400, 'INVALID'), answer
    assert not RoomCharge.objects.exists() and c.balance() == 0


def test_unusable_body_and_key(c):
    for raw in (b'', b'[]', b'nope', b'"x"', b'\xff\xfe'):
        assert c.pos.call('POST', 'charges/', raw=raw, headers={'Idempotency-Key': 'abcdefgh'})[0] == 400
    for key in ('', 'short', 'x' * 65, 'with space 1'):
        status, answer = c.pos.call('POST', 'charges/', {
            'stay': 'x', 'room': '1', 'amount': '1.00', 'currency': 'TZS', 'order_number': '1'},
            headers={'Idempotency-Key': key})
        assert (status, answer['code']) == (400, 'INVALID')


def test_guest_who_left(c):
    stay = c.stay()
    check_out_guest(c.res.pk, c.manager)
    status, answer = c.pos.charge(stay, '5000.00')
    assert (status, answer['code']) == (409, 'NOT_IN_HOUSE') and not RoomCharge.objects.exists()


def test_moved_room_is_asked_again_with_the_same_key(c):
    stay = c.stay()
    move_guest(c.check_in.pk, c.h['rooms'][1].pk, 'Noise', c.manager)
    status, answer = c.pos.charge(stay, '5000.00')
    assert (status, answer['code'], answer['room_now']) == (409, 'ROOM_CHANGED', '102')
    key = c.pos.last_key
    assert c.pos.charge({**stay, 'room': '102'}, '5000.00', key=key)[0] == 201
    assert c.pos.rooms('101')[1]['stays'] == [] and c.stay('102')['stay'] == stay['stay']


def test_stay_of_another_connection_means_nothing():
    with Connected('AAA') as a, Connected('BBB') as b:
        stay = a.stay()
        status, answer = b.pos.charge(stay, '5000.00')
        assert (status, answer['code']) == (409, 'NOT_IN_HOUSE')
        a.pos.charge(stay, '5000.00')
        key = a.pos.last_key
        assert b.pos.get(key)[0] == 404
        assert b.pos.reverse(key)[0] == 404          # burns b's own key, not a's charge
        assert a.balance() == 5000 and a.pos.get(key)[0] == 200
        assert b.pos.call('GET', 'charges/')[1]['charges'] == []
        # a second restaurant of the same hotel does not see the first one's stays either
        bar = FakePos(through_django, name='Bar')
        assert bar.connect(new_code(a.hotel))[0] == 200
        assert bar.charge(stay, '5000.00')[1]['code'] == 'NOT_IN_HOUSE'
        own = bar.rooms('101')[1]['stays'][0]
        assert own['stay'] != stay['stay'] and bar.charge(own, '1000.00')[0] == 201 and a.balance() == 6000
        bar.server.server_close()


def test_limit_counts_both_restaurants_and_gives_back_what_is_reversed(c):
    c.settings.stay_limit = 10000
    c.settings.save()
    stay = c.stay()
    assert stay['limit_left'] == '10000.00'
    c.pos.charge(stay, '7000.00')
    key = c.pos.last_key
    status, answer = c.pos.charge(stay, '3001.00')
    assert (status, answer['code'], answer['limit_left']) == (409, 'OVER_LIMIT', '3000.00')
    assert c.pos.charge(stay, '3000.00')[0] == 201
    full = c.stay()
    assert (full['allowed'], full['limit_left']) == (False, '0.00') and full['reason']
    c.desk.post(pay_url(c.folio), {'amount': '10000', 'payment_method': 'CASH'}, format='json')
    assert c.stay()['limit_left'] == '0.00'       # paying at the hotel does not free it
    c.pos.reverse(key)
    assert c.stay()['limit_left'] == '7000.00'
    StaySettings.objects.create(check_in=c.check_in, limit=50000)
    assert c.stay()['limit_left'] == '47000.00'


def test_no_room_charges_for_this_guest(c):
    stay = c.stay()
    StaySettings.objects.create(check_in=c.check_in, no_charges=True)
    assert c.stay()['allowed'] is False and c.stay()['reason']
    assert c.pos.charge(stay, '5000.00')[1]['code'] == 'NOT_ALLOWED'


def test_closed_bill(c):
    stay = c.stay()
    Folio.objects.filter(pk=c.folio.pk).update(status='CLOSED')
    assert c.stay()['allowed'] is False
    assert c.pos.charge(stay, '5000.00')[1]['code'] == 'FOLIO_CLOSED'


@pytest.mark.parametrize('off', ['switch', 'plan', 'billing', 'inactive', 'disconnected'])
def test_link_off_refuses_new_charges_but_settles_old_ones(c, off):
    stay = c.stay()
    _status, first = c.pos.charge(stay, '5000.00')
    key = c.pos.last_key
    if off == 'switch':
        c.settings.enabled = False
        c.settings.save()
    elif off == 'disconnected':
        assert admin_client(c.hotel).post(f'{STAFF}links/{c.link.pk}/disconnect/', {}, format='json').status_code == 200
    else:
        if off == 'plan':
            c.hotel.plan = 'hotel_only'
        elif off == 'billing':
            c.hotel.disabled_modules = ['pos', 'billing']
        else:
            c.hotel.is_active = False
        c.hotel.save()
    assert c.pos.rooms('101')[0] == 409 and c.pos.rooms('101')[1]['code'] == 'LINK_OFF'
    assert c.pos.charge(stay, '1000.00')[1]['code'] == 'LINK_OFF'
    assert c.pos.charge(stay, '5000.00', key=key) == (200, first)
    assert c.pos.get(key) == (200, first)
    assert c.pos.reverse(key) == (200, {'reversed': True}) and c.balance() == 0
    assert c.pos.reverse('never-sent-2')[1]['code'] == 'NOT_RECEIVED'


def test_disconnected_key_stops_after_ninety_days(c):
    c.pos.charge(c.stay(), '5000.00')
    PosLink.objects.update(disconnected_at=timezone.now() - timedelta(days=89))
    assert c.pos.get(c.pos.last_key)[0] == 200
    assert c.pos.ping()[1]['why'] == 'disconnected'   # the restaurant's page can say the true reason
    PosLink.objects.update(disconnected_at=timezone.now() - timedelta(days=91))
    assert c.pos.ping()[0] == 401
    assert c.pos.get(c.pos.last_key)[0] == 401 and c.pos.rooms('101')[0] == 401


# ── taking back ──────────────────────────────────────────────────────────────

def test_reversal_is_a_second_line_once(c):
    c.pos.charge(c.stay(), '5000.00', order='ORD-9')
    key = c.pos.last_key
    assert c.pos.reverse(key) == (200, {'reversed': True}) == c.pos.reverse(key)
    first, back = c.lines()
    assert (first.amount, back.amount, back.tax_amount) == (5000, -5000, 0)
    assert back.description == 'Taken back: Restaurant (The Grill), order ORD-9' and c.balance() == 0
    row = RoomCharge.objects.get()
    assert (row.state, row.reversed_by, row.reverse_reason) == ('reversed', 'Neema', 'Wrong room')
    again = c.pos.charge(c.stay(), '5000.00', key=key, order='ORD-9')
    assert again[0] == 200 and again[1]['reversed'] is True and again[1]['charge'] == str(first.pk)
    assert c.balance() == 0 and len(c.lines()) == 2


def test_reversal_before_the_charge_arrives(c):
    status, answer = c.pos.reverse('late-charge-1')
    assert (status, answer['code']) == (404, 'NOT_RECEIVED')
    assert c.pos.reverse('late-charge-1')[0] == 404
    status, answer = c.pos.charge(c.stay(), '5000.00', key='late-charge-1')
    assert (status, answer['code']) == (409, 'REVERSED') and c.balance() == 0
    assert c.pos.get('late-charge-1')[0] == 404
    assert c.pos.call('GET', 'charges/')[1]['charges'] == []


def test_reversal_of_a_closed_bill(c):
    c.pos.charge(c.stay(), '5000.00')
    c.desk.post(pay_url(c.folio), {'amount': '5000', 'payment_method': 'CASH'}, format='json')
    check_out_guest(c.res.pk, c.manager)
    c.folio.refresh_from_db()
    assert c.folio.status == 'CLOSED'
    status, answer = c.pos.reverse(c.pos.last_key)
    assert (status, answer['code']) == (409, 'FOLIO_CLOSED') and 'reception' in answer['error']
    assert RoomCharge.objects.get().state == 'posted'


def test_reversal_after_the_guest_left_with_a_debt(c):
    c.pos.charge(c.stay(), '5000.00')
    check_out_guest(c.res.pk, c.manager, unpaid_reason='Company pays')
    c.folio.refresh_from_db()
    invoice = c.folio.invoices.get()
    assert c.folio.status == 'OPEN' and invoice.total == 5000
    assert c.pos.reverse(c.pos.last_key)[0] == 200
    c.folio.refresh_from_db()
    invoice.refresh_from_db()
    assert (c.folio.status, c.folio.balance, invoice.total) == ('CLOSED', 0, 0)


# ── second currency ──────────────────────────────────────────────────────────

def test_second_currency_is_rounded_once_and_the_rate_is_kept():
    with Connected(currency='TZS', pos_currency='USD') as c:
        status, answer = c.pos.charge(c.stay(), '10.33')
        assert status == 201
        assert (answer['amount_posted'], answer['currency_posted'], answer['rate']) == ('25825.00', 'TZS', '2500')
        from apps.billing.exchange import set_rate
        set_rate(c.hotel, second_currency='USD', unit_currency='USD', rate=2600)
        assert c.pos.charge(c.stay(), '10.33', key=c.pos.last_key) == (200, answer)   # the old rate
        assert c.pos.reverse(c.pos.last_key)[0] == 200 and c.balance() == 0           # to the shilling
        assert c.pos.charge(c.stay(), '0.01')[1]['amount_posted'] == '26.00'
        set_rate(c.hotel)
        assert c.pos.charge(c.stay(), '1.00')[1]['code'] == 'CURRENCY'


def test_hotel_in_dollars_restaurant_in_shillings():
    with Connected(currency='USD', pos_currency='TZS') as c:
        # 1 USD = 2,500 TZS; half a cent is rounded up
        assert c.pos.charge(c.stay(), '12512.50')[1]['amount_posted'] == '5.01'
        status, answer = c.pos.charge(c.stay(), '10.00')
        assert (status, answer['code']) == (409, 'CURRENCY') and c.balance() == D('5.01')
        assert c.stay()['currency'] == 'USD'


# ── the list ─────────────────────────────────────────────────────────────────

def test_list_by_day_of_the_hotel(c):
    stay = c.stay()
    for n in range(3):
        c.pos.charge(stay, f'{n + 1}000.00', order=f'ORD-{n}')
    c.pos.reverse(c.pos.last_key)
    first = RoomCharge.objects.order_by('pk').first()
    # 23:30 yesterday in Dar es Salaam is 20:30 UTC
    midnight = timezone.localtime(timezone.now(), timezone.get_fixed_timezone(180)).replace(
        hour=0, minute=0, second=0, microsecond=0)
    RoomCharge.objects.filter(pk=first.pk).update(created_at=midnight - timedelta(minutes=30))
    today, yesterday = c.today.isoformat(), (c.today - timedelta(days=1)).isoformat()
    rows = c.pos.call('GET', f'charges/?from={today}&to={today}&page=1')[1]
    assert [r['order_number'] for r in rows['charges']] == ['ORD-1', 'ORD-2'] and rows['next_page'] is None
    assert [r['reversed'] for r in rows['charges']] == [False, True]
    assert {'key', 'charge', 'room', 'guest', 'amount', 'currency', 'amount_posted', 'currency_posted', 'reversed',
            'at'} <= set(rows['charges'][0])
    both = c.pos.call('GET', f'charges/?from={yesterday}&to={today}')[1]['charges']
    assert [r['order_number'] for r in both] == ['ORD-0', 'ORD-1', 'ORD-2'] and both[0]['at'].endswith('+03:00')
    for query in ('from=x&to=y', f'from={today}&to={yesterday}', 'from=1000-01-01&to=2026-01-01', 'page=0', 'page=x',
                  'from=0001-01-01&to=0001-01-02', 'from=9999-12-30&to=9999-12-31'):
        assert c.pos.call('GET', f'charges/?{query}')[0] == 400, query


def test_list_has_pages(c):
    RoomCharge.objects.bulk_create([
        RoomCharge(link=c.link, key=f'many-{n:06d}', order_number=str(n)) for n in range(PAGE_SIZE + 1)])
    one, two = (c.pos.call('GET', f'charges/?page={n}')[1] for n in (1, 2))
    assert (len(one['charges']), one['next_page'], len(two['charges']), two['next_page']) == (PAGE_SIZE, 2, 1, None)


def test_a_charge_is_nobodys_choice_of_charge_code(c):
    """The code is not in the list for staff, and cannot be posted by hand."""
    c.pos.charge(c.stay(), '5000.00')
    code = FolioCharge.objects.get(reference='ORD-1').charge_code
    rows = c.desk.get('/api/v1/billing/charge-codes/?show_all=1').json()
    assert 'POS-REST' not in json.dumps(rows)
    r = c.desk.post(f'/api/v1/billing/folios/{c.folio.pk}/add-charge/', {'charge_code_id': code.pk, 'unit_price': '5'},
                    format='json')
    assert r.status_code == 404
    assert client(c.manager).get(f'/api/v1/billing/charge-codes/{code.pk}/').status_code == 404


def test_booking_without_a_folio_yet(c):
    res = make_res(c.h, rooms=(2,), guest=make_guest(c.hotel), status='CHECKED_IN')
    from apps.frontdesk.models import CheckIn
    CheckIn.objects.create(reservation=res, room=c.h['rooms'][2], guest=res.guest, registration_number='R-1',
                           expected_check_out=res.check_out_date)
    assert c.pos.charge(c.stay('103'), '5000.00')[0] == 201
    assert Folio.objects.get(reservation=res).balance == 5000
    assert LinkedStay.objects.count() == 1
