"""A guest who did not come: both night audits charge the same, what the hotel has set, and nothing unless it did."""
from datetime import timedelta
from decimal import Decimal as D

import pytest

from apps.billing.adjustments import void_charge
from apps.billing.models import Folio, FolioCharge
from apps.billing.reporting import day_bounds, day_revenue
from apps.core.tasks import run_night_audit
from apps.properties.models import Property
from apps.reports.models import DailyStatistics, NightAudit
from apps.reservations.models import Reservation
from tests.money_helpers import client, make_folio, make_hotel, make_res, user_for

pytestmark = pytest.mark.django_db


def by_timer(h):
    run_night_audit(h['hotel'].pk, now=day_bounds(h['hotel'], h['today'], h['today'])[1] - timedelta(minutes=20))


def by_hand(h):
    audit = NightAudit.objects.create(property=h['hotel'], business_date=h['today'])
    resp = client(user_for(h['hotel'], 'ADMIN')).post(
        f'/api/v1/reports/night-audits/{audit.pk}/start/', {'force': True}, format='json')
    assert resp.status_code == 200, resp.data
    resp = client(user_for(h['hotel'], 'ADMIN')).post(f'/api/v1/reports/night-audits/{audit.pk}/complete/', {}, format='json')
    assert resp.status_code == 200, resp.data


def missing(h, total=200000, **kw):
    res = make_res(h, **kw)
    Reservation.objects.filter(pk=res.pk).update(total_amount=total)
    return res


@pytest.fixture
def h():
    return make_hotel('NS', tax='18')


def percent(h, value):
    Property.objects.filter(pk=h['hotel'].pk).update(no_show_percent=value)
    h['hotel'].refresh_from_db()


both = pytest.mark.parametrize('audit', [by_timer, by_hand])


@both
@pytest.mark.parametrize('value,charged', [('0', None), ('20', 40000), ('12.5', 25000), ('100', 200000)])
def test_the_hotel_sets_what_it_charges(h, audit, value, charged):
    percent(h, value)
    res, no_bill, later = missing(h), missing(h, status='PENDING'), missing(h, start=1)
    folio = make_folio(h, res=res)
    audit(h)
    assert list(Reservation.objects.order_by('pk').values_list('status', flat=True)) == ['NO_SHOW', 'NO_SHOW', 'CONFIRMED']
    done = NightAudit.objects.get()
    assert done.status == 'COMPLETED' and done.no_shows_processed
    if charged is None:
        assert not FolioCharge.objects.exists()
        return
    line = FolioCharge.objects.get()   # the booking without a bill gets none
    assert not Folio.objects.filter(reservation__in=[no_bill, later]).exists()
    assert (line.folio, line.amount, line.tax_amount, line.charge_date) == (folio, charged, D(charged) * 18 / 100, h['today'])
    assert line.charge_code.code == 'NOSHOW' and res.confirmation_number in line.description
    # in the revenue of the day, also in the figures the audit stored
    assert day_revenue(h['hotel'], h['today'])['other'] == charged
    assert DailyStatistics.objects.get().other_revenue == charged


def test_a_new_hotel_charges_nothing():
    assert Property.objects.create(name='New', code='NEW').no_show_percent == 0


@both
def test_not_on_a_closed_bill_or_without_billing(h, audit):
    percent(h, 20)
    folio = make_folio(h, res=missing(h))
    Folio.objects.filter(pk=folio.pk).update(status='CLOSED')
    h['hotel'].disabled_modules = ['billing']
    other = make_hotel('NB')
    Property.objects.filter(pk=other['hotel'].pk).update(no_show_percent=20, disabled_modules=['billing'])
    other['hotel'].refresh_from_db()
    make_folio(other, res=missing(other))
    audit(h), audit(other)
    assert not FolioCharge.objects.exists()
    assert not Reservation.objects.exclude(status='NO_SHOW').exists()


def test_put_back_and_missed_again_is_charged_once(h):
    from apps.reservations.services import mark_no_shows
    percent(h, 20)
    res = missing(h, nights=3)
    folio = make_folio(h, res=res)

    def again(day):
        Reservation.objects.filter(pk=res.pk).update(status='CONFIRMED')
        assert mark_no_shows(h['hotel'], h['today'] + timedelta(days=day)) == 1
        return FolioCharge.objects.filter(void_of=None).count()
    assert [again(0), again(1)] == [1, 1]
    void_charge(folio.charges.get(), reason='he came after all')
    assert again(2) == 2
    folio.refresh_from_db()
    assert folio.total_charges == 40000


def test_the_setting(h):
    url = f'/api/v1/properties/{h["hotel"].pk}/'
    c = client(user_for(h['hotel']))
    assert c.get(url).data['no_show_percent'] == '0.00'
    assert c.patch(url, {'no_show_percent': '25'}, format='json').data['no_show_percent'] == '25.00'
    for wrong in ('-1', '100.01', 'x', ''):
        assert c.patch(url, {'no_show_percent': wrong}, format='json').status_code == 400
    assert client(user_for(h['hotel'], 'FRONT_DESK')).patch(url, {'no_show_percent': '5'}, format='json').status_code == 403
