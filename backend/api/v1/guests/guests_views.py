"""
Views for Guests Enhanced Module
"""
from decimal import Decimal

from rest_framework import generics, serializers, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db import transaction
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from django.db.models import Q, Sum

from apps.billing.loyalty import (
    active_program, change_points, join, level_of, lock_programs, members, paying_program, set_point_value,
)
from apps.billing.payments import PaymentError
from apps.core.money import money, property_currency
from apps.guests.models import (
    GuestPreference, GuestDocument, Company,
    LoyaltyProgram, LoyaltyTier, LoyaltyTransaction, Guest
)
from api.audit import audit
from api.guest_id import GuestDocumentAccessMixin
from api.idempotency import send_once
from .guests_serializers import (
    GuestPreferenceSerializer,
    GuestDocumentSerializer,
    CompanySerializer,
    LoyaltyProgramSerializer,
    LoyaltyTierSerializer,
    LoyaltyTransactionSerializer,
    MAX_POINTS_PER_TRANSACTION,
)
from api.permissions import IsAdminOrManager, IsFrontDeskOrAbove
from api.perms import HasPerm


# ===== Guest Preferences =====

class GuestPreferenceListCreateView(generics.ListCreateAPIView):
    """List all guest preferences or create new preference."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestPreferenceSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['guest', 'category']
    search_fields = ['preference', 'notes']
    
    def get_queryset(self):
        qs = GuestPreference.objects.all().select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class GuestPreferenceDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a guest preference."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestPreferenceSerializer
    
    def get_queryset(self):
        qs = GuestPreference.objects.all().select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class GuestPreferencesByGuestView(generics.ListAPIView):
    """Get preferences for a specific guest."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestPreferenceSerializer
    
    def get_queryset(self):
        guest_id = self.kwargs.get('guest_id')
        qs = GuestPreference.objects.filter(guest_id=guest_id)
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


# ===== Guest Documents =====

class GuestDocumentListCreateView(GuestDocumentAccessMixin, generics.ListCreateAPIView):
    """List all guest documents or create new document."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestDocumentSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['guest', 'document_type']
    search_fields = ['document_number', 'issuing_country']
    ordering_fields = ['issue_date', 'expiry_date']
    ordering = ['-issue_date']
    
    def get_queryset(self):
        qs = GuestDocument.objects.all().select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class GuestDocumentDetailView(GuestDocumentAccessMixin, generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a guest document."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestDocumentSerializer
    
    def get_queryset(self):
        qs = GuestDocument.objects.all().select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class GuestDocumentsByGuestView(GuestDocumentAccessMixin, generics.ListAPIView):
    """Get documents for a specific guest."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = GuestDocumentSerializer
    pagination_class = None
    
    def get_queryset(self):
        guest_id = self.kwargs.get('guest_id')
        qs = GuestDocument.objects.filter(guest_id=guest_id).order_by('-issue_date')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


# ===== Companies =====

def company_of(prop):
    """Filter: companies this hotel knows - through a guest or an account it opened for them."""
    return Q(guests__home_property=prop) | Q(accounts__property=prop)


