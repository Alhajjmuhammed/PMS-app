"""
Regression tests for auth / accounts security fixes:
login + MFA brute-force limits keyed on the real client IP, password reset
hardening, admin login rate limit, SMS MFA without a provider, profile email
re-auth, global role management, API docs exposure, settings loading, logout.
"""
import importlib
import logging
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest
from django.conf import settings
from django.contrib.auth.models import Group
from django.core import mail
from django.core.cache import cache
from django.test import Client, RequestFactory, override_settings
from django.urls import clear_url_caches
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.accounts.mfa_utils import EmailMFA, MFAManager, SMSMFA
from apps.accounts.models import User
from apps.properties.models import Property

BACKEND_DIR = Path(__file__).resolve().parent.parent
PASSWORD = 'Str0ng-Pass-123!'


@pytest.fixture(autouse=True)
def _clear_cache():
    # Rate-limit counters / codes live in the (shared locmem) cache
    cache.clear()
    # a limit counts per minute of the clock: a test that runs over the minute's end would start counting again
    with mock.patch('django_ratelimit.core.time', mock.Mock(time=lambda: 1_800_000_000)):
        yield
    cache.clear()


@pytest.fixture
def hotel():
    return Property.objects.create(name='Grand Plaza', code='GPH', total_rooms=5)


def mk(hotel, email, role='FRONT_DESK', **kw):
    return User.objects.create_user(email=email, password=PASSWORD, first_name='A',
                                    last_name='B', role=role, assigned_property=hotel, **kw)


def ip(addr):
    """Headers as set by nginx for a client at `addr` (REMOTE_ADDR stays 127.0.0.1)."""
    return {'HTTP_X_REAL_IP': addr, 'HTTP_X_FORWARDED_FOR': addr}


def login(client, email, password, addr='203.0.113.1'):
    return client.post('/api/v1/auth/login/', {'email': email, 'password': password},
                       format='json', **ip(addr))


# --------------------------------------------------------------------------
# 1. Real client IP + login / MFA limits
# --------------------------------------------------------------------------

class TestClientIP:
    def test_x_real_ip_used_from_trusted_proxy(self):
        from api.ratelimit import get_client_ip
        req = RequestFactory().get('/', REMOTE_ADDR='127.0.0.1', HTTP_X_REAL_IP='198.51.100.7')
        assert get_client_ip(req) == '198.51.100.7'

    def test_headers_ignored_from_untrusted_peer(self):
        from api.ratelimit import get_client_ip
        req = RequestFactory().get('/', REMOTE_ADDR='192.0.2.50', HTTP_X_REAL_IP='198.51.100.7',
                                   HTTP_X_FORWARDED_FOR='198.51.100.8')
        assert get_client_ip(req) == '192.0.2.50'

    def test_garbage_header_falls_back(self):
        from api.ratelimit import get_client_ip
        req = RequestFactory().get('/', REMOTE_ADDR='127.0.0.1', HTTP_X_REAL_IP='not-an-ip')
        assert get_client_ip(req) == '127.0.0.1'

    def test_ratelimit_ip_key_resolves_real_ip(self):
        from django_ratelimit.core import _get_ip
        req = RequestFactory().get('/', REMOTE_ADDR='127.0.0.1', HTTP_X_REAL_IP='198.51.100.9')
        assert _get_ip(req) == '198.51.100.9'


class TestLoginRateLimit:
    def test_ip_limit_is_per_client_not_global(self, hotel):
        c = APIClient()
        for i in range(10):
            # different emails so only the per-IP limit is in play
            assert login(c, f'nobody{i}@example.com', 'wrong', '203.0.113.1').status_code == 401
        resp = login(c, 'nobody-x@example.com', 'wrong', '203.0.113.1')
        assert resp.status_code == 429
        assert 'error' in resp.json()
        # Another client (different real IP) is unaffected
        assert login(c, 'nobody-y@example.com', 'wrong', '203.0.113.2').status_code == 401

    def test_per_email_limit_across_ips(self, hotel):
        mk(hotel, 'victim@example.com')
        c = APIClient()
        for i in range(5):
            assert login(c, 'victim@example.com', 'wrong', f'198.51.100.{i + 1}').status_code == 401
        resp = login(c, 'victim@example.com', PASSWORD, '198.51.100.99')
        assert resp.status_code == 429
        assert resp.json()['error']
        # other accounts are not affected
        mk(hotel, 'other@example.com')
        assert login(c, 'other@example.com', PASSWORD, '198.51.100.98').status_code == 200

    def test_successful_login_shape_unchanged(self, hotel):
        mk(hotel, 'ok@example.com')
        resp = login(APIClient(), 'ok@example.com', PASSWORD)
        assert resp.status_code == 200
        body = resp.json()
        assert body['token'] and body['user']['email'] == 'ok@example.com'


