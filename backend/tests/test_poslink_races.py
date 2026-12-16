"""
Two things at the same moment, with real threads and connections. SQLite has no row locks,
so these run on PostgreSQL only (pytest --ds=<settings with a PostgreSQL database>).
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connection, connections, transaction

from apps.billing.models import ChargeCode
from apps.frontdesk.models import CheckOut
from apps.frontdesk.services import FrontDeskError, check_out_guest, move_guest
from apps.poslink.models import RoomCharge

from .poslink_helpers import Connected, link_on, new_code, through_django  # noqa: F401
from .fake_pos import FakePos

pytestmark = [
    pytest.mark.skipif(connection.vendor != 'postgresql', reason='needs real row locks'),
    pytest.mark.django_db(transaction=True), pytest.mark.usefixtures('link_on')]
ROUNDS = 8


@pytest.fixture
def c():
    with Connected() as connected:
        yield connected


def together(*jobs):
    """Run the jobs at the same moment, each with its own database connection."""
    gate = threading.Barrier(len(jobs))

    def run(job):
        try:
            gate.wait()
            return job()
        finally:
            connections.close_all()
    with ThreadPoolExecutor(len(jobs)) as pool:
        return [f.result(timeout=60) for f in [pool.submit(run, job) for job in jobs]]


def after(milliseconds, job):
    """A small head start for the other side, so that each side wins some of the rounds."""
    time.sleep(milliseconds / 1000)
    return job()


def test_one_key_ten_times_at_once(c):
    stay = c.stay()
    for n in range(ROUNDS):
        key = f'same-key-{n}'
        answers = together(*[lambda: c.pos.charge(stay, '1000.00', key=key)] * 10)
        assert sorted(status for status, _a in answers) == [200] * 9 + [201]
        assert all(a == answers[0][1] for _s, a in answers)
        assert RoomCharge.objects.filter(key=key).count() == 1
    assert c.balance() == 1000 * ROUNDS and len(c.lines()) == ROUNDS
    assert ChargeCode.objects.filter(code='POS-REST').count() == 1


def test_same_key_for_two_charges_at_once(c):
    stay = c.stay()
    for n in range(ROUNDS):
        key = f'two-uses-{n}'
        answers = together(lambda: c.pos.charge(stay, '1000.00', key=key),
                           lambda: c.pos.charge(stay, '2000.00', key=key))
        assert sorted(status for status, _a in answers) == [201, 409], answers
        assert RoomCharge.objects.filter(key=key).count() == 1


def test_taken_back_while_it_is_being_posted(c):
    stay = c.stay()
    seen = set()
    for n in range(ROUNDS * 4):
        key = f'back-{n:04d}'
        (posted, _a), (back, _b) = together(lambda: c.pos.charge(stay, '1000.00', key=key),
                                            lambda: after(n * 4, lambda: c.pos.reverse(key)))
        row = RoomCharge.objects.get(key=key)
        # either the charge came first and was reversed, or its key was used up before
        assert (posted, back, row.state) in {(201, 200, 'reversed'), (409, 404, 'burned')}
        seen.add(row.state)
        assert c.balance() == 0
    assert seen == {'reversed', 'burned'}


def test_taken_back_ten_times_at_once(c):
    c.pos.charge(c.stay(), '1000.00')
    key = c.pos.last_key
    answers = together(*[lambda: c.pos.reverse(key)] * 10)
    assert answers == [(200, {'reversed': True})] * 10
    assert c.balance() == 0 and len(c.lines()) == 2


def test_unknown_key_burned_ten_times_at_once(c):
    assert {s for s, _a in together(*[lambda: c.pos.reverse('nobody-knows-1')] * 10)} == {404}
    assert RoomCharge.objects.get().state == 'burned'


def test_limit_with_two_tills(c):
    """Grill and bar charge the last 10,000 at the same moment: only one gets it."""
    bar = FakePos(through_django, name='Bar')
    assert bar.connect(new_code(c.hotel))[0] == 200
    c.settings.stay_limit = 10000
    c.settings.save()
    at_grill, at_bar = c.stay(), bar.rooms('101')[1]['stays'][0]
    for _n in range(ROUNDS):
        answers = together(*[lambda: c.pos.charge(at_grill, '6000.00'), lambda: bar.charge(at_bar, '6000.00')] * 3)
        assert sorted(s for s, _a in answers) == [201] + [409] * 5, answers
        assert {a['code'] for s, a in answers if s == 409} == {'OVER_LIMIT'}
        assert c.balance() == 6000
        row = RoomCharge.objects.get(state='posted')
        assert (c.pos if row.link == c.link else bar).reverse(row.key)[0] == 200
    bar.server.server_close()


def test_charge_against_check_out(c):
    """Either the guest is out and the charge is refused, or it is on the bill and he still owes it."""
    seen = set()
    for n in range(ROUNDS * 2):
        room = n % 3
        if n:
            res, _check_in, folio = c.guest_in(room)
        else:
            res, folio = c.res, c.folio
        stay = c.stay(str(101 + room))

        def leave(res=res):
            try:
                check_out_guest(res.pk, c.manager)
                return 'out'
            except FrontDeskError as e:
                return e.code
        (status, answer), left = together(lambda: after(n * 4, lambda: c.pos.charge(stay, '1000.00')), leave)
        if left == 'out':
            assert (status, answer.get('code')) == (409, 'NOT_IN_HOUSE')
            assert c.balance(folio) == 0 and folio.status == 'CLOSED'
        else:
            assert (status, left) == (201, 'UNPAID_BALANCE') and c.balance(folio) == 1000
            assert not CheckOut.objects.filter(check_in__reservation=res).exists()
            assert c.pos.reverse(c.pos.last_key)[0] == 200
            check_out_guest(res.pk, c.manager)
        seen.add(left)
        for r in c.h['rooms']:
            r.refresh_from_db()
            r.status, r.fo_status = 'VC', 'VACANT'
            r.save()
    assert seen == {'out', 'UNPAID_BALANCE'}


def test_charge_against_room_move(c):
    stay = c.stay()
    (status, answer), _move = together(
        lambda: c.pos.charge(stay, '1000.00'),
        lambda: move_guest(c.check_in.pk, c.h['rooms'][1].pk, 'Noise', c.manager).pk)
    assert status == 201 or answer['code'] == 'ROOM_CHANGED'
    assert c.balance() == (1000 if status == 201 else 0)


def test_charge_against_a_payment_and_a_discount(c):
    """Nothing is lost from the totals of the bill."""
    from decimal import Decimal

    from apps.billing.models import Folio
    from apps.billing.payments import take_payment
    stay = c.stay()
    together(
        *[lambda: c.pos.charge(stay, '1000.00')] * 5,
        *[lambda: take_payment(Folio.objects.get(pk=c.folio.pk), amount=Decimal('500'), method='CASH').pk] * 5)
    c.folio.refresh_from_db()
    assert (c.folio.total_charges, c.folio.total_payments, c.folio.balance) == (5000, 2500, 2500)


def test_one_code_used_by_two_restaurants_at_once(c):
    for _n in range(ROUNDS):
        code = new_code(c.hotel)
        one, two = FakePos(through_django, name='One'), FakePos(through_django, name='Two')
        answers = together(lambda: one.connect(code)[0], lambda: two.connect(code)[0])
        assert sorted(answers) == [200, 401]
        one.server.server_close()
        two.server.server_close()


def test_first_look_at_a_guest_by_two_tills_at_once(c):
    answers = together(*[lambda: c.pos.rooms('101')] * 8)
    assert {s for s, _a in answers} == {200} and len({a['stays'][0]['stay'] for _s, a in answers}) == 1


@pytest.mark.parametrize('by', ['timer', 'hand'])
def test_charges_and_reversals_during_the_night_audit(c, by):
    """
    Charges, a reversal, a payment and a check-out while the audit of the day runs: nobody
    waits for each other for ever, every total is right, the hotel's revenue is the nights.
    """
    from decimal import Decimal

    from django.db.models import Sum

    from apps.billing.models import Folio, FolioCharge
    from apps.billing.payments import take_payment
    from apps.billing.reporting import day_revenue, revenue_by_date
    from apps.core.tasks import _audit_property_date
    from apps.reports.models import DailyStatistics, NightAudit
    from api.v1.reports.views import StartNightAuditView
    _res, _in, second = c.guest_in(1, rate=50000)
    leaving, _in, third = c.guest_in(2, rate=50000)
    # the night of the audit is not on the bills yet: the audit posts it while the others wait
    FolioCharge.objects.filter(folio__in=(second, third)).delete()
    for folio in (second, third):
        folio.recalculate_totals()
    stays = [c.stay(), c.stay('102'), c.stay('103')]

    def audit(day):
        if by == 'timer':
            return _audit_property_date(c.hotel, day)
        row = NightAudit.objects.create(property=c.hotel, business_date=day, status='IN_PROGRESS')
        with transaction.atomic():   # as its view does (which refuses a day that is not over)
            StartNightAuditView()._run_audit_steps(row, c.manager)
        return row.total_revenue

    def leave():
        try:
            check_out_guest(leaving.pk, c.manager)
            return 'out'
        except FrontDeskError as e:
            return e.code

    for n in range(ROUNDS):
        NightAudit.objects.all().delete()
        DailyStatistics.objects.all().delete()
        old = f'old-charge-{n}'
        assert c.pos.charge(stays[0], '300.00', key=old)[0] == 201
        answers = together(
            lambda: audit(c.today),
            lambda: after(n * 2, lambda: c.pos.charge(stays[0], '1000.00')[0]),
            lambda: after(n * 2, lambda: c.pos.charge(stays[1], '700.00')[0]),
            lambda: after(n * 3, lambda: c.pos.charge(stays[2], '500.00')[0]),
            lambda: after(n, lambda: c.pos.reverse(old)[0]),
            lambda: take_payment(Folio.objects.get(pk=second.pk), amount=Decimal('100'), method='CASH').pk,
            leave)
        assert answers[1:5] == [201, 201, 201, 200], answers
        assert answers[6] == 'UNPAID_BALANCE'
        assert NightAudit.objects.get().total_revenue == 100000
    for folio in (c.folio, second, third):
        folio.refresh_from_db()
        assert folio.total_charges == folio.charges.aggregate(x=Sum('amount'))['x']
    assert (c.folio.total_charges, second.total_payments) == (1000 * ROUNDS, 100 * ROUNDS)
    assert c.folio.charges.filter(charge_code__code='POS-REST').aggregate(x=Sum('amount'))['x'] == 1000 * ROUNDS
    nights = FolioCharge.objects.filter(folio__in=(second, third), charge_code__category='ROOM')
    assert nights.count() == 2   # once for each guest, whoever posted it
    assert day_revenue(c.hotel, c.today)['total'] == revenue_by_date(c.hotel, c.today, c.today)[c.today]['total'] == 100000


def test_charge_against_a_closing_of_the_bill_by_payment(c):
    """The last payment closes nothing under a charge that arrives at the same moment."""
    from decimal import Decimal

    from apps.billing.models import Folio
    from apps.billing.payments import take_payment
    stay = c.stay()
    for n in range(ROUNDS):
        assert c.pos.charge(stay, '1000.00')[0] == 201
        (status, _a), _paid = together(
            lambda: after(n * 2, lambda: c.pos.charge(stay, '500.00')),
            lambda: take_payment(Folio.objects.get(pk=c.folio.pk), amount=Decimal('1000'), method='CASH').pk)
        assert status == 201 and c.balance() == 500
        take_payment(Folio.objects.get(pk=c.folio.pk), amount=Decimal('500'), method='CASH')
        assert c.balance() == 0
