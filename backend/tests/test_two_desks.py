"""
Double clicks and two people at the same moment, with real threads. Only on PostgreSQL
(SQLite has one writer, so nothing can go wrong there): run the suite with a PostgreSQL
DATABASES setting, as the server has. PMS_RACE_ROUNDS makes it longer.
"""
import os
import random
import threading
import time
from collections import Counter
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.db import connection, connections
from django.db.models import Sum

from apps.accounts.models import User
from apps.billing.exchange import folio_due
from apps.billing.models import CashierShift, CompanyAccount, Folio, FolioCharge, Invoice, Payment
from apps.billing.payments import take_payment
from apps.core.tasks import run_night_audit
from apps.frontdesk.models import CheckIn, CheckOut
from apps.frontdesk.services import check_in_guest
from apps.guests.models import Company, Guest, LoyaltyProgram, LoyaltyTransaction
from apps.pos.models import Outlet, POSOrder
from apps.reports.models import NightAudit
from apps.reservations.models import Reservation
from tests.money_helpers import client, make_folio, make_hotel, make_res, user_for

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif("connection.vendor != 'postgresql'", reason='needs PostgreSQL'),
]
ROUNDS = int(os.environ.get('PMS_RACE_ROUNDS', '8'))


def together(*calls):
    """Run the calls at the same moment, each on its own connection; returns their results."""
    gate, out = threading.Barrier(len(calls)), [None] * len(calls)

    def run(i, call):
        try:
            gate.wait()
            time.sleep(random.random() * .012)
            out[i] = call()
        except Exception as e:   # a 500 of the API comes out here too
            out[i] = e
        finally:
            connections.close_all()

    threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    for x in out:
        assert x is not None and not isinstance(x, Exception), repr(x)
        assert getattr(x, 'status_code', 200) < 500, x.data
    return out


def ask(user, method, url, data=None):
    """One request by a user as another tab of the browser would send it."""
    def call():
        c = client(User.objects.get(pk=user.pk))
        return getattr(c, method)(f'/api/v1{url}', data, format='json')
    return call


def codes(answers):
    return Counter(a.status_code for a in answers)


def books_are_right(folio):
    folio = Folio.objects.get(pk=folio.pk)
    lines = FolioCharge.objects.filter(folio=folio).aggregate(a=Sum('amount'), t=Sum('tax_amount'))
    paid = Payment.objects.filter(folio=folio, status='COMPLETED').aggregate(s=Sum('amount'))['s'] or 0
    assert folio.total_charges == (lines['a'] or 0) and folio.total_taxes == (lines['t'] or 0)
    assert folio.total_payments == paid
    if folio.status == 'CLOSED':
        assert folio_due(folio) == 0, f'closed with {folio.balance} open'
    nights = list(FolioCharge.objects.filter(folio=folio, reference__startswith='ROOMNIGHT').values_list(
        'reference', flat=True))
    assert len(nights) == len(set(nights)), 'a night was charged twice'
    return folio


@pytest.fixture
def h():
    h = make_hotel('RACE', rooms=4, tax='18')
    h['hotel'].currency = 'TZS'
    h['hotel'].save()
    h['boss'] = user_for(h['hotel'], 'ADMIN')
    h['desk'] = user_for(h['hotel'], 'MANAGER')
    return h


def in_house(h, i=0, nights=2, days_ago=0):
    res = make_res(h, nights=nights, start=-days_ago, rooms=(i % 4,), assign=False)
    stay, folio = check_in_guest(res.pk, h['rooms'][i % 4].pk, h['boss'])
    if days_ago:
        CheckIn.objects.filter(pk=stay.pk).update(check_in_time=stay.check_in_time - timedelta(days=days_ago))
        FolioCharge.objects.filter(folio=folio).delete()
        folio.recalculate_totals()
    return res, stay, folio