class CompanyListCreateView(generics.ListCreateAPIView):
    """List all companies or create new company."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = CompanySerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['company_type', 'is_active']
    search_fields = ['name', 'code', 'contact_person', 'email']
    ordering_fields = ['name', 'created_at']
    ordering = ['name']
    
    def get_queryset(self):
        qs = Company.objects.all().prefetch_related('guests')
        if self.request.user.assigned_property:
            qs = qs.filter(company_of(self.request.user.assigned_property)).distinct()
        return qs


def company_shared_with_other_property(company, prop):
    """
    True if anything linked to ``company`` (guests, reservations, folios, ...)
    belongs to a property other than ``prop`` (rows with no property count as
    not ours). Companies are global records, so a property may only change or
    delete one that is used exclusively by itself.
    """
    from api.scoping import property_path
    for rel in company._meta.related_objects:
        if not (rel.one_to_many or rel.one_to_one):
            continue
        path = property_path(rel.related_model)
        if path is None:
            continue
        linked = rel.related_model.objects.filter(**{rel.field.name: company})
        if linked.exclude(**{path: prop}).exists():
            return True
    return False


class CompanyDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a company."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = CompanySerializer
    
    def get_queryset(self):
        qs = Company.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(company_of(self.request.user.assigned_property)).distinct()
        return qs

    def _check_exclusive(self, company):
        user = self.request.user
        prop = user.assigned_property
        if user.is_superuser or prop is None:
            return
        if company_shared_with_other_property(company, prop):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                'This company is also used by another property, so it can only be '
                'changed by a system administrator.'
            )

    def perform_update(self, serializer):
        self._check_exclusive(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self._check_exclusive(instance)
        instance.delete()


class ActiveCompaniesView(generics.ListAPIView):
    """List active companies."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = CompanySerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'code']
    
    def get_queryset(self):
        qs = Company.objects.filter(is_active=True).order_by('name')
        if self.request.user.assigned_property:
            qs = qs.filter(company_of(self.request.user.assigned_property)).distinct()
        return qs


# ===== Loyalty Programs =====

class LoyaltyProgramListCreateView(generics.ListCreateAPIView):
    """List all loyalty programs or create new program."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = LoyaltyProgramSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ['name']
    
    def get_queryset(self):
        return LoyaltyProgram.objects.filter(
            property=self.request.user.assigned_property
        ).prefetch_related('tiers')
    
    @transaction.atomic
    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop is None:
            raise serializers.ValidationError({'detail': 'Choose a property first.'})
        only_one_on(prop, serializer)
        serializer.save(property=prop)


def only_one_on(prop, serializer):
    """A guest has one number of points, so only one program can be on (see lock_programs)."""
    lock_programs(prop)
    name = serializer.validated_data.get('name')
    same = LoyaltyProgram.objects.filter(property=prop, name__iexact=name or '')
    if name and (same.exclude(pk=serializer.instance.pk) if serializer.instance else same).exists():   # also sent twice
        raise serializers.ValidationError({'name': 'There is already a program with this name.'})
    if not serializer.validated_data.get('is_active', serializer.instance is None):
        return
    others = LoyaltyProgram.objects.filter(property=prop, is_active=True)
    if serializer.instance is not None:
        if serializer.instance.is_active:
            return   # an old hotel with several on may still change them
        others = others.exclude(pk=serializer.instance.pk)
    other = others.order_by('id').first()
    if other:
        raise serializers.ValidationError(
            {'is_active': f'The program {other.name} is on. Switch it off first: only one can be on.'})


class LoyaltyProgramDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update or delete a loyalty program. The last program of a hotel whose guests
    have points or numbers is not deleted but switched off (409 HAS_MEMBERS).
    """
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = LoyaltyProgramSerializer
    
    def get_queryset(self):
        return LoyaltyProgram.objects.filter(
            property=self.request.user.assigned_property
        )

    @transaction.atomic
    def perform_update(self, serializer):
        only_one_on(self.request.user.assigned_property, serializer)
        before = {name: getattr(serializer.instance, name) for name in ('point_value', 'spend_per_point', 'is_active')}
        program = serializer.save()
        changed = [f'{name.replace("_", " ")}: {old} -> {getattr(program, name)}' for name, old in before.items()
                   if old != getattr(program, name)]
        if changed:
            audit(self.request, 'UPDATE', f'Loyalty program {program.name}: {", ".join(changed)}', target=program,
                  prop=program.property)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        program = self.get_object()
        lock_programs(program.property)
        others = LoyaltyProgram.objects.filter(property=program.property).exclude(pk=program.pk)
        count = members(program.property).count()
        if count and (program.is_active or not others.exists()):
            return Response({
                'error': f'Guests with points or a loyalty number: {count}. Switch the program off instead: the guests '
                         'keep their points.', 'code': 'HAS_MEMBERS', 'members': count}, status=status.HTTP_409_CONFLICT)
        audit(request, 'DELETE', f'Loyalty program {program.name} deleted', target=program, prop=program.property)
        program.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class LoyaltyMembersView(generics.ListAPIView):
    """
    Guests with a loyalty number or points, most points first, with the totals of the
    hotel: {'summary': {members, points, worth}} (worth: what all points could pay).
    """
    permission_classes = [IsAuthenticated, HasPerm]
    filter_backends = [filters.SearchFilter]
    search_fields = ['first_name', 'last_name', 'phone', 'loyalty_number']

    def get_queryset(self):
        prop = self.request.user.assigned_property
        return members(prop).order_by('-loyalty_points', 'last_name', 'pk') if prop else Guest.objects.none()

    def list(self, request, *args, **kwargs):
        prop = request.user.assigned_property
        program = active_program(prop)
        levels = list(program.tiers.order_by('-min_points')) if program else []
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        response = self.get_paginated_response([{
            'id': g.pk, 'name': f'{g.first_name} {g.last_name}'.strip(), 'phone': g.phone,
            'loyalty_number': g.loyalty_number or '', 'points': g.loyalty_points,
            'level': next((x.name for x in levels if x.min_points <= g.loyalty_points), ''),
        } for g in page])
        everybody = self.get_queryset().order_by()
        points = everybody.aggregate(x=Sum('loyalty_points'))['x'] or 0
        worth = points * program.point_value if program and program.point_value else None
        response.data['summary'] = {'members': everybody.count(), 'points': points,
                                    'worth': None if worth is None else f'{worth:.2f}',
                                    'currency': property_currency(prop)}
        return response


