"""
A hotel that also takes payments in a second currency (apps/billing/exchange.py), and
leftovers too small to pay.
"""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import ActivityLog
from apps.billing.exchange import (
    amount_due, convert, current_rate, folio_currencies, set_rate, to_base, to_second,
)
from apps.billing.models import CashierShift, ExchangeRate, Folio, Invoice, Payment
from apps.billing.payments import PaymentError, refund_payment, take_payment, void_payment
from apps.billing.reporting import received_by_currency, received_total
from apps.billing.services import BillingService, InsufficientBalanceError
from tests.money_helpers import D, charge, client, make_folio, make_hotel, make_res, pay_url, user_for

pytestmark = pytest.mark.django_db


def hotel_in(currency, code='HTL', second=None, unit=None, rate=None, **kw):
    h = make_hotel(code, **kw)
    h['hotel'].currency = currency
    h['hotel'].save()
    if second:
        h['rate'], _ = set_rate(h['hotel'], second_currency=second, unit_currency=unit, rate=D(rate))
    return h


@pytest.fixture
def usd():   # prices in USD, guest pays TZS
    return hotel_in('USD', second='TZS', unit='USD', rate='2500')


@pytest.fixture
def tzs():   # prices in TZS, guest pays USD
    return hotel_in('TZS', 'TZH', second='USD', unit='USD', rate='2500')


def pay(folio, amount, currency='', rate=None, method='CASH', **kw):
    return take_payment(folio, amount=D(amount), method=method, currency=currency,
                        rate_id=rate.pk if rate else None, **kw)


def again(folio):
    return Folio.objects.get(pk=folio.pk)


def rate_url(h):
    return f"/api/v1/properties/{h['hotel'].pk}/exchange-rate/"


USD_RATE = {'second_currency': 'TZS', 'unit_currency': 'USD', 'rate': '2500'}


class TestRounding:
    def test_each_currency_has_its_unit(self):
        assert convert('100.01', D(2500), 'USD', 'TZS') == D('250025')
        assert convert('0.33', D('2533.33'), 'USD', 'TZS') == D('836')     # 835.9989
        assert convert('151010', D(2500), 'USD', 'USD') == D('60.40')
        assert convert('12.5', D(2500), 'USD', 'USD') == D('0.01')         # half up

    @pytest.mark.parametrize('rate', ['2500', '2533.33', '2417.123456', '2699.99', '150'])
    def test_paying_what_is_shown_settles_the_bill_usd_base(self, rate):
        h = hotel_in('USD', second='TZS', unit='USD', rate=rate)
        for amount in ('0.01', '0.99', '33.33', '100.01', '847.63', '99999.99'):
            folio = make_folio(h, amount)
            shown = D(folio_currencies(folio)['second']['balance'])
            assert shown == shown.to_integral_value()
            payment = pay(folio, shown, 'TZS', h['rate'])
            assert payment.amount == D(amount)
            assert again(folio).balance == 0

    @pytest.mark.parametrize('rate', ['2500', '2533.33', '2417.123456', '2699.99', '129.5'])
    def test_paying_what_is_shown_settles_the_bill_tzs_base(self, rate):
        h = hotel_in('TZS', second='USD', unit='USD', rate=rate)
        for amount in ('1500', '84999', '151010', '150000.44', '149999.56', '9999999'):
            folio = make_folio(h, amount)
            payment = pay(folio, folio_currencies(folio)['second']['balance'], 'USD', h['rate'])
            assert payment.amount == D(amount)
            assert again(folio).balance == 0

    def test_rate_given_from_the_hotels_side(self):
        h = hotel_in('USD', second='TZS', unit='USD', rate='2500')
        k = hotel_in('KES', 'KES1', second='TZS', unit='KES', rate='19.25')
        assert to_second(D('100'), h['rate']) == D('250000')
        assert to_second(D('100'), k['rate']) == D('1925')
        assert to_base(D('1925'), k['rate']) == D('100.00')

    def test_partial_payments_end_at_exactly_zero(self, tzs, usd):
        folio = make_folio(tzs, '151010')
        assert pay(folio, '30.33', 'USD', tzs['rate']).amount == D('75825')
        assert folio_currencies(again(folio))['second']['balance'] == '30.07'   # 75,185 TZS
        assert pay(folio, '30.07', 'USD', tzs['rate']).amount == D('75185')
        assert again(folio).balance == 0

        folio = make_folio(usd, '100')
        for part in ('83333', '83333'):   # each is worth 33.33: every payment can be checked with its rate
            pay(folio, part, 'TZS', usd['rate'])
        left = folio_currencies(again(folio))['second']['balance']
        assert left == '83350.00'
        pay(folio, left, 'TZS', usd['rate'])
        assert again(folio).balance == 0

    def test_part_in_each_currency(self, usd):
        folio = make_folio(usd, '100')
        pay(folio, '40')
        assert folio_currencies(again(folio))['second']['balance'] == '150000.00'
        pay(folio, '150000', 'TZS', usd['rate'])
        assert again(folio).balance == 0

    def test_paying_more_is_credit(self, usd):
        folio = make_folio(usd, '100')
        pay(folio, '300000', 'TZS', usd['rate'])
        assert again(folio).balance == D('-20')


