"""Printable bill / invoice of a folio: data for the apps, and the PDF."""
from django.db.models import Prefetch, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.perms import HasPerm
from apps.billing.documents import build_document, current_invoice, render_pdf
from apps.billing.models import Folio, FolioCharge, Invoice, Payment


def own_folios(request):
    """Folios of the caller's property (all for a system admin who chose none)."""
    qs = Folio.objects.all()
    prop = request.user.assigned_property
    if prop:
        qs = qs.filter(Q(reservation__hotel=prop) | Q(reservation__isnull=True, guest__home_property=prop))
    return qs


def _loaded(request):
    return own_folios(request).select_related(
        'guest__home_property', 'company', 'reservation__hotel', 'reservation__company',
    ).prefetch_related(
        Prefetch('charges', FolioCharge.objects.select_related('charge_code', 'discount', 'pos_charge', 'pos_reversal')),
        Prefetch('payments', Payment.objects.select_related('company_account__company')), 'invoices', 'fiscal_receipts', 'reservation__rooms__room',
    )


class _DocumentView(APIView):
    permission_classes = [IsAuthenticated, HasPerm]
    required_perms = {'GET': 'billing.view'}

    def document(self, request, pk):
        folio = get_object_or_404(_loaded(request), pk=pk)
        return build_document(folio, current_invoice(folio))


class _InvoiceMixin:
    def document(self, request, pk):
        folio = get_object_or_404(_loaded(request), invoices__pk=pk)
        return build_document(folio, get_object_or_404(Invoice, pk=pk))


class FolioDocumentView(_DocumentView):
    """The folio's bill: with its invoice number when it has an invoice."""

    def get(self, request, pk):
        return Response(self.document(request, pk))


class FolioExportView(_DocumentView):
    """The same document as a PDF; ?lang=sw: in Swahili, the guest's choice when printing."""

    def get(self, request, pk):
        doc = self.document(request, pk)
        response = HttpResponse(render_pdf(doc, request.query_params.get('lang', 'en')), content_type='application/pdf')
        name = f"invoice_{doc['number']}" if doc['number'] else f"folio_{doc['folio_number']}"
        response['Content-Disposition'] = f'attachment; filename="{name}.pdf"'
        return response


class InvoiceDocumentView(_InvoiceMixin, FolioDocumentView):
    """One invoice as a document."""


class InvoiceExportView(_InvoiceMixin, FolioExportView):
    """One invoice as a PDF."""
