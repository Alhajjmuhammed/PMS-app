"""The restaurant order behind a charge: kept as it came, asked for when it is missing, shown to the reception only."""
import copy as copying
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import ActivityLog
from apps.poslink.models import OrderCopy, RoomCharge
from apps.poslink.order_copy import ENDED, NOT_THERE, OTHER_CURRENCY

from .money_helpers import client, make_hotel, user_for
from .poslink_helpers import STAFF, Connected, link_on, system_admin  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures('link_on')]

ORDER = {
    'v': 1, 'currency': 'TZS', 'taken_at': '2026-12-16T13:05:00+03:00', 'number': 'ORD-1', 'placed_at': '2026-12-16T12:10:00+03:00',
    'type': 'dine-in', 'table': 'T4', 'more': 0, 'part': {'kind': 'whole'},
    'items': [{'name': 'Pilau', 'qty': 2, 'price': '5000.00', 'amount': '10000.00'},
              {'name': 'Juice', 'qty': 1, 'price': '4000.00', 'amount': '4000.00'}],
    'subtotal': '14000.00', 'discount': '1000.00', 'service_charge': '0.00', 'delivery_fee': '0.00',
    'tax': '2340.00', 'total': '15340.00'}


def order(**changes):
    return {**copying.deepcopy(ORDER), **changes}


@pytest.fixture
def c():
    with Connected() as connected:
        yield connected


def send(c, raw, amount='15340.00', **extra):
    """A charge with ``raw`` as its copy. (status, RoomCharge)"""
    key = extra.pop('key', None) or f'key-{RoomCharge.objects.count():05d}'
    status, _answer = c.pos.call('POST', 'charges/', {
        'key': key, 'stay': c.stay()['stay'], 'room': '101',
        'amount': amount, 'net': amount, 'tax': '0.00', 'currency': c.pos.currency, 'order_number': 'ORD-1',
        'order_ref': '1', 'outlet': 'The Grill', 'cashier': 'Neema',
        'lines': [{'name': 'Pilau', 'qty': 2, 'amount': '10000.00'}], **({} if raw is None else {'order': raw}), **extra,
    }, headers={'Idempotency-Key': key})
    return status, RoomCharge.objects.get(key=key)


def see(c, charge, by=None):
    return (by or c.desk).get(f'{STAFF}charges/{charge.pk}/order/')


def test_the_copy_is_kept_and_shown(c):
    status, charge = send(c, order())
    assert status == 201
    c.pos.down = True                       # not needed: the hotel has its own copy
    data = see(c, charge).data
    assert (data['order_number'], data['restaurant'], data['room'], data['amount']) == ('ORD-1', 'The Grill', '101', '15340.00')
    assert [(x['name'], x['qty'], x['amount']) for x in data['copy']['items']] == [('Pilau', 2, '10000.00'), ('Juice', 1, '4000.00')]
    assert (data['copy']['table'], data['copy']['discount'], data['copy']['tax'], data['copy']['total']) == ('T4', '1000.00', '2340.00', '15340.00')
    assert data['copy']['placed_at'] and data['copy']['part'] == {'kind': 'whole'} and data['taken_back'] is None
    assert not any(path.endswith('/order/') for _method, path in c.pos.calls)


def test_the_line_on_the_bill_names_its_charge_also_after_it_was_taken_back(c):
    _status, charge = send(c, order())
    c.pos.reverse(charge.key)
    lines = [x['restaurant'] for x in c.desk.get(f'/api/v1/billing/folios/{c.folio.pk}/').data['charges'] if x.get('restaurant')]
    assert [(x['charge'], x['order']) for x in lines] == [(charge.pk, 'ORD-1')] * 2
    lines = [x for x in c.desk.get(f'/api/v1/billing/folios/{c.folio.pk}/document/').data['lines'] if x.get('restaurant_charge')]
    assert [(x['restaurant_charge'], x['order_number']) for x in lines] == [(charge.pk, 'ORD-1')] * 2
    assert see(c, charge).data['taken_back']['reason'] == 'Wrong room'


