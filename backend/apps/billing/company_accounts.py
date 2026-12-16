"""
Companies that pay later ("city ledger").

Putting a guest's bill on a company account is only allowed for an active account of
this hotel, up to its credit limit. The debt is then the company's: it is the sum of
the bills on the account minus what the company has paid (settlements).
"""
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.core.business_date import property_today
from apps.core.money import format_money, property_currency

from .exchange import amount_due, unit_of
from .models import CompanyAccount, CompanySettlement, Payment
from .payments import PaymentError, check_reference, clean_reason, hold_shift, to_cents, replay_of


def with_balances(accounts):
    """[account] with .billed, .paid and .owed (Decimal), two queries for all of them."""
    accounts = list(accounts)

    def sums(model, field):
        rows = model.objects.filter(**{f'{field}__in': accounts}, status=Payment.Status.COMPLETED).order_by().values(
            field).annotate(total=Sum('amount'))
        return {row[field]: row['total'] or Decimal('0') for row in rows}

    billed, paid = sums(Payment, 'company_account'), sums(CompanySettlement, 'account')
    for account in accounts:
        account.billed = to_cents(billed.get(account.pk, 0))
        account.paid = to_cents(paid.get(account.pk, 0))
        account.owed = account.billed - account.paid
    return accounts


def owed(account):
    return with_balances([account])[0].owed


def why_not(account):
    """Why this account cannot take a new bill now ('' when it can)."""
    company = account.company
    if not account.is_active or not company.is_active:
        return f'The account of {company.name} is not active.'
    today = property_today(account.property)
    if company.contract_end and company.contract_end < today:
        return f'The contract of {company.name} ended on {company.contract_end}.'
    if company.contract_start and company.contract_start > today:
        return f'The contract of {company.name} starts on {company.contract_start}.'
    return ''


def check_may_owe(account, folio, amount):
    """Locks the account and refuses a bill it may not take."""
    if account is None:
        raise PaymentError('Choose the company that will pay this bill.', 'COMPANY_REQUIRED',
                           field='company_account')
    prop = folio.hotel
    account = CompanyAccount.objects.select_for_update(no_key=True, of=('self',)).select_related(
        'company', 'property').filter(pk=account.pk, property=prop).first()
    if account is None:
        raise PaymentError('This company has no account at this hotel.', 'COMPANY_REQUIRED', field='company_account')
    reason = why_not(account)
    if reason:
        raise PaymentError(reason, 'COMPANY_NOT_ACTIVE', field='company_account')
    if account.credit_limit is not None:
        left, currency = account.credit_limit - owed(account), property_currency(prop)
        if amount > left:
            raise PaymentError(
                f'{account.company.name} may owe {format_money(max(left, Decimal("0")), currency)} more '
                f'(credit limit {format_money(account.credit_limit, currency)}).', 'CREDIT_LIMIT', field='amount',
                credit_left=str(max(left, Decimal('0'))))


def _lock(account):
    list(CompanyAccount.objects.select_for_update(no_key=True).filter(pk=account.pk).values_list('pk', flat=True))


@transaction.atomic
def settle(account, *, amount, method, reference='', notes='', user=None, key=None):
    """Record money a company paid for what it owes. Returns the CompanySettlement."""
    amount = to_cents(amount)
    reference = (reference or '').strip()
    _lock(account)
    earlier = replay_of(CompanySettlement.objects.filter(account=account), key, amount=amount,
                        payment_method=method, reference=reference)
    if earlier:
        return earlier
    if method in Payment.NOT_MONEY:
        raise PaymentError('Choose how the company paid (cash, card, bank or mobile money).', 'SETTLEMENT_METHOD',
                           field='payment_method')
    if amount <= 0:
        raise PaymentError('The amount must be greater than zero.', 'INVALID_AMOUNT', field='amount')
    check_reference(method, reference)
    debt = owed(account)
    currency = property_currency(account.property)
    if amount - debt >= unit_of(currency):   # up to the debt as it is shown
        shown = format_money(max(amount_due(debt, currency), Decimal('0')), currency)
        raise PaymentError(f'{account.company.name} owes {shown}; the payment cannot be more.',
                           'SETTLEMENT_TOO_HIGH', field='amount', owed=str(debt))
    hold_shift(user)
    return CompanySettlement.objects.create(
        account=account, amount=amount, payment_method=method, reference=reference, notes=notes or '',
        received_by=user, idempotency_key=key or None)


@transaction.atomic
def void_settlement(settlement, *, reason, user=None):
    reason = clean_reason(reason)
    _lock(settlement.account)
    settlement.refresh_from_db()
    if settlement.status != Payment.Status.COMPLETED:
        raise PaymentError('This payment is already voided.', 'ALREADY_VOIDED', 409)
    settlement.status = Payment.Status.VOIDED
    settlement.voided_at = timezone.now()
    settlement.voided_by = user
    settlement.void_reason = reason
    settlement.save()
    return settlement
