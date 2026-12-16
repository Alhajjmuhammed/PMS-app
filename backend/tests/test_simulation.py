"""
Two hotels worked at random through the real API: bookings, stays, money in two
currencies, corrections, shifts and night audits, with the books checked after every
step against a plain list of what was asked for (class Desk).

Seeded, so a failure can be repeated. Short in the normal suite; the long run:

    PMS_SIM_RUNS=200 PMS_SIM_STEPS=150 pytest tests/test_simulation.py
    PMS_SIM_SEED=1234 PMS_SIM_RUNS=1 ...      # one seed again
"""
import os
import random
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta
from datetime import timezone as dt_tz
from decimal import ROUND_HALF_UP, Decimal
from unittest import mock

import pytest
from django.apps import apps
from django.core.cache import cache
from django.db.models import Count, Sum
from django.utils import timezone

from apps.billing.exchange import set_rate
from apps.billing.models import (
    ChargeCode, CompanyAccount, CompanySettlement, Folio, FolioCharge, Invoice, Payment,
)
from apps.core.tasks import run_night_audit
from apps.frontdesk.models import CheckIn
from apps.guests.models import Guest, LoyaltyProgram, LoyaltyTransaction
from apps.pos.models import MenuCategory, MenuItem, Outlet
from apps.properties.models import TaxConfiguration
from apps.rates.models import RatePlan, RoomRate, Season
from apps.reports.models import DailyStatistics
from apps.reservations.models import Reservation
from apps.rooms.models import Room
from tests.money_helpers import D, client, make_guest, make_hotel, user_for

pytestmark = pytest.mark.django_db

RUNS = int(os.environ.get('PMS_SIM_RUNS', '6'))
STEPS = int(os.environ.get('PMS_SIM_STEPS', '45'))
SEED = int(os.environ.get('PMS_SIM_SEED', '20261215'))

MONEY_METHODS = ['CASH', 'CASH', 'CASH', 'CREDIT_CARD', 'DEBIT_CARD', 'BANK_TRANSFER', 'M_PESA', 'TIGO_PESA',
                 'AIRTEL_MONEY', 'HALOPESA']
WHOLE = ('TZS', 'UGX', 'RWF', 'JPY')    # no cents
UNIT = {c: D(1) if c in WHOLE else D('0.01') for c in ('TZS', 'UGX', 'RWF', 'JPY', 'KES', 'USD', 'EUR')}
# What one dollar is worth, about: prices and amounts of a size that fits the currency
WORTH = {'TZS': D('2533.33'), 'UGX': D('3702.5'), 'RWF': D('1453.2'), 'JPY': D('155.25'), 'KES': D('129.4'),
         'USD': D(1), 'EUR': D('0.92')}
PAIRS = [('KES', 'USD'), ('UGX', 'KES'), ('RWF', 'EUR'), ('EUR', 'JPY'),
         ('JPY', 'USD'), ('KES', 'TZS'), ('TZS', None), ('EUR', None), ('JPY', None), ('USD', 'EUR')]
ZERO = D(0)


def total(values):
    return sum(values, ZERO)


