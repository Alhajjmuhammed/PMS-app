"""A levy of some thousand shillings per night (Zanzibar) next to VAT in percent."""
import pytest

from apps.properties.models import TaxConfiguration
from tests.money_helpers import D, client, make_folio, make_hotel, user_for

pytestmark = pytest.mark.django_db
URL = '/api/v1/properties/taxes/'


def test_a_levy_in_shillings_can_be_set_and_is_charged():
    h = make_hotel(tax=18)
    api = client(user_for(h['hotel'], 'ADMIN'))
    levy = {'property': h['hotel'].pk, 'name': 'Levy', 'code': 'LEVY', 'rate': '12500', 'is_percentage': False,
            'applies_to_services': False}
    made = api.post(URL, levy, format='json')
    assert made.status_code == 201, made.data
    folio = make_folio(h, 100000, code='ROOM', category='ROOM')
    assert folio.charges.get().tax_amount == D(18000 + 12500)
    assert make_folio(h, 1000).charges.get().tax_amount == 180


def test_a_percentage_stays_within_100():
    h = make_hotel(tax=18)
    api = client(user_for(h['hotel'], 'ADMIN'))
    data = {'property': h['hotel'].pk, 'name': 'X', 'code': 'X', 'rate': '101'}
    assert api.post(URL, data, format='json').status_code == 400
    assert api.post(URL, {**data, 'rate': '-1', 'is_percentage': False}, format='json').status_code == 400
    levy = TaxConfiguration.objects.create(property=h['hotel'], name='L', code='L', rate=5000, is_percentage=False)
    assert api.patch(f'{URL}{levy.pk}/', {'is_percentage': True}, format='json').status_code == 400
    assert api.patch(f'{URL}{levy.pk}/', {'rate': '9000'}, format='json').status_code == 200