class TestTakingPayments:
    def post(self, h, folio, user=None, **body):
        return client(user or user_for(h['hotel'])).post(
            pay_url(folio), {'payment_method': 'CASH', **body}, format='json')

    def test_server_works_out_the_amount_and_keeps_the_rate(self, usd):
        folio = make_folio(usd, '100')
        r = self.post(usd, folio, amount='125000', currency='TZS', rate_id=usd['rate'].pk,
                      base_amount='100', exchange_rate='1')
        assert r.status_code == 200, r.data
        assert r.data['payment']['amount'] == '50.00'
        assert r.data['payment']['received'] == {
            'currency': 'TZS', 'amount': '125000.00', 'rate': '2500.000000', 'unit_currency': 'USD',
            'rate_text': '1 USD = 2,500 TZS'}
        assert r.data['amount_due'] == '50.00'
        assert r.data['second_currency']['balance'] == '125000.00'
        assert r.data['second_currency']['total'] == '250000.00'

    def test_options_show_the_rate_only_when_set_up(self, usd):
        folio = make_folio(usd, '100')
        c = client(user_for(usd['hotel']))
        data = c.get(f'/api/v1/billing/folios/{folio.pk}/payment-options/').data
        assert data['second_currency']['balance'] == '250000.00'
        assert data['second_currency']['rate_id'] == usd['rate'].pk
        assert data['second_currency']['decimals'] == 0
        methods = {m['value']: m['second_currency'] for m in data['methods']}
        assert methods['CASH'] and methods['M_PESA'] and not methods['CITY_LEDGER'] and not methods['LOYALTY']
        set_rate(usd['hotel'])
        data = c.get(f'/api/v1/billing/folios/{folio.pk}/payment-options/').data
        assert data['second_currency'] is None and data['currency'] == 'USD'

    def test_changed_rate_is_refused_with_the_new_amount(self, usd):
        folio = make_folio(usd, '100')
        new, _ = set_rate(usd['hotel'], second_currency='TZS', unit_currency='USD', rate=D('2600'))
        r = self.post(usd, folio, amount='250000', currency='TZS', rate_id=usd['rate'].pk)
        assert r.status_code == 409 and r.data['code'] == 'RATE_CHANGED'
        assert '1 USD = 2,600 TZS' in r.data['error'] and 'TZS 260,000' in r.data['error']
        assert r.data['second_currency']['balance'] == '260000.00'
        assert r.data['second_currency']['rate_id'] == new.pk
        assert not Payment.objects.exists()
        # also for an app that does not say which rate it showed
        assert self.post(usd, folio, amount='250000', currency='TZS').data['code'] == 'RATE_CHANGED'
        assert self.post(usd, folio, amount='260000', currency='TZS', rate_id=new.pk).data['amount_due'] == '0.00'

    def test_same_rate_saved_again_is_no_change(self, usd):
        entry, changed = set_rate(usd['hotel'], second_currency='TZS', unit_currency='USD', rate=D('2500.00'))
        assert entry == usd['rate'] and not changed

    def test_old_payments_keep_their_rate(self, usd):
        folio = make_folio(usd, '100')
        payment = pay(folio, '125000', 'TZS', usd['rate'])
        set_rate(usd['hotel'], second_currency='TZS', unit_currency='USD', rate=D('5000'))
        payment.refresh_from_db()
        assert (payment.amount, payment.exchange_rate) == (D('50'), D('2500'))
        assert again(folio).balance == D('50')
        data = folio_currencies(again(folio))
        assert data['payments'][payment.pk]['rate_text'] == '1 USD = 2,500 TZS'
        assert data['second']['balance'] == '250000.00'

    def test_retry_returns_the_first_payment_with_its_rate(self, usd):
        folio = make_folio(usd, '100')
        body = {'amount': '250000', 'currency': 'TZS', 'rate_id': usd['rate'].pk, 'idempotency_key': 'key-tzs-0001'}
        first = self.post(usd, folio, **body)
        for change in ({'rate': D('2600'), 'second_currency': 'TZS', 'unit_currency': 'USD'}, {}):
            set_rate(usd['hotel'], **change)   # another rate, then switched off
            r = self.post(usd, folio, **body)
            assert r.status_code == 200 and r.data['replayed'] is True
            assert r.data['payment']['id'] == first.data['payment']['id']
            assert r.data['payment']['received']['rate'] == '2500.000000'
        assert Payment.objects.count() == 1

    def test_key_for_the_same_number_in_another_currency_is_refused(self, usd):
        folio = make_folio(usd, '500000')
        self.post(usd, folio, amount='2500', idempotency_key='key-same-0001')
        r = self.post(usd, folio, amount='2500', currency='TZS', rate_id=usd['rate'].pk,
                      idempotency_key='key-same-0001')
        assert r.status_code == 409 and r.data['code'] == 'IDEMPOTENCY_KEY_REUSED'

    @pytest.mark.parametrize('currency', ['EUR', 'TZS'])
    def test_currency_not_accepted(self, currency):
        h = hotel_in('USD')
        folio = make_folio(h, '100')
        r = self.post(h, folio, amount='100', currency=currency, rate_id=1)
        assert r.status_code == 409 and r.data['code'] == 'CURRENCY_NOT_ACCEPTED'
        assert 'USD 100.00' in r.data['error']

    def test_refused_amounts(self, usd):
        folio = make_folio(usd, '100')
        r = self.post(usd, folio, amount='1000.50', currency='TZS', rate_id=usd['rate'].pk)
        assert r.status_code == 400 and r.data['code'] == 'NO_DECIMALS'
        r = self.post(usd, folio, amount='5', currency='TZS', rate_id=usd['rate'].pk)
        assert r.status_code == 400 and r.data['code'] == 'INVALID_AMOUNT'
        r = self.post(usd, folio, amount='250000', currency='TZS', rate_id=usd['rate'].pk, payment_method='VOUCHER',
                      reference_number='V-1')
        assert r.status_code == 400 and r.data['code'] == 'CURRENCY_METHOD'
        r = self.post(usd, folio, amount='999999999999', payment_method='CASH')
        assert r.status_code == 400 and r.data['code'] == 'INVALID_AMOUNT'
        assert not Payment.objects.exists()

    def test_large_shilling_amounts_fit(self, usd):
        folio = make_folio(usd, '90000')
        r = self.post(usd, folio, amount='225000000', currency='TZS', rate_id=usd['rate'].pk)
        assert r.status_code == 200 and r.data['amount_due'] == '0.00'

    def test_naming_the_hotels_own_currency_is_a_normal_payment(self, usd):
        folio = make_folio(usd, '100')
        r = self.post(usd, folio, amount='100', currency='USD')
        assert r.status_code == 200 and r.data['payment']['received'] is None

    def test_invoice_payment(self, usd):
        folio = make_folio(usd, '100')
        inv = Invoice.objects.create(invoice_number='I-1', folio=folio, total=D('100'), bill_to_name='x')
        c = client(user_for(usd['hotel']))
        body = {'amount': '250000', 'currency': 'TZS', 'rate_id': 0, 'payment_method': 'CASH'}
        assert c.post(f'/api/v1/billing/invoices/{inv.pk}/pay/', body, format='json').status_code == 400
        body['rate_id'] = usd['rate'].pk
        r = c.post(f'/api/v1/billing/invoices/{inv.pk}/pay/', body, format='json')
        assert r.status_code == 200 and r.data['status'] == 'PAID'

    def test_rate_is_void_after_the_hotels_currency_changes(self, usd):
        usd['hotel'].currency = 'KES'
        usd['hotel'].save()
        assert current_rate(usd['hotel']) is None

    def test_database_refuses_half_a_second_currency(self, usd):
        folio = make_folio(usd, '100')
        with pytest.raises(IntegrityError), transaction.atomic():
            Payment.objects.create(folio=folio, payment_method='CASH', amount=1, received_currency='TZS')