class ActiveLoyaltyProgramsView(generics.ListAPIView):
    """List active loyalty programs."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyProgramSerializer
    
    def get_queryset(self):
        return LoyaltyProgram.objects.filter(
            property=self.request.user.assigned_property,
            is_active=True
        )


class PointValueSerializer(serializers.Serializer):
    # Empty (null): points cannot pay a bill
    point_value = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'), allow_null=True)


class LoyaltyPointValueView(APIView):
    """What one loyalty point is worth when a guest pays a bill with points: GET and PUT {"point_value": "50" | null}."""
    permission_classes = [IsAuthenticated, HasPerm]

    def _answer(self, prop):
        program = paying_program(prop)
        return Response({'point_value': str(program.point_value) if program else None,
                         'currency': property_currency(prop)})

    def get(self, request):
        return self._answer(request.user.assigned_property)

    def put(self, request):
        prop = request.user.assigned_property
        if prop is None:
            return Response({'error': 'Choose a property first.'}, status=status.HTTP_400_BAD_REQUEST)
        serializer = PointValueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            before, after = set_point_value(prop, serializer.validated_data['point_value'])
        except PaymentError as e:
            return Response(e.body(), status=e.status)
        if before != after:
            old, new = (money(v, prop) if v else 'not set' for v in (before, after))
            audit(request, 'UPDATE', f'Value of a loyalty point: {old} -> {new}', target=prop, prop=prop,
                  extra={'before': before, 'after': after})
        return self._answer(prop)


# ===== Loyalty Tiers =====

class LoyaltyTierListCreateView(generics.ListCreateAPIView):
    """List all loyalty tiers or create new tier."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = LoyaltyTierSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['program']
    ordering = ['min_points']
    
    def get_queryset(self):
        return LoyaltyTier.objects.filter(
            program__property=self.request.user.assigned_property
        ).select_related('program')


class LoyaltyTierDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a loyalty tier."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = LoyaltyTierSerializer
    
    def get_queryset(self):
        return LoyaltyTier.objects.filter(
            program__property=self.request.user.assigned_property
        ).select_related('program')


