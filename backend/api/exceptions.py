"""
DRF exception handler (Dec 2026): DRF's own handling, plus deleting something that other
records still need (on_delete=PROTECT / RESTRICT) is a 400 with a clear message instead
of a 500.
"""
from django.db.models import ProtectedError, RestrictedError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


def in_use_message(exc, what='This record'):
    objs = list(getattr(exc, 'protected_objects', None) or getattr(exc, 'restricted_objects', None) or [])[:50]
    kinds = sorted({str(type(o)._meta.verbose_name_plural) for o in objs})
    if kinds:
        return f'{what} cannot be deleted while it still has: {", ".join(kinds)}.'
    return f'{what} cannot be deleted because other records still use it.'


def exception_handler(exc, context):
    if isinstance(exc, (ProtectedError, RestrictedError)):
        return Response({'detail': in_use_message(exc), 'code': 'in_use'}, status=status.HTTP_400_BAD_REQUEST)
    return drf_exception_handler(exc, context)
