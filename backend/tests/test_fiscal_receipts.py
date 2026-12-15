"""
TRA fiscal receipts recorded by hand on folios: who may record / correct, history,
printed on the invoice, and paid folios without one.
"""
from datetime import datetime, timedelta
from datetime import timezone as dt_tz
from decimal import Decimal

import pytest

from apps.accounts.models import ActivityLog
from apps.billing.models import FiscalReceipt, FiscalReceiptChange, Folio, Payment
from apps.core.business_date import property_today
from apps.properties.models import Property
from tests.test_fixes_billing_frontdesk_pos import client_for
from tests.test_invoice_document import doc_of, make_bill, pdf_text

GOOD = {'receipt_number': '12345', 'verification_code': 'abc99x12345', 'receipt_date': '2026-12-01',
        'receipt_time': '10:30', 'verification_url': 'https://verify.example.test/ABC99X12345'}
MISSING = '/api/v1/billing/fiscal-receipts/missing/'


def url(h):
    return f"/api/v1/billing/folios/{h['folio'].pk}/fiscal-receipts/"


def one(pk, remove=False):
    return f'/api/v1/billing/fiscal-receipts/{pk}/' + ('remove/' if remove else '')


def record(h, c, **over):
    resp = c.post(url(h), {**GOOD, **over}, format='json')
    assert resp.status_code == 201, resp.data
    return resp.data


class TestRecord:
    def test_recorded_with_who_and_history(self):
        h = make_bill('FRA')
        c, user = client_for(h['hotel'], 'desk@fra.test', 'FRONT_DESK')
        data = record(h, c)
        assert data['verification_code'] == 'ABC99X12345'     # codes are printed in capitals
        receipt = FiscalReceipt.objects.get()
        assert (receipt.recorded_by, receipt.property, receipt.folio) == (user, h['hotel'], h['folio'])
        assert [(x['action'], x['by_name']) for x in data['changes']] == [('Recorded', 'A B')]
        assert ActivityLog.objects.filter(property=h['hotel'], model_name='FiscalReceipt', user=user).count() == 1

    @pytest.mark.parametrize('over', [
        {'receipt_number': ''}, {'receipt_number': '<b>1</b>'}, {'verification_code': ''}, {'verification_code': 'x' * 51},
        {'receipt_date': ''}, {'receipt_date': '2026-13-01'}, {'receipt_time': ''}, {'receipt_time': '25:00'},
        {'verification_url': 'http://verify.example.test/A'}, {'verification_url': 'javascript:alert(1)'},
        {'verification_url': 'https://'}, {'verification_url': 'https://tra.go.tz@evil.test/'},
        {'verification_url': 'verify.example.test'},
    ])
    def test_bad_details_are_refused(self, over):
        h = make_bill('FRB')
        c, _ = client_for(h['hotel'], 'm@frb.test')
        resp = c.post(url(h), {**GOOD, **over}, format='json')
        assert resp.status_code == 400 and list(resp.data) == list(over)
        assert not FiscalReceipt.objects.exists() and not FiscalReceiptChange.objects.exists()

    def test_date_in_the_future_is_refused(self):
        h = make_bill('FRC')
        c, _ = client_for(h['hotel'], 'm@frc.test')
        day = property_today(h['hotel']) + timedelta(days=2)
        assert c.post(url(h), {**GOOD, 'receipt_date': day.isoformat()}, format='json').status_code == 400

    def test_link_is_optional_and_a_folio_may_have_two_receipts(self):
        h = make_bill('FRD')
        c, _ = client_for(h['hotel'], 'm@frd.test')
        record(h, c, verification_url='')
        record(h, c, receipt_number='12346', verification_code='B2')
        assert len(c.get(url(h)).data) == 2

    def test_same_receipt_twice_in_a_property(self):
        a, b = make_bill('FRE'), make_bill('FRF')
        c, _ = client_for(a['hotel'], 'm@fre.test')
        record(a, c)
        resp = c.post(url(a), GOOD, format='json')
        assert resp.status_code == 400 and 'F-FRE' in resp.data['error']
        assert FiscalReceiptChange.objects.count() == 1
        # another hotel has its own machine: no clash, and nothing about the first hotel is told
        record(b, client_for(b['hotel'], 'm@frf.test')[0])

    def test_client_cannot_choose_folio_or_property(self):
        a, b = make_bill('FRG'), make_bill('FRH')
        c, _ = client_for(a['hotel'], 'm@frg.test')
        data = record(a, c, folio=b['folio'].pk, property=b['hotel'].pk, is_removed=True)
        receipt = FiscalReceipt.objects.get(pk=data['id'])
        assert (receipt.folio, receipt.property, receipt.is_removed) == (a['folio'], a['hotel'], False)