BAD = {
    'text': 'nonsense', 'list': [1, 2], 'number': 5, 'empty': {}, 'true': True,
    'no items': order(items=[]), 'items are text': order(items=['a']), 'other order': order(number='ORD-2'),
    'no currency': {k: v for k, v in ORDER.items() if k != 'currency'}, 'other currency': order(currency='USD'),
    'money as number': order(total=15340), 'money nan': order(total='NaN'), 'money huge': order(total='9e99'),
    'negative': order(discount='-5.00'), 'sum': order(total='15341.00'), 'less than charged': order(
        items=[{'name': 'Pilau', 'qty': 1, 'price': '10.00', 'amount': '10.00'}], subtotal='10.00', discount='0.00', tax='0.00', total='10.00'),
    'quantity': order(items=[{'name': 'Pilau', 'qty': '2', 'price': '7000.00', 'amount': '14000.00'}]),
    'line': order(items=[{'name': 'Pilau', 'qty': 2, 'price': '5000.00', 'amount': '14000.00'}]),
    'people': order(part={'kind': 'equal', 'person': 3, 'people': 2}), 'more': order(more=-1),
    'huge list': order(items=[['x' * 100]] * 12000), 'huge text': order(table={'a': 'x' * 500_000}, total='x' * 500_000),
}


@pytest.mark.parametrize('name', BAD)
def test_an_odd_copy_never_stops_or_changes_a_charge(c, name):
    status, charge = send(c, BAD[name])
    assert status == 201 and charge.amount_posted == Decimal('15340.00') and c.balance() == Decimal('15340.00')
    assert not OrderCopy.objects.exists()
    data = see(c, charge).data
    assert data['copy'] is None and data['missing'] and data['lines'] == [{'name': 'Pilau', 'qty': '2', 'amount': '10000.00'}]


def test_a_copy_that_cannot_be_stored_leaves_the_charge(c, monkeypatch):
    from django.db import connection

    def broken(**kw):
        connection.cursor().execute('select no_such_column from poslink_roomcharge')
    monkeypatch.setattr(OrderCopy.objects, 'get_or_create', broken)
    status, charge = send(c, order())
    assert status == 201 and c.balance() == Decimal('15340.00') and charge.state == 'posted'


def test_the_same_key_again_and_the_comparison_do_not_look_at_the_copy(c):
    _status, charge = send(c, order(), key='same-key-1')
    status, _again = send(c, order(table='T9'), key='same-key-1')
    assert status == 200 and OrderCopy.objects.get().data['table'] == 'T4'
    assert send(c, None, key='same-key-1')[0] == 200
    assert 'order' not in charge.sent and c.posted() == 1


def test_names_are_cleaned_and_stay_text(c):
    odd = '<img src=x onerror=alert(1)>‮\u0007 {name}\n"quoted"   Ugali ç ' + 'y' * 300
    raw = order(items=[{'name': odd, 'qty': 2, 'price': '7000.00', 'amount': '14000.00'}], table='A​1')
    data = see(c, send(c, raw)[1]).data
    name = data['copy']['items'][0]['name']
    assert name.startswith('<img src=x onerror=alert(1)> {name} "quoted" Ugali ç y') and len(name) == 120
    assert data['copy']['table'] == 'A1'


def test_a_name_the_database_cannot_hold(c):
    raw = order(items=[{'name': 'Pi\x00lau \ud800', 'qty': 2, 'price': '7000.00', 'amount': '14000.00'}])
    status, charge = send(c, raw)
    assert status == 201 and OrderCopy.objects.get().data['items'][0]['name'] == 'Pilau'


def test_a_long_order(c):
    raw = order(items=[{'name': f'Dish {n}', 'qty': 1, 'price': '50.00', 'amount': '50.00'} for n in range(280)])
    data = see(c, send(c, raw)[1]).data['copy']
    assert len(data['items']) == 200 and data['more'] == 80


