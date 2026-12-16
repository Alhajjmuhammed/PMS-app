"""
The guest's bill / invoice: hotel details, lines, tax split, totals, payments; PDF;
invoice numbers in sequence per property; property TIN / VRN.
"""
import re
import zlib
from base64 import a85decode
from datetime import date
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.billing.adjustments import apply_discount, cancel_discount
from apps.billing.exchange import set_rate
from apps.billing.models import ChargeCode, Folio, FolioCharge, FolioDiscount, Invoice, InvoiceCounter, Payment
from apps.billing.payments import refund_payment, take_payment, void_payment
from apps.billing.services import BillingService, next_invoice_number
from apps.core.business_date import property_today
from apps.guests.models import Company
from apps.properties.models import Property, TaxConfiguration
from tests.test_fixes_billing_frontdesk_pos import client_for, make_hotel


def pdf_text(content):
    """Text drawn in a reportlab PDF (enough to check what is printed)."""
    out = []
    for raw in re.findall(rb'stream\r?\n(.*?)endstream', content, re.S):
        try:
            data = zlib.decompress(a85decode(raw.strip(), adobe=False) if not raw.strip().endswith(b'~>')
                                   else a85decode(raw.strip()[:-2]))
        except Exception:
            continue
        out += [t.decode('latin-1') for t in re.findall(rb'\(((?:\\.|[^()\\])*)\) Tj', data)]
    text = re.sub(r'\\([0-7]{3})', lambda m: chr(int(m.group(1), 8)), ' '.join(out))
    return re.sub(r'\\([()\\])', r'\1', text)


def make_bill(code, **hotel):
    h = make_hotel(code)
    details = {'address': 'Plot 5, Kaunda Drive\nOysterbay', 'city': 'Dar es Salaam', 'country': 'Tanzania',
               'phone': '+255 22 000 0000', 'email': 'stay@hotel.example', 'tax_id': '100-200-300', 'vrn': '40-000001-A'}
    Property.objects.filter(pk=h['hotel'].pk).update(**{**details, **hotel})
    h['hotel'].refresh_from_db()
    h['vat'] = TaxConfiguration.objects.create(property=h['hotel'], name='VAT', code='VAT', rate=18)
    h['levy'] = TaxConfiguration.objects.create(property=h['hotel'], name='Tourism levy', code='TL', rate=2,
                                                applies_to_services=False)
    h['room_code'] = ChargeCode.objects.create(code=f'R{code}', name='Room', category='ROOM')
    h['food_code'] = ChargeCode.objects.create(code=f'F{code}', name='Food', category='FOOD')
    h['folio'] = Folio.objects.create(folio_number=f'F-{code}', guest=h['guest'], reservation=h['res'])
    charge(h, 'room_code', 'Night 1', 100000)
    charge(h, 'food_code', 'Dinner', 25000, quantity=2)
    Payment.objects.create(folio=h['folio'], payment_method='CASH', amount=50000, reference='R-77')
    return h


def charge(h, code, text, price, **extra):
    keep = extra.pop('keep_tax_amount', False)
    c = FolioCharge(folio=h['folio'], charge_code=h[code], description=text, unit_price=Decimal(price), **extra)
    c.save(keep_tax_amount=keep)
    return c


def doc_of(h, client=None, url=None):
    c = client or client_for(h['hotel'], f"m{h['hotel'].pk}@doc.test")[0]
    resp = c.get(url or f"/api/v1/billing/folios/{h['folio'].pk}/document/")
    assert resp.status_code == 200, resp.data
    return resp.data