class TestCorrect:
    def setup_bill(self, code):
        h = make_bill(code)
        desk, _ = client_for(h['hotel'], f'desk@{code}.test', 'FRONT_DESK')
        boss, _ = client_for(h['hotel'], f'boss@{code}.test', 'MANAGER')
        return h, desk, boss, record(h, desk)['id']

    def test_manager_corrects_with_a_reason_and_the_old_values_stay(self):
        h, desk, boss, pk = self.setup_bill('FCA')
        assert boss.patch(one(pk), {'receipt_number': '999'}, format='json').status_code == 400      # no reason
        assert boss.patch(one(pk), {'receipt_number': '999', 'reason': ' '}, format='json').status_code == 400
        resp = boss.patch(one(pk), {'receipt_number': '54321', 'reason': 'Typed wrong'}, format='json')
        assert resp.status_code == 200 and resp.data['receipt_number'] == '54321'
        change = FiscalReceiptChange.objects.last()
        assert (change.action, change.reason) == ('CORRECTED', 'Typed wrong')
        assert (change.before['receipt_number'], change.after['receipt_number']) == ('12345', '54321')
        assert change.before['verification_code'] == 'ABC99X12345'
        # the same rules as for recording
        assert boss.patch(one(pk), {'verification_url': 'http://x.test', 'reason': 'r'}, format='json').status_code == 400
        # nothing changed: no history entry
        boss.patch(one(pk), {'receipt_number': '54321', 'reason': 'again'}, format='json')
        assert FiscalReceiptChange.objects.count() == 2

    def test_staff_cannot_correct_or_remove(self):
        h, desk, boss, pk = self.setup_bill('FCB')
        acc, _ = client_for(h['hotel'], 'acc@fcb.test', 'ACCOUNTANT')
        for c in (desk, acc):
            assert c.patch(one(pk), {'receipt_number': '1', 'reason': 'x'}, format='json').status_code == 403
            assert c.post(one(pk, True), {'reason': 'x'}, format='json').status_code == 403
        assert FiscalReceipt.objects.get().receipt_number == '12345'

    def test_cannot_become_a_receipt_that_exists(self):
        h, desk, boss, pk = self.setup_bill('FCC')
        record(h, desk, receipt_number='2', verification_code='B')
        resp = boss.patch(one(pk), {'receipt_number': '2', 'verification_code': 'B', 'reason': 'x'}, format='json')
        assert resp.status_code == 400 and resp.data['code'] == 'receipt_exists'
        assert FiscalReceipt.objects.get(pk=pk).receipt_number == '12345'

    def test_removed_receipt_is_kept_but_no_longer_used(self):
        h, desk, boss, pk = self.setup_bill('FCD')
        assert boss.post(one(pk, True), {}, format='json').status_code == 400
        assert boss.post(one(pk, True), {'reason': 'Wrong folio'}, format='json').status_code == 200
        assert doc_of(h, boss)['fiscal_receipts'] == []
        listed = boss.get(url(h)).data
        assert listed[0]['is_removed'] and listed[0]['changes'][-1]['reason'] == 'Wrong folio'
        assert boss.patch(one(pk), {'receipt_number': '1', 'reason': 'x'}, format='json').status_code == 404
        assert boss.post(one(pk, True), {'reason': 'x'}, format='json').status_code == 404
        record(h, desk)     # the same receipt can now be recorded where it belongs


def test_history_keeps_the_name_of_a_deleted_account():
    h = make_bill('FHA')
    c, user = client_for(h['hotel'], 'gone@fha.test', 'FRONT_DESK')
    record(h, c)
    user.delete()
    data = client_for(h['hotel'], 'm@fha.test')[0].get(url(h)).data
    assert data[0]['changes'][0]['by_name'] == 'A B'


class TestAccess:
    def test_other_property_sees_and_changes_nothing(self):
        a, b = make_bill('FXA'), make_bill('FXB')
        pk = record(a, client_for(a['hotel'], 'm@fxa.test')[0])['id']
        c, _ = client_for(b['hotel'], 'owner@fxb.test', 'ADMIN')
        assert c.get(url(a)).status_code == 404
        assert c.post(url(a), {**GOOD, 'receipt_number': '7'}, format='json').status_code == 404
        assert c.patch(one(pk), {'receipt_number': '7', 'reason': 'x'}, format='json').status_code == 404
        assert c.post(one(pk, True), {'reason': 'x'}, format='json').status_code == 404
        assert FiscalReceipt.objects.get().details()['receipt_number'] == '12345'

    def test_people_without_billing(self):
        h = make_bill('FXC')
        for role in ('HOUSEKEEPING', 'MAINTENANCE', 'POS_STAFF'):
            c, _ = client_for(h['hotel'], f'{role.lower()}@fxc.test', role)
            assert c.get(url(h)).status_code == 403
            assert c.post(url(h), GOOD, format='json').status_code == 403
            assert c.get(MISSING).status_code == 403

    def test_view_only_cannot_record(self):
        from apps.accounts.models import CustomRole
        h = make_bill('FXD')
        c, user = client_for(h['hotel'], 'v@fxd.test', 'FRONT_DESK')
        user.custom_role = CustomRole.objects.create(property=h['hotel'], name='Viewer', base_role='FRONT_DESK',
                                                     permissions=['billing.view'])
        user.save()
        assert c.get(url(h)).status_code == 200
        assert c.post(url(h), GOOD, format='json').status_code == 403


