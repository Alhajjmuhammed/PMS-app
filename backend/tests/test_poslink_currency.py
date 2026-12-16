"""Restaurant and hotel with different currencies: what is shown is what is posted, parts add up, a changed setting posts nothing."""
from decimal import ROUND_HALF_UP
from decimal import Decimal as D

import pytest

from apps.billing.exchange import set_rate
from apps.billing.models import ExchangeRate
from apps.poslink import services
from apps.poslink.models import PosLink, RoomCharge
from apps.properties.models import Property

from .poslink_helpers import STAFF, Connected, admin_client, link_on  # noqa: F401

pytestmark = pytest.mark.usefixtures('link_on')

# hotel, restaurant, unit, rate, bill of the restaurant, the hotel's amount calculated by hand
PAIRS = [
    ('TZS', 'USD', 'USD', '2500', '12.00', '30000.00'), ('TZS', 'USD', 'USD', '2512.5', '10.33', '25954.00'),
    ('USD', 'TZS', 'USD', '2500', '15340.00', '6.14'), ('TZS', 'KES', 'KES', '19.4', '1250.50', '24260.00'),
    ('USD', 'UGX', 'USD', '3600', '50000.00', '13.89'), ('RWF', 'USD', 'USD', '1450', '3.99', '5786.00'),
    ('TZS', 'EUR', 'EUR', '2900', '8.45', '24505.00'), ('ZAR', 'USD', 'USD', '17.5', '19.99', '349.83'),
    ('TZS', 'JPY', 'JPY', '16.45', '1200.00', '19740.00'), ('USD', 'JPY', 'USD', '152', '1200.00', '7.89'),
    ('JPY', 'CNY', 'CNY', '21.4', '88.50', '1894.00'),
]


def pair(own, other, unit, rate):
    c = Connected(currency=own)
    set_rate(c.hotel, second_currency=other, unit_currency=unit, rate=D(rate))
    c.pos.currency = other
    return c


@pytest.mark.parametrize('own,other,unit,rate,amount,posted', PAIRS)
def test_every_pair_is_quoted_posted_and_given_back_to_the_unit(own, other, unit, rate, amount, posted):
    with pair(own, other, unit, rate) as c:
        status, quote = c.pos.quote(amount)
        assert (status, quote['quotes']) == (200, [{'amount': amount, 'amount_posted': posted}])
        assert (quote['currency'], quote['currency_posted']) == (other, own) and quote['rate_text'].startswith(f'1 {unit} = ')
        status, answer = c.pos.charge(c.stay(), amount)
        assert (status, answer['amount_posted'], answer['currency_posted']) == (201, posted, own)
        assert c.balance() == D(posted)
        set_rate(c.hotel, second_currency=other, unit_currency=unit, rate=D(rate) * 3)
        assert c.pos.reverse(c.pos.last_key)[0] == 200 and c.balance() == 0


