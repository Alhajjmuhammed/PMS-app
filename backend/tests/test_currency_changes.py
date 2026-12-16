"""
Changing a hotel's currency or exchange rate. Nothing is converted, so a change is free
only while there is nothing to relabel; otherwise it shows real amounts and asks, and it is
refused where the stored amounts certainly are in the present currency.
"""
from io import StringIO

import pytest
from django.core.management import call_command
from django.forms import modelform_factory
from django.urls import get_resolver
from django.utils import timezone

from apps.accounts.models import ActivityLog, User
from apps.billing.exchange import current_rate, set_rate
from apps.billing.models import CashierShift, ExchangeRate, Folio, Payment
from apps.payroll.models import PayRun
from apps.properties.admin import PropertyForm
from apps.properties.models import Property
from tests.money_helpers import D, charge, client, make_folio, user_for
from tests.poslink_helpers import Connected, link_on  # noqa: F401
from tests.test_money_second_currency import hotel_in, pay, rate_url, usd  # noqa: F401

pytestmark = pytest.mark.django_db


def url(h):
    return f"/api/v1/properties/{h['hotel'].pk}/"


def boss(h):
    return client(user_for(h['hotel']))


def currency_of(h):
    return Property.objects.get(pk=h['hotel'].pk).currency


def price(h, amount):
    h['rt'].base_rate = D(amount)
    h['rt'].save()