class TestDocument:
    def test_everything_a_guest_needs(self):
        h = make_bill('DOA')
        doc = doc_of(h)
        assert doc['hotel'] == {
            'name': 'Hotel DOA', 'phone': '+255 22 000 0000', 'email': 'stay@hotel.example',
            'address': ['Plot 5, Kaunda Drive', 'Oysterbay', 'Dar es Salaam, Tanzania'],
            'tin': '100-200-300', 'vrn': '40-000001-A'}
        assert doc['bill_to'] == {'name': 'Ann DOA', 'address': []}
        assert doc['stay']['check_in'] == h['res'].check_in_date.isoformat()
        assert doc['currency'] == 'TZS'
        assert [(x['description'], x['quantity'], Decimal(x['amount'])) for x in doc['lines']] == [
            ('Night 1', '1', 100000), ('Dinner', '2', 50000)]
        assert [(t['name'], t['rate'], Decimal(t['taxable']), Decimal(t['amount'])) for t in doc['taxes']] == [
            ('VAT', '18', 150000, 27000), ('Tourism levy', '2', 100000, 2000)]
        assert [Decimal(doc[k]) for k in ('subtotal', 'tax_total', 'total', 'paid', 'balance')] == [
            150000, 29000, 179000, 50000, 129000]
        assert doc['payments'][0]['method'] == 'Cash' and doc['payments'][0]['reference'] == 'R-77'

    def test_no_invoice_yet_is_a_bill_without_a_number(self):
        doc = doc_of(make_bill('DOB'))
        assert (doc['title'], doc['number'], doc['invoice_id']) == ('Guest bill', '', None)
        assert Invoice.objects.count() == 0      # looking at it creates nothing

    def test_empty_hotel_details_are_left_out(self):
        h = make_bill('DOC', address='', city='', country='', phone='', email='', tax_id='', vrn='')
        assert doc_of(h)['hotel'] == {'name': 'Hotel DOC', 'address': []}

    def test_company_is_billed_and_the_guest_named(self):
        h = make_bill('DOD')
        h['res'].company = Company.objects.create(name='Acme & Sons Ltd', code='ACME', address='PO Box 1',
                                                  city='Arusha', country='Tanzania', tax_id='999-888-777')
        h['res'].save()
        assert doc_of(h)['bill_to'] == {'name': 'Acme & Sons Ltd', 'address': ['PO Box 1', 'Arusha, Tanzania'],
                                        'tin': '999-888-777', 'guest': 'Ann DOD'}

    def test_name_typed_on_the_invoice_wins(self):
        h = make_bill('DOE')
        c, _ = client_for(h['hotel'], 'm@doe.test')
        inv = c.post('/api/v1/billing/invoices/', {'folio': h['folio'].pk, 'bill_to_name': 'Ministry of Works',
                                                   'bill_to_address': 'Dodoma'}, format='json').data
        doc = doc_of(h, c, f"/api/v1/billing/invoices/{inv['id']}/document/")
        assert doc['bill_to'] == {'name': 'Ministry of Works', 'address': ['Dodoma'], 'guest': 'Ann DOE'}
        assert (doc['title'], doc['number']) == ('Invoice', inv['invoice_number'])
        assert doc['invoiced_total'] == ''
        # the bill changes after the invoice was made: current amounts, and it says so
        charge(h, 'food_code', 'Breakfast', 10000)
        doc = doc_of(h, c)
        assert Decimal(doc['invoiced_total']) == 179000 and Decimal(doc['total']) == 190800

    def test_cancelled_invoice_is_not_the_folios_invoice(self):
        h = make_bill('DOF')
        inv = Invoice.objects.create(invoice_number='X-1', folio=h['folio'], status='CANCELLED')
        c, _ = client_for(h['hotel'], 'm@dof.test')
        assert doc_of(h, c)['number'] == ''
        assert doc_of(h, c, f'/api/v1/billing/invoices/{inv.pk}/document/')['title'] == 'Cancelled invoice'


