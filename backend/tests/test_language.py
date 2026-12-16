"""
Language of the apps: the user's own choice on /auth/me, the Swahili bill, and the labels
the server sends (choices, role names) are in the apps' Swahili dictionaries.
"""
import ast
import json
import re
from pathlib import Path

import pytest

from apps.accounts.models import User
from apps.billing.invoice_sw import TEXTS
from apps.billing.models import ChargeCode, Folio, FolioDiscount, Invoice, Payment
from apps.guests.models import Guest, GuestPreference
from apps.housekeeping.models import HousekeepingTask, LinenInventory, StockMovement
from apps.maintenance.models import MaintenanceRequest
from apps.notifications.models import Notification
from apps.pos.models import Outlet, POSOrder
from apps.properties.models import Property
from apps.rates.models import RatePlan
from apps.reports.models import NightAudit
from apps.reservations.models import Reservation
from apps.rooms.models import Room
from tests.test_fixes_billing_frontdesk_pos import client_for
from tests.test_invoice_document import make_bill, pdf_text

REPO = Path(__file__).resolve().parents[2]
WEB = json.loads((REPO / 'web/src/lib/sw.json').read_text(encoding='utf-8'))
MOBILE = json.loads((REPO / 'mobile/src/sw.json').read_text(encoding='utf-8'))
ME = '/api/v1/auth/me/'

pytestmark = pytest.mark.django_db


def test_user_chooses_his_language():
    h = make_bill('LG1')
    client, user = client_for(h['hotel'], 'lang@sw.test')
    assert client.get(ME).data['language'] == ''   # never chosen: the app keeps its own
    assert client.patch(ME, {'language': 'sw'}, format='json').data['language'] == 'sw'
    user.refresh_from_db()
    assert user.language == 'sw'
    assert client.get(ME).data['language'] == 'sw'


def test_unknown_language_is_refused():
    h = make_bill('LG2')
    client, user = client_for(h['hotel'], 'lang2@sw.test')
    assert client.patch(ME, {'language': 'fr'}, format='json').status_code == 400
    user.refresh_from_db()
    assert user.language == ''


def test_sign_in_sends_the_language():
    from rest_framework.test import APIClient
    h = make_bill('LG3')
    _, user = client_for(h['hotel'], 'lang3@sw.test')
    user.set_password('Strong-pass-9')
    user.language = 'sw'
    user.save()
    resp = APIClient().post('/api/v1/auth/login/', {'email': user.email, 'password': 'Strong-pass-9'}, format='json')
    assert resp.status_code == 200 and resp.data['user']['language'] == 'sw'


def test_bill_pdf_in_swahili():
    h = make_bill('LG4')
    client = client_for(h['hotel'], 'lang4@sw.test')[0]
    url = f"/api/v1/billing/folios/{h['folio'].pk}/export/"
    swahili = pdf_text(client.get(url, {'lang': 'sw'}).content)
    for text in ('BILI YA MGENI', 'Tarehe:', 'Kwa', 'Kuingia:', 'Jumla ndogo', 'VAT 18% kwa', 'Kiasi kinachodaiwa',
                 'Malipo', 'Fedha taslimu', 'Hii si risiti ya EFD.', 'Ukurasa 1'):
        assert text in swahili, text
    assert 'Subtotal' not in swahili and 'Balance due' not in swahili
    english = pdf_text(client.get(url).content)
    assert 'GUEST BILL' in english and 'This is not a fiscal receipt.' in english
    # only the words differ: the amounts are the same
    amounts = re.compile(r'TZS[\s\xa0]?[\d,.]+')
    assert sorted(amounts.findall(swahili)) == sorted(amounts.findall(english))


def test_bill_words_are_those_of_the_web_page():
    assert {k: WEB.get(k) for k in TEXTS} == TEXTS


def test_every_payment_method_and_status_is_in_the_swahili_bill():
    labels = [str(label) for c in (Payment.PaymentMethod, Payment.Status) for label in c.labels]
    assert [x for x in labels if x not in TEXTS and x != 'Completed'] == []


def code_text(code):
    """Like tCode() of the apps: IN_PROGRESS -> In Progress."""
    return re.sub(r'\b(?:(?:hvac|vip|pos|sms|ota)\b|[a-z])', lambda m: m.group(0).upper(),
                  code.lower().replace('_', ' '))