@pytest.fixture
def no_drf_mfa_throttle(monkeypatch):
    """Isolate the django-ratelimit / per-token logic from the DRF throttle."""
    from api.v1.auth import views
    monkeypatch.setattr(views.MFAVerifyView, 'throttle_classes', [])


class TestMFAVerifyLimits:
    def _mfa_login(self, hotel, client, addr='203.0.113.10'):
        user = mk(hotel, 'mfa@example.com', mfa_enabled=True, mfa_method='EMAIL')
        resp = login(client, user.email, PASSWORD, addr)
        assert resp.status_code == 200 and resp.json()['mfa_required'] is True
        return user, resp.json()['mfa_token']

    def test_ip_ratelimit_actually_blocks(self, hotel, no_drf_mfa_throttle):
        c = APIClient()
        for i in range(5):
            r = c.post('/api/v1/auth/mfa/verify/', {'mfa_token': f'bogus{i}', 'mfa_code': '000000'},
                       format='json', **ip('203.0.113.20'))
            assert r.status_code == 401
        r = c.post('/api/v1/auth/mfa/verify/', {'mfa_token': 'bogus', 'mfa_code': '000000'},
                   format='json', **ip('203.0.113.20'))
        assert r.status_code == 429
        assert 'error' in r.json()

    def test_token_invalidated_after_five_wrong_codes(self, hotel, no_drf_mfa_throttle):
        c = APIClient()
        user, mfa_token = self._mfa_login(hotel, c)
        code = cache.get(EmailMFA._get_cache_key(user.email))
        assert code
        wrong = '000000' if code != '000000' else '111111'
        for i in range(5):
            r = c.post('/api/v1/auth/mfa/verify/', {'mfa_token': mfa_token, 'mfa_code': wrong},
                       format='json', **ip(f'198.51.100.{i + 1}'))
            assert r.status_code == 401
            assert 'error' in r.json()
        # Even the right code no longer works: the MFA session is gone
        r = c.post('/api/v1/auth/mfa/verify/', {'mfa_token': mfa_token, 'mfa_code': code},
                   format='json', **ip('198.51.100.50'))
        assert r.status_code == 401
        assert 'token' not in r.json()

    def test_correct_code_still_logs_in(self, hotel, no_drf_mfa_throttle):
        c = APIClient()
        user, mfa_token = self._mfa_login(hotel, c)
        code = cache.get(EmailMFA._get_cache_key(user.email))
        r = c.post('/api/v1/auth/mfa/verify/', {'mfa_token': mfa_token, 'mfa_code': code},
                   format='json', **ip('203.0.113.10'))
        assert r.status_code == 200
        assert r.json()['token']


    @pytest.mark.parametrize('trouble', (OSError('no such host'), None))
    def test_a_code_that_could_not_be_sent_is_told(self, hotel, trouble):
        """The backup codes still work; the screens say so."""
        mk(hotel, 'mail@example.com', mfa_enabled=True, mfa_method='EMAIL', backup_codes=['ABCD1234'])
        c = APIClient()
        if trouble:
            with mock.patch('apps.accounts.mfa_utils.send_mail', side_effect=trouble):
                r = login(c, 'mail@example.com', PASSWORD)
        else:
            with override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST=''):
                r = login(c, 'mail@example.com', PASSWORD)
        assert r.status_code == 200 and r.json()['code_sent'] is False and 'has been sent' not in r.json()['message']
        r = c.post('/api/v1/auth/mfa/verify/', {'mfa_token': r.json()['mfa_token'], 'mfa_code': 'ABCD1234'}, format='json')
        assert r.status_code == 200


# --------------------------------------------------------------------------
# 2. Password reset
# --------------------------------------------------------------------------

RESET_REQ = '/api/v1/accounts/password-reset/request/'
RESET_CONFIRM = '/api/v1/accounts/password-reset/confirm/'