class TestTaxSplit:
    def test_rates_changed_since_are_not_guessed(self):
        h = make_bill('TXA')
        h['vat'].rate = 20
        h['vat'].save()
        taxes = doc_of(h)['taxes']
        # both charges were taxed with the old rate: one honest line with what was charged
        assert [(t['name'], t['rate'], Decimal(t['amount'])) for t in taxes] == [('Tax', None, 29000)]

    def test_pos_order_with_its_own_tax(self):
        h = make_bill('TXB')
        charge(h, 'food_code', 'POS Order #1', 10000, tax_amount=Decimal('900'), keep_tax_amount=True)
        doc = doc_of(h)
        assert [(t['name'], Decimal(t['amount'])) for t in doc['taxes']] == [
            ('VAT', 27000), ('Tourism levy', 2000), ('Other tax', 900)]
        assert sum(Decimal(t['amount']) for t in doc['taxes']) == Decimal(doc['tax_total'])

    def test_rows_add_up_to_the_cent(self):
        h = make_bill('TXC')
        for price in ('33333.33', '0.07', '12345.67'):
            charge(h, 'room_code', 'odd', price)
        doc = doc_of(h)
        assert sum(Decimal(t['amount']) for t in doc['taxes']) == Decimal(doc['tax_total'])

    def test_no_tax_configured_no_tax_line(self):
        h = make_hotel('TXD')
        h['folio'] = Folio.objects.create(folio_number='F-TXD', guest=h['guest'], reservation=h['res'])
        h['room_code'] = ChargeCode.objects.create(code='RTXD', name='Room', category='ROOM')
        charge(h, 'room_code', 'Night', 100)
        assert doc_of(h)['taxes'] == []


class TestPdf:
    def test_shows_the_hotel_and_the_amounts(self):
        h = make_bill('PDA')
        c, _ = client_for(h['hotel'], 'm@pda.test')
        c.post('/api/v1/billing/invoices/', {'folio': h['folio'].pk, 'bill_to_name': 'Ann PDA'}, format='json')
        resp = c.get(f"/api/v1/billing/folios/{h['folio'].pk}/export/")
        assert resp.status_code == 200 and resp.content.startswith(b'%PDF')
        assert 'invoice_INV-PDA-000001.pdf' in resp['Content-Disposition']
        text = pdf_text(resp.content)
        for wanted in ('Hotel PDA', 'Kaunda', 'TIN:', '100-200-300', 'VRN:', '40-000001-A', 'INV-PDA-000001',
                       'TZS 100,000', 'VAT 18%', 'TZS 27,000', 'TZS 179,000', 'TZS 129,000', 'Dinner', 'R-77'):
            assert all(word in text for word in wanted.split()), (wanted, text)
        assert '$' not in text

    def test_awkward_text_and_a_long_bill(self):
        h = make_bill('PDB', name='Fish & Chips <Hotel>', tax_id='', vrn='')
        for i in range(90):
            charge(h, 'food_code', f'<b>Item {i}</b> & more ' + 'long ' * 20, 1000)
        resp = client_for(h['hotel'], 'm@pdb.test')[0].get(f"/api/v1/billing/folios/{h['folio'].pk}/export/")
        assert resp.status_code == 200
        text = pdf_text(resp.content)
        assert 'Fish & Chips' in text and 'TIN:' not in text and 'VRN:' not in text


