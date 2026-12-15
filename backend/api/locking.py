"""Edits of records that other actions change at the same moment."""
from django.db import transaction


class LockedUpdateMixin:
    """
    For RetrieveUpdate views: the row is locked before it is read. Without it a form saved
    while somebody checks the guest in, takes a payment or gives points writes the old
    status, totals or points back.
    """

    def update(self, request, *args, **kwargs):
        with transaction.atomic():
            # no_key: rows that point to this one may still be added
            self.get_queryset().model.objects.select_for_update(no_key=True).filter(
                pk=self.kwargs['pk']).values_list('pk', flat=True).first()
            return super().update(request, *args, **kwargs)