class TestVoidAndRefund:
    def test_void_takes_back_both(self, usd):
        folio = make_folio(usd, '100')
        payment = pay(folio, '250000', 'TZS', usd['rate'])
        set_rate(usd['hotel'], second_currency='TZS', unit_currency='USD', rate=D('2600'))
        r = client(user_for(usd['hotel'])).post(f'/api/v1/billing/payments/{payment.pk}/void/',
                                                {'reason': 'typed twice'}, format='json')
        assert r.status_code == 200
        assert r.data['payment']['received']['amount'] == '250000.00'
        assert r.data['amount_due'] == '100.00'
        log = ActivityLog.objects.filter(description__contains='voided').first()
        assert 'TZS 250,000' in log.description and '1 USD = 2,500 TZS' in log.description
        assert received_by_currency(usd['hotel'], usd['today'])[0]['amount'] == '0.00'

    def test_refund_uses_the_payments_own_rate(self, usd):
        folio = make_folio(usd, '100')
        payment = pay(folio, '250000', 'TZS', usd['rate'])
        set_rate(usd['hotel'], second_currency='TZS', unit_currency='USD', rate=D('5000'))
        r = client(user_for(usd['hotel'])).post(
            f'/api/v1/billing/payments/{payment.pk}/refund/',
            {'amount': '125000', 'currency': 'TZS', 'reason': 'left early'}, format='json')
        assert r.status_code == 200, r.data
        assert r.data['payment']['amount'] == '-50.00'
        assert r.data['payment']['received']['amount'] == '-125000.00'
        assert r.data['payment']['received']['rate'] == '2500.000000'
        first = next(p for p in r.data['payments'] if p['id'] == payment.pk)
        assert first['refundable_received'] == '125000.00' and first['refundable_amount'] == '50.00'

    def test_never_more_than_received(self, usd, tzs):
        payment = pay(make_folio(usd, '100'), '250000', 'TZS', usd['rate'])
        refund_payment(payment, amount=D('100000'), currency='TZS', reason='x')
        with pytest.raises(PaymentError) as e:
            refund_payment(payment, amount=D('150001'), currency='TZS', reason='x')
        assert e.value.code == 'REFUND_TOO_HIGH' and 'TZS 150,000' in str(e.value)
        payment = pay(make_folio(tzs, '151010'), '60.40', 'USD', tzs['rate'])
        with pytest.raises(PaymentError):
            refund_payment(payment, amount=D('60.41'), currency='USD', reason='x')

    def test_parts_add_up_to_the_whole_on_both_sides(self, usd, tzs):
        for h, total, cur, shown, parts in (
                (usd, '100.01', 'TZS', '250025', ('83341', '83341', '83343')),
                (tzs, '151010', 'USD', '60.40', ('20.13', '20.13', '20.14'))):
            payment = pay(make_folio(h, total), shown, cur, h['rate'])
            backs = [refund_payment(payment, amount=D(p), currency=cur, reason='x') for p in parts]
            assert sum(b.amount for b in backs) == -D(total)
            assert sum(b.received_amount for b in backs) == -D(shown)
            assert again(payment.folio).balance == D(total)
            with pytest.raises(PaymentError):
                refund_payment(payment, amount=D(1), currency=cur, reason='x')

    def test_the_currency_must_be_named(self, usd):
        """An app that does not know second currencies must not refund 100 'dollars' as shillings."""
        payment = pay(make_folio(usd, '100'), '250000', 'TZS', usd['rate'])
        for currency in ('', 'USD'):
            with pytest.raises(PaymentError) as e:
                refund_payment(payment, amount=D('100'), currency=currency, reason='x')
            assert e.value.code == 'REFUND_CURRENCY'
        own = pay(make_folio(usd, '100'), '100')
        with pytest.raises(PaymentError):
            refund_payment(own, amount=D('100'), currency='TZS', reason='x')
        assert refund_payment(own, amount=D('100'), currency='USD', reason='x').amount == D('-100')

    def test_too_small_part(self, usd):
        payment = pay(make_folio(usd, '100'), '250000', 'TZS', usd['rate'])
        with pytest.raises(PaymentError):
            refund_payment(payment, amount=D('10'), currency='TZS', reason='x')

    def test_refund_retry(self, usd):
        payment = pay(make_folio(usd, '100'), '250000', 'TZS', usd['rate'])
        one = refund_payment(payment, amount=D('250000'), currency='TZS', reason='x', key='refund-key-1')
        two = refund_payment(payment, amount=D('250000'), currency='TZS', reason='x', key='refund-key-1')
        assert one.pk == two.pk

    def test_voiding_the_refund(self, usd):
        folio = make_folio(usd, '100')
        payment = pay(folio, '250000', 'TZS', usd['rate'])
        void_payment(refund_payment(payment, amount=D('50000'), currency='TZS', reason='x'), reason='mistake')
        assert again(folio).balance == 0


