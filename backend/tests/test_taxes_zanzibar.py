"""
Hotel taxes of Zanzibar and the mainland on bills, invoices, quotes and the tax list. The bills
are worked out by hand in the comments.
"""
from datetime import timedelta
from decimal import Decimal as D

import pytest

from apps.billing.adjustments import apply_discount, cancel_discount, void_charge
from apps.billing.exchange import set_rate
from apps.billing.models import Folio, Invoice
from apps.billing.services import post_audit_night
from apps.billing.taxes import guests_of
from apps.frontdesk.services import check_in_guest, check_out_bill
from apps.properties.currency import prepare_change
from apps.properties.models import TaxConfiguration
from apps.rates.services import PricingService
from apps.reservations.models import Reservation, ReservationRoom
from tests.money_helpers import charge, client, make_hotel, make_res, user_for
from tests.test_invoice_document import pdf_text

pytestmark = pytest.mark.django_db
TAXES = '/api/v1/properties/taxes/'
INFRA = {'name': 'Infrastructure tax', 'code': 'INFRA', 'kind': 'INFRASTRUCTURE', 'is_percentage': False, 'per_person': True,
         'currency': 'USD', 'applies_to_services': False}
LEVY = {'name': 'Hotel levy', 'code': 'LEVY', 'kind': 'LEVY', 'rate': '12', 'applies_to_services': False}
VAT = {'name': 'VAT', 'code': 'VAT', 'kind': 'VAT', 'rate': '15'}


class Stay:
    """A hotel with its taxes, set up over the API by the owner, and a guest to check in."""

    def __init__(self, *taxes, place='ZANZIBAR', currency='TZS', usd='2500', rate=100000, adults=2, children=0, nights=2):
        self.h = make_hotel('TX', base_rate=rate)
        self.hotel = self.h['hotel']
        self.hotel.location, self.hotel.currency = place, currency
        self.hotel.save()
        if usd and currency != 'USD':
            set_rate(self.hotel, second_currency='USD', unit_currency='USD', rate=D(usd))
        self.user = user_for(self.hotel, 'ADMIN')
        self.api = client(self.user)
        for tax in taxes:
            self.tax(tax)
        self.res = make_res(self.h, nights=nights, rate=rate)
        Reservation.objects.filter(pk=self.res.pk).update(adults=adults, children=children)
        self.night = self.h['today']

    def tax(self, data, status=201):
        r = self.api.post(TAXES, {'property': self.hotel.pk, **data}, format='json')
        assert r.status_code == status, r.data
        return r.data

    def check_in(self):
        check_in_guest(self.res.pk, self.h['rooms'][0].pk, self.user)
        return self

    def next_night(self):
        """What the night audit does."""
        self.night += timedelta(days=1)
        assert post_audit_night(Reservation.objects.get(pk=self.res.pk), self.night, self.user) == 1

    @property
    def folio(self):
        return Folio.objects.get(reservation=self.res)

    def doc(self):
        return self.api.get(f'/api/v1/billing/folios/{self.folio.pk}/document/').data

    def taxes(self):
        return {t['name']: D(t['amount']) for t in self.doc()['taxes']}

    def total(self):
        return D(self.doc()['total'])

    def guests(self, status=200, **data):
        r = self.api.patch(f'/api/v1/reservations/{self.res.pk}/', data, format='json')
        assert r.status_code == status, r.data


# ── bills by hand ─────────────────────────────────────────────────────────────

def test_1_small_hotel_with_levy_and_infrastructure_tax():
    """
    2 nights at TZS 100,000; 2 adults and 1 child; levy 12%, infrastructure tax USD 2, 1 USD = 2,500 TZS.
    A night: levy 12,000; 3 guests x USD 2 = USD 6 = 15,000. Two nights: 200,000 + 24,000 + 30,000 = 254,000.
    """
    s = Stay(LEVY, {**INFRA, 'rate': '2'}, children=1).check_in()
    s.next_night()
    doc = s.doc()
    assert s.taxes() == {'Hotel levy': 24_000, 'Infrastructure tax': 30_000}
    assert (D(doc['subtotal']), D(doc['tax_total']), D(doc['total'])) == (200_000, 54_000, 254_000)
    levy, infra = doc['taxes']
    assert (levy['rate'], D(levy['taxable'])) == ('12', 200_000)
    assert infra['detail'] == {'text': '{count} guest nights x {amount} ({rate})',
                               'values': {'count': '6', 'amount': 'USD 2', 'rate': '1 USD = 2,500 TZS'}}
    pdf = pdf_text(s.api.get(f'/api/v1/billing/folios/{s.folio.pk}/export/').content)
    for part in ('Hotel levy 12%', 'TZS 24,000', 'Infrastructure tax: 6 guest nights x USD 2', 'TZS 30,000', 'TZS 254,000'):
        assert all(w in pdf for w in part.split()), part
    sw = pdf_text(s.api.get(f'/api/v1/billing/folios/{s.folio.pk}/export/?lang=sw').content)
    assert 'miundombinu' in sw and 'Tozo' in sw


