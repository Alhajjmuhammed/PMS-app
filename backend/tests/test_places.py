"""
Where a hotel is (mainland, Zanzibar, another country): who chooses it, that nothing is
guessed, and that papers keep the names they were issued with.
"""
import pytest

from apps.billing.models import Invoice
from apps.properties.models import Property
from apps.properties.places import suggested_place
from tests.money_helpers import charge, client, make_folio, make_guest, make_hotel, user_for
from tests.test_invoice_document import pdf_text

pytestmark = pytest.mark.django_db
RECEIPT = {'receipt_number': '77', 'verification_code': 'AB12', 'receipt_date': '2026-12-01', 'receipt_time': '10:30'}


def url(hotel):
    return f'/api/v1/properties/{hotel.pk}/'


@pytest.mark.parametrize('address, wanted', [
    ({'country': 'Tanzania', 'city': 'Arusha'}, 'MAINLAND'),
    ({'country': 'United Republic of Tanzania', 'city': 'Dar es Salaam'}, 'MAINLAND'),
    ({'country': 'TZ', 'city': 'Nungwi'}, 'ZANZIBAR'),
    ({'country': 'Tanzania', 'state': 'Zanzibar Urban'}, 'ZANZIBAR'),
    ({'country': 'Zanzibar'}, 'ZANZIBAR'),
    ({'country': 'Tanzania', 'address': 'Wete, Pemba'}, 'ZANZIBAR'),
    ({'country': 'Kenya', 'city': 'Mombasa'}, 'OTHER'),
    ({'city': 'Arusha'}, ''),
])
def test_the_address_only_suggests(address, wanted):
    h = make_hotel()['hotel']
    Property.objects.filter(pk=h.pk).update(**address)
    h.refresh_from_db()
    assert suggested_place(h) == wanted
    seen = client(user_for(h, 'ADMIN')).get(url(h)).data
    assert (seen['location'], seen['location_suggestion']) == ('', wanted)


def test_only_the_owner_or_the_system_admin_chooses():
    h = make_hotel()['hotel']
    manager, owner = client(user_for(h, 'MANAGER')), client(user_for(h, 'ADMIN'))
    refused = manager.patch(url(h), {'location': 'ZANZIBAR'}, format='json')
    assert refused.status_code == 403 and 'owner' in refused.data['detail']
    assert owner.patch(url(h), {'location': 'MARS'}, format='json').status_code == 400
    saved = owner.patch(url(h), {'location': 'ZANZIBAR', 'zra_number': 'Z-1'}, format='json')
    assert (saved.data['location'], saved.data['location_suggestion'], saved.data['zra_number']) == ('ZANZIBAR', '', 'Z-1')
    # the manager saves his form with the place in it unchanged; nobody takes the choice back
    assert manager.patch(url(h), {'location': 'ZANZIBAR', 'phone': '1'}, format='json').status_code == 200
    assert owner.patch(url(h), {'location': ''}, format='json').status_code == 400
    h.refresh_from_db()
    assert client(user_for(h)).get('/api/v1/auth/me/').data['assigned_property']['location'] == 'ZANZIBAR'


def test_a_system_admin_without_a_hotel_learns_which_places_there_are():
    a, b = make_hotel('A1')['hotel'], make_hotel('B1')['hotel']
    Property.objects.filter(pk=b.pk).update(location='ZANZIBAR')
    admin = user_for(a, 'ADMIN')
    admin.is_superuser, admin.assigned_property = True, None
    admin.save()
    assert client(admin).get('/api/v1/auth/me/').data['locations'] == ['', 'ZANZIBAR']
    assert 'locations' not in client(user_for(a)).get('/api/v1/auth/me/').data


def bill(place, code='HT'):
    h = make_hotel(code)
    Property.objects.filter(pk=h['hotel'].pk).update(location=place, tax_id='111', vrn='222', zra_number='Z333')
    h['hotel'].refresh_from_db()
    h['guest'].refresh_from_db()
    h['folio'] = make_folio(h, 1000)
    h['api'] = client(user_for(h['hotel'], 'ADMIN'))
    return h


