"""
Amounts are shown in the property's own currency: one field decides
(Property.currency), new properties start with TZS, existing ones keep what they
have, and nothing writes a fixed "$" / "USD".
"""
import ast
import importlib
from decimal import Decimal
from pathlib import Path

import pytest

from apps.billing.models import ChargeCode, Folio, FolioCharge
from apps.billing.services import BillingService, InsufficientBalanceError
from apps.core.money import format_money, money, property_currency
from apps.properties.models import Property, SystemSetting
from tests.test_fixes_billing_frontdesk_pos import client_for, make_hotel

BACKEND = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize('amount,currency,shown', [
    (150000, 'TZS', 'TZS 150,000'),
    ('150000.00', 'tzs', 'TZS 150,000'),
    (Decimal('1234.50'), 'TZS', 'TZS 1,235'),
    (Decimal('0.44'), 'TZS', 'TZS 0.44'),      # still owed: not "TZS 0"
    (0, 'TZS', 'TZS 0'),
    (-5000, 'TZS', '-TZS 5,000'),
    (Decimal('1234.5'), 'USD', 'USD 1,234.50'),
    (10, 'EUR', 'EUR 10.00'),
    (10, '', '10.00'),
    (None, 'TZS', 'TZS 0'),
])
def test_format_money(amount, currency, shown):
    assert format_money(amount, currency) == shown


def test_new_property_starts_with_tzs():
    prop = Property.objects.create(name='New', code='NEW')
    assert prop.currency == 'TZS'
    assert money(1000, prop) == 'TZS 1,000'
    assert property_currency(None) == ''


def test_existing_property_keeps_its_currency():
    """The migration only changes the default for new rows: no data operation."""
    from django.db import migrations
    mig = importlib.import_module('apps.properties.migrations.0005_default_currency_tzs').Migration
    assert all(isinstance(op, migrations.AlterField) for op in mig.operations)
    old = Property.objects.create(name='Old', code='OLD', currency='USD')
    old.refresh_from_db()
    assert money(10, old) == 'USD 10.00'


def test_me_gives_the_currency_of_the_property_worked_on():
    h, other = make_hotel('CUA'), make_hotel('CUB')
    Property.objects.filter(pk=other['hotel'].pk).update(currency='USD')
    c, _ = client_for(h['hotel'], 'm@cua.test')
    assert c.get('/api/v1/auth/me/').data['assigned_property'] == {
        'id': h['hotel'].pk, 'name': 'Hotel CUA', 'currency': 'TZS', 'timezone': 'Africa/Dar_es_Salaam'}

    # a system admin sees the chosen property's currency, and none without a choice
    c, admin = client_for(None, 'root@cu.test', 'ADMIN')
    admin.is_superuser = True
    admin.save()
    assert c.get('/api/v1/auth/me/').data['assigned_property'] is None
    for prop, currency in ((other['hotel'], 'USD'), (h['hotel'], 'TZS')):
        me = c.get('/api/v1/auth/me/', HTTP_X_PROPERTY_ID=str(prop.pk)).data
        assert me['assigned_property']['currency'] == currency


