"""
`seed_demo --reset` wipes properties, reservations, folios, guests and users.
It must refuse to run outside DEBUG unless explicitly confirmed.
"""
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from apps.core.management.commands import seed_demo
from apps.properties.models import Property


class ResetReached(Exception):
    pass


@pytest.fixture
def hotel(db):
    return Property.objects.create(name='Live Hotel', code='LIVE')


@pytest.fixture
def reset_spy(monkeypatch):
    def fake_reset(self):
        raise ResetReached
    monkeypatch.setattr(seed_demo.Command, '_reset_data', fake_reset)


def test_reset_refused_when_not_debug(hotel, settings):
    settings.DEBUG = False
    with pytest.raises(CommandError, match='DEBUG is False'):
        call_command('seed_demo', reset=True)
    assert Property.objects.filter(pk=hotel.pk).exists()


def test_reset_with_flag_needs_terminal(hotel, settings, monkeypatch, reset_spy):
    settings.DEBUG = False
    monkeypatch.setattr('sys.stdin.isatty', lambda: False)
    with pytest.raises(CommandError, match='interactive'):
        call_command('seed_demo', reset=True, i_know_this_is_production=True)
    assert Property.objects.filter(pk=hotel.pk).exists()


def test_reset_with_flag_and_wrong_confirmation(hotel, settings, monkeypatch, reset_spy):
    settings.DEBUG = False
    monkeypatch.setattr('sys.stdin.isatty', lambda: True)
    monkeypatch.setattr('builtins.input', lambda prompt='': 'yes')
    with pytest.raises(CommandError, match='did not match'):
        call_command('seed_demo', reset=True, i_know_this_is_production=True)
    assert Property.objects.filter(pk=hotel.pk).exists()


def test_reset_with_flag_and_typed_db_name_proceeds(hotel, settings, monkeypatch, reset_spy):
    settings.DEBUG = False
    monkeypatch.setattr('sys.stdin.isatty', lambda: True)
    monkeypatch.setattr('builtins.input', lambda prompt='': str(connection.settings_dict['NAME']))
    with pytest.raises(ResetReached):
        call_command('seed_demo', reset=True, i_know_this_is_production=True)


def test_reset_allowed_in_debug(hotel, settings, reset_spy):
    settings.DEBUG = True
    with pytest.raises(ResetReached):
        call_command('seed_demo', reset=True)