def texts(h, what='folios', pk=None, lang='en'):
    pk = pk or h['folio'].pk
    doc = h['api'].get(f'/api/v1/billing/{what}/{pk}/document/').data
    pdf = h['api'].get(f'/api/v1/billing/{what}/{pk}/export/', {'lang': lang}) if what == 'folios' else None
    return doc, pdf_text(pdf.content) if pdf else ''


@pytest.mark.parametrize('place, has, has_not', [
    ('', ['TIN:', 'VRN:', 'This is not a fiscal receipt.'], ['ZRA', 'Z333']),
    ('MAINLAND', ['TIN:', 'VRN:', 'This is not a fiscal receipt.'], ['ZRA', 'Z333']),
    ('ZANZIBAR', ['TIN:', 'VRN:', 'ZRA no.:', 'Z333', 'This is not a ZRA (VFMS) fiscal receipt.'], ['TRA', 'EFD']),
    ('OTHER', ['Tax number:', 'VAT number:', 'This document is not a fiscal receipt.'], ['TIN:', 'VRN:', 'TRA', 'ZRA']),
])
def test_names_on_a_bill(place, has, has_not):
    _doc, pdf = texts(bill(place))
    assert [x for x in has if not all(w in pdf for w in x.split())] == []
    assert [x for x in has_not if x in pdf] == []


def test_the_receipt_is_named_by_whom_it_was_issued_for():
    h = bill('ZANZIBAR')
    made = h['api'].post(f"/api/v1/billing/folios/{h['folio'].pk}/fiscal-receipts/", RECEIPT, format='json')
    assert made.status_code == 201 and made.data['place'] == 'ZANZIBAR'
    doc, pdf = texts(h)
    assert doc['fiscal_receipts'][0]['label'] == 'ZRA (VFMS) receipt no.:' and doc['not_fiscal'] == ''
    assert 'TRA' not in pdf.replace('ZRA', '')
    assert 'Namba ya risiti ya ZRA (VFMS):'.split()[0] in texts(h, lang='sw')[1]
    # the hotel's setting was wrong and is put right: the receipt keeps its name
    Property.objects.filter(pk=h['hotel'].pk).update(location='MAINLAND')
    assert texts(h)[0]['fiscal_receipts'][0]['label'] == 'ZRA (VFMS) receipt no.:'


def test_an_invoice_keeps_its_names_and_amounts_when_the_place_changes():
    h = bill('')
    made = h['api'].post('/api/v1/billing/invoices/', {'folio': h['folio'].pk, 'bill_to_name': 'Ann'}, format='json').data
    before, _ = texts(h, 'invoices', made['id'])
    assert h['api'].patch(url(h['hotel']), {'location': 'OTHER'}, format='json').status_code == 200
    after, _ = texts(h, 'invoices', made['id'])
    assert after == before and after['labels'] == {'tin': 'TIN:', 'vrn': 'VRN:'}
    # a new one has the new names
    other = make_folio(h, 500, guest=make_guest(Property.objects.get(pk=h['hotel'].pk)))
    Invoice.objects.create(invoice_number='N-1', folio=other)
    assert texts(h, 'folios', other.pk)[0]['labels'] == {'tin': 'Tax number:', 'vrn': 'VAT number:'}
    assert charge(other, 100).tax_amount == 0


def test_the_words_are_those_of_the_apps_and_have_a_swahili_text():
    """web/src/lib/places.json names the same things on the screens; every word has a Swahili one."""
    import ast

    from apps.payroll import reports
    from apps.payroll.defaults import CERTAINTY
    from apps.properties.places import _WORDS
    from tests.test_language import MOBILE, REPO, WEB
    import json
    screens = json.loads((REPO / 'web/src/lib/places.json').read_text(encoding='utf-8'))
    for place, words in _WORDS.items():
        assert {k: screens[place].get(k) for k in words} == words
    texts = {x for words in screens.values() for x in words.values()} | set(reports.PAID_TO.values())
    texts |= {x for rows in CERTAINTY.values() for what, _level, why in rows for x in (what, why)}
    texts |= {'Suggested rates, Zanzibar', 'Suggested rates, Tanzania mainland'}
    assert sorted(texts - set(WEB)) == []
    # what the phone shows comes with the bill and the payslip
    on_paper = {x for words in _WORDS.values() for key, x in words.items() if key.endswith((':', '.')) and 'no.' != key[-3:]}
    assert sorted(on_paper - set(MOBILE)) == []