def leave(h, res, stay):
    """Everything of the stay is over: the room is free again for the next round."""
    Reservation.objects.filter(pk=res.pk).update(status='CHECKED_OUT')
    CheckOut.objects.get_or_create(check_in=stay)
    type(stay.room).objects.filter(hotel=h['hotel']).update(status='VC', fo_status='VACANT')


class TestMoney:
    def test_the_same_payment_twice_is_one(self, h):
        for i in range(ROUNDS):
            folio = make_folio(h, '1000')
            pay = {'amount': '1000', 'payment_method': 'CASH', 'idempotency_key': f'double-click-{i}'}
            url = f'/billing/folios/{folio.pk}/payments/'
            answers = together(*[ask(h['boss'], 'post', url, pay)] * 3)
            assert codes(answers) == {200: 3} and Payment.objects.filter(folio=folio).count() == 1
            books_are_right(folio)

    def test_everything_at_once_on_one_folio(self, h):
        for i in range(ROUNDS):
            folio = make_folio(h, '10000')
            payment = take_payment(folio, amount=D(4000), method='CASH', user=h['boss'])
            url = f'/billing/folios/{folio.pk}'
            from apps.billing.models import ChargeCode
            other = ChargeCode.objects.get(code='OTHER')
            together(
                ask(h['boss'], 'post', f'/billing/payments/{payment.pk}/void/', {'reason': 'x'}),
                ask(h['desk'], 'post', f'/billing/payments/{payment.pk}/refund/', {'amount': '3000', 'reason': 'x'}),
                ask(h['desk'], 'post', f'{url}/payments/', {'amount': '6000', 'payment_method': 'CASH'}),
                ask(h['boss'], 'post', f'{url}/add-charge/', {'charge_code_id': other.pk, 'unit_price': '500'}),
                ask(h['boss'], 'post', f'{url}/discounts/', {'discount_type': 'PERCENT', 'value': '10', 'reason': 'x'}),
                ask(h['desk'], 'patch', f'{url}/', {'folio_type': 'MASTER'}))
            books_are_right(folio)
            payment.refresh_from_db()
            assert not (payment.status == 'VOIDED' and payment.refunds.filter(status='COMPLETED').exists())

    def test_two_refunds_are_never_more_than_the_payment(self, h):
        for i in range(ROUNDS):
            folio = make_folio(h, '1000')
            payment = take_payment(folio, amount=D(1000), method='CASH', user=h['boss'])
            answers = together(*[ask(u, 'post', f'/billing/payments/{payment.pk}/refund/',
                                     {'amount': '700', 'reason': 'x'}) for u in (h['boss'], h['desk'])])
            assert codes(answers) == {200: 1, 400: 1}
            books_are_right(folio)

    def test_a_charge_never_lands_on_a_closed_folio(self, h):
        for i in range(ROUNDS * 2):
            folio = make_folio(h, '1000')
            take_payment(folio, amount=D(1000), method='CASH', user=h['boss'])
            code = folio.charges.first().charge_code_id
            together(ask(h['boss'], 'post', f'/billing/folios/{folio.pk}/close/'),
                     ask(h['desk'], 'post', f'/billing/folios/{folio.pk}/add-charge/',
                         {'charge_code_id': code, 'unit_price': '500'}))
            books_are_right(folio)

    def test_points_and_company_debt_are_not_spent_twice(self, h):
        LoyaltyProgram.objects.create(property=h['hotel'], name='P', point_value=D(1))
        company = Company.objects.create(name='Co', code='CO')
        for i in range(ROUNDS):
            account = CompanyAccount.objects.create(property=h['hotel'], company=Company.objects.create(
                name=f'Co {i}', code=f'CO{i}'), credit_limit=D(1000))
            guest = h['guest']
            before = Guest.objects.get(pk=guest.pk).loyalty_points
            Guest.objects.filter(pk=guest.pk).update(loyalty_points=1000)
            a, b = make_folio(h, '1000'), make_folio(h, '1000')
            answers = together(*[ask(h['boss'], 'post', f'/billing/folios/{f.pk}/payments/',
                                     {'amount': '800', 'payment_method': 'LOYALTY'}) for f in (a, b)],
                               ask(h['desk'], 'patch', f'/guests/{guest.pk}/', {'city': f'Arusha {i}'}))
            assert codes(answers) == {200: 2, 400: 1}, [x.data for x in answers]
            assert Guest.objects.get(pk=guest.pk).loyalty_points == 200, before
            a, b = make_folio(h, '1000'), make_folio(h, '1000')
            answers = together(*[ask(h['boss'], 'post', f'/billing/folios/{f.pk}/payments/', {
                'amount': '800', 'payment_method': 'CITY_LEDGER', 'company_account': account.pk}) for f in (a, b)])
            assert codes(answers) == {200: 1, 400: 1}
            answers = together(*[ask(u, 'post', f'/billing/company-accounts/{account.pk}/settle/', {
                'amount': '500', 'payment_method': 'CASH'}) for u in (h['boss'], h['desk'])])
            assert codes(answers) == {200: 1, 400: 1}
        assert company.pk

    def test_editing_a_guest_keeps_points_earned_meanwhile(self, h):
        guest = h['guest']
        for i in range(ROUNDS * 2):
            together(ask(h['boss'], 'patch', f'/guests/{guest.pk}/', {'city': f'Moshi {i}'}),
                     ask(h['desk'], 'post', f'/guests/{guest.pk}/loyalty/earn/', {'points': 10}))
            guest.refresh_from_db()
            assert guest.loyalty_points == LoyaltyTransaction.objects.filter(guest=guest).aggregate(
                s=Sum('points'))['s']

    def test_invoice_numbers(self, h):
        folios = [make_folio(h, '1000') for _ in range(6)]
        for f in folios:
            together(*[ask(h['boss'], 'post', '/billing/invoices/', {'folio': f.pk, 'bill_to_name': 'A'})] * 2)
        together(*[ask(h['boss'], 'post', '/billing/invoices/', {'folio': make_folio(h, '5').pk, 'bill_to_name': 'A'})
                   for f in folios])
        numbers = sorted(Invoice.objects.values_list('invoice_number', flat=True))
        assert numbers == [f'INV-RACE-{n + 1:06d}' for n in range(len(numbers))]
        assert len(numbers) == 12, 'a double click made two invoices of one bill'


