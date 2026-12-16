from django.urls import path
from . import views
from . import cashier_shift_views
from . import company_views
from . import document_views
from . import fiscal_views
from . import tax_views

app_name = 'billing'

urlpatterns = [
    # Folio endpoints
    path('folios/', views.FolioListCreateView.as_view(), name='folio_list'),
    path('folios/<int:pk>/', views.FolioDetailView.as_view(), name='folio_detail'),
    path('folios/<int:pk>/charges/', views.FolioChargesView.as_view(), name='folio_charges'),
    path('folios/<int:pk>/add-charge/', views.AddChargeView.as_view(), name='add_charge'),
    path('folios/<int:pk>/payments/', views.AddPaymentView.as_view(), name='add_payment'),
    path('bookings/<int:pk>/payments/', views.BookingPaymentView.as_view(), name='booking_payments'),
    path('folios/<int:pk>/payment-options/', views.PaymentOptionsView.as_view(), name='payment_options'),
    path('folios/<int:pk>/discounts/', views.FolioDiscountView.as_view(), name='folio_discount'),
    path('discounts/<int:pk>/cancel/', views.CancelDiscountView.as_view(), name='discount_cancel'),
    path('folios/<int:pk>/close/', views.CloseFolioView.as_view(), name='close_folio'),
    path('folios/<int:pk>/document/', document_views.FolioDocumentView.as_view(), name='folio_document'),
    path('folios/<int:pk>/export/', document_views.FolioExportView.as_view(), name='export_folio'),
    
    # Charge Code endpoints
    path('charge-codes/', views.ChargeCodeListCreateView.as_view(), name='charge_codes'),
    path('charge-codes/<int:pk>/', views.ChargeCodeDetailView.as_view(), name='charge_code_detail'),
    
    # Invoice endpoints
    path('invoices/', views.InvoiceListView.as_view(), name='invoice_list'),
    path('invoices/<int:pk>/', views.InvoiceDetailView.as_view(), name='invoice_detail'),
    path('invoices/<int:pk>/document/', document_views.InvoiceDocumentView.as_view(), name='invoice_document'),
    path('invoices/<int:pk>/export/', document_views.InvoiceExportView.as_view(), name='invoice_export'),
    path('invoices/<int:pk>/pay/', views.InvoicePayView.as_view(), name='invoice_pay'),
    
    # What each tax of the hotel came to in a period
    path('tax-list/', tax_views.TaxListView.as_view(), name='tax_list'),

    # Fiscal receipts of the TRA or ZRA (recorded by hand)
    path('folios/<int:pk>/fiscal-receipts/', fiscal_views.FolioFiscalReceiptsView.as_view(), name='fiscal_receipts'),
    path('fiscal-receipts/<int:pk>/', fiscal_views.FiscalReceiptCorrectView.as_view(), name='fiscal_receipt_correct'),
    path('fiscal-receipts/<int:pk>/remove/', fiscal_views.FiscalReceiptRemoveView.as_view(),
         name='fiscal_receipt_remove'),
    path('fiscal-receipts/missing/', fiscal_views.MissingFiscalReceiptsView.as_view(), name='fiscal_missing'),

    # Payment endpoints
    path('payments/', views.PaymentListView.as_view(), name='payment_list'),
    path('payments/<int:pk>/', views.PaymentDetailView.as_view(), name='payment_detail'),
    path('charges/<int:pk>/void/', views.VoidChargeView.as_view(), name='charge_void'),
    path('payments/<int:pk>/void/', views.VoidPaymentView.as_view(), name='payment_void'),
    path('payments/<int:pk>/refund/', views.RefundPaymentView.as_view(), name='payment_refund'),
    
    # Companies that pay later (city ledger)
    path('company-accounts/', company_views.CompanyAccountListCreateView.as_view(), name='company_accounts'),
    path('company-accounts/<int:pk>/', company_views.CompanyAccountDetailView.as_view(), name='company_account'),
    path('company-accounts/<int:pk>/settle/', company_views.SettleCompanyAccountView.as_view(),
         name='company_account_settle'),
    path('company-settlements/<int:pk>/void/', company_views.VoidSettlementView.as_view(),
         name='company_settlement_void'),

    # Folio Charge endpoints  
    path('folio-charges/', views.FolioChargeListView.as_view(), name='folio_charge_list'),
    
    # Cashier Shift endpoints
    path('cashier-shifts/', cashier_shift_views.CashierShiftListView.as_view(), name='shift_list'),
    path('cashier-shifts/<int:pk>/', cashier_shift_views.CashierShiftDetailView.as_view(), name='shift_detail'),
    path('cashier-shifts/open/', cashier_shift_views.OpenCashierShiftView.as_view(), name='shift_open'),
    path('cashier-shifts/<int:pk>/close/', cashier_shift_views.CloseCashierShiftView.as_view(), name='shift_close'),
    path('cashier-shifts/<int:pk>/reconcile/', cashier_shift_views.ReconcileCashierShiftView.as_view(), name='shift_reconcile'),
    path('cashier-shifts/<int:pk>/summary/', cashier_shift_views.CashierShiftSummaryView.as_view(), name='shift_summary'),
    path('cashier-shifts/current/', cashier_shift_views.CurrentShiftView.as_view(), name='shift_current'),
]