class Desk:
    """One hotel, its staff, and what the books must say."""

    def __init__(self, rnd, clock, code, currency, second):
        self.rnd, self.clock, self.code, self.currency, self.second = rnd, clock, code, currency, second
        self.worth = D(1000) if currency in ('TZS', 'UGX', 'RWF') else D(50) if currency in ('JPY', 'KES') else D(1)
        big = self.worth > 1
        self.h = make_hotel(code, rooms=4, base_rate=int(100 * self.worth) if big else 40)
        self.hotel = self.h['hotel']
        self.hotel.currency = currency
        self.hotel.save()
        TaxConfiguration.objects.create(property=self.hotel, name='VAT', code=f'V{code}', rate=D(18),
                                        is_percentage=True, applies_to_room=True, applies_to_services=True)
        TaxConfiguration.objects.create(property=self.hotel, name='Levy', code=f'L{code}', rate=D('1.5'),
                                        is_percentage=True, applies_to_room=True, applies_to_services=False)
        plan = RatePlan.objects.create(property=self.hotel, name='Best', code='BAR', rate_type='BAR')
        today = self.h['today']
        high = Season.objects.create(property=self.hotel, name='High', start_date=today + timedelta(days=3),
                                     end_date=today + timedelta(days=9), priority=5)
        low = tuple(int(v * self.worth / 1000) for v in (99999, 133333, 15000, 7777)) if big else (D('41.35'), D('57.77'), D('9.99'), D('3.33'))
        self.rates = []
        for season, factor in ((None, 1), (high, D('1.35'))):
            self.rates.append(RoomRate.objects.create(
                rate_plan=plan, room_type=self.h['rt'], season=season,
                **{k: D(v * factor).quantize(D('0.01')) for k, v in
                   zip(('single_rate', 'double_rate', 'extra_adult', 'extra_child'), low)}))
        if second:
            # "1 of the dearer = more than 1 of the other", as the page asks for it
            self.unit, other = sorted((currency, second), key=lambda c: WORTH[c])
            self.rate = (WORTH[other] / WORTH[self.unit]).quantize(D('0.000001'))
            set_rate(self.hotel, second_currency=second, unit_currency=self.unit, rate=self.rate)
        LoyaltyProgram.objects.create(property=self.hotel, name='P', point_value=self.worth / 20 if big else D('0.02'))
        self.codes = [ChargeCode.objects.get_or_create(code=c, defaults={
            'name': c, 'category': cat, 'is_taxable': tax})[0] for c, cat, tax in (
                ('MINI', 'MINIBAR', True), ('FOOD', 'FOOD', True), ('GIFT', 'OTHER', False))]
        outlet = Outlet.objects.create(property=self.hotel, name='Bar', code='BAR', outlet_type='BAR')
        category = MenuCategory.objects.create(outlet=outlet, name='Drinks')
        self.items = [MenuItem.objects.create(category=category, name=n, price=D(p), is_taxable=t)
                      for n, p, t in (('Soda', 2500 if big else '1.15', True), ('Tip', 777 if big else '0.35', False))]
        self.outlet = outlet
        self.staff = [user_for(self.hotel, 'ADMIN'), user_for(self.hotel, 'MANAGER'), user_for(self.hotel, 'ADMIN')]
        self.clients = {u.pk: client(u) for u in self.staff}
        self.guests = [make_guest(self.hotel) for _ in range(4)]
        # ── what must be true ──
        self.charges = defaultdict(list)    # folio -> amounts with tax
        self.payments = {}                  # id -> [folio, amount, received currency, received, user, method, alive]
        self.discounts = {}                 # id -> [folio, amount with tax, alive]
        self.points = defaultdict(int)
        self.shifts = {}                    # user -> {id, opening: {currency: x}, start}
        self.debt = defaultdict(lambda: ZERO)
        self.settlements = {}               # id -> [account, amount, user, method, alive]
        self.last = None
        self.log = []

    # ── asking ──

    def ask(self, method, url, data=None, user=None):
        user = user or self.rnd.choice(self.staff)
        resp = getattr(self.clients[user.pk], method)(f'/api/v1{url}', data, **({} if method == 'get' else
                                                                               {'format': 'json'}))
        self.log.append(f'{self.clock.now:%m-%d %H:%M} {self.code} {method} {url} {data} -> {resp.status_code}')
        assert resp.status_code < 500, (url, data, resp.data)
        return resp

    def amount(self, low=1, high=300):
        """A random amount of the hotel's currency that can be paid."""
        if self.currency in WHOLE:
            return D(self.rnd.randint(low, high) * self.rnd.choice([1, 777, int(self.worth)]))
        return D(self.rnd.randint(low, high * 100)) / 100

    def folios(self, **kw):
        return list(Folio.objects.filter(reservation__hotel=self.hotel, **kw).order_by('pk'))

    def pick(self, rows):
        rows = list(rows)
        return self.rnd.choice(rows) if rows else None

    def today(self):
        return self.clock.today()

    # ── steps ──

    def book(self):
        start = self.today() + timedelta(days=self.rnd.choice([0, 0, 0, 1, 2, 5]))
        nights = self.rnd.choice([1, 1, 2, 3, 6])
        data = {'guest_id': self.rnd.choice(self.guests).pk, 'room_type_id': self.h['rt'].pk,
                'check_in_date': start.isoformat(), 'check_out_date': (start + timedelta(days=nights)).isoformat(),
                'adults': self.rnd.choice([1, 2, 3]), 'children': self.rnd.choice([0, 0, 2])}
        if self.rnd.random() < .2:
            data['room_rate'] = str(self.amount(50, 300))
        quote = self.ask('post', '/reservations/calculate-price/', data)
        resp = self.ask('post', '/reservations/create/', data)
        if resp.status_code == 201:
            res = Reservation.objects.get(pk=resp.data['id'])
            if 'room_rate' not in data:
                assert quote.status_code == 200
                assert D(str(quote.data['subtotal'])).quantize(D('0.01')) == res.total_amount
            if self.rnd.random() < .8:
                assert self.ask('post', f'/reservations/{res.pk}/confirm/').status_code == 200
            if self.rnd.random() < .3:    # a deposit before arrival
                made = self.ask('post', '/billing/folios/', {'folio_type': 'GUEST', 'guest': res.guest_id,
                                                             'reservation': res.pk})
                assert made.status_code == 201, made.data
                self.pay(Folio.objects.get(pk=made.data['id']))
        else:
            assert resp.status_code == 409, resp.data

    def change_dates(self):
        res = self.pick(Reservation.objects.filter(hotel=self.hotel, status__in=['CONFIRMED', 'CHECKED_IN',
                                                                                'PENDING']))
        if not res:
            return
        out = max(res.check_in_date, self.today()) + timedelta(days=self.rnd.choice([1, 1, 2, 4, 7]))
        agreed = {d.date: d.rate for line in res.rooms.all() for d in line.rate_details.all()}
        resp = self.ask('patch', f'/reservations/{res.pk}/', {'check_out_date': out.isoformat()})
        assert resp.status_code in (200, 409), resp.data
        res.refresh_from_db()
        if resp.status_code == 200:
            assert res.check_out_date == out
            line = res.rooms.get()
            assert res.total_amount == line.total_rate
            now = {d.date: d.rate for d in line.rate_details.all()}
            assert all(now[day] == rate for day, rate in agreed.items() if day in now)
            if now:
                assert total(now.values()) == line.total_rate and len(now) == res.nights
            stay = CheckIn.objects.filter(reservation=res).first()
            assert stay is None or stay.expected_check_out == out

    def cancel(self):
        res = self.pick(Reservation.objects.filter(hotel=self.hotel))
        if res:
            resp = self.ask('post', f'/reservations/{res.pk}/{self.rnd.choice(["cancel", "no-show"])}/')
            assert (resp.status_code == 200) == (res.status in ('PENDING', 'CONFIRMED')), (res.status, resp.data)

    def check_in(self):
        res = self.pick(Reservation.objects.filter(hotel=self.hotel, status__in=['CONFIRMED', 'PENDING'],
                                                   check_in_date__lte=self.today()))
        room = self.rnd.choice(self.h['rooms'])
        if not res:
            return
        free = not CheckIn.objects.filter(room=room, reservation__status='CHECKED_IN').exists()
        resp = self.ask('post', '/frontdesk/check-in/', {'reservation_id': res.pk, 'room_id': room.pk})
        if resp.status_code == 201:
            assert free
            self.sync_nights(Folio.objects.get(reservation=res))
        else:
            assert not free, resp.data

    def move(self):
        stay = self.pick(self.stays())
        room = self.rnd.choice(self.h['rooms'])
        if stay:
            free = not any(s.room_id == room.pk for s in self.stays())
            resp = self.ask('post', '/frontdesk/room-move/', {
                'check_in_id': stay.pk, 'new_room_id': room.pk, 'reason': 'GUEST_REQUEST'})
            assert (resp.status_code == 200) == free, resp.data

    def stays(self):
        return list(CheckIn.objects.filter(reservation__hotel=self.hotel, check_out__isnull=True).order_by('pk'))

    def sync_nights(self, folio):
        """Room nights are posted by the system: take them over, each night once."""
        rows = list(FolioCharge.objects.filter(folio=folio, reference__startswith='ROOMNIGHT').order_by('pk'))
        assert len({r.reference for r in rows}) == len(rows), 'a night was charged twice'
        known = [c for c in self.charges[folio.pk] if c[0] == 'night']
        for row in rows[len(known):]:
            tax = (row.amount * D('19.5') / 100).quantize(D('0.01'), ROUND_HALF_UP)
            assert abs(row.tax_amount - tax) < D('0.01')
            self.charges[folio.pk].append(('night', row.amount + row.tax_amount))

    def charge(self):
        folio = self.pick(self.folios())
        if not folio:
            return
        code, price, count = self.rnd.choice(self.codes), self.amount(0, 90), self.rnd.choice([1, 1, 3])
        resp = self.ask('post', f'/billing/folios/{folio.pk}/add-charge/', {
            'charge_code_id': code.pk, 'unit_price': str(price), 'quantity': count})
        assert (resp.status_code == 200) == (folio.status == 'OPEN'), resp.data
        if resp.status_code == 200:
            tax = (price * count * 18 / 100).quantize(D('0.01'), ROUND_HALF_UP) if code.is_taxable else ZERO
            self.charges[folio.pk].append(('charge', price * count + tax))

    def pos(self):
        stay = self.pick(self.stays())
        if not stay:
            return
        order = self.ask('post', '/pos/orders/', {
            'outlet': self.outlet.pk, 'check_in': stay.pk, 'room_number': stay.room.room_number,
            'items': [{'menu_item': i.pk, 'quantity': self.rnd.randint(1, 3)} for i in self.items]})
        assert order.status_code == 201, order.data
        folio = Folio.objects.get(reservation=stay.reservation_id)
        resp = self.ask('post', f"/pos/orders/{order.data['id']}/post-to-room/")
        assert (resp.status_code == 200) == (folio.status == 'OPEN'), resp.data
        if resp.status_code == 200:
            self.charges[folio.pk].append(('pos', D(str(order.data['total'])).quantize(D('0.01'))))
        else:
            assert self.ask('post', f"/pos/orders/{order.data['id']}/close/").status_code == 200

    def pay(self, folio=None, whole=None):
        folio = folio or self.pick(self.folios())
        if not folio:
            return
        options = self.ask('get', f'/billing/folios/{folio.pk}/payment-options/').data
        due = D(options['amount_due'])
        whole = self.rnd.random() < .6 if whole is None else whole
        method = self.rnd.choice(MONEY_METHODS + ([] if whole else ['VOUCHER', 'CITY_LEDGER', 'LOYALTY']))
        data = {'payment_method': method, 'reference_number': f'R{self.rnd.randint(1, 10**9)}',
                'idempotency_key': f'key-{self.rnd.randint(1, 10**12):012d}'}
        second = options['second_currency'] if method not in Payment.NOT_MONEY and self.rnd.random() < .4 else None
        if second:
            data.update(currency=second['currency'], rate_id=second['rate_id'])
            shown = D(second['balance'])
            data['amount'] = str(shown if whole and shown > 0 else
                                 (self.rnd.randint(1, 400) * WORTH[second['currency']]).quantize(UNIT[second['currency']]))
        else:
            data['amount'] = str(due if whole and due > 0 else self.amount())
        if method == 'CITY_LEDGER':
            account = self.pick(CompanyAccount.objects.filter(property=self.hotel))
            if not account:
                return
            data['company_account'] = account.pk
        user = self.rnd.choice(self.staff)
        resp = self.ask('post', f'/billing/folios/{folio.pk}/payments/', data, user)
        if resp.status_code != 200:
            assert (folio.status != 'OPEN' or method in ('CITY_LEDGER', 'LOYALTY')
                    or 'worth less' in resp.data['error']), resp.data
            return
        payment = Payment.objects.get(pk=resp.data['payment']['id'])
        if whole and due > 0:
            assert D(resp.data['amount_due']) == 0, (data, resp.data['balance'])
        if method == 'CITY_LEDGER':
            self.debt[payment.company_account_id] += payment.amount
        if method == 'LOYALTY':
            self.points[folio.guest_id] -= payment.loyalty_points
        self.took(folio, payment, user, second and second['currency'], D(data['amount']))
        if self.rnd.random() < .4:     # the app never got the answer and sends it again
            again = self.ask('post', f'/billing/folios/{folio.pk}/payments/', data)
            assert again.status_code == 200 and again.data['replayed'], again.data
            assert again.data['payment']['id'] == payment.pk

    def took(self, folio, payment, user, currency, received):
        if currency:
            assert (payment.received_currency, abs(payment.received_amount)) == (currency, abs(received))
        else:
            assert abs(payment.amount) == abs(received)
        self.payments[payment.pk] = [folio.pk, payment.amount, currency or self.currency,
                                     received if payment.amount > 0 else -abs(received), user.pk,
                                     payment.payment_method, True]

    def void(self):
        pk = self.pick(sorted(self.payments))
        if pk is None:
            return
        row = self.payments[pk]
        refunds = [p for p in Payment.objects.filter(refund_of=pk) if self.payments[p.pk][6]]
        resp = self.ask('post', f'/billing/payments/{pk}/void/', {'reason': 'typo'})
        payment = Payment.objects.get(pk=pk)
        if resp.status_code == 200:
            assert row[6] and not refunds
            row[6] = False
            if row[5] == 'CITY_LEDGER':
                self.debt[payment.company_account_id] -= row[1]
            self.points[payment.folio.guest_id] += payment.loyalty_points
        else:
            assert not row[6] or refunds or 'points' in resp.data['error'], resp.data

    def refund(self):
        pk = self.pick(sorted(self.payments))
        if pk is None:
            return
        payment = Payment.objects.get(pk=pk)
        foreign = bool(payment.received_currency)
        mine = [self.payments[p.pk] for p in payment.refunds.all() if self.payments[p.pk][6]]
        left = (payment.received_amount if foreign else payment.amount) + total(r[3] for r in mine)
        amount = left if self.rnd.random() < .5 else self.amount()
        user = self.rnd.choice(self.staff)
        data = {'amount': str(amount), 'reason': 'back', 'reference_number': 'X1', 'currency':
                payment.received_currency, 'idempotency_key': f'key-{self.rnd.randint(1, 10**12):012d}'}
        resp = self.ask('post', f'/billing/payments/{pk}/refund/', data, user)
        if resp.status_code == 200:
            refund = Payment.objects.get(pk=resp.data['payment']['id'])
            assert self.payments[pk][6] and payment.refund_of_id is None and amount <= left
            if refund.payment_method == 'CITY_LEDGER':
                self.debt[refund.company_account_id] += refund.amount
            self.points[payment.folio.guest_id] -= refund.loyalty_points
            self.took(payment.folio, refund, user, payment.received_currency, amount)
            if self.rnd.random() < .4:
                assert self.ask('post', f'/billing/payments/{pk}/refund/', data).data['replayed']
        else:
            assert (not self.payments[pk][6] or payment.refund_of_id or amount > left or left <= 0
                    or 'too small' in str(resp.data) or 'no decimals' in str(resp.data)), (left, resp.data)

    def discount(self):
        folio = self.pick(self.folios())
        if not folio:
            return
        kind = self.rnd.choice(['PERCENT', 'AMOUNT'])
        value = D(self.rnd.choice([5, 10, 33, 100])) if kind == 'PERCENT' else self.amount(1, 60)
        resp = self.ask('post', f'/billing/folios/{folio.pk}/discounts/', {
            'discount_type': kind, 'value': str(value), 'reason': 'noise',
            'idempotency_key': f'key-{self.rnd.randint(1, 10**12):012d}'})
        if resp.status_code == 200:
            d = resp.data['discount']
            before = folio.total_charges
            if kind == 'PERCENT':
                assert abs(D(d['amount']) - before * value / 100) <= D('0.01')
            else:
                assert D(d['amount']) == value
            self.discounts[d['id']] = [folio.pk, D(d['amount']) + D(d['tax_amount']), True]
        else:
            assert kind == 'AMOUNT' or folio.total_charges <= D('0.1'), resp.data

    def cancel_discount(self):
        pk = self.pick(sorted(self.discounts))
        if pk is not None:
            resp = self.ask('post', f'/billing/discounts/{pk}/cancel/', {'reason': 'no'})
            assert (resp.status_code == 200) == self.discounts[pk][2], resp.data
            self.discounts[pk][2] = False

    def check_out(self):
        stay = self.pick(self.stays())
        if not stay:
            return
        res = stay.reservation
        before = self.ask('get', f'/reservations/{res.pk}/checkout/').data
        folio = Folio.objects.get(reservation=res)
        assert before['folio_id'] == folio.pk
        self.ask('post', f'/reservations/{res.pk}/checkout/', {'prepare': True})
        self.sync_nights(folio)
        folio.refresh_from_db()
        due = folio.balance if abs(folio.balance) >= UNIT[self.currency] else ZERO
        assert abs(D(before['amount']) - D(before['credit']) - due) < UNIT[self.currency], (before, folio.balance)
        if due > 0 and self.rnd.random() < .6:
            self.pay(folio, whole=True)
            folio.refresh_from_db()
            due = folio.balance if abs(folio.balance) >= UNIT[self.currency] else ZERO
        data = {'allow_unpaid': True, 'reason': 'company will pay'} if self.rnd.random() < .3 else {}
        resp = self.ask('post', f'/reservations/{res.pk}/checkout/', data)
        assert (resp.status_code == 200) == (due < UNIT[self.currency] or bool(data)), (due, resp.data)
        if resp.status_code != 200:
            assert resp.status_code == 409 and abs(D(resp.data['amount']) - due) < UNIT[self.currency]
            return
        folio.refresh_from_db()
        assert (folio.status == 'CLOSED') == (due == 0)
        arrived = self.clock.local(stay.check_in_time).date()
        nights = max((self.today() - arrived).days, 1)
        assert len([c for c in self.charges[folio.pk] if c[0] == 'night']) == nights
        room = Room.objects.get(pk=CheckIn.objects.get(pk=stay.pk).room_id)
        assert (room.status, room.fo_status) == ('VD', 'VACANT')

    def company(self):
        accounts = list(CompanyAccount.objects.filter(property=self.hotel))
        if len(accounts) < 2:
            resp = self.ask('post', '/billing/company-accounts/', {
                'name': f'Co {len(accounts)} {self.code}',
                'credit_limit': None if self.rnd.random() < .5 else str(self.amount(100, 300))})
            assert resp.status_code == 201, resp.data
            return
        account, user = self.rnd.choice(accounts), self.rnd.choice(self.staff)
        owed = self.debt[account.pk]
        method = self.rnd.choice(MONEY_METHODS)
        amount = owed if owed > 0 and self.rnd.random() < .5 else self.amount()
        data = {'amount': str(amount), 'payment_method': method, 'reference_number': 'C1',
                'idempotency_key': f'key-{self.rnd.randint(1, 10**12):012d}'}
        resp = self.ask('post', f'/billing/company-accounts/{account.pk}/settle/', data, user)
        assert (resp.status_code == 200) == (amount - owed < UNIT[self.currency]), (owed, resp.data)
        if resp.status_code == 200:
            self.debt[account.pk] -= amount
            self.settlements[resp.data['settlement']['id']] = [account.pk, amount, user.pk, method, True]
            assert self.ask('post', f'/billing/company-accounts/{account.pk}/settle/', data).data['replayed']

    def void_settlement(self):
        pk = self.pick(sorted(self.settlements))
        if pk is not None:
            row = self.settlements[pk]
            resp = self.ask('post', f'/billing/company-settlements/{pk}/void/', {'reason': 'typo'})
            assert (resp.status_code == 200) == row[4]
            if row[4]:
                row[4] = False
                self.debt[row[0]] += row[1]

    def earn(self):
        guest, points = self.rnd.choice(self.guests), self.rnd.randint(1, 4000)
        if self.rnd.random() < .7:
            assert self.ask('post', f'/guests/{guest.pk}/loyalty/earn/', {'points': points}).status_code == 201
            self.points[guest.pk] += points
        else:
            resp = self.ask('post', f'/guests/{guest.pk}/loyalty/redeem/', {'points': points})
            assert (resp.status_code == 201) == (self.points[guest.pk] >= points)
            self.points[guest.pk] -= points if resp.status_code == 201 else 0

    def prices(self):
        """The hotel changes its prices or its exchange rate while guests stay."""
        if self.rnd.random() < .5 or not self.second:
            rate = self.rnd.choice(self.rates)
            rate.double_rate = self.amount(60, 300)
            rate.save()
        else:
            resp = self.ask('post', f'/properties/{self.hotel.pk}/exchange-rate/', {
                'second_currency': self.second, 'unit_currency': self.unit, 'confirm': True,
                'rate': str((self.rate * self.rnd.choice([D(1), D('0.9541'), D('1.0657'), D('1.02')]))
                            .quantize(D('0.0001')))}, self.staff[0])
            assert resp.status_code == 200, resp.data

    def shift(self):
        user = self.rnd.choice(self.staff)
        mine = self.shifts.get(user.pk)
        if mine is None:
            opening = {self.currency: self.amount(0, 50),
                       **({self.second: D(self.rnd.randint(0, 50))} if self.second else {})}
            resp = self.ask('post', '/billing/cashier-shifts/open/', {
                'opening_balance': str(opening[self.currency]),
                'opening_other': {self.second: str(opening[self.second])} if self.second else {}}, user)
            assert resp.status_code == 201, resp.data
            self.shifts[user.pk] = {'id': resp.data['id'], 'must': opening,
                                    'seen': {p for p in self.payments}, 'paid': set(self.settlements)}
            return
        must = self.drawer(user)
        resp = self.ask('post', f"/billing/cashier-shifts/{mine['id']}/close/", {
            'closing_balance': str(must[self.currency] + 5 if must[self.currency] >= 0 else 5),
            'other_balances': {self.second: str(max(must[self.second], ZERO))} if self.second else {}}, user)
        assert resp.status_code == 200, resp.data
        assert D(str(resp.data['variance'])) == 5 - min(must[self.currency], ZERO)
        del self.shifts[user.pk]

    def drawer(self, user):
        mine = self.shifts[user.pk]
        must = dict(mine['must'])
        for pk, (_folio, _amount, currency, received, who, method, alive) in self.payments.items():
            if pk not in mine['seen'] and who == user.pk and method == 'CASH' and alive:
                must[currency] += received
        for pk, (_account, amount, who, method, alive) in self.settlements.items():
            if pk not in mine['paid'] and who == user.pk and method == 'CASH' and alive:
                must[self.currency] += amount
        return must

    def invoice(self):
        folio = self.pick(self.folios())
        if folio:
            resp = self.ask('post', '/billing/invoices/', {'folio': folio.pk, 'bill_to_name': 'Asha Mfaume'})
            assert resp.status_code in (200, 201), resp.data

    def later(self):
        self.clock.forward(hours=self.rnd.choice([1, 3, 6, 13]))

    STEPS = [(book, 10), (check_in, 10), (change_dates, 5), (cancel, 2), (move, 4), (charge, 8), (pos, 4), (pay, 14),
             (void, 4), (refund, 5), (discount, 4), (cancel_discount, 2), (check_out, 9), (company, 5),
             (void_settlement, 1), (earn, 3), (prices, 3), (shift, 5), (invoice, 3), (later, 9)]

    # ── the books ──

    def check(self):
        for folio in self.folios():
            self.sync_nights(folio)
            mine = [p for p in self.payments.values() if p[0] == folio.pk and p[6]]
            off = total(d[1] for d in self.discounts.values() if d[0] == folio.pk and d[2])
            charges = total(c[1] for c in self.charges[folio.pk])
            paid = total(p[1] for p in mine)
            assert folio.total_charges + folio.total_taxes == charges - off, folio.pk
            assert folio.total_payments == paid
            assert folio.balance == charges - off - paid
            assert folio.total_charges >= 0 and folio.total_taxes >= 0
            if folio.status == 'CLOSED':
                assert abs(folio.balance) < UNIT[self.currency], 'closed with money open'
        for pk, row in self.payments.items():
            if row[1] > 0:
                back = total(self.payments[r][1] for r in Payment.objects.filter(
                    refund_of=pk).values_list('pk', flat=True) if self.payments[r][6])
                assert 0 <= -back <= row[1]
        rooms = [s.room_id for s in self.stays()]
        assert len(set(rooms)) == len(rooms), 'two stays in one room'
        assert set(Room.objects.filter(hotel=self.hotel, fo_status='OCCUPIED').values_list('pk', flat=True)) \
            == set(rooms)
        for guest in Guest.objects.filter(pk__in=[g.pk for g in self.guests]):
            assert guest.loyalty_points == self.points[guest.pk] >= 0
            assert guest.loyalty_points == (LoyaltyTransaction.objects.filter(guest=guest).aggregate(
                s=Sum('points'))['s'] or 0)
        numbers = sorted(Invoice.objects.filter(folio__reservation__hotel=self.hotel).values_list(
            'invoice_number', flat=True))
        assert numbers == [f'INV-{self.code}-{i + 1:06d}' for i in range(len(numbers))]

    def check_screens(self):
        """The same figures as people see them: folio, invoice, company, shift and reports."""
        manager = self.staff[0]
        folio = self.pick(self.folios())
        if folio:
            page = self.ask('get', f'/billing/folios/{folio.pk}/', user=manager).data
            doc = self.ask('get', f'/billing/folios/{folio.pk}/document/', user=manager).data
            assert D(page['balance']) == folio.balance and D(doc['total']) == folio.total_charges + folio.total_taxes
            assert total(D(x['amount']) for x in doc['lines']) == D(doc['subtotal'])
            assert total(D(x['amount']) for x in doc['taxes']) == D(doc['tax_total'])
            assert total(D(x['amount']) for x in doc['payments'] if x['counts']) == D(doc['paid'])
            assert D(doc['balance']) == D(page['amount_due'])
            for invoice in folio.invoices.all():
                document = self.ask('get', f'/billing/invoices/{invoice.pk}/document/', user=manager).data
                assert document['total'] == doc['total'] and document['number'] == invoice.invoice_number
        for row in self.ask('get', '/billing/company-accounts/', user=manager).data:
            assert D(row['owed']) == self.debt[row['id']]
        for user in self.staff:
            if user.pk in self.shifts:
                shift = self.ask('get', '/billing/cashier-shifts/current/', user=user).data
                must = self.drawer(user)
                assert {r['currency']: D(r['expected']) for r in shift['cash']} == must
        self.check_reports(manager)

    def check_reports(self, manager):
        start, end = self.h['today'] - timedelta(days=1), self.today() + timedelta(days=1)
        span = {'start': start.isoformat(), 'end': end.isoformat()}
        charged = total(FolioCharge.objects.filter(folio__reservation__hotel=self.hotel).values_list(
            'amount', flat=True))
        revenue = self.ask('get', '/reports/revenue/', span, manager).data
        assert D(str(revenue['totals']['total'])).quantize(D('0.01')) == charged, (revenue['totals'], charged)
        money = total(p[1] for p in self.payments.values() if p[6] and p[5] not in Payment.NOT_MONEY) \
            + total(s[1] for s in self.settlements.values() if s[4])
        summary = self.ask('get', '/reports/summary/', span, manager).data['period']
        assert total(D(r['base_amount']) for r in summary['received_by_currency']) == money
        assert D(str(summary['total_revenue'])).quantize(D('0.01')) == charged
        day = self.ask('get', '/reports/daily/', {'date': self.today().isoformat()}, manager).data
        parts = total(D(str(day[k])) for k in ('room_revenue', 'fb_revenue', 'other_revenue'))
        assert D(str(day['total_revenue'])).quantize(D('0.01')) == parts.quantize(D('0.01'))