class TestCurrency:
    def test_free_without_amounts(self):
        h = hotel_in('USD')
        price(h, 0)
        r = boss(h).patch(url(h), {'currency': 'TZS'}, format='json')
        assert r.status_code == 200 and currency_of(h) == 'TZS'

    @pytest.mark.parametrize('path', ['property', 'settings'])
    def test_asks_with_real_amounts(self, path):
        """The old default: priced in shillings under a USD sign."""
        h = hotel_in('USD')
        price(h, 150000)
        folio = make_folio(h, '300000')
        pay(folio, '50000')
        c = boss(h)

        def send(**body):
            if path == 'property':
                return c.patch(url(h), body, format='json')
            return c.post('/api/v1/properties/settings/', body, format='json')
        for body in ({'currency': 'TZS'}, {'currency': 'TZS', 'confirm_currency': 'KES'},
                     {'currency': 'TZS', 'confirm_currency': True}):
            r = send(**body)
            assert r.status_code == 409 and r.data['code'] == 'confirm_currency', r.data
            assert currency_of(h) == 'USD'
        assert (r.data['from'], r.data['to']) == ('USD', 'TZS')
        assert [(e['kind'], e['before'], e['after']) for e in r.data['examples']] == [
            ('room', 'USD 150,000.00', 'TZS 150,000'), ('bill', 'USD 300,000.00', 'TZS 300,000'),
            ('payment', 'USD 50,000.00', 'TZS 50,000')]
        assert r.data['counts']['open_bills'] == 1 and r.data['counts']['payments'] == 1
        assert send(currency='TZS', confirm_currency='TZS').status_code == 200
        assert currency_of(h) == 'TZS'
        assert Folio.objects.get(pk=folio.pk).balance == 250000
        log = ActivityLog.objects.filter(property=h['hotel'], action='UPDATE').latest('id')
        assert log.extra['changes']['currency'] == ['USD', 'TZS']

    def test_bills_are_shown_only_to_who_may_see_them(self):
        h = hotel_in('USD')
        pay(make_folio(h, '300'), '50')
        clerk = client(user_for(h['hotel'], 'HOUSEKEEPING', perms=['property.view', 'property.settings']))
        r = clerk.patch(url(h), {'currency': 'TZS'}, format='json')
        assert r.status_code == 409 and {e['kind'] for e in r.data['examples']} == {'room'}

    def test_the_whole_form_with_the_same_currency_asks_nothing(self):
        h = hotel_in('USD')
        price(h, 100)
        r = boss(h).patch(url(h), {'currency': 'usd', 'phone': '123'}, format='json')
        assert r.status_code == 200 and r.data['phone'] == '123'

    def test_nothing_of_a_refused_form_is_saved(self):
        h = hotel_in('USD')
        price(h, 100)
        assert boss(h).patch(url(h), {'currency': 'TZS', 'phone': '123'}, format='json').status_code == 409
        assert Property.objects.get(pk=h['hotel'].pk).phone != '123'

    def test_refused_after_payments_at_a_rate(self, usd):  # noqa: F811
        pay(make_folio(usd, '100'), '250000', 'TZS', usd['rate'])
        r = boss(usd).patch(url(usd), {'currency': 'TZS', 'confirm_currency': 'TZS'}, format='json')
        assert r.status_code == 409 and r.data['code'] == 'currency_in_use' and currency_of(usd) == 'USD'
        assert current_rate(usd['hotel']) == usd['rate']

    def test_refused_after_a_restaurant_charged_a_room(self, link_on):
        with Connected(currency='TZS') as c:
            assert c.pos.charge(c.stay(), '15340.00')[0] in (200, 201)
            h = {'hotel': c.hotel}
            r = boss(h).patch(url(h), {'currency': 'USD', 'confirm_currency': 'USD'}, format='json')
            assert r.status_code == 409 and 'a restaurant has charged rooms in TZS' in str(r.data)
            assert currency_of(h) == 'TZS'

    def test_the_room_limit_is_among_the_amounts(self, link_on):
        with Connected(currency='TZS') as c:
            c.settings.stay_limit = 50000
            c.settings.save()
            r = boss({'hotel': c.hotel}).patch(url({'hotel': c.hotel}), {'currency': 'USD'}, format='json')
            limit = [e for e in r.data['examples'] if e['kind'] == 'limit']
            assert limit == [{'kind': 'limit', 'name': '', 'before': 'TZS 50,000', 'after': 'USD 50,000.00'}]

    def test_payslips_are_no_reason_to_refuse(self):
        """They are in shillings and stay so, whatever the hotel counts in (tests/test_payroll_currencies.py)."""
        h = hotel_in('TZS')
        PayRun.objects.create(property=h['hotel'], month='2026-10-01', currency='TZS')
        r = boss(h).patch(url(h), {'currency': 'USD', 'confirm_currency': 'USD'}, format='json')
        assert r.status_code == 200 and PayRun.objects.get().currency == 'TZS'

    def test_refused_while_a_shift_is_open(self):
        h = hotel_in('USD')
        shift = CashierShift.objects.create(property=h['hotel'], user=user_for(h['hotel']), opening_balance=100,
                                            shift_start=timezone.now())
        body = {'currency': 'TZS', 'confirm_currency': 'TZS'}
        assert boss(h).patch(url(h), body, format='json').data['code'] == 'currency_open_shift'
        CashierShift.objects.filter(pk=shift.pk).update(shift_end=timezone.now())
        assert boss(h).patch(url(h), body, format='json').status_code == 200

    def test_the_old_rate_does_not_come_back(self, usd):  # noqa: F811
        """There and back again: a rate of long ago must not be in force unseen."""
        c = boss(usd)
        for new in ('TZS', 'USD'):
            assert c.patch(url(usd), {'currency': new, 'confirm_currency': new}, format='json').status_code == 200
        assert current_rate(Property.objects.get(pk=usd['hotel'].pk)) is None
        assert [str(r) for r in ExchangeRate.objects.filter(property=usd['hotel'])][-1] == '1 USD = 2,500 TZS'

    def test_django_admin(self):
        h = hotel_in('USD')
        price(h, 150000)

        def errors(currency):
            form = modelform_factory(Property, form=PropertyForm, fields=['currency'])({'currency': currency}, instance=Property.objects.get(pk=h['hotel'].pk))
            return form.errors
        assert 'Property page' in str(errors('TZS')['currency'])
        assert not errors('USD')