class TestShift:
    def test_one_open_shift(self, h):
        for i in range(ROUNDS):
            together(*[ask(h['boss'], 'post', '/billing/cashier-shifts/open/', {'opening_balance': '0'})] * 3)
            assert CashierShift.objects.filter(user=h['boss'], shift_end__isnull=True).count() == 1
            CashierShift.objects.all().delete()

    def test_money_taken_while_closing_is_in_the_shift_or_after_it(self, h):
        for i in range(ROUNDS * 3):
            shift = CashierShift.objects.create(user=h['boss'], property=h['hotel'], opening_balance=0,
                                                shift_start=h['boss'].date_joined)
            Payment.objects.all().delete()
            folios = [make_folio(h, '1000') for _ in range(3)]
            together(*[ask(h['boss'], 'post', f'/billing/folios/{f.pk}/payments/',
                           {'amount': '1000', 'payment_method': 'CASH'}) for f in folios],
                     ask(h['boss'], 'post', f'/billing/cashier-shifts/{shift.pk}/close/', {'closing_balance': '0'}),
                     ask(h['desk'], 'post', f'/billing/cashier-shifts/{shift.pk}/reconcile/',
                         {'actual_cash': '0', 'actual_card': '0'}))
            shift.refresh_from_db()
            assert shift.shift_end, 'the reconciliation opened the shift again'
            inside = Payment.objects.filter(payment_date__lte=shift.shift_end).aggregate(s=Sum('amount'))['s'] or 0
            assert shift.total_cash_received == inside and shift.variance == -inside