@pytest.mark.parametrize('choices', [
    HousekeepingTask.TaskType, HousekeepingTask.Priority, HousekeepingTask.Status, LinenInventory.LinenType,
    StockMovement.MovementType, MaintenanceRequest.RequestType, MaintenanceRequest.Priority, MaintenanceRequest.Status,
    Guest.Gender, GuestPreference.PreferenceCategory, Room.RoomStatus, Room.FrontOfficeStatus, User.Role,
    Property.PropertyType, Notification.Priority, Folio.Status, ChargeCode.ChargeCategory, FolioDiscount.DiscountType,
    Payment.PaymentMethod, Payment.Status, Invoice.Status, Reservation.Status, Reservation.Source, Outlet.OutletType,
    POSOrder.Status, RatePlan.RateType, NightAudit.Status,
], ids=lambda c: c.__qualname__)
def test_labels_of_the_server_have_a_swahili_text(choices):
    for name, dictionary in (('web', WEB), ('mobile', MOBILE)):
        missing = [str(label) for label in choices.labels if str(label) not in dictionary]
        missing += [c for c in choices.values if len(c) > 3 and code_text(c) not in dictionary]
        assert missing == [], name


def test_permission_catalogue_and_log_actions_have_a_swahili_text():
    from api.permission_registry import MODULES, PERMISSIONS
    from apps.accounts.models import ActivityLog
    texts = [x for pair in MODULES.values() for x in pair] + [x for _, *pair in PERMISSIONS for x in pair]
    texts += [str(label) for _, label in ActivityLog._meta.get_field('action').choices]
    assert [x for x in texts if x not in WEB] == []