class TestPasswordReset:
    def test_code_invalidated_after_five_wrong_guesses(self, hotel):
        mk(hotel, 'reset@example.com')
        c = APIClient()
        c.post(RESET_REQ, {'email': 'reset@example.com'}, format='json', **ip('203.0.113.30'))
        code = cache.get('pwd_reset:reset@example.com')
        assert code
        wrong = '000000' if code != '000000' else '111111'
        for i in range(5):
            r = c.post(RESET_CONFIRM, {'email': 'reset@example.com', 'code': wrong,
                                       'new_password': 'N3w-Secret-Pass!'},
                       format='json', **ip(f'198.51.100.{i + 1}'))
            assert r.status_code == 400 and 'error' in r.json()
        r = c.post(RESET_CONFIRM, {'email': 'reset@example.com', 'code': code,
                                   'new_password': 'N3w-Secret-Pass!'},
                   format='json', **ip('198.51.100.60'))
        assert r.status_code == 400
        assert User.objects.get(email='reset@example.com').check_password(PASSWORD)

    def test_correct_code_resets_password(self, hotel):
        u = mk(hotel, 'reset2@example.com')
        Token.objects.create(user=u)
        c = APIClient()
        c.post(RESET_REQ, {'email': 'reset2@example.com'}, format='json')
        code = cache.get('pwd_reset:reset2@example.com')
        r = c.post(RESET_CONFIRM, {'email': 'reset2@example.com', 'code': code,
                                   'new_password': 'N3w-Secret-Pass!'}, format='json')
        assert r.status_code == 200
        u.refresh_from_db()
        assert u.check_password('N3w-Secret-Pass!')
        assert not Token.objects.filter(user=u).exists()

    def test_mails_per_email_capped_silently(self, hotel):
        mk(hotel, 'spam@example.com')
        c = APIClient()
        responses = [c.post(RESET_REQ, {'email': 'spam@example.com'}, format='json',
                            **ip(f'198.51.100.{i + 1}')) for i in range(5)]
        assert all(r.status_code == 200 for r in responses)
        assert len({r.json()['message'] for r in responses}) == 1
        assert len(mail.outbox) == 3

    def test_a_server_without_email_says_so(self, hotel):
        mk(hotel, 'known@example.com')
        with override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST=''):
            answers = [APIClient().post(RESET_REQ, {'email': e}, format='json') for e in ('known@example.com', 'x@example.com')]
        assert [a.status_code for a in answers] == [503, 503] and answers[0].json() == answers[1].json()
        assert answers[0].json()['code'] == 'EMAIL_NOT_SET_UP'
        assert cache.get('pwd_reset:known@example.com') is None

    @pytest.mark.parametrize('email', (5, ['a'], {'a': 1}, None, True))
    def test_odd_values_are_no_server_error(self, hotel, email):
        c = APIClient()
        for url in (RESET_REQ, RESET_CONFIRM):
            r = c.post(url, {'email': email, 'code': email, 'new_password': email}, format='json')
            assert r.status_code in (200, 400), r.content

    def test_same_response_for_unknown_email(self, hotel):
        mk(hotel, 'known@example.com')
        c = APIClient()
        known = c.post(RESET_REQ, {'email': 'known@example.com'}, format='json')
        unknown = c.post(RESET_REQ, {'email': 'unknown@example.com'}, format='json')
        assert known.status_code == unknown.status_code == 200
        assert known.json() == unknown.json()
        assert cache.get('pwd_reset:unknown@example.com') is None

    @override_settings(PASSWORD_RESET_EMAIL_ASYNC=True)
    def test_email_sent_off_request_path_for_both_cases(self, hotel):
        mk(hotel, 'known@example.com')
        c = APIClient()
        with mock.patch('api.v1.accounts.views.threading.Thread') as thread:
            c.post(RESET_REQ, {'email': 'known@example.com'}, format='json')
            c.post(RESET_REQ, {'email': 'unknown@example.com'}, format='json')
        assert thread.call_count == 2
        assert thread.return_value.start.call_count == 2
        recipients = [call.kwargs['args'][0] for call in thread.call_args_list]
        assert recipients == ['known@example.com', None]

    def test_ip_throttle_configured(self, hotel):
        from django.conf import settings
        assert 'sensitive' in settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']
        c = APIClient()
        for i in range(20):
            assert c.post(RESET_REQ, {'email': f'x{i}@example.com'}, format='json',
                          **ip('203.0.113.40')).status_code == 200
        assert c.post(RESET_REQ, {'email': 'y@example.com'}, format='json',
                      **ip('203.0.113.40')).status_code == 429
        # a different real client IP is not throttled
        assert c.post(RESET_REQ, {'email': 'z@example.com'}, format='json',
                      **ip('203.0.113.41')).status_code == 200