def test_2_larger_hotel_with_vat_a_dinner_and_a_discount():
    """
    1 night at 180,000 for 2 adults, dinner 45,000; VAT 15%, infrastructure tax USD 4, 1 USD = 2,533.50 TZS.
    VAT 27,000 + 6,750 = 33,750. 2 x USD 4 = USD 8 = 20,268. 225,000 + 33,750 + 20,268 = 279,018.
    Discount 10%: 22,500 and its VAT 3,375 less; the tax per person stays: 253,143.
    """
    s = Stay(VAT, {**INFRA, 'rate': '4'}, usd='2533.5', rate=180000).check_in()
    charge(s.folio, 45_000, 'FOOD', 'FOOD')
    assert s.taxes() == {'VAT': 33_750, 'Infrastructure tax': 20_268} and s.total() == 279_018
    discount = apply_discount(s.folio, discount_type='PERCENT', value=10, reason='x', user=s.user)
    assert s.taxes() == {'VAT': 30_375, 'Infrastructure tax': 20_268} and s.total() == 253_143
    # the settings change afterwards: the bill keeps what was charged, under the same names
    TaxConfiguration.objects.filter(kind='VAT').update(name='New VAT', rate=16)
    assert s.taxes() == {'VAT': 30_375, 'Infrastructure tax': 20_268}
    cancel_discount(discount, reason='x', user=s.user)
    assert s.taxes() == {'VAT': 33_750, 'Infrastructure tax': 20_268} and s.total() == 279_018


def test_3_a_hotel_in_dollars_needs_no_exchange_rate():
    """3 nights at USD 120 for 1 adult: VAT 15% 18.00, tax per person 5.00: 143.00 a night, 429.00 together."""
    s = Stay(VAT, {**INFRA, 'rate': '5'}, currency='USD', rate=120, adults=1, nights=3).check_in()
    assert s.total() == 143
    s.next_night()
    s.next_night()
    assert s.total() == 429 and s.taxes() == {'VAT': 54, 'Infrastructure tax': 15}
    assert s.doc()['taxes'][1]['detail']['values'] == {'count': '3', 'amount': 'USD 5'}


def test_4_mainland_vat_only():
    """2 nights at 100,000 with VAT 18%: 236,000."""
    s = Stay({**VAT, 'rate': '18'}, place='MAINLAND').check_in()
    s.next_night()
    assert s.total() == 236_000 and s.taxes() == {'VAT': 36_000}


def test_5_the_number_of_guests_changes():
    """
    USD 3, 1 USD = 2,500: TZS 7,500 a guest. Night 1 for 2 adults 15,000; a third comes the same evening:
    7,500 more; night 2 for 3: 22,500; then one leaves: night 3 for 2: 15,000. Together 60,000.
    """
    s = Stay({**INFRA, 'rate': '3'}, nights=3).check_in()
    assert s.taxes() == {'Infrastructure tax': 15_000}
    s.guests(adults=3)
    assert s.taxes() == {'Infrastructure tax': 22_500}
    line = s.folio.charges.get(reference__startswith='GUESTS:')
    assert (line.amount, line.tax_amount) == (0, 7_500) and line.description.startswith('Guests 3 instead of 2:')
    s.guests(adults=3, special_requests='x')      # nothing new: no second line
    assert s.folio.charges.count() == 2
    s.next_night()
    assert s.taxes() == {'Infrastructure tax': 45_000}
    s.res.check_in.check_in_time -= timedelta(days=1)   # it is the second day: tonight is night 2
    folio_nights = s.folio.charges.filter(reference__startswith='ROOMNIGHT').order_by('charge_date')
    first = folio_nights[0]
    first.charge_date -= timedelta(days=1)
    type(first).objects.filter(pk=first.pk).update(charge_date=first.charge_date)
    type(first).objects.filter(pk=folio_nights[1].pk).update(charge_date=s.h['today'])
    Reservation.objects.filter(pk=s.res.pk).update(adults=2)
    s.night = s.h['today']
    s.next_night()
    assert s.taxes() == {'Infrastructure tax': 60_000}