class TestRate:
    def ask(self, h, rate, unit='USD', second='TZS', **kw):
        return boss(h).post(rate_url(h), {'second_currency': second, 'unit_currency': unit, 'rate': rate, **kw},
                            format='json')

    def test_first_rate_shows_what_a_room_would_cost(self):
        h = hotel_in('USD')
        price(h, 80)
        r = self.ask(h, '2500')
        assert r.status_code == 409 and (r.data['code'], r.data['reason']) == ('confirm_rate', 'first_rate')
        assert r.data['new'] == '1 USD = 2,500 TZS'
        assert r.data['examples'] == [{'owed': 'USD 80.00', 'paid': 'TZS 200,000'}]
        # the two currencies mixed up: the example gives it away
        r = self.ask(h, '2500', unit='TZS')
        assert r.data['examples'] == [{'owed': 'USD 80.00', 'paid': 'TZS 0.03'}] or 'TZS 0' in str(r.data['examples'])
        assert not ExchangeRate.objects.exists()
        assert self.ask(h, '2500', confirm=True).status_code == 200

    @pytest.mark.parametrize('unit,rate,ok', [
        ('USD', '2600', True), ('USD', '2999', True), ('USD', '2001', True),
        ('USD', '250', False), ('USD', '25000', False), ('USD', '3001', False), ('TZS', '2500', False),
    ])
    def test_far_from_the_last(self, usd, unit, rate, ok):  # noqa: F811
        r = self.ask(usd, rate, unit=unit)
        assert r.status_code == (200 if ok else 409), r.data
        if not ok:
            assert r.data['last'] == '1 USD = 2,500 TZS' and current_rate(usd['hotel']) == usd['rate']
            assert ('turned round' in r.data['error']) == (unit == 'TZS')

    def test_a_rate_after_a_pause_is_compared_too(self, usd):  # noqa: F811
        set_rate(usd['hotel'])
        assert self.ask(usd, '25').data['reason'] == 'far_rate'
        assert self.ask(usd, '2550').status_code == 200

    def test_the_other_direction_of_the_same_rate_is_no_question(self):
        h = hotel_in('RWF', second='UGX', unit='RWF', rate='2.5')
        assert self.ask(h, '2.6', unit='RWF', second='UGX').status_code == 200
        assert self.ask(h, '0.4', unit='UGX', second='UGX').status_code == 400

    def test_turning_off_asks_nothing(self, usd):  # noqa: F811
        assert boss(usd).post(rate_url(usd), {'second_currency': ''}, format='json').status_code == 200


def test_list_of_currencies_changes_nothing():
    wrong, right = hotel_in('USD', 'WRG'), hotel_in('TZS', 'RGT', second='USD', unit='USD', rate='2500')
    price(wrong, 150000)
    price(right, 150000)
    charge(make_folio(right, '10'), '5')
    before = [list(m.objects.order_by('pk').values()) for m in (Property, ExchangeRate, Folio, Payment)]
    out = StringIO()
    call_command('hotel_currencies', stdout=out)
    text = out.getvalue()
    assert 'USD 150,000.00: are these shillings?' in text and 'TZS 150,000' in text and '1 USD = 2,500 TZS' in text
    assert '2 hotels, 1 to check. Nothing was changed.' in text
    assert before == [list(m.objects.order_by('pk').values()) for m in (Property, ExchangeRate, Folio, Payment)]




def lists(resolver, before='/'):
    """Every address of the API without a number in it."""
    for p in resolver.url_patterns:
        path = before + str(p.pattern)
        if hasattr(p, 'url_patterns'):
            yield from lists(p, path)
        elif path.startswith('/api/v1/') and not set(path) & set('<(^$'):
            yield path


def test_no_report_adds_two_currencies():
    """A system admin who has not chosen a hotel got the shillings and the dollars in one sum."""
    hotels = hotel_in('TZS', 'SMA'), hotel_in('USD', 'SMB')
    for h, amount in zip(hotels, ('300000', '777')):
        pay(make_folio(h, amount), amount)
    User.objects.create_superuser(email='root@sum.test', password='x', first_name='R', last_name='A')

    def root():
        return client(User.objects.get(email='root@sum.test'))
    urls = [f'/api/v1/reports/{u}' for u in (
        'dashboard/', 'daily/', 'summary/', 'revenue/', 'revenue-forecast/', 'occupancy/',
        'advanced-analytics/', 'advanced-analytics/?metric=adr', 'night-audits/dashboard/')]
    for path in urls:
        r = root().get(path)
        assert r.status_code in (200, 400) and '300777' not in r.content.decode(), path
        if 'revenue' in path:
            assert r.status_code == 400 and r.data['error'] == 'Choose a property first.'
    assert root().get(urls[2]).data['period']['total_revenue'] is None
    for kind in ('OCCUPANCY', 'REVENUE', 'RESERVATION', 'CUSTOM'):
        r = root().post('/api/v1/reports/generate/', {
            'report_type': kind, 'start_date': str(hotels[0]['today']), 'end_date': str(hotels[0]['today'])}, format='json')
        assert r.status_code == 400 and r.data['error'] == 'Choose a property first.', kind
    for path in lists(get_resolver()):     # and so does no other page
        assert '300777' not in root().get(path).content.decode('utf-8', 'ignore'), path
    for h, amount in zip(hotels, (300000, 777)):
        r = root().get(urls[2], HTTP_X_PROPERTY_ID=str(h['hotel'].pk))
        assert float(r.data['period']['total_revenue']) == amount
    # one currency everywhere: the sum means something
    Property.objects.update(currency='TZS')
    assert float(root().get(urls[2]).data['period']['total_revenue']) == 300777