def english(node):
    """The text of a literal, {} for each value put into an f-string; None for anything else."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return ''.join(v.value if isinstance(v, ast.Constant) else '{}' for v in node.values)
    return None


@pytest.mark.parametrize('path', [
    'apps/billing/payments.py', 'apps/billing/adjustments.py', 'apps/billing/company_accounts.py',
    'apps/billing/loyalty.py', 'apps/billing/services.py', 'apps/frontdesk/services.py', 'apps/frontdesk/walkin.py',
    'api/v1/frontdesk/checkout.py', 'api/v1/frontdesk/views.py', 'api/v1/guests/guests_views.py',
    'api/v1/billing/cashier_shift_views.py', 'api/v1/billing/company_views.py', 'api/v1/billing/exchange_views.py',
    'api/v1/pos/pos_views.py', 'apps/notifications/guest_email.py',
    'apps/reservations/bookings.py', 'apps/reservations/groups.py', 'apps/billing/booking_payments.py',
    'api/v1/reservations/booking_views.py',
])
def test_errors_of_money_and_front_desk_have_a_swahili_text(path):
    """What staff read when a payment, a check-in or an order is refused."""
    tree = ast.parse((REPO / 'backend' / path).read_text(encoding='utf-8'))
    texts = set()
    for node in ast.walk(tree):
        found = []
        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
            found = [x for x in node.exc.args[:2] if ' ' in (english(x) or '')][:1]   # (the code may come first)
        elif isinstance(node, ast.Dict):
            found = [v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and k.value == 'error']
        texts |= {english(x) for x in found} - {None}
    texts = {x for x in texts if ' ' in x and not x.startswith('{} can only pay')}   # that one: next test
    assert texts
    only_web = ('bookings.py', 'groups.py', 'booking_payments.py', 'booking_views.py')   # the phone does not call these
    for name, dictionary in (('web', WEB), ('mobile', MOBILE))[:1 if path.endswith(only_web) else 2]:
        known = {re.sub(r'\{\w+\}', '{}', k) for k in dictionary}
        assert sorted(texts - known) == [], name


def test_payroll_has_a_swahili_text():
    """Refusals, warnings of a payslip, lists and the fields named in an error (all shown in the web app)."""
    from api.v1.payroll import serializers as s
    from apps.payroll import reports
    from rest_framework.serializers import Serializer
    def pieces(node):
        text = english(node)
        if text is not None:   # sentences only (not a code, a field name, a separator or a pattern)
            return [text] if re.match(r'[A-Z{].* ', text) else []
        return [x for child in ast.iter_child_nodes(node) for x in pieces(child)]

    texts = {reports.NOT_OFFICIAL, 'No department'}
    for title, columns, *_ in [*reports.MONTHLY.values(), *reports.GROUPED.values()]:
        texts |= {title, *(label for _, label, _ in columns)}
    for path in ('apps/payroll/services.py', 'api/v1/payroll/views.py', 'api/v1/payroll/serializers.py'):
        found = set()
        for node in ast.walk(ast.parse((REPO / 'backend' / path).read_text(encoding='utf-8'))):
            name = getattr(getattr(node, 'func', None), 'attr', getattr(getattr(node, 'func', None), 'id', ''))
            if name in ('PayrollError', 'ValidationError', 'PermissionDenied', 'RegexValidator', '_warn', 'must_be_owner'):
                found |= {x for arg in node.args for x in pieces(arg)}
        assert len(found) > 5, path
        texts |= found
    texts |= {'TIN', 'NSSF number', 'HESLB number', 'bank account', 'mobile money number'}   # what is missing
    for cls in vars(s).values():
        if (isinstance(cls, type) and issubclass(cls, Serializer) and cls.__module__ == s.__name__
                and cls not in (s.RunSerializer, s.SlipSerializer, s.EventSerializer)):   # (only sent, never typed)
            texts |= {name.replace('_', ' ') for name, field in cls().fields.items() if not field.read_only}
    known = {re.sub(r'\{\w+\}', '{}', k) for k in WEB}
    assert sorted({re.sub(r'\{\w+\}', '{}', x) for x in texts} - known) == []


def test_limits_of_company_and_points_have_a_swahili_text():
    for what in ('A company account', 'Loyalty points'):
        text = f'{what} can only pay what is owed on the folio ({{amount}}).'
        assert text in WEB and text in MOBILE


def test_staff_notifications_have_a_swahili_text():
    from apps.channels.models import SyncLog
    from apps.notifications import mailer
    from apps.notifications.events import KINDS
    from apps.notifications.models import EmailLog
    texts = [x for name, why, _, phone in KINDS.values() for x in (name, why)] + [mailer.NOT_SET_UP_TEXT]
    labels = [str(x) for c in (EmailLog.Kind, EmailLog.Status, SyncLog.Status, SyncLog.SyncType) for x in c.labels]
    assert [x for x in texts + labels if x not in WEB] == []
    assert [x for x in texts if x not in MOBILE] == []


def _texts_of(path, calls):
    """Every sentence a module gives to one of these calls, or puts under 'message' / 'reason' / 'text' / 'error'."""
    texts = set()
    for node in ast.walk(ast.parse((REPO / 'backend' / path).read_text(encoding='utf-8'))):
        found = []
        if isinstance(node, ast.Call):
            name = getattr(node.func, 'id', getattr(node.func, 'attr', ''))
            if name in calls:
                found = node.args[calls[name]:calls[name] + 1]
        elif isinstance(node, ast.Assign) and any(getattr(x, 'id', '').isupper() or getattr(x, 'id', '') == 'message'
                                                  for x in node.targets):
            found = [node.value]
        elif isinstance(node, ast.Dict):
            found = [v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and k.value == 'message']
        for x in found:
            for part in ((x.body, x.orelse) if isinstance(x, ast.IfExp) else (x,)):
                texts.add(english(part))
    return {x for x in texts if x and ' ' in x}


# What only the restaurant system reads: the answers to its signed calls (it translates them itself).
TO_THE_RESTAURANT = re.compile(
    r'^"(?!from)|^The charge must|must be a JSON|^This charge was cancelled|^This key|^The Idempotency-Key|^The hotel '
    r'(does not|never)|^This guest is not|^The guest has|^This amount|^This is more than|^The guest\'s hotel bill|^The restaurant uses')


def test_restaurant_connection_has_a_swahili_text():
    texts = _texts_of('apps/poslink/services.py', {'LinkRefused': 0, 'LinkError': 0, '_bad': 0, 'add': 1, 'append': 0})
    texts |= _texts_of('apps/poslink/client.py', {'LinkError': 0})
    texts |= _texts_of('api/v1/poslink/views.py', {'LinkRefused': 0})
    order = _texts_of('apps/poslink/order_copy.py', {})    # the web and the app
    assert len(order) == 4 and all(x in WEB and x in MOBILE for x in order)
    assert 'This restaurant order was not found.' in WEB and 'This restaurant order was not found.' in MOBILE
    assert all(x in MOBILE for x in _texts_of('apps/poslink/client.py', {'LinkError': 0}) if '{}' not in x)
    texts = {x for x in texts if not TO_THE_RESTAURANT.search(x)}
    assert len(texts) > 25
    known = {re.sub(r'\{\w+\}', '{}', k) for k in WEB}
    assert sorted(texts - known) == []
    assert [str(x) for x in Property.Plan.labels if str(x) not in WEB] == []
    from apps.billing.documents import RESTAURANT_RECEIPT
    from apps.poslink.services import NO_ANSWER, TAX_NOTE, WHY_RESTAURANT
    assert [x for x in WHY_RESTAURANT.values() if x not in WEB] == []
    for text in (NO_ANSWER, TAX_NOTE, *RESTAURANT_RECEIPT.values()):   # check-out and the bill: the app too
        assert text in WEB and text in MOBILE
