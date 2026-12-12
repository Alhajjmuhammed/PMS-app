"""Bad availability / price requests answer a plain message, never Python's error text."""
import pytest
from api.v1.reservations.views import _input_error
from django.core.exceptions import ValidationError


def test_value_and_type_errors_get_plain_message():
    for e in (TypeError("fromisoformat: argument must be str"), ValueError("Invalid isoformat string: 'x'")):
        msg = _input_error(e)
        assert 'fromisoformat' not in msg and 'isoformat' not in msg
        assert 'YYYY-MM-DD' in msg


def test_validation_error_keeps_its_message():
    assert _input_error(ValidationError('No rooms available')) == 'No rooms available'