class LoyaltyTiersByProgramView(generics.ListAPIView):
    """Get tiers for a specific program."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyTierSerializer
    
    def get_queryset(self):
        program_id = self.kwargs.get('program_id')
        return LoyaltyTier.objects.filter(
            program_id=program_id,
            program__property=self.request.user.assigned_property
        ).order_by('min_points')


# ===== Loyalty Transactions =====

class LoyaltyTransactionListCreateView(generics.ListCreateAPIView):
    """List all loyalty transactions or create new transaction."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyTransactionSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['guest', 'transaction_type']
    search_fields = ['description', 'reference']
    ordering_fields = ['created_at', 'points']
    ordering = ['-created_at']
    
    def get_queryset(self):
        qs = LoyaltyTransaction.objects.all().select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class LoyaltyTransactionDetailView(generics.RetrieveAPIView):
    """Retrieve a loyalty transaction."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyTransactionSerializer
    
    def get_queryset(self):
        qs = LoyaltyTransaction.objects.all().select_related('guest')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


class LoyaltyTransactionsByGuestView(generics.ListAPIView):
    """Get transactions for a specific guest."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = LoyaltyTransactionSerializer
    
    def get_queryset(self):
        guest_id = self.kwargs.get('guest_id')
        qs = LoyaltyTransaction.objects.filter(guest_id=guest_id).select_related('guest', 'created_by').order_by(
            '-created_at', '-pk')
        if self.request.user.assigned_property:
            qs = qs.filter(guest__home_property=self.request.user.assigned_property)
        return qs


# ===== Loyalty Actions =====

def _positive_int(raw):
    """Parse a positive whole number of points; None if invalid."""
    if isinstance(raw, bool):
        return None
    try:
        value = int(str(raw).strip())  # rejects "12.5", "1e3", "abc", None
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


class _GuestOfHotel:
    def guest(self, request, guest_id):
        prop = request.user.assigned_property
        return (Guest.objects.filter(home_property=prop) if prop else Guest.objects.all()).filter(pk=guest_id).first()

    not_found = {'error': 'Guest not found'}