# --------------------------------------------------------------------------
# 3. Admin login rate limit / production auth classes
# --------------------------------------------------------------------------

class TestAdminLogin:
    def test_admin_login_rate_limited(self, hotel):
        c = Client()
        for _ in range(5):
            r = c.post('/admin/login/', {'username': 'root@example.com', 'password': 'nope'},
                       **ip('203.0.113.50'))
            assert r.status_code == 200  # form re-rendered with error
        r = c.post('/admin/login/', {'username': 'root@example.com', 'password': 'nope'},
                   **ip('203.0.113.50'))
        assert r.status_code == 403


def _import_fresh(modname, env):
    """Run `modname` import in a subprocess and return selected settings."""
    code = (
        'import json, importlib\n'
        f'm = importlib.import_module({modname!r})\n'
        'print(json.dumps({"auth": m.REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"],'
        ' "rates": m.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"],'
        ' "debug": getattr(m, "DEBUG", None),'
        ' "swagger_public": getattr(m, "SWAGGER_PUBLIC", None)}))\n'
    )
    full_env = {k: v for k, v in os.environ.items()
                if k not in ('DJANGO_ENV', 'DJANGO_SETTINGS_MODULE')}
    full_env.update(env)
    out = subprocess.run([sys.executable, '-c', code], cwd=BACKEND_DIR, env=full_env,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    import json
    return json.loads(out.stdout.strip().splitlines()[-1])


class TestProductionSettings:
    def test_production_api_is_token_only_and_docs_private(self):
        res = _import_fresh('config.settings.production',
                            {'DJANGO_SECRET_KEY': 'test-only-key', 'DJANGO_SETTINGS_MODULE': 'config.settings.production'})
        assert res['auth'] == ['api.authentication.ExpiringTokenAuthentication']
        assert res['swagger_public'] is False
        assert res['debug'] is False
        # a busy reception or bar makes 1,000 and more requests an hour
        assert int(res['rates']['user'].split('/')[0]) >= 3000


# --------------------------------------------------------------------------
# 4. SMS MFA without a provider
# --------------------------------------------------------------------------

class TestSMSMFA:
    def test_send_code_fails_and_never_logs_code(self, hotel, caplog):
        u = mk(hotel, 'sms@example.com', phone='+15550001')
        with caplog.at_level(logging.DEBUG):
            with mock.patch.object(SMSMFA, 'generate_sms_code', return_value='424242'):
                assert SMSMFA.send_code(u) is False
        assert '424242' not in caplog.text

    def test_setup_refuses_sms(self, hotel):
        u = mk(hotel, 'sms@example.com', phone='+15550001')
        c = APIClient()
        c.force_authenticate(u)
        r = c.post('/api/v1/accounts/mfa/setup/', {'method': 'SMS'}, format='json')
        assert r.status_code == 400 and 'error' in r.json()
        r = c.post('/api/v1/accounts/mfa/enable/', {'method': 'SMS', 'code': '123456'}, format='json')
        assert r.status_code == 400 and 'error' in r.json()
        u.refresh_from_db()
        assert u.mfa_enabled is False

    def test_existing_sms_user_falls_back_to_email(self, hotel, no_drf_mfa_throttle):
        u = mk(hotel, 'smsuser@example.com', phone='+15550001', mfa_enabled=True, mfa_method='SMS')
        c = APIClient()
        r = login(c, u.email, PASSWORD)
        assert r.status_code == 200
        body = r.json()
        assert body['mfa_required'] is True and body['mfa_method'] == 'EMAIL'
        assert len(mail.outbox) == 1 and mail.outbox[0].to == [u.email]
        code = cache.get(EmailMFA._get_cache_key(u.email))
        r = c.post('/api/v1/auth/mfa/verify/', {'mfa_token': body['mfa_token'], 'mfa_code': code},
                   format='json')
        assert r.status_code == 200 and r.json()['token']

    def test_shared_phone_does_not_500(self, hotel, no_drf_mfa_throttle):
        mk(hotel, 'a@example.com', phone='+15550009')
        u = mk(hotel, 'b@example.com', phone='+15550009', mfa_enabled=True, mfa_method='SMS')
        assert MFAManager.verify_sms_code('+15550009', '123456') is False
        with override_settings(TWILIO_ACCOUNT_SID='AC1', TWILIO_AUTH_TOKEN='t', TWILIO_PHONE_NUMBER='+1'):
            c = APIClient()
            r = login(c, u.email, PASSWORD)
            assert r.status_code == 200 and r.json()['mfa_method'] == 'SMS'
            r = c.post('/api/v1/auth/mfa/verify/', {'mfa_token': r.json()['mfa_token'],
                                                    'mfa_code': '123456'}, format='json')
            assert r.status_code == 401

    def test_sms_codes_are_per_user(self, hotel):
        a = mk(hotel, 'a@example.com', phone='+15550009')
        b = mk(hotel, 'b@example.com', phone='+15550009')
        cache.set(SMSMFA._get_cache_key(a), '555555', 600)
        assert SMSMFA.verify_code(b, '555555') is False
        assert SMSMFA.verify_code(a, '555555') is True


# --------------------------------------------------------------------------
# 5. Profile email change needs the current password
# --------------------------------------------------------------------------

class TestProfileEmail:
    def _client(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def test_email_change_without_password_rejected(self, hotel):
        u = mk(hotel, 'me@example.com')
        r = self._client(u).patch('/api/v1/auth/me/', {'email': 'evil@example.com'}, format='json')
        assert r.status_code == 400 and 'error' in r.json()
        u.refresh_from_db()
        assert u.email == 'me@example.com'

    def test_email_change_wrong_password_rejected(self, hotel):
        u = mk(hotel, 'me@example.com')
        r = self._client(u).put('/api/v1/auth/profile/', {'email': 'evil@example.com',
                                                          'current_password': 'nope'}, format='json')
        assert r.status_code == 400
        u.refresh_from_db()
        assert u.email == 'me@example.com'

    def test_email_change_with_password_ok(self, hotel):
        u = mk(hotel, 'me@example.com')
        r = self._client(u).patch('/api/v1/auth/me/', {'email': 'new@example.com',
                                                       'current_password': PASSWORD}, format='json')
        assert r.status_code == 200
        u.refresh_from_db()
        assert u.email == 'new@example.com'

    def test_other_fields_and_same_email_need_no_password(self, hotel):
        u = mk(hotel, 'me@example.com')
        r = self._client(u).patch('/api/v1/auth/me/', {'email': 'ME@example.com', 'first_name': 'Zed'},
                                  format='json')
        assert r.status_code == 200
        u.refresh_from_db()
        assert u.first_name == 'Zed'


# --------------------------------------------------------------------------
# 6. Global roles (Django Groups)
# --------------------------------------------------------------------------

class TestRoles:
    def test_manager_cannot_modify_roles(self, hotel):
        mgr = mk(hotel, 'mgr@example.com', 'MANAGER')
        g = Group.objects.create(name='Existing')
        c = APIClient()
        c.force_authenticate(mgr)
        # Dec 2026: Django groups are global -> system admin only (even reading)
        assert c.get('/api/v1/auth/roles/').status_code == 403
        assert c.post('/api/v1/auth/roles/', {'name': 'Evil'}, format='json').status_code == 403
        assert c.patch(f'/api/v1/auth/roles/{g.id}/', {'name': 'Renamed'}, format='json').status_code == 403
        assert c.delete(f'/api/v1/auth/roles/{g.id}/').status_code == 403
        assert Group.objects.filter(name='Existing').exists()
        assert not Group.objects.filter(name='Evil').exists()

    def test_admin_can_modify_roles(self, hotel):
        # Dec 2026: Django groups are global -> only the system admin changes them;
        # a hotel ADMIN (owner) manages his property's roles under /api/v1/permissions/.
        adm = mk(hotel, 'adm@example.com', 'ADMIN')
        c = APIClient()
        c.force_authenticate(adm)
        assert c.post('/api/v1/auth/roles/', {'name': 'Owner Try'}, format='json').status_code == 403
        root = User.objects.create_superuser(email='root-roles@example.com', password='x-pass-123')
        c.force_authenticate(root)
        r = c.post('/api/v1/auth/roles/', {'name': 'Night Audit'}, format='json')
        assert r.status_code == 201
        assert c.delete(f"/api/v1/auth/roles/{r.json()['id']}/").status_code == 204


# --------------------------------------------------------------------------
# 7. API docs exposure
# --------------------------------------------------------------------------

@pytest.fixture
def private_docs():
    import config.urls
    with override_settings(SWAGGER_PUBLIC=False):
        importlib.reload(config.urls)
        clear_url_caches()
        yield
    importlib.reload(config.urls)
    clear_url_caches()


class TestDocs:
    def test_docs_require_staff_when_not_public(self, hotel, private_docs):
        c = APIClient()
        assert c.get('/swagger/?format=openapi').status_code in (401, 403)
        assert c.get('/api/schema/?format=openapi').status_code in (401, 403)
        staff = mk(hotel, 'plain@example.com')
        c.force_authenticate(staff)
        assert c.get('/swagger/?format=openapi').status_code == 403

    def test_root_is_json_not_docs_redirect(self, private_docs):
        r = Client().get('/')
        assert r.status_code == 200
        assert r.json()['name'] == 'Hotel PMS API'

    def test_staff_can_read_docs(self, hotel, private_docs):
        root = User.objects.create_superuser(email='root@example.com', password=PASSWORD,
                                             first_name='R', last_name='T')
        c = Client()
        c.force_login(root)
        assert c.get('/swagger/?format=openapi').status_code == 200


# --------------------------------------------------------------------------
# 8. Token-aware ratelimit key
# --------------------------------------------------------------------------

class TestTokenUserKey:
    def test_resolves_token_user_before_drf_auth(self, hotel):
        from api.ratelimit import token_user_or_ip_key
        u = mk(hotel, 'k@example.com')
        t = Token.objects.create(user=u)
        rf = RequestFactory()
        req = rf.get('/', HTTP_AUTHORIZATION=f'Token {t.key}')
        assert token_user_or_ip_key('g', req) == f'user:{u.pk}'
        req = rf.get('/', HTTP_AUTHORIZATION='Token invalid', REMOTE_ADDR='127.0.0.1',
                     HTTP_X_REAL_IP='198.51.100.3')
        assert token_user_or_ip_key('g', req) == 'ip:198.51.100.3'

    def test_views_limit_each_token_user_separately(self, hotel):
        """Availability / reservation list / cancel used key='user', which ran before token
        auth: every app user shared one bucket (one busy user throttled every hotel)."""
        import inspect
        from api.v1.reservations import views as rv
        from api.v1.rooms import views as rmv
        for mod in (rv, rmv):
            assert "key='user'" not in inspect.getsource(mod)
        a = mk(hotel, 'ra@example.com', role='MANAGER')
        b = mk(hotel, 'rb@example.com', role='MANAGER')
        ca, cb = APIClient(), APIClient()
        ca.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=a).key}')
        cb.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=b).key}')
        codes = [ca.get('/api/v1/rooms/availability/').status_code for _ in range(101)]
        assert codes[-1] == 429 and 429 not in codes[:100]
        assert cb.get('/api/v1/rooms/availability/').status_code == 200


