"""What happens after the night audit closed the day still belongs to that day in every report."""
from datetime import datetime, timedelta, timezone as dt_tz

import pytest
from django.utils import timezone

from apps.core.tasks import run_night_audit
from apps.frontdesk.services import check_in_guest
from apps.reports.daily import period_averages
from apps.reports.models import DailyStatistics, NightAudit
from tests.money_helpers import D, client, make_guest, make_hotel, make_res, user_for
from tests.test_simulation import Clock, running

pytestmark = pytest.mark.django_db


@pytest.fixture
def day():
    """The 10th of June 2026, 21:00 in Dar es Salaam; ``day(hours)`` moves on."""
    clock = Clock()
    clock.now = datetime(2026, 6, 10, 18, 0, tzinfo=dt_tz.utc)
    with running(clock):
        yield lambda hours: clock.forward(hours=hours)


def arrive(h, room, user, nights=1):
    res = make_res(h, nights=nights, rooms=(room,), guest=make_guest(h['hotel']))
    check_in_guest(res.pk, h['rooms'][room].pk, user)


def test_a_guest_who_comes_after_the_audit_is_in_all_reports_of_the_day(day):
    h = make_hotel(rooms=4)
    h['rooms'][3].is_active = False      # a room that is not let is no empty room
    h['rooms'][3].save()
    owner = user_for(h['hotel'], 'ADMIN')
    arrive(h, 0, owner)
    run_night_audit(property_id=h['hotel'].pk)
    stored = DailyStatistics.objects.get(property=h['hotel'])
    assert (stored.total_rooms, stored.rooms_sold) == (3, 1)
    arrive(h, 1, owner)
    day(12)

    api, d = client(owner), h['today'].isoformat()
    span = {'start': d, 'end': d}
    revenue = api.get('/api/v1/reports/revenue/', span).data['totals']['total']
    assert revenue == 200000
    generated = api.post('/api/v1/reports/generate/', {'report_type': 'REVENUE', 'start_date': d, 'end_date': d},
                         format='json').data
    assert generated['summary']['total_revenue'] == revenue
    assert D(generated['data'][0]['total_revenue']) == revenue and generated['data'][0]['occupancy_percent'] == '66.67'
    for row in (api.get('/api/v1/reports/occupancy/', span).data['data'][0],
                api.get('/api/v1/reports/daily/', {'date': d}).data):
        assert (row['rooms_sold'], row['adr'], row['revpar']) == (2, 100000, 66666.67)
        assert row.get('occupancy', row.get('occupancy_percent')) == 66.67
    period = api.get('/api/v1/reports/summary/', span).data['period']
    assert (period['avg_occupancy'], period['avg_adr'], period['total_revenue']) == (66.7, 100000, revenue)
    # the audit stays what was signed
    assert NightAudit.objects.get(property=h['hotel']).rooms_sold == 1


def test_a_night_is_sold_once_and_only_while_the_guest_was_there(day):
    from apps.frontdesk.models import CheckOut
    from apps.frontdesk.models import CheckIn
    from apps.reports.daily import nights_sold
    h = make_hotel(rooms=3)
    owner = user_for(h['hotel'], 'ADMIN')
    arrive(h, 0, owner, nights=3)
    day(27)   # the 12th, just after midnight: two nights were slept here
    CheckOut.objects.create(check_in=CheckIn.objects.get(), checked_out_by=owner)
    t = h['today']
    sold = nights_sold(h['hotel'], t - timedelta(days=2), t + timedelta(days=5))
    assert dict(sold) == {t: 1, t + timedelta(days=1): 1}
    assert nights_sold(h['hotel'], t + timedelta(days=1), t + timedelta(days=1))[t + timedelta(days=1)] == 1


def test_an_empty_day_does_not_lower_the_average_room_price():
    days = [DailyStatistics(total_rooms=10, rooms_sold=5, room_revenue=D(500000)),
            DailyStatistics(total_rooms=10, rooms_sold=0, room_revenue=D(0))]
    assert period_averages(days) == {'occupancy': D('25.00'), 'adr': D('100000.00'), 'revpar': D('25000.00')}
    assert period_averages([])['adr'] == 0


def test_the_forecast_does_not_change_by_itself():
    h = make_hotel()
    DailyStatistics.objects.create(property=h['hotel'], date=timezone.localdate() - timedelta(days=3),
                                   total_revenue=D(123456))
    api = client(user_for(h['hotel'], 'ADMIN'))
    first, second = (api.get('/api/v1/reports/revenue-forecast/').data for _ in range(2))
    assert first == second and {f['forecasted_revenue'] for f in first['forecast']} == {123456.0}


def rolled_back_day():
    """Three closed days; the first one is rolled back."""
    h = make_hotel(rooms=2)
    owner = user_for(h['hotel'], 'ADMIN')
    arrive(h, 0, owner, nights=5)
    return h, client(owner), owner


@pytest.mark.parametrize('by_hand', (True, False))
def test_a_day_that_was_rolled_back_can_be_closed_again(day, by_hand):
    h, api, owner = rolled_back_day()
    first = h['today']
    for _ in range(3):
        run_night_audit(property_id=h['hotel'].pk)
        day(24)
    audit = NightAudit.objects.get(property=h['hotel'], business_date=first)
    before = DailyStatistics.objects.filter(property=h['hotel'], date=first).values('rooms_sold', 'room_revenue').get()
    assert api.post(f'/api/v1/reports/night-audits/{audit.pk}/rollback/').status_code == 200
    if by_hand:
        for step in ('start', 'complete'):
            r = api.post(f'/api/v1/reports/night-audits/{audit.pk}/{step}/')
            assert r.status_code == 200, r.content
    else:
        assert [r['business_date'] for r in run_night_audit(property_id=h['hotel'].pk)][0] == first.isoformat()
    audit.refresh_from_db()
    assert audit.status == 'COMPLETED'
    # the same figures again, and no night charged twice
    assert DailyStatistics.objects.filter(property=h['hotel'], date=first).values('rooms_sold', 'room_revenue').get() == before