class _PointsByHand(_GuestOfHotel, APIView):
    """Points given or taken by hand. With an idempotency key a second press changes nothing."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    sign, kind, default_text = 1, 'EARN', 'Points earned'

    def post(self, request, guest_id):
        guest = self.guest(request, guest_id)
        if guest is None:
            return Response(self.not_found, status=status.HTTP_404_NOT_FOUND)
        points = _positive_int(request.data.get('points'))
        if points is None:
            return Response({'error': 'Points must be a positive whole number'}, status=status.HTTP_400_BAD_REQUEST)
        if points > MAX_POINTS_PER_TRANSACTION:
            return Response({'error': f'At most {MAX_POINTS_PER_TRANSACTION:,} points per transaction'},
                            status=status.HTTP_400_BAD_REQUEST)
        text = str(request.data.get('description') or self.default_text).strip()
        reference = str(request.data.get('reference') or '')[:100]

        def make():
            try:
                tx = change_points(guest, self.sign * points, self.kind, text, reference, request.user)
            except PaymentError:
                return Response({'error': 'Insufficient loyalty points'}, status=status.HTTP_400_BAD_REQUEST)
            audit(request, 'UPDATE', f'Loyalty points of {guest.full_name}: {tx.points:+} ({text}), now {tx.balance_after}',
                  target=tx, prop=guest.home_property)
            return Response(LoyaltyTransactionSerializer(tx).data, status=status.HTTP_201_CREATED)

        def again(pk):
            tx = LoyaltyTransaction.objects.filter(pk=pk).first()
            return tx and LoyaltyTransactionSerializer(tx).data

        return send_once(request, 'loyalty_points', guest.home_property, make, again)


class EarnLoyaltyPointsView(_PointsByHand):
    """Give a guest points."""


class RedeemLoyaltyPointsView(_PointsByHand):
    """Take points of a guest."""
    sign, kind, default_text = -1, 'REDEEM', 'Points redeemed'


class LoyaltyJoinSerializer(serializers.Serializer):
    # The number of the guest's card; empty: the system makes one
    loyalty_number = serializers.RegexField(r'^[A-Za-z0-9 ./-]+$', max_length=50, required=False, allow_blank=True)


class JoinLoyaltyView(_GuestOfHotel, APIView):
    """POST: the guest joins the loyalty program. DELETE: he leaves it (the points stay in his history)."""
    permission_classes = [IsAuthenticated, HasPerm]

    def post(self, request, guest_id):
        guest = self.guest(request, guest_id)
        if guest is None:
            return Response(self.not_found, status=status.HTTP_404_NOT_FOUND)
        data = LoyaltyJoinSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            guest = join(guest, data.validated_data.get('loyalty_number', '').strip())
        except PaymentError as e:
            return Response(e.body(), status=e.status)
        return Response({'id': guest.pk, 'loyalty_number': guest.loyalty_number})

    @transaction.atomic
    def delete(self, request, guest_id):
        guest = self.guest(request, guest_id)
        if guest is None:
            return Response(self.not_found, status=status.HTTP_404_NOT_FOUND)
        guest = Guest.objects.select_for_update(no_key=True).get(pk=guest.pk)
        if guest.loyalty_points:
            return Response({'error': f'The guest still has {guest.loyalty_points} points. Use them or take them off first.',
                             'code': 'HAS_POINTS'}, status=status.HTTP_409_CONFLICT)
        guest.loyalty_number = None
        guest.save(update_fields=['loyalty_number', 'updated_at'])
        return Response(status=status.HTTP_204_NO_CONTENT)


class GuestLoyaltyDashboardView(APIView):
    """Get loyalty dashboard for a guest."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    
    def get(self, request, guest_id):
        prop = request.user.assigned_property
        try:
            guest_qs = Guest.objects.filter(home_property=prop) if prop else Guest.objects.all()
            guest = guest_qs.get(id=guest_id)
            
            # Calculate totals
            transactions = LoyaltyTransaction.objects.filter(guest=guest)
            earned = transactions.filter(transaction_type='EARN').aggregate(
                total=Sum('points')
            )['total'] or 0
            redeemed = transactions.filter(transaction_type='REDEEM').aggregate(
                total=Sum('points')
            )['total'] or 0
            
            # Get recent transactions
            recent = transactions.select_related('created_by', 'guest').order_by('-created_at', '-pk')[:10]
            
            program = active_program(guest.home_property)
            level = level_of(program, guest.loyalty_points)
            following = program and program.tiers.filter(min_points__gt=guest.loyalty_points).order_by('min_points').first()
            currency = property_currency(guest.home_property)

            data = {
                'joined': bool(guest.loyalty_number),
                'program': program and {
                    'id': program.pk, 'name': program.name, 'currency': currency,
                    'point_value': None if program.point_value is None else str(program.point_value),
                    'spend_per_point': None if program.spend_per_point is None else str(program.spend_per_point)},
                'worth': f'{guest.loyalty_points * program.point_value:.2f}' if program and program.point_value else None,
                'level': level and {'name': level.name, 'benefits': level.benefits,
                                    'discount_percentage': str(level.discount_percentage)},
                'next_level': following and {'name': following.name, 'min_points': following.min_points},
                'guest_id': guest.id,
                'guest_name': guest.full_name,
                'loyalty_number': guest.loyalty_number or '',
                'loyalty_tier': level.name if level else guest.loyalty_tier or '',
                'loyalty_points': guest.loyalty_points,
                'total_earned': earned,
                'total_redeemed': abs(redeemed),
                'recent_transactions': LoyaltyTransactionSerializer(recent, many=True).data
            }
            
            return Response(data)
            
        except Guest.DoesNotExist:
            return Response(
                {'error': 'Guest not found'},
                status=status.HTTP_404_NOT_FOUND
            )