def test_parts(c):
    _s, part = send(c, order(part={'kind': 'whole'}), amount='5000.00')          # it says whole, the amount says not
    assert see(c, part).data['copy']['part'] == {'kind': 'amount'}
    _s, share = send(c, order(part={'kind': 'equal', 'person': 2, 'people': 3}), amount='5113.33')
    assert see(c, share).data['copy']['part'] == {'kind': 'equal', 'person': 2, 'people': 3}
    # 5,340 was paid before: half of the rest is not half of the order
    _s, left = send(c, order(part={'kind': 'equal', 'person': 1, 'people': 2}), amount='5000.00')
    assert see(c, left).data['copy']['part'] == {'kind': 'equal_rest', 'person': 1, 'people': 2}
    _s, some = send(c, order(part={'kind': 'items'}, items=[{'name': 'Juice', 'qty': 1, 'price': '4000.00', 'amount': '4000.00'}]),
                    amount='4382.85')
    data = see(c, some).data['copy']
    assert (data['part'], data['rest'], data['total']) == ({'kind': 'items'}, '382.85', '15340.00')


# ── asked for later ──────────────────────────────────────────────────────────

def test_asked_once_then_stored(c):
    _status, charge = send(c, None)
    c.pos.orders[charge.key] = order(later=True, changed=True)
    data = see(c, charge).data
    assert data['copy']['later'] is True and data['copy']['changed'] is True and data['lines'] == [] and not data['missing']
    c.pos.down = True
    assert see(c, charge).data['copy']['total'] == '15340.00'
    assert [path for _m, path in c.pos.calls if path.endswith('/order/')] == [f'/hotel-link/v1/charges/{charge.key}/order/']


def test_restaurant_down_older_or_odd(c):
    _status, charge = send(c, None)
    data = see(c, charge).data                                                 # an older system: 404
    assert (data['missing'], data['again'], data['copy'], len(data['lines'])) == (NOT_THERE, False, None, 1)
    c.pos.orders[charge.key] = order(number='ORD-77')
    assert 'cannot be read' in see(c, charge).data['missing']
    c.pos.down = True
    assert see(c, charge).data['again'] is True
    assert not OrderCopy.objects.exists()
    c.pos.down = False
    c.pos.orders[charge.key] = order()
    assert see(c, charge).data['copy']['total'] == '15340.00'


def test_after_the_connection_ended_nobody_is_asked(c):
    _status, charge = send(c, None)
    c.link.disconnected_at = charge.created_at.replace(year=2020)
    c.link.save()
    c.pos.calls.clear()
    assert see(c, charge).data['missing'] == ENDED and c.pos.calls == []


@pytest.mark.parametrize('hotel, restaurant, unit, rate, amount, posted, text', [
    ('USD', 'TZS', 'USD', '2500', '15340.00', '6.14', '1 USD = 2,500 TZS'),
    ('TZS', 'USD', 'USD', '2500', '15.34', '38350.00', '1 USD = 2,500 TZS'),
    ('TZS', 'KES', 'KES', '19.5', '1534.00', '29913.00', '1 KES = 19.5 TZS'),
    ('EUR', 'UGX', 'EUR', '4100', '61500.00', '15.00', '1 EUR = 4,100 UGX'),
])
def test_two_currencies(hotel, restaurant, unit, rate, amount, posted, text):
    from apps.billing.exchange import set_rate
    with Connected(currency=hotel, pos_currency=restaurant) as c:
        def new_rate(value):
            set_rate(c.hotel, second_currency=restaurant, unit_currency=unit, rate=value)
        new_rate(Decimal(rate))
        raw = order(currency=restaurant, items=[{'name': 'Pilau', 'qty': 1, 'price': amount, 'amount': amount}],
                    subtotal=amount, discount='0.00', tax='0.00', total=amount)
        _status, charge = send(c, raw, amount=amount, expect_posted=posted, expect_currency=hotel)

        def check():
            data = see(c, charge).data
            assert (data['amount'], data['currency'], data['amount_posted'], data['currency_posted'], data['rate_text']) == (
                amount, restaurant, posted, hotel, text)
            assert (data['copy']['currency'], data['copy']['total'], data['copy']['items'][0]['price']) == (restaurant, amount, amount)
        check()
        new_rate(Decimal(rate) * 2)             # the hotel changes its rate: the charge keeps its own
        check()
        c.hotel.currency = 'GBP'                # and even its currency
        c.hotel.save()
        check()


