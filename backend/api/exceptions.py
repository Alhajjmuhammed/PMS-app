"""
DRF exception handler (Dec 2026): DRF's own handling, plus deleting something that other
records still need (on_delete=PROTECT / RESTRICT) is a 400 with a clear message instead
of a 500. A unique-constraint IntegrityError (a duplicate code the serializer did not
catch, or a race between two requests) is a 400 {detail, code: "duplicate"}. Text or a
number the database cannot hold is a 400 too.
"""
from django.db import DataError, IntegrityError
from django.db.models import ProtectedError, RestrictedError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler, set_rollback


def in_use_message(exc, what='This record'):
    objs = list(getattr(exc, 'protected_objects', None) or getattr(exc, 'restricted_objects', None) or [])[:50]
    kinds = sorted({str(type(o)._meta.verbose_name_plural) for o in objs})
    if kinds:
        return f'{what} cannot be deleted while it still has: {", ".join(kinds)}.'
    return f'{what} cannot be deleted because other records still use it.'


def is_unique_violation(exc):
    # sqlite: "UNIQUE constraint failed"; PostgreSQL: "duplicate key value violates unique constraint"
    cause = getattr(exc, '__cause__', None)
    if getattr(cause, 'pgcode', None) == '23505':
        return True
    text = str(exc).lower()
    return 'unique constraint' in text or 'duplicate key' in text or 'duplicate entry' in text


def is_unstorable(exc):
    """A NUL character, half a character, a number / text too long for its column, a date past the year 9999."""
    return isinstance(exc, (DataError, UnicodeEncodeError, OverflowError)) or isinstance(exc, ValueError) and 'NUL' in str(exc)


def exception_handler(exc, context):
    if isinstance(exc, IntegrityError) and is_unique_violation(exc):
        set_rollback()
        return Response({'detail': 'A record with these values already exists.', 'code': 'duplicate'},
                        status=status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, (ProtectedError, RestrictedError)):
        return Response({'detail': in_use_message(exc), 'code': 'in_use'}, status=status.HTTP_400_BAD_REQUEST)
    if is_unstorable(exc):
        set_rollback()
        return Response({'detail': 'A value that was sent is too large or has characters that cannot be stored.',
                         'code': 'invalid_value'}, status=status.HTTP_400_BAD_REQUEST)
    return drf_exception_handler(exc, context)