class TestInvoiceNumbers:
    def test_in_sequence_per_property(self):
        a, b = make_bill('NUA'), make_bill('NUB')
        numbers = []
        for h, name in ((a, 'Ann'), (b, 'Ann'), (a, 'Ann Ltd')):
            c, _ = client_for(h['hotel'], f'm{len(numbers)}@nu.test')
            resp = c.post('/api/v1/billing/invoices/', {'folio': h['folio'].pk, 'bill_to_name': name}, format='json')
            assert resp.status_code == 201, resp.data
            numbers.append(resp.data['invoice_number'])
        assert numbers == ['INV-NUA-000001', 'INV-NUB-000001', 'INV-NUA-000002']

    def test_the_same_bill_asked_for_twice_is_one_invoice(self):
        h = make_bill('NUE')
        c, _ = client_for(h['hotel'], 'm@nue.test')
        first, second, other = (c.post('/api/v1/billing/invoices/', {
            'folio': h['folio'].pk, 'bill_to_name': name}, format='json') for name in ('Ann', 'Ann', 'Ann Ltd'))
        assert (first.status_code, second.status_code, other.status_code) == (201, 200, 201)
        assert first.data['id'] == second.data['id'] != other.data['id']

    def test_a_number_already_used_is_skipped(self):
        h = make_bill('NUC')
        Invoice.objects.create(invoice_number='INV-NUC-000001', folio=h['folio'])
        assert next_invoice_number(h['hotel']) == 'INV-NUC-000002'

    def test_a_refused_invoice_uses_no_number(self):
        h = make_bill('NUD')
        c, _ = client_for(h['hotel'], 'm@nud.test')
        assert c.post('/api/v1/billing/invoices/', {'folio': h['folio'].pk}, format='json').status_code == 400
        assert not InvoiceCounter.objects.filter(property=h['hotel']).exists()

    def test_check_out_invoice_uses_the_same_sequence(self):
        from apps.frontdesk.models import CheckIn
        h = make_bill('NUE')
        h['res'].status = 'CHECKED_IN'      # only a guest in the house is checked out
        h['res'].save()
        ci = CheckIn.objects.create(reservation=h['res'], room=h['room'], guest=h['guest'],
                                    registration_number='REG-NUE', check_in_time=timezone.now(),
                                    expected_check_out=date(2026, 12, 3))
        Payment.objects.create(folio=h['folio'], payment_method='CASH', amount=129000)
        c, _ = client_for(h['hotel'], 'm@nue.test')
        resp = c.post('/api/v1/frontdesk/check-outs/', {'check_in': ci.pk}, format='json')
        assert resp.status_code == 201, resp.data
        assert h['folio'].invoices.get().invoice_number == 'INV-NUE-000001'
        # booked for two nights, left today: the invoice says so
        assert h['res'].check_out_date > property_today(h['hotel'])
        assert doc_of(h, c)['stay']['check_out'] == property_today(h['hotel']).isoformat()


class TestAccess:
    URLS = ['/api/v1/billing/folios/{f}/document/', '/api/v1/billing/folios/{f}/export/',
            '/api/v1/billing/invoices/{i}/document/', '/api/v1/billing/invoices/{i}/export/']

    def test_other_property_and_people_without_billing(self):
        a, b = make_bill('ACA'), make_bill('ACB')
        inv = Invoice.objects.create(invoice_number='ACA-1', folio=a['folio'])
        standalone = Folio.objects.create(folio_number='F-ALONE', guest=a['guest'])   # no booking
        own, _ = client_for(a['hotel'], 'm@aca.test', 'FRONT_DESK')
        other, _ = client_for(b['hotel'], 'm@acb.test')
        keeper, _ = client_for(a['hotel'], 'h@aca.test', 'HOUSEKEEPING')
        for url in self.URLS:
            url = url.format(f=a['folio'].pk, i=inv.pk)
            assert own.get(url).status_code == 200, url
            assert other.get(url).status_code == 404, url
            assert keeper.get(url).status_code == 403, url
        assert own.get(self.URLS[0].format(f=standalone.pk)).data['hotel']['name'] == 'Hotel ACA'
        assert other.get(self.URLS[0].format(f=standalone.pk)).status_code == 404


def test_tin_and_vrn_are_property_settings():
    h = make_hotel('TIN')
    url = f"/api/v1/properties/{h['hotel'].pk}/"
    m, _ = client_for(h['hotel'], 'm@tin.test')
    data = m.patch(url, {'tax_id': ' 123-456-789 ', 'vrn': '40-123456-B'}, format='json').data
    assert (data['tax_id'], data['vrn']) == ('123-456-789', '40-123456-B')
    assert m.patch(url, {'tax_id': 'x' * 51}, format='json').status_code == 400
    desk, _ = client_for(h['hotel'], 'd@tin.test', 'FRONT_DESK')
    assert desk.patch(url, {'vrn': 'no'}, format='json').status_code == 403
    other, _ = client_for(make_hotel('TIO')['hotel'], 'm@tio.test')
    assert other.patch(url, {'vrn': 'no'}, format='json').status_code == 404