class TestRooms:
    def test_two_guests_one_room(self, h):
        for i in range(ROUNDS):
            a, b = make_res(h, rooms=(0,), assign=False), make_res(h, rooms=(0,), assign=False)
            answers = together(*[ask(h['boss'], 'post', '/frontdesk/check-in/', {
                'reservation_id': r.pk, 'room_id': h['rooms'][0].pk}) for r in (a, b, a)])
            assert codes(answers)[201] == 1
            stay = CheckIn.objects.get(reservation__in=[a, b])
            books_are_right(Folio.objects.get(reservation=stay.reservation))
            leave(h, stay.reservation, stay)
            Reservation.objects.filter(status='CONFIRMED').update(status='CANCELLED')

    def test_cancel_or_change_dates_during_check_in(self, h):
        for i in range(ROUNDS * 2):
            res = make_res(h, rooms=(0,), assign=False)
            out = (res.check_out_date + timedelta(days=1)).isoformat()
            answers = together(
                ask(h['boss'], 'post', '/frontdesk/check-in/', {'reservation_id': res.pk, 'room_id': h['rooms'][0].pk}),
                ask(h['desk'], 'post', f'/reservations/{res.pk}/{("cancel", "no-show")[i % 2]}/'),
                ask(h['desk'], 'patch', f'/reservations/{res.pk}/', {'check_out_date': out}))
            res.refresh_from_db()
            stay = CheckIn.objects.filter(reservation=res).first()
            assert (res.status == 'CHECKED_IN') == (answers[0].status_code == 201) == bool(stay), res.status
            if stay:
                assert answers[1].status_code == 400
                leave(h, res, stay)

    def test_two_moves_into_one_room(self, h):
        for i in range(ROUNDS):
            a, b = in_house(h, 0), in_house(h, 1)
            answers = together(*[ask(h['boss'], 'post', '/frontdesk/room-move/', {
                'check_in_id': x[1].pk, 'new_room_id': h['rooms'][2].pk, 'reason': 'GUEST_REQUEST'}) for x in (a, b)])
            assert codes(answers) == {200: 1, 400: 1}
            leave(h, a[0], a[1])
            leave(h, b[0], b[1])

    def test_the_last_room_is_sold_once(self, h):
        c = {'guest_id': h['guest'].pk, 'room_type_id': h['rt'].pk, 'check_in_date': h['today'].isoformat(),
             'check_out_date': (h['today'] + timedelta(days=1)).isoformat()}
        for i in range(ROUNDS):
            Reservation.objects.all().delete()
            answers = together(*[ask(h['boss'], 'post', '/reservations/create/', c)] * 6)
            assert codes(answers) == {201: 4, 409: 2}