class Clock:
    """The time of the whole system (django.utils.timezone.now)."""

    def __init__(self):
        self.now = datetime(2028, 2, 25, 9, 0, tzinfo=dt_tz.utc)    # a leap year, over the end of February

    def local(self, moment):
        return moment.astimezone(dt_tz(timedelta(hours=3)))

    def today(self):
        return self.local(self.now).date()

    def forward(self, **delta):
        self.now += timedelta(**delta)

    def tick(self):
        self.now += timedelta(seconds=7)
        return self.now


@contextmanager
def running(clock):
    """Patch the time, also where a model field keeps the function itself as its default."""
    fields = [f for model in apps.get_models() for f in model._meta.local_fields if f.default is timezone.now]
    with mock.patch('django.utils.timezone.now', side_effect=clock.tick):
        for field in fields:
            field.__dict__['_get_default'] = lambda: timezone.now()
        try:
            yield
        finally:
            for field in fields:
                field.__dict__.pop('_get_default', None)


def run(seed, steps, pairs=(('TZS', 'USD'), ('USD', 'TZS'))):
    rnd, clock = random.Random(seed), Clock()
    with running(clock):
        desks = [Desk(rnd, clock, f'SIM{x}', *pair) for x, pair in zip('AB', pairs)]
        names, weights = zip(*Desk.STEPS)
        audited = clock.today()
        try:
            for step in range(steps):
                desk = rnd.choice(desks)
                cache.clear()   # (the limit of requests per hour is not what is looked at)
                rnd.choices(names, weights)[0](desk)
                if clock.today() != audited:      # it became midnight: the night audit runs
                    run_night_audit(now=clock.now)
                    audited = clock.today()
                for d in desks:
                    d.check()
                if step % 10 == 9 or step == steps - 1:
                    for d in desks:
                        d.check_screens()
        except Exception as e:
            log = '\n'.join(line for d in desks for line in d.log[-25:])
            raise AssertionError(f'seed {seed}, step {step}: {type(e).__name__} {e}\n{log}') from e
        assert not DailyStatistics.objects.values('property', 'date').annotate(n=Count('id')).filter(n__gt=1)
        assert CompanySettlement.objects.filter(status='COMPLETED').count() == sum(
            s[4] for d in desks for s in d.settlements.values())


@pytest.mark.parametrize('seed', range(SEED, SEED + RUNS))
def test_the_books_agree_whatever_people_do(seed):
    run(seed, STEPS)


@pytest.mark.parametrize('seed', range(SEED, SEED + int(os.environ.get('PMS_SIM_RUNS', '1'))))
@pytest.mark.parametrize('pairs', [PAIRS[i:i + 2] for i in range(0, len(PAIRS), 2)],
                         ids=lambda pairs: '-'.join(f'{a}+{b}' for a, b in pairs))
def test_in_every_currency(pairs, seed):
    """Two hotels of different currencies side by side, with and without a second one."""
    run(seed, STEPS, pairs)
