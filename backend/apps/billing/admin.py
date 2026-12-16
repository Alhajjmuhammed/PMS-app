from django.contrib import admin
from .models import RESTAURANT_CATEGORY, Folio, ChargeCode, FolioCharge, Payment, Invoice, CashierShift


class FolioChargeInline(admin.TabularInline):
    model = FolioCharge
    extra = 0

    def get_queryset(self, request):
        return super().get_queryset(request).exclude(charge_code__category=RESTAURANT_CATEGORY)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'charge_code':
            kwargs['queryset'] = ChargeCode.objects.exclude(category=RESTAURANT_CATEGORY)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class RestaurantChargeInline(admin.TabularInline):
    """Charges of a connected restaurant: to look at. Only the restaurant takes them back,
    or its books and the guest's bill no longer agree."""
    model = FolioCharge
    extra = 0
    verbose_name_plural = 'restaurant charges (only the restaurant can change them)'
    fields = readonly_fields = ('description', 'amount', 'charge_date', 'posted_at')

    def get_queryset(self, request):
        return super().get_queryset(request).filter(charge_code__category=RESTAURANT_CATEGORY)

    def has_add_permission(self, request, obj=None):
        return False

    has_change_permission = has_delete_permission = has_add_permission


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0


@admin.register(Folio)
class FolioAdmin(admin.ModelAdmin):
    list_display = ('folio_number', 'guest', 'folio_type', 'status', 'total_charges', 'total_payments', 'balance')
    list_filter = ('status', 'folio_type')
    search_fields = ('folio_number', 'guest__first_name', 'guest__last_name')
    inlines = [FolioChargeInline, RestaurantChargeInline, PaymentInline]


@admin.register(ChargeCode)
class ChargeCodeAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'category', 'default_amount', 'is_taxable', 'is_active')
    list_filter = ('category', 'is_active')

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and not (obj and obj.category == RESTAURANT_CATEGORY)

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and not (obj and obj.category == RESTAURANT_CATEGORY)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('payment_number', 'folio', 'payment_method', 'amount', 'status', 'payment_date')
    list_filter = ('payment_method', 'status', 'payment_date')


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ('invoice_number', 'folio', 'status', 'total', 'invoice_date')
    list_filter = ('status', 'invoice_date')


@admin.register(CashierShift)
class CashierShiftAdmin(admin.ModelAdmin):
    list_display = ('user', 'shift_start', 'shift_end', 'opening_balance', 'closing_balance', 'is_balanced')
    list_filter = ('is_balanced', 'shift_start')