class TestSettings:
    def test_off_by_default_then_history(self):
        h = hotel_in('USD')
        boss = user_for(h['hotel'])
        c = client(boss)
        assert c.get(rate_url(h)).data == {'currency': 'USD', 'current': None, 'history': []}
        assert c.post(rate_url(h), {**USD_RATE, 'confirm': True}, format='json').data['current']['text'] == '1 USD = 2,500 TZS'
        c.post(rate_url(h), {**USD_RATE, 'rate': '2612.5'}, format='json')
        r = c.post(rate_url(h), {'second_currency': ''}, format='json')
        assert r.data['current'] is None
        assert [(e['before'], e['text'], e['set_by']) for e in r.data['history']] == [
            ('1 USD = 2,612.5 TZS', 'off', boss.get_full_name()),
            ('1 USD = 2,500 TZS', '1 USD = 2,612.5 TZS', boss.get_full_name()),
            ('off', '1 USD = 2,500 TZS', boss.get_full_name())]
        log = ActivityLog.objects.filter(description__contains='2,500 TZS -> 1 USD = 2,612.5 TZS').get()
        assert log.property == h['hotel'] and log.user == boss

    @pytest.mark.parametrize('body,field', [
        ({'second_currency': 'USD', 'unit_currency': 'USD', 'rate': '1'}, 'second_currency'),
        ({'second_currency': 'TZS', 'unit_currency': 'EUR', 'rate': '2500'}, 'unit_currency'),
        ({'second_currency': 'TZS', 'rate': '2500'}, 'unit_currency'),
        ({'second_currency': 'TZS', 'unit_currency': 'USD'}, 'rate'),
        ({'second_currency': 'TZS', 'unit_currency': 'USD', 'rate': '0'}, 'rate'),
        ({'second_currency': 'TZS', 'unit_currency': 'USD', 'rate': '-2500'}, 'rate'),
        ({'second_currency': 'TZS', 'unit_currency': 'USD', 'rate': 'NaN'}, 'rate'),
        ({'second_currency': 'TZS', 'unit_currency': 'USD', 'rate': '2500.1234567'}, 'rate'),
        ({'second_currency': 'T$', 'unit_currency': 'USD', 'rate': '2500'}, 'second_currency'),
        ({'rate': '2500'}, 'second_currency'),
    ])
    def test_refused(self, body, field):
        h = hotel_in('USD')
        r = client(user_for(h['hotel'])).post(rate_url(h), body, format='json')
        assert r.status_code == 400 and field in r.data
        assert not ExchangeRate.objects.exists()

    def test_upside_down_rate_shows_the_right_way(self):
        h = hotel_in('USD')
        r = client(user_for(h['hotel'])).post(
            rate_url(h), {'second_currency': 'TZS', 'unit_currency': 'TZS', 'rate': '0.0004'}, format='json')
        assert r.status_code == 400 and '1 USD = 2,500 TZS' in str(r.data['rate'])

    def test_who_may(self, usd):
        for role in ('ACCOUNTANT', 'FRONT_DESK'):
            r = client(user_for(usd['hotel'], role)).post(rate_url(usd), {**USD_RATE, 'rate': '9'}, format='json')
            assert r.status_code == 403, role
        assert client(user_for(usd['hotel'], 'ACCOUNTANT')).get(rate_url(usd)).status_code == 200
        assert client(user_for(usd['hotel'], 'HOUSEKEEPING')).get(rate_url(usd)).status_code == 403
        clerk = user_for(usd['hotel'], 'FRONT_DESK', perms=['property.view', 'property.settings'])
        assert client(clerk).post(rate_url(usd), {**USD_RATE, 'rate': '2600'}, format='json').status_code == 200

    def test_hotels_are_apart(self, usd):
        other = hotel_in('USD', 'OTH', second='TZS', unit='USD', rate='9999')
        boss = client(user_for(usd['hotel']))
        assert boss.get(rate_url(other)).status_code == 404
        assert boss.post(rate_url(other), USD_RATE, format='json').status_code == 404
        assert current_rate(other['hotel']).rate == D('9999')
        assert len(boss.get(rate_url(usd)).data['history']) == 1
        # another hotel's rate cannot be used for a payment
        folio = make_folio(usd, '100')
        r = boss.post(pay_url(folio), {'amount': '250000', 'payment_method': 'CASH', 'currency': 'TZS',
                                       'rate_id': other['rate'].pk}, format='json')
        assert r.status_code == 409 and r.data['second_currency']['rate_id'] == usd['rate'].pk
        r = boss.post(pay_url(make_folio(other, '1')), {'amount': '9999', 'payment_method': 'CASH',
                                                        'currency': 'TZS', 'rate_id': other['rate'].pk}, format='json')
        assert r.status_code == 404