class TestInvoice:
    def test_says_it_is_not_a_fiscal_receipt_until_one_is_recorded(self):
        h = make_bill('FIA')
        c, _ = client_for(h['hotel'], 'm@fia.test')
        export = f"/api/v1/billing/folios/{h['folio'].pk}/export/"
        doc = doc_of(h, c)
        assert doc['not_fiscal'] == 'This is not a fiscal receipt.' and doc['fiscal_receipts'] == []
        assert 'not a fiscal receipt' in pdf_text(c.get(export).content)

        record(h, c)
        doc = doc_of(h, c)
        assert doc['not_fiscal'] == ''
        assert doc['fiscal_receipts'] == [{'number': '12345', 'code': 'ABC99X12345', 'date': '2026-12-01 10:30',
                                           'url': GOOD['verification_url']}]
        text = pdf_text(c.get(export).content)
        assert 'not a fiscal receipt' not in text
        assert 'TRA receipt no.' in text and '12345' in text and 'ABC99X12345' in text


class TestMissing:
    def pay(self, h, when, amount=None, **extra):
        h['folio'].refresh_from_db()
        Payment.objects.create(folio=h['folio'], payment_method='CASH', amount=amount or h['folio'].balance,
                               payment_date=when, **extra)

    def test_paid_folios_without_a_receipt(self):
        h, other = make_bill('FMA'), make_bill('FMB')
        Payment.objects.update(payment_date=datetime(2026, 11, 1, 9, tzinfo=dt_tz.utc))
        c, _ = client_for(h['hotel'], 'm@fma.test')
        december = {'start_date': '2026-12-01', 'end_date': '2026-12-31'}
        assert c.get(MISSING, december).data['results'] == []          # part paid only
        self.pay(h, datetime(2026, 12, 5, 9, tzinfo=dt_tz.utc))
        self.pay(other, datetime(2026, 12, 5, 9, tzinfo=dt_tz.utc))    # another hotel's
        data = c.get(MISSING, december).data
        assert [(f['folio_number'], f['paid_on']) for f in data['results']] == [('F-FMA', '2026-12-05')]
        assert data['count'] == 1 and Decimal(data['total_paid']) == 179000     # two payments, counted once
        assert c.get(MISSING, {'start_date': '2026-12-06', 'end_date': '2026-12-31'}).data['count'] == 0

        pk = record(h, c)['id']
        assert c.get(MISSING, december).data['count'] == 0
        c.post(one(pk, True), {'reason': 'Wrong folio'}, format='json')
        assert c.get(MISSING, december).data['count'] == 1

    def test_dates_are_the_hotels_dates(self):
        h = make_bill('FMC')
        Property.objects.filter(pk=h['hotel'].pk).update(timezone='Africa/Dar_es_Salaam')
        Payment.objects.update(payment_date=datetime(2026, 11, 1, tzinfo=dt_tz.utc))
        self.pay(h, datetime(2026, 12, 4, 22, 30, tzinfo=dt_tz.utc))    # 01:30 on the 5th in Dar es Salaam
        c, _ = client_for(Property.objects.get(pk=h['hotel'].pk), 'm@fmc.test')
        assert c.get(MISSING, {'start_date': '2026-12-04', 'end_date': '2026-12-04'}).data['count'] == 0
        rows = c.get(MISSING, {'start_date': '2026-12-05', 'end_date': '2026-12-05'}).data['results']
        assert rows[0]['paid_on'] == '2026-12-05'

    def test_bad_dates(self):
        h = make_bill('FMD')
        c, _ = client_for(h['hotel'], 'm@fmd.test')
        assert c.get(MISSING).status_code == 200
        assert c.get(MISSING, {'start_date': 'x'}).status_code == 400
        assert c.get(MISSING, {'start_date': '2026-12-02', 'end_date': '2026-12-01'}).status_code == 400

    def test_number_of_queries_does_not_grow(self, django_assert_max_num_queries):
        h = make_bill('FME')
        self.pay(h, datetime(2026, 12, 5, 9, tzinfo=dt_tz.utc))
        for i in range(15):
            folio = Folio.objects.create(folio_number=f'F-E{i}', guest=h['guest'])
            Payment.objects.create(folio=folio, payment_method='CASH', amount=10,
                                   payment_date=datetime(2026, 12, 5, 9, tzinfo=dt_tz.utc))
        c, _ = client_for(h['hotel'], 'm@fme.test')
        with django_assert_max_num_queries(12):
            assert c.get(MISSING, {'start_date': '2026-12-01', 'end_date': '2026-12-31'}).data['count'] == 16