class TestMoneyOnTheDocument:
    """Second currency, discounts, refunds and voided payments, the same on the page and in the PDF."""

    @pytest.fixture
    def h(self):
        h = make_bill('MOD', currency='TZS')          # 179,000 with tax, 50,000 paid in cash
        h['user'] = client_for(h['hotel'], 'm@mod.test')[1]
        h['rate'], _ = set_rate(h['hotel'], second_currency='USD', unit_currency='USD', rate=Decimal('2500'))
        return h

    def pay(self, h, amount, currency='USD'):
        return take_payment(Folio.objects.get(pk=h['folio'].pk), amount=Decimal(amount), method='CASH', user=h['user'],
                            currency=currency, rate_id=h['rate'].pk if currency else None)

    def both(self, h):
        c = client_for(h['hotel'], f'b{Payment.objects.count()}@mod.test')[0]
        return doc_of(h, c), pdf_text(c.get(f"/api/v1/billing/folios/{h['folio'].pk}/export/").content)

    def test_second_currency(self, h):
        self.pay(h, '20')
        doc, text = self.both(h)
        assert doc['second'] == {'currency': 'USD', 'rate_text': '1 USD = 2,500 TZS', 'total': '71.60', 'balance': '31.60'}
        assert [p['received'] for p in doc['payments']] == [
            None, {'currency': 'USD', 'amount': '20.00', 'rate_text': '1 USD = 2,500 TZS'}]
        assert (Decimal(doc['paid']), Decimal(doc['balance'])) == (100000, 79000)
        for wanted in ('Total in USD (1 USD = 2,500 TZS)', 'USD 71.60', 'In USD', 'USD 31.60', 'Received USD 20.00'):
            assert wanted in text, text

    def test_none_without_a_second_currency(self):
        doc = doc_of(make_bill('MOE'))
        assert doc['second'] is None and doc['payments'][0]['received'] is None
        assert (doc['discount_total'], doc['refunded']) == ('', '')

    def test_refund_and_void(self, h):
        paid, wrong = self.pay(h, '20'), self.pay(h, '7000', '')
        refund_payment(paid, amount=Decimal('10'), method='CASH', reason='Left early', user=h['user'], currency='USD')
        void_payment(wrong, reason='Typed twice', user=h['user'])
        doc, text = self.both(h)
        assert [(Decimal(p['amount']), p['counts'], p['refund'], p['status']) for p in doc['payments']] == [
            (50000, True, False, ''), (50000, True, False, ''), (7000, False, False, 'Voided'), (-25000, True, True, '')]
        assert (Decimal(doc['paid']), Decimal(doc['refunded']), Decimal(doc['balance'])) == (75000, 25000, 104000)
        for wanted in ('TZS 100,000', 'Refunded', '-TZS 25,000', 'Refund · Cash', 'Given back USD 10.00', 'Cash (Voided)'):
            assert wanted in text, text
        assert 'Typed twice' not in text and 'Left early' not in text      # for the hotel, not for the guest

    def test_the_new_lines_in_swahili(self, h):
        paid = self.pay(h, '20')
        refund_payment(paid, amount=Decimal('10'), method='CASH', reason='Left early', user=h['user'], currency='USD')
        c = client_for(h['hotel'], 'sw@mod.test')[0]
        text = pdf_text(c.get(f"/api/v1/billing/folios/{h['folio'].pk}/export/", {'lang': 'sw'}).content)
        for wanted in ('Jumla kwa USD (1 USD = 2,500 TZS)', 'Imerudishwa USD 10.00', 'Imepokelewa USD 20.00',
                       'Marejesho · Fedha taslimu', 'Kwa USD'):
            assert wanted in text, text
        assert 'Given back' not in text and 'Received' not in text

    def test_discount(self, h):
        gone = apply_discount(h['folio'], discount_type='AMOUNT', value=Decimal('1000'), reason='x', user=h['user'])
        cancel_discount(gone, reason='y', user=h['user'])
        apply_discount(h['folio'], discount_type='PERCENT', value=Decimal('10'), reason='Regular guest', user=h['user'])
        doc, text = self.both(h)
        assert (Decimal(doc['charges_total']), Decimal(doc['discount_total']), Decimal(doc['subtotal'])) == (
            150000, -15000, 135000)
        assert sum(Decimal(x['amount']) for x in doc['lines']) == 135000
        assert sum(x['discount'] for x in doc['lines']) == 2       # room and food; the cancelled one is not printed
        assert [(t['name'], Decimal(t['amount'])) for t in doc['taxes']] == [('VAT', 24300), ('Tourism levy', 1800)]
        assert 'Discount' in text and '-TZS 15,000' in text and 'Regular guest' not in text

    def test_a_closed_bill_keeps_its_rate(self, h):
        self.pay(h, '51.60')
        assert Folio.objects.get(pk=h['folio'].pk).closed_at is None
        BillingService.close_folio(Folio.objects.get(pk=h['folio'].pk))
        c = client_for(h['hotel'], 'c@mod.test')[0]
        before = doc_of(h, c)
        assert Decimal(before['balance']) == 0 and before['second']['total'] == '71.60'
        set_rate(h['hotel'], second_currency='USD', unit_currency='USD', rate=Decimal('2600'))
        assert doc_of(h, c)['second'] == before['second']