def test_the_restaurant_uses_another_currency_now(c):
    _status, charge = send(c, None)
    c.pos.orders[charge.key] = order(currency='USD', later=True)
    data = see(c, charge).data
    assert (data['missing'], data['again'], data['copy'], data['currency']) == (OTHER_CURRENCY, False, None, 'TZS')
    assert not OrderCopy.objects.exists()


# ── who ──────────────────────────────────────────────────────────────────────

def test_only_people_who_may_see_the_bills_of_this_hotel(c):
    _status, charge = send(c, order())
    other = make_hotel('OTH')['hotel']
    for who, expected in ((c.desk, 200), (client(user_for(c.hotel, 'FRONT_DESK')), 200), (client(user_for(c.hotel, 'HOUSEKEEPING')), 403),
                          (client(user_for(other)), 404), (APIClient(), 401)):
        assert see(c, charge, who).status_code == expected
        answer = who.post(f'{STAFF}charges/{charge.pk}/order/printed/', {}, format='json')
        assert answer.status_code == expected
    assert c.desk.get(f'{STAFF}charges/{charge.pk + 999}/order/').status_code == 404
    c.hotel.plan = 'hotel_only'             # the bill is still there, so is its order
    c.hotel.save()
    assert see(c, charge).status_code == 200


def test_burned_keys_have_no_order(c):
    c.pos.reverse('never-arrived-1')
    assert see(c, RoomCharge.objects.get(key='never-arrived-1')).status_code == 404


def test_printing_is_in_the_audit_log(c):
    _status, charge = send(c, order())
    assert c.desk.post(f'{STAFF}charges/{charge.pk}/order/printed/', {}, format='json').data == {'ok': True}
    entry = ActivityLog.objects.get(action='PRINT')
    assert (entry.user, entry.property, entry.description) == (
        c.manager, c.hotel, 'Copy of restaurant order ORD-1 printed, room 101')


def test_the_bill_asks_the_database_once(c):
    url = f'/api/v1/billing/folios/{c.folio.pk}/'
    send(c, order())
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    with CaptureQueriesContext(connection) as one:
        c.desk.get(url)
    for n in range(5):
        c.pos.reverse(send(c, order())[1].key)
    with CaptureQueriesContext(connection) as many:
        c.desk.get(url)
    assert len(many) == len(one)


def test_the_copy_uses_the_words_of_the_hotels_place(c):
    """In Zanzibar there is no EFD: the Swahili text of the mainland names one."""
    from apps.billing.invoice_sw import TEXTS
    _status, charge = send(c, order())
    said = {}
    for place in ('', 'ZANZIBAR', 'OTHER'):
        type(c.hotel).objects.filter(pk=c.hotel.pk).update(location=place)
        said[place] = see(c, charge).data['not_fiscal']
    assert said == {'': 'This is not a fiscal receipt.', 'ZANZIBAR': 'This is not a ZRA (VFMS) fiscal receipt.',
                    'OTHER': 'This document is not a fiscal receipt.'}
    assert ['EFD' in TEXTS[said[p]] for p in ('', 'ZANZIBAR', 'OTHER')] == [True, False, False]


def test_a_wrong_clock_is_named_like_on_the_other_pages(c):
    _status, charge = send(c, None)
    c.pos.clock = 900
    data = see(c, charge).data
    assert 'The clocks of the two systems do not agree' in data['missing'] and data['again'] is True