# --------------------------------------------------------------------------
# 9. Settings package honours .env / explicit module
# --------------------------------------------------------------------------

class TestSettingsSelection:
    def _run(self, env, dotenv_env=None):
        """Import config.settings in a subprocess; optionally fake .env contents."""
        fake = ''
        if dotenv_env:
            fake = (
                'import os, dotenv\n'
                f'_vals = {dotenv_env!r}\n'
                'def _fake(*a, **kw):\n'
                '    for k, v in _vals.items():\n'
                '        if kw.get("override") or k not in os.environ: os.environ[k] = v\n'
                '    return True\n'
                'dotenv.load_dotenv = _fake\n'
            )
        code = fake + (
            'import json, config.settings as s\n'
            'print(json.dumps({"has_debug": hasattr(s, "DEBUG"), "debug": getattr(s, "DEBUG", None)}))\n'
        )
        full_env = {k: v for k, v in os.environ.items()
                    if k not in ('DJANGO_ENV', 'DJANGO_SETTINGS_MODULE')}
        full_env.update(env)
        out = subprocess.run([sys.executable, '-c', code], cwd=BACKEND_DIR, env=full_env,
                             capture_output=True, text=True, timeout=60)
        assert out.returncode == 0, out.stderr
        import json
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_dotenv_django_env_is_honoured(self):
        res = self._run({'DJANGO_SETTINGS_MODULE': 'config.settings'},
                        dotenv_env={'DJANGO_ENV': 'production', 'DJANGO_SECRET_KEY': 'k'})
        assert res['debug'] is False

    def test_real_env_beats_dotenv(self):
        res = self._run({'DJANGO_SETTINGS_MODULE': 'config.settings', 'DJANGO_ENV': 'development'},
                        dotenv_env={'DJANGO_ENV': 'production', 'DJANGO_SECRET_KEY': 'k'})
        assert res['debug'] is True

    def test_explicit_submodule_not_overridden(self):
        res = self._run({'DJANGO_SETTINGS_MODULE': 'config.settings.testing'},
                        dotenv_env={'DJANGO_ENV': 'production'})
        # package must not import production (would fail without a secret key)
        assert res['has_debug'] is False


