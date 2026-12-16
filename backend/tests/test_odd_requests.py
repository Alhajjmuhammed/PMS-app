"""Nonsense in a request is refused with a 400, never a server error."""
import json

import pytest

from tests.money_helpers import client, make_hotel, user_for

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize('body', ([], ['a'], 'x', 5, True, None))
@pytest.mark.parametrize('path', ('auth/login/', 'auth/profile/', 'reservations/calculate-price/', 'billing/invoices/',
                                  'accounts/password-reset/request/'))
def test_a_body_without_fields(path, body):
    api = client(user_for(make_hotel()['hotel'], 'ADMIN'))
    send = api.patch if path == 'auth/profile/' else api.post
    r = send(f'/api/v1/{path}', json.dumps(body), content_type='application/json')
    assert r.status_code < 500 and (r.status_code == 400 or body is None), r.content


@pytest.mark.parametrize('path,params', (
    ('billing/payments/', {'folio': 'NaN'}),
    ('guests/search/', {'q': 'a\x00b'}),
    ('reports/advanced-analytics/', {'end_date': '9999-12-31'}),
))
def test_values_nobody_can_mean(path, params):
    assert client(user_for(make_hotel()['hotel'], 'ADMIN')).get(f'/api/v1/{path}', params).status_code in (200, 400)