@pytest.mark.parametrize('own,other,unit,rate,amount,_posted', PAIRS)
def test_parts_add_up_to_the_whole_however_it_is_split(own, other, unit, rate, amount, _posted):
    """33 small parts and a rest, over two rooms: not a unit more or less than the order converted once."""
    def worth(value):
        worth = D(value) * D(rate) if unit == other else D(value) / D(rate)
        return worth.quantize(D('1') if own in ('TZS', 'RWF', 'JPY') else D('0.01'), rounding=ROUND_HALF_UP)

    with pair(own, other, unit, rate) as c:
        _res, _check_in, second = c.guest_in(1)
        stays = c.stay(), c.stay('102')
        step = D('1') if other in ('TZS', 'UGX', 'JPY') else D('0.01')
        part = (D(amount) / 34).quantize(step)
        parts = [part] * 33 + [D(amount) - part * 33]
        keys, posted = [], D('0')
        for n, value in enumerate(parts):
            status, answer = c.pos.charge(stays[n % 2], f'{value:.2f}')
            if status == 409:   # worth less than the smallest unit together with the others: nothing is posted
                assert answer.get('too_small'), answer
                parts[-1 if n < 33 else n] += value if n < 33 else 0
                continue
            assert status == 201, answer
            keys.append(c.pos.last_key)
            posted += D(answer['amount_posted'])
        assert posted == worth(amount) == c.balance() + c.balance(second)
        # one part in the middle is taken back and charged again: still the whole
        c.pos.reverse(keys[len(keys) // 2])
        gone = RoomCharge.objects.get(key=keys[len(keys) // 2])
        assert c.balance() + c.balance(second) == worth(amount) - gone.amount_posted
        assert c.pos.charge(stays[0], f'{gone.amount:.2f}')[0] == 201
        assert c.balance() + c.balance(second) == worth(amount)
        for charge in RoomCharge.objects.filter(state='posted'):
            assert c.pos.reverse(charge.key)[0] == 200
        assert c.balance() == c.balance(second) == 0


def test_a_rate_changed_after_it_was_shown_posts_nothing():
    with pair('TZS', 'USD', 'USD', '2500') as c:
        shown = ('30000.00', 'TZS')
        set_rate(c.hotel, second_currency='USD', unit_currency='USD', rate=D(2600))
        status, answer = c.pos.charge(c.stay(), '12.00', shown=shown)
        assert (status, answer['code'], answer['amount_posted'], answer['currency_posted'], answer['rate_text']) == (
            409, 'AMOUNT_CHANGED', '31200.00', 'TZS', '1 USD = 2,600 TZS')
        assert c.balance() == 0 and not RoomCharge.objects.exists()
        assert c.pos.charge(c.stay(), '12.00', shown=('31200.00', 'TZS'))[0] == 201
        # stored: the same key gets the same answer at any rate, whatever was shown
        set_rate(c.hotel, second_currency='USD', unit_currency='USD', rate=D(2000))
        assert c.pos.charge(c.stay(), '12.00', key=c.pos.last_key, shown=('31200.00', 'TZS'))[0] == 200
        assert c.balance() == 31200
        for wrong in (('31200.00', 'USD'), ('31200.00', ''), ('0.00', 'TZS')):
            assert c.pos.charge(c.stay(), '12.00', shown=wrong)[1]['code'] == 'AMOUNT_CHANGED'
        assert c.pos.charge(c.stay(), '12.00', shown=('abc', 'TZS'))[0] == 400


def test_a_hotel_that_changes_its_currency_posts_nothing_in_the_new_one():
    with Connected(currency='TZS') as c:
        shown = ('15340.00', 'TZS')
        assert c.pos.charge(c.stay(), '15340.00', shown=shown)[0] == 201
        Property.objects.filter(pk=c.hotel.pk).update(currency='USD')
        assert c.pos.charge(c.stay(), '15340.00', shown=shown)[1]['code'] == 'CURRENCY'
        c.hotel.refresh_from_db()
        set_rate(c.hotel, second_currency='TZS', unit_currency='USD', rate=D(2500))
        status, answer = c.pos.charge(c.stay(), '15340.00', shown=shown)
        assert (status, answer['code'], answer['amount_posted']) == (409, 'AMOUNT_CHANGED', '6.14')
        assert c.pos.charge(c.stay(), '15340.00')[1]['amount_posted'] == '6.14'
        # never one total of both
        data = c.desk.get(f'{STAFF}statement/').data
        assert (data['currency'], data['total']) == ('USD', '6.14')
        assert data['other_totals'] == [
            {'currency': 'TZS', 'total': '15340.00', 'taken_back': '0.00', 'net_total': '15340.00'}]
        text = c.desk.get(f'{STAFF}statement/?export=csv').content.decode()
        assert '15340.00,TZS' in text and '6.14,USD' in text and '15346.14' not in text
        assert services.charged(c.check_in.__class__.objects.get(pk=c.check_in.pk)) == D('6.14')


def test_an_older_restaurant_system_keeps_working_in_the_same_currency_only():
    with pair('TZS', 'USD', 'USD', '2500') as c:
        status, answer = c.pos.charge(c.stay(), '12.00', shown=None)
        assert (status, answer['code']) == (409, 'CURRENCY') and 'must be updated' in answer['error']
        assert c.balance() == 0
        assert c.pos.charge(c.stay(), '15340.00', shown=None, currency='TZS')[1]['amount_posted'] == '15340.00'


def test_a_nul_character_is_no_server_error():
    with Connected() as c:   # (PostgreSQL refuses it; SQLite does not mind)
        assert 'a\x00' not in str(c.pos.call('GET', 'rooms/?q=a%00b')) and c.pos.call('GET', 'rooms/?q=1%0001')[1]['stays']
        assert c.pos.call('GET', 'charges/a%00bcccccccccc/')[0] == 404


def test_the_limit_is_in_the_hotels_currency():
    with pair('TZS', 'USD', 'USD', '2500') as c:
        c.desk.patch(STAFF, {'stay_limit': '30000'}, format='json')
        assert c.stay()['limit_left'] == '30000.00'
        status, answer = c.pos.charge(c.stay(), '12.01')
        assert (status, answer['code'], answer['limit_left']) == (409, 'OVER_LIMIT', '30000.00')
        assert c.pos.charge(c.stay(), '12.00')[0] == 201 and c.stay()['allowed'] is False


def test_quote_answers_examples_and_refuses_nonsense():
    with pair('TZS', 'USD', 'USD', '2500') as c:
        assert [q['amount_posted'] for q in c.pos.quote('10000.00', '0.01', '12.50')[1]['quotes']] == [
            '25000000.00', '25.00', '31250.00']
        assert c.pos.quote('15000.00', currency='TZS')[1] == {
            'currency': 'TZS', 'currency_posted': 'TZS', 'rate': None, 'rate_text': None, 'rate_at': None,
            'quotes': [{'amount': '15000.00', 'amount_posted': '15000.00'}]}
        assert c.pos.quote('1.00', currency='KES')[1]['code'] == 'CURRENCY'
        for query in ('x=1', 'currency=USD', 'amount=1.00', 'currency=USD&amount=x', 'currency=USD&amount=-1.00',
                      'currency=USD&amount=0.00', 'currency=USD&' + '&'.join(['amount=1.00'] * 11), 'currency=%00&amount=1.00',
                      'currency=USD&amount=1.00&order_ref=%00'):
            assert c.pos.call('GET', f'quote/?{query}')[0] == 400, query
        assert c.pos.call('GET', 'quote/?currency=USD&amount=1.00', key='wrong')[0] == 401
        c.settings.enabled = False   # the owner of the restaurant can check the currency before the hotel switches on
        c.settings.save()
        assert c.pos.quote('1.00')[0] == 200
        services.disconnect(PosLink.objects.get())
        assert c.pos.quote('1.00')[1]['code'] == 'LINK_OFF'


def test_the_restaurant_is_told_of_another_currency(django_capture_on_commit_callbacks):
    with Connected(currency='TZS') as c:
        c.pos.ping()

        def after(act):
            with django_capture_on_commit_callbacks(execute=True):
                act()
            said = c.pos.told[-1]
            return said['enabled'], said['currency'], said['second_currency'], len(c.pos.told)

        assert after(lambda: set_rate(c.hotel, second_currency='USD', unit_currency='USD', rate=D(2500))) == (True, 'TZS', 'USD', 1)
        assert after(lambda: set_rate(c.hotel, second_currency='USD', unit_currency='USD', rate=D(2600))) == (True, 'TZS', 'USD', 1)
        assert after(lambda: set_rate(c.hotel)) == (True, 'TZS', None, 2)
        admin = admin_client(c.hotel)
        url = f'/api/v1/properties/{c.hotel.pk}/'
        assert after(lambda: admin.patch(url, {'currency': 'USD'}, format='json')) == (True, 'TZS', None, 2)   # asked first
        usd = {'currency': 'USD', 'confirm_currency': 'USD'}
        assert after(lambda: admin.patch(url, usd, format='json')) == (True, 'USD', None, 3)
        c.hotel.refresh_from_db()
        assert after(lambda: set_rate(c.hotel, second_currency='TZS', unit_currency='USD', rate=D(2500)))[:3] == (True, 'USD', 'TZS')
        # the change also ends the rate: whatever is told on the way, the last word is what counts now
        assert after(lambda: admin.patch(url, {'currency': 'KES', 'confirm_currency': 'KES'}, format='json'))[:3] == (True, 'KES', None)


def test_open_bills_carry_the_restaurants_currency_of_now():
    with pair('TZS', 'USD', 'USD', '2500') as c:
        PosLink.objects.update(currency='KES')
        c.pos.open_bills[c.stay()['stay']] = {
            'currency': 'USD', 'orders': [{'number': 'A', 'total': '12.00', 'status': 'served'}],
            'pending': [{'amount': '500.00', 'currency': 'KES'}, {'amount': '1.00'}]}
        (found,) = services.open_at_restaurants(c.res)
        assert found['currency'] == 'USD' and [p['currency'] for p in found['pending']] == ['KES', 'USD']


def rate_post(c, **data):
    r = admin_client(c.hotel).post(f'/api/v1/properties/{c.hotel.pk}/exchange-rate/', data, format='json')
    return r.status_code, r.data.get('code'), r.data


def test_a_strange_exchange_rate_has_to_be_confirmed():
    with Connected(currency='TZS') as c:
        usd = {'second_currency': 'USD', 'unit_currency': 'USD'}
        assert rate_post(c, **usd, rate='0.0004')[0] == 400   # upside down: shown the right way round
        for rate in ('0', '-2500', '2000000', 'x', 'NaN', 'Infinity', '2500.1234567'):
            assert rate_post(c, **usd, rate=rate)[0] == 400, rate
        for unit, rate in (('TZS', '2500'), ('USD', '25000'), ('USD', '250'), ('USD', '2.5'), ('USD', '1')):
            status, code, data = rate_post(c, second_currency='USD', unit_currency=unit, rate=rate)
            assert (status, code, data['reason'], data['usual']) == (409, 'confirm_rate', 'unusual_rate', '1 USD = 2,500 TZS'), rate
        assert not ExchangeRate.objects.exists()
        assert rate_post(c, **usd, rate='2512.5')[2]['reason'] == 'first_rate'   # a first one is always shown with amounts
        assert rate_post(c, **usd, rate='2512.5', confirm=True)[0] == 200
        assert rate_post(c, **usd, rate='2600.123456')[0] == 200   # twice a day, with decimals
        status, code, data = rate_post(c, **usd, rate='26001.23')
        assert (status, code, data['reason'], data['usual']) == (409, 'confirm_rate', 'far_rate', None)
        assert (data['last'], data['new']) == ('1 USD = 2,600.123456 TZS', '1 USD = 26,001.23 TZS')
        assert rate_post(c, **usd, rate='26001.23', confirm=True)[0] == 200   # the hotel knows best
        assert rate_post(c, **usd, rate='26001.23')[0] == 200                 # the same again
        assert rate_post(c, second_currency='ABC', unit_currency='ABC', rate='7', confirm=True)[0] == 200   # nothing to compare with
        assert rate_post(c, second_currency='')[0] == 200