def test_a_wrong_number_from_the_start_is_put_right_for_the_whole_stay():
    """2 nights for 2 were charged (30,000); it was 1 guest all the time: 15,000. The exchange rate of the night counts."""
    s = Stay({**INFRA, 'rate': '3'}, nights=3).check_in()
    s.next_night()
    type(s.folio.charges.first()).objects.filter(folio=s.folio).update(charge_date=s.h['today'] - timedelta(days=1))
    set_rate(s.hotel, second_currency='USD', unit_currency='USD', rate=D('2600'))
    s.guests(adults=1)                            # from tonight on: the nights before stay
    assert s.taxes() == {'Infrastructure tax': 30_000}
    Reservation.objects.filter(pk=s.res.pk).update(adults=2)
    s.guests(adults=1, guests_since='arrival')
    assert s.taxes() == {'Infrastructure tax': 15_000}
    assert s.doc()['taxes'][0]['detail']['values']['count'] == '2'
    s.guests(adults=2, guests_since='arrival')    # and back again
    assert s.taxes() == {'Infrastructure tax': 30_000}


# ── details ───────────────────────────────────────────────────────────────────

def test_children_need_not_count():
    s = Stay({**INFRA, 'rate': '2', 'count_children': False}, children=2).check_in()
    assert s.taxes() == {'Infrastructure tax': 10_000}
    s.guests(children=0)
    assert s.taxes() == {'Infrastructure tax': 10_000}


def test_a_stay_with_two_rooms_counts_each_guest_once():
    s = Stay({**INFRA, 'rate': '2'}, adults=3, children=1)
    ReservationRoom.objects.create(reservation=s.res, room_type=s.h['rt'], room=s.h['rooms'][1], rate_per_night=100000)
    s.res.rooms.update(adults=3, children=1)      # both rooms were saved with everybody
    rooms = list(Reservation.objects.get(pk=s.res.pk).rooms.order_by('pk'))
    assert [guests_of(r) for r in rooms] == [(3, 1), (0, 0)]
    ReservationRoom.objects.filter(pk=rooms[0].pk).update(adults=1, children=0)
    rooms = list(Reservation.objects.get(pk=s.res.pk).rooms.order_by('pk'))
    assert [guests_of(r) for r in rooms] == [(1, 0), (2, 1)]
    s.check_in()
    assert s.taxes() == {'Infrastructure tax': 4 * 5_000}


def test_quote_and_check_out_preview_are_what_the_bill_will_be():
    s = Stay(LEVY, {**INFRA, 'rate': '2'}, children=1)
    quote = PricingService.calculate_room_rate(s.h['rt'].pk, None, s.night, s.night + timedelta(days=2), 2, 1)
    assert quote['tax_amount'] == 54_000 and quote['total_amount'] == 254_000
    s.check_in()
    reservation = Reservation.objects.get(pk=s.res.pk)
    stay = reservation.check_in
    stay.check_in_time -= timedelta(days=1)
    stay.save()
    Folio.objects.get(reservation=reservation).charges.all().delete()
    s.folio.recalculate_totals()
    assert check_out_bill(reservation)['amount'] == '127000.00'


def test_voiding_a_night_takes_all_its_taxes_back():
    s = Stay(VAT, {**INFRA, 'rate': '2'}).check_in()
    s.guests(adults=3)                            # a line of its own, which goes as well
    assert s.taxes() == {'VAT': 15_000, 'Infrastructure tax': 15_000}
    void_charge(s.folio.charges.get(reference__startswith='ROOMNIGHT'), reason='x', user=s.user)
    assert s.total() == 0 and s.taxes() == {}
    assert s.folio.charges.count() == 4


def test_a_free_room_still_has_the_tax_per_person():
    s = Stay(LEVY, {**INFRA, 'rate': '2'}, rate=0).check_in()
    assert s.total() == 10_000


def test_old_bills_do_not_change_when_taxes_and_place_do():
    s = Stay({**VAT, 'rate': '18'}, place='').check_in()
    Invoice.objects.create(invoice_number='X1', folio=s.folio, total=118_000)
    before = s.doc()
    assert s.folio.charges.get().tax_parts == []      # nobody has chosen a place: stored as always
    s.hotel.location = 'ZANZIBAR'
    s.hotel.save()
    s.tax({**INFRA, 'rate': '2'})
    after = s.doc()
    assert after == before and D(after['total']) == 118_000


# ── setting them up ───────────────────────────────────────────────────────────

