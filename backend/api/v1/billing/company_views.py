"""Companies that pay later ("city ledger"): accounts, what they owe, what they pay."""
import re
import uuid

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from api.audit import audit
from api.perms import HasPerm
from apps.billing.company_accounts import settle, void_settlement, why_not, with_balances
from apps.billing.models import CompanyAccount, CompanySettlement, Payment
from apps.billing.payments import PaymentError
from apps.guests.models import Company

from .serializers import ReasonSerializer, person_name
from api.idempotency import idempotency_key


def accounts_of(user):
    qs = CompanyAccount.objects.select_related('company', 'property')
    return qs.filter(property=user.assigned_property) if user.assigned_property else qs


def account_data(account):
    """The account with its balance (``account`` comes from with_balances)."""
    limit = account.credit_limit
    return {
        'id': account.pk, 'company': account.company_id, 'company_name': account.company.name,
        'company_code': account.company.code, 'contact_person': account.company.contact_person,
        'phone': account.company.phone, 'email': account.company.email,
        'credit_limit': None if limit is None else f'{limit:.2f}', 'is_active': account.is_active,
        'notes': account.notes, 'billed': str(account.billed), 'paid': str(account.paid),
        'owed': str(account.owed), 'credit_left': None if limit is None else f'{max(limit - account.owed, 0):.2f}',
        'can_take_bills': not why_not(account), 'reason': why_not(account),
    }


class AccountSerializer(serializers.Serializer):
    """Open an account: for a company the hotel already knows, or a new one (name)."""
    company = serializers.IntegerField(required=False, min_value=1)
    name = serializers.CharField(required=False, max_length=200)
    contact_person = serializers.CharField(required=False, allow_blank=True, max_length=100)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True)
    credit_limit = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0, required=False,
                                            allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=1000)

    def validate(self, data):
        if not data.get('company') and not data.get('name'):
            raise serializers.ValidationError({'company': 'Choose a company or enter the name of a new one.'})
        return data


class AccountUpdateSerializer(serializers.Serializer):
    credit_limit = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0, required=False,
                                            allow_null=True)
    is_active = serializers.BooleanField(required=False)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=1000)


class SettlementSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    payment_method = serializers.ChoiceField(choices=Payment.PaymentMethod.choices)
    reference_number = serializers.CharField(required=False, allow_blank=True, max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=500)


def settlement_data(s):
    return {
        'id': s.pk, 'amount': f'{s.amount:.2f}', 'payment_method': s.payment_method,
        'method_label': s.get_payment_method_display(), 'reference': s.reference, 'notes': s.notes,
        'status': s.status, 'payment_date': s.payment_date, 'received_by_name': person_name(s.received_by),
        'voided_at': s.voided_at, 'voided_by_name': person_name(s.voided_by), 'void_reason': s.void_reason,
        'idempotency_key': s.idempotency_key,
    }


def bill_data(p):
    return {
        'id': p.pk, 'folio': p.folio_id, 'folio_number': p.folio.folio_number, 'guest_name': p.folio.guest.full_name,
        'amount': f'{p.amount:.2f}', 'status': p.status, 'payment_date': p.payment_date, 'reference': p.reference,
        'refund_of': p.refund_of_id,
    }


def account_detail(account):
    with_balances([account])
    return {
        **account_data(account),
        'bills': [bill_data(p) for p in account.bills.select_related('folio__guest')[:500]],
        'settlements': [settlement_data(s)
                        for s in account.settlements.select_related('received_by', 'voided_by')[:500]],
    }


def new_company_code(name):
    """Company codes are unique over all hotels; make one from the name."""
    base = re.sub(r'[^A-Z0-9]', '', name.upper())[:10] or 'CO'
    code = base
    while Company.objects.filter(code=code).exists():
        code = f'{base}-{uuid.uuid4().hex[:5].upper()}'
    return code


class CompanyAccountListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasPerm]

    def get(self, request):
        accounts = with_balances(accounts_of(request.user)[:1000])
        return Response([account_data(a) for a in accounts])

    @transaction.atomic
    def post(self, request):
        prop = request.user.assigned_property
        if prop is None:
            return Response({'error': 'Choose a property first.'}, status=status.HTTP_400_BAD_REQUEST)
        serializer = AccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data.get('company'):
            # only companies this hotel already works with: the list of other hotels is not ours to see
            company = Company.objects.filter(
                Q(guests__home_property=prop) | Q(accounts__property=prop) | Q(folios__reservation__hotel=prop)
                | Q(folios__reservation__isnull=True, folios__guest__home_property=prop),
                pk=data['company']).distinct().first()
            if company is None:
                return Response({'error': 'Company not found.'}, status=status.HTTP_404_NOT_FOUND)
        else:
            name = data['name'].strip()
            if accounts_of(request.user).filter(company__name__iexact=name).exists():
                return Response({'error': f'{name} already has an account.', 'code': 'ACCOUNT_EXISTS'},
                                status=status.HTTP_400_BAD_REQUEST)
            company = Company.objects.create(
                name=name, code=new_company_code(name), contact_person=data.get('contact_person', ''),
                phone=data.get('phone', ''), email=data.get('email', ''))
        if CompanyAccount.objects.filter(property=prop, company=company).exists():
            return Response({'error': f'{company.name} already has an account.', 'code': 'ACCOUNT_EXISTS'},
                            status=status.HTTP_400_BAD_REQUEST)
        account = CompanyAccount.objects.create(
            property=prop, company=company, credit_limit=data.get('credit_limit'), notes=data.get('notes', ''),
            created_by=request.user)
        audit(request, 'CREATE', f'Company account opened for {company.name} (credit limit '
                                 f'{account.credit_limit if account.credit_limit is not None else "none"})',
              target=account, prop=prop)
        return Response(account_detail(account), status=status.HTTP_201_CREATED)


class CompanyAccountDetailView(APIView):
    permission_classes = [IsAuthenticated, HasPerm]

    def get(self, request, pk):
        return Response(account_detail(get_object_or_404(accounts_of(request.user), pk=pk)))

    def patch(self, request, pk):
        account = get_object_or_404(accounts_of(request.user), pk=pk)
        serializer = AccountUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        before = {k: getattr(account, k) for k in serializer.validated_data}
        for field, value in serializer.validated_data.items():
            setattr(account, field, value)
        if before:
            account.save(update_fields=list(before))
            audit(request, 'UPDATE', f'Company account of {account.company.name} changed', target=account,
                  prop=account.property, extra={'before': before, 'after': serializer.validated_data})
        return Response(account_detail(account))


class SettleCompanyAccountView(APIView):
    """Record money the company paid."""
    permission_classes = [IsAuthenticated, HasPerm]

    def post(self, request, pk):
        account = get_object_or_404(accounts_of(request.user), pk=pk)
        serializer = SettlementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            settlement = settle(account, amount=data['amount'], method=data['payment_method'],
                                reference=data.get('reference_number', ''), notes=data.get('notes', ''),
                                user=request.user, key=idempotency_key(request))
        except PaymentError as e:
            return Response(e.body(), status=e.status)
        replayed = getattr(settlement, 'replayed', False)
        if not replayed:
            audit(request, 'CREATE', f'{account.company.name} paid {settlement.amount} on its account',
                  target=settlement, prop=account.property,
                  extra={'method': settlement.payment_method, 'reference': settlement.reference})
        return Response({**account_detail(account), 'settlement': settlement_data(settlement),
                         'replayed': replayed})


class VoidSettlementView(APIView):
    permission_classes = [IsAuthenticated, HasPerm]

    def post(self, request, pk):
        settlements = CompanySettlement.objects.filter(account__in=accounts_of(request.user))
        settlement = get_object_or_404(settlements.select_related('account__company', 'account__property'), pk=pk)
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            void_settlement(settlement, reason=serializer.validated_data['reason'], user=request.user)
        except PaymentError as e:
            return Response(e.body(), status=e.status)
        account = settlement.account
        audit(request, 'UPDATE', f'Payment of {settlement.amount} by {account.company.name} voided: '
                                 f'{settlement.void_reason}', target=settlement, prop=account.property)
        return Response(account_detail(account))