class TestCheckOut:
    def test_check_out_twice_and_money_at_the_same_moment(self, h):
        for i in range(ROUNDS * 2):
            res, stay, folio = in_house(h, 0)
            take_payment(folio, amount=D(118000), method='CASH', user=h['boss'])
            code = folio.charges.first().charge_code_id
            answers = together(
                ask(h['boss'], 'post', f'/reservations/{res.pk}/checkout/'),
                ask(h['desk'], 'post', f'/reservations/{res.pk}/checkout/'),
                ask(h['desk'], 'post', f'/billing/folios/{folio.pk}/add-charge/',
                    {'charge_code_id': code, 'unit_price': '500'}))
            assert codes(answers[:2])[200] <= 1
            assert Invoice.objects.filter(folio=folio).count() == codes(answers[:2])[200]
            folio = books_are_right(folio)
            res.refresh_from_db()
            assert res.status == ('CHECKED_OUT' if codes(answers[:2])[200] else 'CHECKED_IN')
            leave(h, res, stay)

    def test_night_audit_during_check_out(self, h):
        for i in range(ROUNDS * 2):
            res, stay, folio = in_house(h, 0, nights=2, days_ago=2)
            NightAudit.objects.all().delete()
            audit = NightAudit.objects.create(property=h['hotel'], business_date=h['today'] - timedelta(days=1))
            together(lambda: run_night_audit(h['hotel'].pk) or True,
                     ask(h['boss'], 'post', f'/reports/night-audits/{audit.pk}/start/'),
                     ask(h['desk'], 'post', f'/reservations/{res.pk}/checkout/', {'prepare': True}),
                     ask(h['desk'], 'post', f'/reservations/{res.pk}/checkout/',
                         {'allow_unpaid': True, 'reason': 'x'}))
            books_are_right(folio)
            assert FolioCharge.objects.filter(folio=folio, charge_date__lt=h['today']).count() == 2
            leave(h, res, stay)

    def test_restaurant_order_posted_twice_closed_and_checked_out(self, h):
        outlet = Outlet.objects.create(property=h['hotel'], name='Bar', code='B', outlet_type='BAR')
        for i in range(ROUNDS * 2):
            res, stay, folio = in_house(h, 0)
            take_payment(folio, amount=D(118000), method='CASH', user=h['boss'])
            order = POSOrder.objects.create(outlet=outlet, check_in=stay, order_number=f'O{i}', subtotal=1000, total=1000)
            url = f'/pos/orders/{order.pk}'
            answers = together(ask(h['boss'], 'post', f'{url}/post-to-room/'), ask(h['desk'], 'post', f'{url}/post-to-room/'),
                               ask(h['desk'], 'post', f'{url}/close/'),
                               ask(h['boss'], 'post', f'/reservations/{res.pk}/checkout/'))
            order.refresh_from_db()
            posted = FolioCharge.objects.filter(folio=folio, reference=str(order.pk)).count()
            assert posted == codes(answers[:2])[200] <= 1
            assert order.is_posted_to_room == bool(posted)
            books_are_right(folio)
            leave(h, res, stay)


def test_payroll_steps_pressed_twice():
    from apps.payroll.models import LoanRepayment, PayRun, Payslip, StaffLoan
    from tests.test_payroll import B, Hotel
    h = Hotel('RC')
    path = B.replace('/api/v1', '')
    for i in range(min(max(2, ROUNDS // 3), 12)):
        month = f'2026-{i + 1:02d}-01'
        asha, mistake = h.employee(f'A{i}', start=month), h.employee(f'M{i}', start=month)
        loan = h.ok('post', 'advances/', {'employee': asha, 'name': 'A', 'amount': '50000', 'instalment': '30000',
                                          'given_on': month, 'first_month': month})['id']
        assert codes(together(*[ask(h.owner, 'post', f'{path}runs/', {'month': month})] * 2)) == {201: 1, 409: 1}
        run = PayRun.objects.get(month=month)
        # calculated twice, while somebody removes a person and types another salary
        together(*[ask(h.owner, 'post', f'{path}runs/{run.pk}/calculate/')] * 2,
                 ask(h.owner, 'delete', f'{path}employees/{mistake}/'))
        h.calc(run.pk)
        got = together(*[ask(h.owner, 'post', f'{path}runs/{run.pk}/approve/')] * 2,
                       ask(h.owner, 'post', f'{path}advances/{loan}/repay/', {'amount': '30000', 'note': 'cash'}))
        assert codes(got[:2])[200] <= 1
        run.refresh_from_db()
        if run.status != 'APPROVED':   # the repayment came first
            h.calc(run.pk)
            h.ok('post', f'runs/{run.pk}/approve/')
        assert codes(together(*[ask(h.owner, 'post', f'{path}runs/{run.pk}/paid/', {'method': 'x'})] * 2)) == {200: 1, 409: 1}
        assert LoanRepayment.objects.filter(run=run, loan=loan).count() == 1 and StaffLoan.objects.get(pk=loan).balance >= 0
        run.refresh_from_db()
        assert D(run.totals['net']) == Payslip.objects.filter(run=run).aggregate(s=Sum('net'))['s']