@pytest.mark.django_db
def test_lines_the_pms_writes_itself_are_in_the_language_of_the_bill():
    h = make_bill('OWN')
    add_charge = {'folio': h['folio'], 'charge_code': h['room_code'], 'unit_price': Decimal('100')}
    FolioCharge.objects.create(description='Room rate for 2026-12-05 - Room 306', **add_charge)
    FolioCharge.objects.create(description='No-show penalty for OWN-1', **add_charge)
    FolioCharge.objects.create(description='POS Order #12 - Garden Bar', **add_charge)
    night = FolioCharge.objects.create(description='Room rate for 2026-12-06 - Room 306', **add_charge)
    FolioCharge.objects.create(description='Voided: Room rate for 2026-12-06 - Room 306', void_of=night, **add_charge)
    FolioCharge.objects.create(description='Room rate agreed by phone', **add_charge)
    FolioCharge.objects.create(description='Guests 3 instead of 2: 2026-12-05 - Room 306', **add_charge)
    more = FolioCharge.objects.create(description='Guests 1 instead of 2: 2026-12-06 - Room 306', **add_charge)
    FolioCharge.objects.create(description=f'Voided: {more.description}', void_of=more, **add_charge)
    for kind, value, why in ((FolioDiscount.DiscountType.PERCENT, '2.5', 'kind'), (FolioDiscount.DiscountType.AMOUNT, '7', 'late')):
        apply_discount(h['folio'], discount_type=kind, value=Decimal(value), reason=why)
    client = client_for(h['hotel'], 'own@mod.test')[0]
    url = f"/api/v1/billing/folios/{h['folio'].pk}/export/"
    swahili, english = (pdf_text(client.get(url, {'lang': lang}).content) for lang in ('sw', 'en'))
    for text in ('Bei ya chumba kwa 2026-12-05 - Chumba 306', 'Adhabu ya kutofika, nafasi OWN-1', 'Oda ya POS #12 - Garden Bar',
                 'Imefutwa: Bei ya chumba kwa 2026-12-06 - Chumba 306', 'Room rate agreed by phone',
                 'Wageni 3 badala ya 2: 2026-12-05 - Chumba 306', 'Imefutwa: Wageni 1 badala ya 2: 2026-12-06 - Chumba 306',
                 'Punguzo la chumba (2.5%)'):
        assert text in swahili, swahili
    assert swahili.count('Punguzo la chumba') == 2 and 'Discount on' not in swahili and 'Guests' not in swahili
    for text in ('Guests 3 instead of 2: 2026-12-05 - Room 306', 'Discount on room (2.5%)', 'Room rate for 2026-12-05 - Room 306', 'No-show penalty for OWN-1', 'Voided: Room rate for 2026-12-06 - Room 306'):
        assert text in english, english