def test_offers_are_not_saved_by_themselves():
    s = Stay()
    page = s.api.get(f'{TAXES}advice/').data
    assert [(x['kind'], x['rate']) for x in page['suggestions']] == [('VAT', '15'), ('LEVY', '12'), ('INFRASTRUCTURE', '')]
    assert page['warnings'] == [] and not s.hotel.taxes.exists()
    s.tax({k: v for k, v in page['suggestions'][1].items() if k != 'why'})
    assert [x['kind'] for x in s.api.get(f'{TAXES}advice/').data['suggestions']] == ['VAT', 'INFRASTRUCTURE']
    for place, kinds in (('MAINLAND', [('VAT', '18')]), ('OTHER', []), ('', [])):
        s.hotel.location = place
        s.hotel.save()
        s.hotel.taxes.all().delete()
        s.user.assigned_property.refresh_from_db()
        assert [(x['kind'], x['rate']) for x in s.api.get(f'{TAXES}advice/').data['suggestions']] == kinds


def test_vat_and_levy_together_are_warned_about():
    s = Stay({'name': 'VAT 15', 'code': 'V', 'rate': '15'})     # typed by hand: known by its name
    s.tax(LEVY)
    (w,) = s.api.get(f'{TAXES}advice/').data['warnings']
    assert 'never both' in w['text']
    TaxConfiguration.objects.filter(code='V').update(is_active=False)
    assert s.api.get(f'{TAXES}advice/').data['warnings'] == []
    TaxConfiguration.objects.filter(code='V').update(is_active=True, rate=18)
    assert {'rate': '18', 'usual': '15'} in [w['values'] for w in s.api.get(f'{TAXES}advice/').data['warnings']]


def test_a_tax_per_person_needs_an_amount_and_an_exchange_rate():
    s = Stay(usd=None)
    assert 'own_rate' in s.tax({**INFRA, 'rate': '2'}, 400)
    assert 'rate' in s.tax({**INFRA, 'rate': '0', 'own_rate': '2500'}, 400)
    assert 'is_percentage' in s.tax({**INFRA, 'rate': '2', 'is_percentage': True}, 400)
    assert 'currency' in s.tax({**LEVY, 'currency': 'USD'}, 400)
    made = s.tax({**INFRA, 'rate': '2', 'own_rate': '2450', 'applies_to_services': True})
    assert (made['applies_to_room'], made['applies_to_services']) == (True, False)
    s.check_in()
    assert s.taxes() == {'Infrastructure tax': 2 * 2 * 2450}
    # its own rate was one to the old currency
    prepare_change(s.hotel, 'KES', s.user, confirmed=True)
    s.hotel.currency = 'KES'
    s.hotel.save()
    s.user.assigned_property.refresh_from_db()
    (w,) = s.api.get(f'{TAXES}advice/').data['warnings']
    assert w['values'] == {'name': 'Infrastructure tax', 'currency': 'USD'}


def test_the_last_exchange_rate_counts_when_dollars_are_no_longer_taken():
    s = Stay({**INFRA, 'rate': '2'})
    set_rate(s.hotel, second_currency='')
    s.check_in()
    assert s.taxes() == {'Infrastructure tax': 10_000}


def test_the_tax_list_of_a_period():
    s = Stay(LEVY, {**INFRA, 'rate': '2'}, children=1).check_in()
    apply_discount(s.folio, discount_type='PERCENT', value=10, reason='x', user=s.user)
    page = s.api.get('/api/v1/billing/tax-list/').data
    assert [(r['name'], D(r['taxable']), D(r['amount']), r['guest_nights']) for r in page['results']] == [
        ('Hotel levy', 90_000, 10_800, ''), ('Infrastructure tax', 0, 15_000, '3')]
    assert (D(page['charges_total']), D(page['tax_total'])) == (90_000, 25_800)
    text = s.api.get('/api/v1/billing/tax-list/?file=csv').content.decode()
    assert 'Infrastructure tax,,,3,15000.00,TZS' in text and 'Total,,90000.00,,25800.00,TZS' in text
    assert s.api.get('/api/v1/billing/tax-list/?start_date=2026-02-02&end_date=2026-01-01').status_code == 400
    assert client(user_for(s.hotel, 'FRONT_DESK')).get('/api/v1/billing/tax-list/').status_code == 403


def test_changes_of_a_tax_are_in_the_activity_log():
    from apps.accounts.models import ActivityLog
    s = Stay(LEVY)
    tax = TaxConfiguration.objects.get()
    assert s.api.patch(f'{TAXES}{tax.pk}/', {'rate': '10'}, format='json').status_code == 200
    log = ActivityLog.objects.filter(model_name='TaxConfiguration').order_by('-pk').first()
    assert log.extra['changes'] == {'rate': ['12.00', '10.00']}
