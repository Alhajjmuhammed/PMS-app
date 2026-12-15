"""
The guest's bill / invoice: hotel details, lines, tax split, totals, payments; PDF;
invoice numbers in sequence per property; property TIN / VRN.
"""
import re
import zlib
from base64 import a85decode
from datetime import date
from decimal import Decimal

from django.utils import timezone

from apps.billing.models import ChargeCode, Folio, FolioCharge, Invoice, InvoiceCounter, Payment
from apps.billing.services import next_invoice_number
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
    return re.sub(r'\\([()\\])', r'\1', ' '.join(out))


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
        for h in (a, b, a):
            c, _ = client_for(h['hotel'], f'm{len(numbers)}@nu.test')
            resp = c.post('/api/v1/billing/invoices/', {'folio': h['folio'].pk, 'bill_to_name': 'Ann'}, format='json')
            assert resp.status_code == 201, resp.data
            numbers.append(resp.data['invoice_number'])
        assert numbers == ['INV-NUA-000001', 'INV-NUB-000001', 'INV-NUA-000002']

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