class TestPerCurrencyFigures:
    def mixed(self, h, user=None):
        folio = make_folio(h, '1000')
        pay(folio, '100', user=user)
        pay(folio, '250000', 'TZS', h['rate'], user=user)
        pay(folio, '125000', 'TZS', h['rate'], method='M_PESA', reference='MP1', user=user)
        refund_payment(pay(folio, '50000', 'TZS', h['rate'], user=user), amount=D('25000'), currency='TZS',
                       reason='x', user=user)
        return folio

    def test_received_by_currency(self, usd):
        self.mixed(usd)
        own, tzs = received_by_currency(usd['hotel'], usd['today'])
        assert (own['currency'], own['cash'], own['amount'], own['base_amount']) == ('USD', '100.00', '100.00', '100.00')
        assert (tzs['currency'], tzs['cash'], tzs['mobile'], tzs['amount']) == (
            'TZS', '275000.00', '125000.00', '400000.00')
        assert tzs['base_amount'] == '160.00'
        assert D(own['base_amount']) + D(tzs['base_amount']) == received_total(usd['hotel'], usd['today'])
        other = hotel_in('USD', 'OTH')
        assert received_by_currency(other['hotel'], other['today'])[0]['amount'] == '0.00'

    def test_reports_and_night_audit(self, usd):
        self.mixed(usd)
        boss = client(user_for(usd['hotel']))
        day = usd['today'].isoformat()
        r = boss.get('/api/v1/reports/summary/', {'start': day, 'end': day})
        assert [x['currency'] for x in r.data['period']['received_by_currency']] == ['USD', 'TZS']
        from apps.core.tasks import _audit_property_date
        from apps.reports.models import NightAudit
        _audit_property_date(usd['hotel'], usd['today'])
        audit = NightAudit.objects.get()
        assert audit.payments_collected == D('260')
        assert audit.payments_by_currency[1]['cash'] == '275000.00'
        r = boss.get(f'/api/v1/reports/night-audits/{audit.pk}/')
        assert r.data['payments_by_currency'][1]['amount'] == '400000.00'

    def test_money_figures_stay_hidden(self, usd):
        self.mixed(usd)
        user = user_for(usd['hotel'], 'FRONT_DESK', perms=['reports.view'])
        r = client(user).get('/api/v1/reports/summary/')
        assert r.status_code == 200 and r.data['period']['received_by_currency'] is None

    def test_cashier_counts_each_currency(self, usd):
        user = user_for(usd['hotel'], 'ACCOUNTANT')
        c = client(user)
        r = c.post('/api/v1/billing/cashier-shifts/open/',
                   {'opening_balance': '50', 'opening_other': {'TZS': '20000'}}, format='json')
        assert r.status_code == 201, r.data
        url = f"/api/v1/billing/cashier-shifts/{r.data['id']}/"
        self.mixed(usd, user)
        r = c.post(url + 'close/', {'closing_balance': '150'}, format='json')
        assert r.status_code == 400 and r.data['code'] == 'COUNT_REQUIRED' and r.data['currencies'] == ['TZS']
        assert CashierShift.objects.get().shift_end is None
        assert c.post(url + 'close/', {'closing_balance': '150', 'other_balances': {'EUR': '5'}},
                      format='json').data['code'] == 'UNKNOWN_CURRENCY'
        r = c.post(url + 'close/', {'closing_balance': '150', 'other_balances': {'TZS': '290000'}}, format='json')
        assert r.status_code == 200, r.data
        # the drawer: 50 + 100 dollars, and 20,000 + 275,000 shillings (5,000 short)
        assert r.data['expected_closing'] == D('150') and r.data['variance'] == '0.00'
        assert r.data['other_currencies']['TZS']['cash'] == '275000.00'
        assert r.data['other_currencies']['TZS']['variance'] == '-5000.00'
        assert r.data['is_balanced'] is False
        # the totals in dollars hold everything once
        assert r.data['total_cash_received'] == '210.00' and r.data['total_mobile_received'] == '50.00'
        s = c.get(url + 'summary/').data['summary']
        assert s['total_amount'] == 260.0 and s['by_currency'][1]['amount'] == '400000.00'
        r = c.post(url + 'reconcile/', {'actual_cash': '100', 'actual_card': '0',
                                        'actual_other_cash': {'TZS': '275000'}}, format='json')
        assert r.status_code == 200, r.data
        rec = r.data['reconciliation']
        assert rec['expected_cash'] == 100.0 and rec['total_variance'] == 0.0
        assert rec['other_currencies']['TZS']['cash_variance'] == 0.0

    def test_shift_without_second_currency_is_as_before(self):
        h = hotel_in('USD')
        c = client(user_for(h['hotel'], 'ACCOUNTANT'))
        r = c.post('/api/v1/billing/cashier-shifts/open/', {'opening_balance': '50'}, format='json')
        r = c.post(f"/api/v1/billing/cashier-shifts/{r.data['id']}/close/", {'closing_balance': '50'}, format='json')
        assert r.data['is_balanced'] is True and r.data['other_currencies'] == {}
        assert c.post('/api/v1/billing/cashier-shifts/open/', {'opening_balance': '1', 'opening_other': {'TZS': '1'}},
                      format='json').status_code == 400