# --------------------------------------------------------------------------
# 10. Logout revokes the token
# --------------------------------------------------------------------------

class TestLogout:
    def test_logout_deletes_token(self, hotel):
        mk(hotel, 'bye@example.com')
        c = APIClient()
        token = login(c, 'bye@example.com', PASSWORD).json()['token']
        c.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        assert c.get('/api/v1/auth/me/').status_code == 200
        r = c.post('/api/v1/auth/logout/')
        assert r.status_code == 200
        assert not Token.objects.filter(key=token).exists()
        assert c.get('/api/v1/auth/me/').status_code == 401


# ---------------------------------------------------------------------------
# A password set by a manager
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestPasswordSetByAManager:
    def people(self, hotel):
        from tests.money_helpers import user_for
        boss, clerk = user_for(hotel, 'ADMIN'), user_for(hotel, 'FRONT_DESK')
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION='Token ' + Token.objects.create(user=clerk).key)
        m = APIClient()
        m.credentials(HTTP_AUTHORIZATION='Token ' + Token.objects.create(user=boss).key)
        return m, c, clerk

    def test_new_password_signs_the_old_devices_out(self, hotel):
        boss, stolen, clerk = self.people(hotel)
        url = f'/api/v1/auth/users/{clerk.pk}/'
        assert boss.patch(url, {'phone': '0700000001'}, format='json').status_code == 200
        assert stolen.get('/api/v1/auth/me/').status_code == 200     # any other change leaves them signed in
        r = boss.patch(url, {'password': 'N3w-Secret-Pass!'}, format='json')
        assert r.status_code == 200, r.data
        assert stolen.get('/api/v1/auth/me/').status_code == 401
        assert boss.get('/api/v1/auth/me/').status_code == 200

    def test_signing_in_does_not_sign_out(self, hotel):
        """Django saves the password again when its hash is of an older kind."""
        _boss, device, clerk = self.people(hotel)
        clerk.set_password(PASSWORD)
        clerk.save()
        key = Token.objects.create(user=clerk).key
        with override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher',
                                                 *settings.PASSWORD_HASHERS]):
            assert User.objects.get(pk=clerk.pk).check_password(PASSWORD)
        device.credentials(HTTP_AUTHORIZATION='Token ' + key)
        assert device.get('/api/v1/auth/me/').status_code == 200

    def test_weak_passwords_are_refused(self, hotel):
        boss, _c, clerk = self.people(hotel)
        new = {'email': 'weak@example.com', 'first_name': 'W', 'last_name': 'K', 'role': 'FRONT_DESK'}
        for weak in ('1', '12345678', 'password'):
            assert boss.post('/api/v1/auth/users/', {**new, 'password': weak}, format='json').status_code == 400, weak
            r = boss.patch(f'/api/v1/auth/users/{clerk.pk}/', {'password': weak}, format='json')
            assert r.status_code == 400 and 'password' in r.data, weak
        assert boss.post('/api/v1/auth/users/', {**new, 'password': 'N3w-Secret-Pass!'}, format='json').status_code == 201
