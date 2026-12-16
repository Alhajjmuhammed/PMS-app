"""A guest who comes before the first day of the booking: the extra nights are never given away."""
from datetime import timedelta

import pytest

from apps.frontdesk.models import CheckIn
from tests.money_helpers import client, make_hotel, make_res, user_for

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize('path', ['check-in/', 'check-ins/'])
def test_not_before_the_first_day_until_the_dates_are_changed(path):
    h = make_hotel(rooms=2)
    api, res = client(user_for(h['hotel'], 'MANAGER')), make_res(h, nights=2, start=2, assign=False)

    def enter():
        return api.post('/api/v1/frontdesk/' + path, {
            'reservation': res.pk, 'reservation_id': res.pk, 'room': h['rooms'][0].pk, 'room_id': h['rooms'][0].pk,
            'guest': res.guest_id, 'expected_check_out': res.check_out_date.isoformat()}, format='json')

    resp = enter()
    assert resp.status_code == 400 and 'starts on' in str(resp.data), resp.data
    assert not CheckIn.objects.exists()
    resp = api.patch(f'/api/v1/reservations/{res.pk}/', {'check_in_date': h['today'].isoformat()}, format='json')
    assert resp.status_code == 200, resp.data
    resp = enter()
    assert resp.status_code in (200, 201), resp.data
    res.refresh_from_db()
    assert (res.check_out_date - res.check_in_date) == timedelta(days=4) and res.total_amount >= 400000