class TestChangingTheCurrency:
    def test_on_the_property(self):
        h = make_hotel('CUC')
        url = f"/api/v1/properties/{h['hotel'].pk}/"
        c, _ = client_for(h['hotel'], 'm@cuc.test')
        assert c.patch(url, {'currency': 'usd', 'confirm_currency': 'USD'}, format='json').data['currency'] == 'USD'
        for bad in ('', 'TZ', '$$$', 'T1S', 'ŦŽŠ'):
            assert c.patch(url, {'currency': bad}, format='json').status_code == 400, bad
        h['hotel'].refresh_from_db()
        assert h['hotel'].currency == 'USD'
        desk, _ = client_for(h['hotel'], 'd@cuc.test', 'FRONT_DESK')
        assert desk.patch(url, {'currency': 'EUR'}, format='json').status_code == 403

    def test_property_settings_show_and_change_the_same_currency(self):
        h, other = make_hotel('CUD'), make_hotel('CUE')
        # an older copy that differs from the property is not shown
        SystemSetting.objects.create(property=h['hotel'], currency='GBP')
        c, _ = client_for(h['hotel'], 'm@cud.test')
        assert c.get('/api/v1/properties/settings/').data['currency'] == 'TZS'
        # saving something else leaves it alone
        assert c.post('/api/v1/properties/settings/', {'tax_rate': '1'}, format='json').data['currency'] == 'TZS'
        assert c.post('/api/v1/properties/settings/', {'currency': 'KES', 'confirm_currency': 'KES'}, format='json').data['currency'] == 'KES'
        h['hotel'].refresh_from_db()
        other['hotel'].refresh_from_db()
        assert (h['hotel'].currency, other['hotel'].currency) == ('KES', 'TZS')

    def test_stored_amounts_do_not_change(self):
        h = make_hotel('CUF')
        c, _ = client_for(h['hotel'], 'm@cuf.test')
        c.patch(f"/api/v1/properties/{h['hotel'].pk}/", {'currency': 'USD', 'confirm_currency': 'USD'},
                format='json')
        h['rt'].refresh_from_db()
        assert h['rt'].base_rate == 100


def test_messages_and_channels_use_the_property_currency():
    h = make_hotel('CUG')
    folio = Folio.objects.create(folio_number='F-CUG', guest=h['guest'], reservation=h['res'])
    code = ChargeCode.objects.create(code='CUG', name='Room', category='ROOM', is_taxable=False)
    FolioCharge.objects.create(folio=folio, charge_code=code, description='Night', unit_price=150000)
    folio.refresh_from_db()
    with pytest.raises(InsufficientBalanceError, match='outstanding balance TZS 150,000$'):
        BillingService.close_folio(folio)

    from datetime import date
    from apps.channels.models import Channel, PropertyChannel
    from apps.channels.payloads import rates_payload
    site = PropertyChannel.objects.create(
        property=h['hotel'], property_code='X',
        channel=Channel.objects.create(name='Site', code='CUG', channel_type='OTA'))
    assert rates_payload(site, date(2026, 12, 1), date(2026, 12, 1))['currency'] == 'TZS'


def test_folio_of_a_guest_without_booking_belongs_to_the_home_property():
    h = make_hotel('CUH')
    assert Folio.objects.create(folio_number='F-CUH', guest=h['guest']).hotel == h['hotel']


# ── guard ─────────────────────────────────────────────────────────────────────

def _fixed_currency(tree):
    """Lines with a text that names a fixed currency ("USD", or "$" before a value)."""
    hits = []
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
            and isinstance(n.body[0], ast.Expr)}
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            for text, value in zip(node.values, node.values[1:]):
                if isinstance(text, ast.Constant) and str(text.value).endswith('$') \
                        and isinstance(value, ast.FormattedValue):
                    hits.append(node.lineno)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            if node.value == 'USD' or '${:' in node.value or '$%' in node.value:
                hits.append(node.lineno)
    return hits


def test_guard_finds_a_fixed_currency():
    assert _fixed_currency(ast.parse('a = f"Balance ${x}"'))
    assert _fixed_currency(ast.parse('a = {"currency": "USD"}'))
    assert not _fixed_currency(ast.parse('a = f"{x} rooms"'))


def test_no_fixed_currency_in_the_backend():
    # demo data names its own currency on purpose
    allowed = {BACKEND / 'apps/core/management/commands/seed_demo.py'}
    hits = []
    for folder in ('api', 'apps'):
        for path in (BACKEND / folder).rglob('*.py'):
            if 'migrations' in path.parts or path in allowed:
                continue
            hits += [f'{path.relative_to(BACKEND)}:{n}' for n in _fixed_currency(ast.parse(path.read_text(encoding='utf-8-sig')))]
    assert hits == []
