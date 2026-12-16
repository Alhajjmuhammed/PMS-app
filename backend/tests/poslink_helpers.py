"""A hotel that is connected with the fake restaurant POS, shared by the test_poslink_*.py files."""
import pytest
from django.test import Client

from apps.accounts.models import User
from apps.core.business_date import property_today
from apps.frontdesk.services import check_in_guest
from apps.poslink.models import LinkSettings, PosLink, RoomCharge

from .fake_pos import FakePos
from .money_helpers import client, make_guest, make_hotel, make_res, user_for

PUBLIC = 'http://127.0.0.1'
STAFF = '/api/v1/restaurant-link/'


@pytest.fixture
def link_on(settings):
    settings.EASYFIX_LINK_ALLOW_LOCAL = True
    settings.EASYFIX_LINK_PUBLIC_URL = PUBLIC
    from django.core.cache import cache
    cache.clear()


def through_django(method, path, headers, body):
    """The fake POS's calls into the PMS, without a server."""
    extra = {f"HTTP_{k.upper().replace('-', '_')}": v for k, v in headers.items() if k != 'Content-Type'}
    answer = Client(raise_request_exception=False).generic(
        method, path, body, content_type='application/json', **extra)
    return answer.status_code, answer.content


def system_admin(email='root@example.com'):
    return User.objects.filter(email=email).first() or User.objects.create_superuser(email=email, password='x-pass-123')


def admin_client(hotel):
    c = client(system_admin())
    c.credentials(HTTP_X_PROPERTY_ID=str(hotel.pk))
    return c


def new_code(hotel, link=None):
    answer = admin_client(hotel).post(f'{STAFF}links/{link.pk}/code/' if link else f'{STAFF}links/', {}, format='json')
    assert answer.status_code == 201, answer.data
    return answer.data['code']


class Connected:
    """``with Connected() as c``: c.pos is connected, charges are switched on, c.res is in house in room 101."""

    def __init__(self, code='HTL', currency='TZS', pos_currency=None, enabled=True, **hotel):
        self.h = make_hotel(code, **hotel)
        self.hotel = self.h['hotel']
        self.hotel.currency = currency
        self.hotel.plan = 'all_in_one'
        self.hotel.disabled_modules = ['pos']
        self.hotel.save()
        if pos_currency and pos_currency != currency:
            from apps.billing.exchange import set_rate
            set_rate(self.hotel, second_currency=pos_currency, unit_currency='USD', rate=2500)
        self.pos = FakePos(through_django, currency=pos_currency or currency)
        self.enabled = enabled

    def __enter__(self):
        self.pos.__enter__()
        status, answer = self.pos.connect(new_code(self.hotel))
        assert status == 200, answer
        self.link = PosLink.objects.get(property=self.hotel)
        self.settings = LinkSettings.objects.create(property=self.hotel, enabled=self.enabled)
        self.manager = user_for(self.hotel)
        self.desk = client(self.manager)
        self.res, self.check_in, self.folio = self.guest_in(0)
        return self

    def __exit__(self, *exc):
        self.pos.__exit__(*exc)

    def guest_in(self, room, rate=0):
        res = make_res(self.h, rooms=(room,), guest=make_guest(self.hotel), rate=rate)
        check_in, folio = check_in_guest(res.pk, self.h['rooms'][room].pk, self.manager)
        folio.refresh_from_db()
        return res, check_in, folio

    def stay(self, number='101'):
        status, answer = self.pos.rooms(number)
        assert status == 200 and answer['stays'], answer
        return answer['stays'][0]

    def balance(self, folio=None):
        folio = folio or self.folio
        folio.refresh_from_db()
        return folio.balance

    def lines(self, folio=None):
        return list((folio or self.folio).charges.filter(charge_code__code='POS-REST').order_by('pk'))

    def posted(self):
        return RoomCharge.objects.filter(link=self.link, state='posted').count()

    @property
    def today(self):
        return property_today(self.hotel)
