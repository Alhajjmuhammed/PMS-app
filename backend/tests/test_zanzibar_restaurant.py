"""A hotel in Zanzibar with its levy, a tax per person in dollars and a connected restaurant: one bill."""
import uuid
from decimal import Decimal as D

import pytest

from apps.billing.adjustments import apply_discount
from apps.billing.exchange import set_rate
from apps.frontdesk.services import check_in_guest
from apps.properties.models import TaxConfiguration
from apps.reservations.models import Reservation
from tests.money_helpers import make_guest, make_res
from tests.test_invoice_document import pdf_text

from .poslink_helpers import Connected, link_on  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures('link_on')]


def test_hotel_taxes_and_a_restaurant_charge_on_one_bill():
    """
    1 night at 100,000 for 2 adults. VAT 15% 15,000; levy 12% 12,000; 2 x USD 3 at 2,500 = 15,000: 142,000.
    Dinner for USD 10 at the restaurant: 25,000, its tax is the restaurant's. Together 167,000.
    10% off the room: 10,000 and 2,700 of VAT and levy less; not off the dinner or the tax per person: 154,300.
    """
    with Connected(pos_currency='USD') as c:
        c.hotel.location = 'ZANZIBAR'
        c.hotel.save()
        for data in ({'name': 'VAT', 'code': 'VAT', 'kind': 'VAT', 'rate': 15},
                     {'name': 'Hotel levy', 'code': 'LEVY', 'kind': 'LEVY', 'rate': 12, 'applies_to_services': False},
                     {'name': 'Infrastructure tax', 'code': 'INFRA', 'kind': 'INFRASTRUCTURE', 'rate': 3, 'currency': 'USD',
                      'is_percentage': False, 'per_person': True, 'applies_to_services': False}):
            TaxConfiguration.objects.create(property=c.hotel, **data)
        res = make_res(c.h, rooms=(1,), guest=make_guest(c.hotel))
        Reservation.objects.filter(pk=res.pk).update(adults=2, children=0)
        _check_in, folio = check_in_guest(res.pk, c.h['rooms'][1].pk, c.manager)
        assert c.balance(folio) == 142_000
        key = str(uuid.uuid4())
        status, answer = c.pos.charge(c.stay('102'), '10.00', key=key)
        assert status in (200, 201), answer
        line = c.lines(folio)[0]
        assert (line.amount, line.tax_amount, line.tax_parts) == (25_000, 0, [])
        assert c.balance(folio) == 167_000
        apply_discount(folio, discount_type='PERCENT', value=10, reason='x', user=c.manager)
        assert c.balance(folio) == 154_300
        url = f'/api/v1/billing/folios/{folio.pk}/'
        doc = c.desk.get(url + 'document/').data
        assert {t['name']: D(t['amount']) for t in doc['taxes']} == {
            'VAT': 13_500, 'Hotel levy': 10_800, 'Infrastructure tax': 15_000}
        assert 'ZRA' in doc['restaurant_receipt']
        text = pdf_text(c.desk.get(url + 'export/?lang=sw').content)
        for word in ('Punguzo la chumba (10%)', 'oda ORD-1', 'wageni kwa usiku 2 x USD 3 (1 USD = 2,500 TZS)', 'ZRA (VFMS)', 'TZS 154,300'):
            assert word in text, text
        for word in ('TRA ', 'EFD', 'Restaurant', 'guest', 'Discount'):
            assert word not in text, text
        # another exchange rate: what is on the bill stays, and the restaurant takes back the same amount
        set_rate(c.hotel, second_currency='USD', unit_currency='USD', rate=D('2600'))
        assert c.pos.reverse(key)[0] == 200
        assert c.balance(folio) == 129_300
        # the hotel corrects its place: the open bill speaks of the mainland, nothing is worth less
        c.hotel.location = 'MAINLAND'
        c.hotel.save()
        assert D(c.desk.get(url + 'document/').data['total']) == 129_300