class TestLeftovers:
    """Percent taxes leave cents on a TZS folio that nobody can pay."""

    def test_amount_due(self):
        assert amount_due(D('0.44'), 'TZS') == 0 == amount_due(D('-0.99'), 'TZS')
        assert amount_due(D('150000.44'), 'TZS') == D('150000')
        assert amount_due(D('0.44'), 'USD') == D('0.44')
        assert amount_due(D('0.44'), '') == D('0.44')

    @pytest.mark.parametrize('bill,paid', [('150000.44', '150000'), ('149999.56', '150000')])
    def test_folio_closes_and_history_stays(self, bill, paid):
        h = hotel_in('TZS')
        folio = make_folio(h, bill)
        inv = Invoice.objects.create(invoice_number='I-1', folio=folio, total=D(bill), bill_to_name='x',
                                     status='ISSUED')
        pay(folio, paid)
        BillingService.close_folio(folio)
        folio = again(folio)
        inv.refresh_from_db()
        assert folio.status == 'CLOSED' and inv.status == 'PAID'
        assert (folio.total_charges, folio.total_payments) == (D(bill), D(paid))
        assert folio.charges.count() == 1 and folio.payments.count() == 1

    def test_real_money_still_blocks(self):
        h = hotel_in('TZS')
        folio = make_folio(h, '1000')
        pay(folio, '999')
        with pytest.raises(InsufficientBalanceError, match='TZS 1'):
            BillingService.close_folio(folio)
        u = hotel_in('USD', 'USD1')
        folio = make_folio(u, '100.44')
        pay(folio, '100')
        with pytest.raises(InsufficientBalanceError, match='USD 0.44'):
            BillingService.close_folio(folio)

    def check_out(self, bill, paid):
        from apps.frontdesk.models import CheckIn
        h = hotel_in('TZS')
        res = make_res(h, nights=1, status='CHECKED_IN', start=0)
        folio = make_folio(h, bill, res=res)
        CheckIn.objects.create(reservation=res, room=h['rooms'][0], guest=h['guest'], check_in_time=timezone.now(),
                               expected_check_out=h['today'] + timedelta(days=1), checked_in_by=user_for(h['hotel']))
        pay(folio, paid)
        c = client(user_for(h['hotel']))
        url = f'/api/v1/reservations/{res.pk}/checkout/'
        return c.get(url), c.post(url, {}, format='json'), folio

    @pytest.mark.parametrize('bill,paid', [('100000.44', '100000'), ('99999.56', '100000')])
    def test_check_out(self, bill, paid):
        before, done, folio = self.check_out(bill, paid)
        assert (before.data['amount'], before.data['credit']) == ('0.00', '0.00')
        assert done.status_code in (200, 201), done.data
        assert done.data['warnings'] == []
        assert again(folio).status == 'CLOSED'

    def test_check_out_with_a_shilling_open(self):
        before, done, folio = self.check_out('100001', '100000')
        assert before.data['amount'] == '1.00'
        assert done.status_code == 409 and done.data['code'] == 'UNPAID_BALANCE'

    def test_closed_folio_stays_closed(self):
        h = hotel_in('TZS')
        folio = make_folio(h, '100000.44')
        pay(folio, '100000')
        BillingService.close_folio(folio)
        # correcting a payment by the same amount leaves the folio as it is
        payment = folio.payments.get()
        void_payment(payment, reason='wrong method')
        assert again(folio).status == 'OPEN'

    def test_rounded_balance_on_a_company_account(self):
        from apps.billing.company_accounts import settle
        from apps.billing.models import CompanyAccount
        from apps.guests.models import Company
        h = hotel_in('TZS')
        account = CompanyAccount.objects.create(property=h['hotel'],
                                                company=Company.objects.create(name='Safari', code='SAF'))
        folio = make_folio(h, '149999.56')
        pay(folio, '150000', method='CITY_LEDGER', company_account=account)
        with pytest.raises(PaymentError):
            pay(make_folio(h, '149999.56'), '150001', method='CITY_LEDGER', company_account=account)
        settle(account, amount=D('150000'), method='CASH')
        with pytest.raises(PaymentError):
            settle(account, amount=D('1'), method='CASH')

    def test_night_audit_does_not_call_it_unsettled(self):
        _, done, folio = self.check_out('100000.44', '100000')
        res = folio.reservation
        res.check_out_date = property_day = res.check_in_date
        res.save()
        from apps.core.tasks import _audit_property_date
        from apps.reports.models import NightAudit
        _audit_property_date(res.hotel, property_day)
        assert NightAudit.objects.get().folios_settled is True


def test_check_out_bill_shows_both_currencies(usd):
    from apps.frontdesk.models import CheckIn
    res = make_res(usd, nights=1, status='CHECKED_IN')
    make_folio(usd, '100', res=res)
    CheckIn.objects.create(reservation=res, room=usd['rooms'][0], guest=usd['guest'], check_in_time=timezone.now(),
                           expected_check_out=usd['today'] + timedelta(days=1), checked_in_by=user_for(usd['hotel']))
    data = client(user_for(usd['hotel'])).get(f'/api/v1/reservations/{res.pk}/checkout/').data
    assert data['amount'] == '100.00' and data['currency'] == 'USD'
    assert data['second_currency']['balance'] == '250000.00'
