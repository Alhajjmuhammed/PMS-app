"""
Language of the apps: the user's own choice on /auth/me, the Swahili bill, and the labels
the server sends (choices, role names) are in the apps' Swahili dictionaries.
"""
import json
import re
from pathlib import Path

import pytest

from apps.accounts.models import User
from apps.billing.invoice_sw import TEXTS
from apps.billing.models import Folio, Payment
from apps.guests.models import Guest, GuestPreference
from apps.housekeeping.models import HousekeepingTask, LinenInventory, StockMovement
from apps.maintenance.models import MaintenanceRequest
from apps.notifications.models import Notification
from apps.properties.models import Property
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
    Property.PropertyType, Notification.Priority, Folio.Status,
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
