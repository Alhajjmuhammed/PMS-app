"""
Views for Reports Module
"""
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db import transaction
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from django.db.models import Q, Count, Sum
from datetime import date

from apps.reports.models import (
    DailyStatistics, MonthlyStatistics, ReportTemplate, NightAudit, AuditLog
)
from apps.billing.reporting import revenue_by_date, sum_revenue
from apps.reports.daily import daily_statistics, period_averages
from apps.reservations.models import Reservation
from .reports_serializers import (
    DailyStatisticsSerializer,
    MonthlyStatisticsSerializer,
    ReportTemplateSerializer,
    NightAuditSerializer,
    AuditLogSerializer,
    NightAuditSummarySerializer,
    GenerateReportSerializer
)
from api.v1.reports.financial import FinancialRedactionMixin, may_see_financial, refuse_mixed
from api.permissions import IsAdminOrManager, IsAccountantOrAbove
from api.params import parse_date


# A booking that was cancelled or whose guest did not come brings nothing.
WORTH = ~Q(status__in=['CANCELLED', 'NO_SHOW'])


# ===== Daily Statistics =====

class DailyStatisticsListCreateView(FinancialRedactionMixin, generics.ListCreateAPIView):
    """List all daily statistics or create new entry."""
    # Produced by the night audit - read-only over the API
    http_method_names = ['get', 'head', 'options']
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = DailyStatisticsSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['property']
    ordering_fields = ['date']
    ordering = ['-date']
    
    def get_queryset(self):
        queryset = DailyStatistics.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('property')
        
        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        
        if start_date:
            queryset = queryset.filter(date__gte=start_date)
        if end_date:
            queryset = queryset.filter(date__lte=end_date)
        
        return queryset
    
    def perform_create(self, serializer):
        serializer.save(property=self.request.user.assigned_property)


class DailyStatisticsDetailView(FinancialRedactionMixin, generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete daily statistics."""
    # Produced by the night audit - read-only over the API
    http_method_names = ['get', 'head', 'options']
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = DailyStatisticsSerializer
    
    def get_queryset(self):
        return DailyStatistics.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('property')


class DailyStatisticsByDateView(FinancialRedactionMixin, generics.RetrieveAPIView):
    """Get daily statistics for a specific date."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    serializer_class = DailyStatisticsSerializer
    lookup_field = 'date'
    
    def get_queryset(self):
        return DailyStatistics.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('property')


# ===== Monthly Statistics =====

class MonthlyStatisticsListCreateView(FinancialRedactionMixin, generics.ListCreateAPIView):
    """List all monthly statistics or create new entry."""
    # Produced by the night audit - read-only over the API
    http_method_names = ['get', 'head', 'options']
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = MonthlyStatisticsSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['property', 'year']
    ordering_fields = ['year', 'month']
    ordering = ['-year', '-month']
    
    def get_queryset(self):
        return MonthlyStatistics.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('property')
    
    def perform_create(self, serializer):
        serializer.save(property=self.request.user.assigned_property)


class MonthlyStatisticsDetailView(FinancialRedactionMixin, generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete monthly statistics."""
    # Produced by the night audit - read-only over the API
    http_method_names = ['get', 'head', 'options']
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = MonthlyStatisticsSerializer
    
    def get_queryset(self):
        return MonthlyStatistics.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('property')


# ===== Report Templates =====

class ReportTemplateListCreateView(generics.ListCreateAPIView):
    """List all report templates or create new template."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    serializer_class = ReportTemplateSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['report_type', 'is_scheduled']
    search_fields = ['name', 'description']
    ordering = ['name']
    
    def get_queryset(self):
        return ReportTemplate.objects.filter(
            Q(property=self.request.user.assigned_property) | Q(property__isnull=True)
        ).select_related('property', 'created_by')
    
    def perform_create(self, serializer):
        serializer.save(
            property=self.request.user.assigned_property,
            created_by=self.request.user
        )


class ReportTemplateDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a report template."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    required_perms = {'GET': 'reports.export', 'PUT': 'reports.export', 'PATCH': 'reports.export',
                      'DELETE': 'reports.export'}
    serializer_class = ReportTemplateSerializer
    
    def get_queryset(self):
        return ReportTemplate.objects.filter(
            Q(property=self.request.user.assigned_property) | Q(property__isnull=True)
        ).select_related('property', 'created_by')

    def _check_global_template(self, template):
        """Shared (property-less) templates: only the system admin may change them."""
        from api.perms import PermissionDenied, is_system_admin
        if template.property_id is None and not is_system_admin(self.request.user):
            raise PermissionDenied('system_admin', 'Shared report templates can only be changed by a system administrator.')

    def perform_update(self, serializer):
        self._check_global_template(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self._check_global_template(instance)
        instance.delete()


class GenerateReportView(FinancialRedactionMixin, APIView):
    """Generate a report based on template or parameters."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def post(self, request):
        serializer = GenerateReportSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        data = serializer.validated_data
        report_type = data['report_type']
        start_date = data['start_date']
        end_date = data['end_date']
        prop = request.user.assigned_property

        # money reports need reports.financial (other reports show amounts as null without it,
        # FinancialRedactionMixin); night audit reports need night_audit.view (and the module on)
        refuse_mixed(request.user)
        from api.perms import require_perm
        if report_type == 'REVENUE':
            require_perm(request, 'reports.financial')
        elif report_type == 'AUDIT':
            require_perm(request, 'night_audit.view')

        report_data = {
            'report_type': report_type,
            'start_date': start_date,
            'end_date': end_date,
            'generated_at': timezone.localdate(),
        }

        if report_type in ('DAILY', 'OCCUPANCY', 'REVENUE'):
            stats = daily_statistics(prop, start_date, end_date)
            report_data['data'] = DailyStatisticsSerializer(stats, many=True).data
            averages = period_averages(stats)
            # the whole period, also the days that were not audited, as in the revenue report
            revenue = sum_revenue(revenue_by_date(prop, start_date, end_date))
            report_data['summary'] = {
                'total_revenue': revenue['total'], 'total_room_revenue': revenue['room'],
                'avg_occupancy': averages['occupancy'], 'avg_adr': averages['adr'],
            }

        elif report_type == 'ARRIVAL':
            reservations = Reservation.objects.filter(
                hotel=prop,
                check_in_date__range=[start_date, end_date]
            ).select_related('guest').order_by('check_in_date')
            report_data['data'] = [
                {
                    'confirmation_number': r.confirmation_number,
                    'guest': f"{r.guest.first_name} {r.guest.last_name}",
                    'check_in_date': r.check_in_date,
                    'check_out_date': r.check_out_date,
                    'status': r.status,
                    'adults': r.adults,
                }
                for r in reservations
            ]
            report_data['summary'] = {'total_arrivals': reservations.count()}

        elif report_type == 'DEPARTURE':
            reservations = Reservation.objects.filter(
                hotel=prop,
                check_out_date__range=[start_date, end_date]
            ).select_related('guest').order_by('check_out_date')
            report_data['data'] = [
                {
                    'confirmation_number': r.confirmation_number,
                    'guest': f"{r.guest.first_name} {r.guest.last_name}",
                    'check_in_date': r.check_in_date,
                    'check_out_date': r.check_out_date,
                    'status': r.status,
                }
                for r in reservations
            ]
            report_data['summary'] = {'total_departures': reservations.count()}

        elif report_type == 'IN_HOUSE':
            reservations = Reservation.objects.filter(
                hotel=prop,
                status=Reservation.Status.CHECKED_IN,
                check_in_date__lte=end_date,
                check_out_date__gte=start_date,
            ).select_related('guest').order_by('check_in_date')
            report_data['data'] = [
                {
                    'confirmation_number': r.confirmation_number,
                    'guest': f"{r.guest.first_name} {r.guest.last_name}",
                    'check_in_date': r.check_in_date,
                    'check_out_date': r.check_out_date,
                    'nights': r.nights,
                }
                for r in reservations
            ]
            report_data['summary'] = {'total_in_house': reservations.count()}

        elif report_type in ('RESERVATION', 'FORECAST'):
            reservations = Reservation.objects.filter(
                hotel=prop,
                check_in_date__range=[start_date, end_date]
            ).select_related('guest').order_by('check_in_date')
            report_data['data'] = [
                {
                    'confirmation_number': r.confirmation_number,
                    'guest': f"{r.guest.first_name} {r.guest.last_name}",
                    'check_in_date': r.check_in_date,
                    'check_out_date': r.check_out_date,
                    'status': r.status,
                    'source': r.source,
                    'total_amount': str(r.total_amount),
                }
                for r in reservations
            ]
            report_data['summary'] = {
                'total_reservations': reservations.count(),
                'total_revenue': reservations.aggregate(
                    total=Sum('total_amount', filter=WORTH)
                )['total'],
            }

        elif report_type == 'PRODUCTION':
            reservations = Reservation.objects.filter(
                hotel=prop,
                check_in_date__range=[start_date, end_date]
            )
            report_data['data'] = list(
                reservations.values('source').annotate(
                    count=Count('id'),
                    revenue=Sum('total_amount', filter=WORTH)
                ).order_by('-revenue')
            )
            report_data['summary'] = {
                'total_reservations': reservations.count(),
                'total_revenue': reservations.aggregate(
                    total=Sum('total_amount', filter=WORTH)
                )['total'],
            }

        elif report_type == 'AUDIT':
            audits = NightAudit.objects.filter(
                property=prop,
                business_date__range=[start_date, end_date]
            ).order_by('business_date')
            report_data['data'] = NightAuditSerializer(audits, many=True).data
            report_data['summary'] = audits.aggregate(
                total_revenue=Sum('total_revenue'),
                total_payments=Sum('payments_collected'),
            )

        else:
            # HOUSEKEEPING, CUSTOM
            stats = daily_statistics(prop, start_date, end_date)
            report_data['data'] = DailyStatisticsSerializer(stats, many=True).data

        return Response(report_data)


# ===== Night Audit =====

class NightAuditListCreateView(FinancialRedactionMixin, generics.ListCreateAPIView):
    """List all night audits or create new audit."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = NightAuditSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['status']
    ordering_fields = ['business_date']
    ordering = ['-business_date']
    
    def get_queryset(self):
        queryset = NightAudit.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('property', 'completed_by').prefetch_related('logs')
        
        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        business_date = parse_date(self.request.query_params, 'business_date')
        
        if business_date:
            queryset = queryset.filter(business_date=business_date)
        if start_date:
            queryset = queryset.filter(business_date__gte=start_date)
        if end_date:
            queryset = queryset.filter(business_date__lte=end_date)
        
        return queryset
    
    def perform_create(self, serializer):
        from django.db import IntegrityError
        from rest_framework.exceptions import ValidationError as DRFValidationError
        try:
            serializer.save(property=self.request.user.assigned_property)
        except IntegrityError:
            raise DRFValidationError(
                {'non_field_errors': ['A night audit for this property and business date already exists.']}
            )


class NightAuditDetailView(FinancialRedactionMixin, generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a night audit."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = NightAuditSerializer
    
    def get_queryset(self):
        return NightAudit.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('property', 'completed_by').prefetch_related('logs')

    def perform_destroy(self, instance):
        # A completed audit is part of the books - use rollback, not delete
        if instance.status == 'COMPLETED':
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('A completed night audit cannot be deleted.')
        instance.delete()


class PendingNightAuditsView(FinancialRedactionMixin, generics.ListAPIView):
    """List pending night audits."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    serializer_class = NightAuditSerializer
    
    def get_queryset(self):
        return NightAudit.objects.filter(
            property=self.request.user.assigned_property,
            status='PENDING'
        ).select_related('property').order_by('business_date')


class StartNightAuditView(FinancialRedactionMixin, APIView):
    """Start a night audit process."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def post(self, request, pk):
        try:
            from django.utils import timezone
            audit = NightAudit.objects.get(
                pk=pk,
                property=request.user.assigned_property
            )
            
            if audit.status != 'PENDING':
                return Response(
                    {'error': 'Audit is not in pending status'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            audit.status = 'IN_PROGRESS'
            audit.started_at = timezone.now()
            with transaction.atomic():
                audit.save()
                AuditLog.objects.create(
                    night_audit=audit,
                    step='STARTED',
                    message=f'Audit started by {request.user.get_full_name()}'
                )
            
            serializer = NightAuditSerializer(audit)
            return Response(serializer.data)
            
        except NightAudit.DoesNotExist:
            return Response(
                {'error': 'Night audit not found'},
                status=status.HTTP_404_NOT_FOUND
            )


class CompleteNightAuditView(FinancialRedactionMixin, APIView):
    """Complete a night audit process."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def post(self, request, pk):
        try:
            from django.utils import timezone
            audit = NightAudit.objects.get(
                pk=pk,
                property=request.user.assigned_property
            )
            
            if audit.status != 'IN_PROGRESS':
                return Response(
                    {'error': 'Audit is not in progress'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            audit.status = 'COMPLETED'
            audit.completed_at = timezone.now()
            audit.completed_by = request.user
            with transaction.atomic():
                audit.save()
                AuditLog.objects.create(
                    night_audit=audit,
                    step='COMPLETED',
                    message=f'Audit completed by {request.user.get_full_name()}'
                )
            
            serializer = NightAuditSerializer(audit)
            return Response(serializer.data)
            
        except NightAudit.DoesNotExist:
            return Response(
                {'error': 'Night audit not found'},
                status=status.HTTP_404_NOT_FOUND
            )


# ===== Audit Logs =====

class AuditLogListView(generics.ListAPIView):
    """List audit logs for a night audit."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    serializer_class = AuditLogSerializer
    
    def get_queryset(self):
        audit_id = self.kwargs.get('audit_id')
        return AuditLog.objects.filter(
            night_audit_id=audit_id,
            night_audit__property=self.request.user.assigned_property
        ).order_by('created_at')


# ===== Dashboard & Stats =====

class NightAuditDashboardView(FinancialRedactionMixin, APIView):
    """Get night audit dashboard statistics."""
    permission_classes = [IsAuthenticated, IsAccountantOrAbove]
    
    def get(self, request):
        property_obj = request.user.assigned_property
        today = timezone.localdate()
        
        # Get last audit
        last_audit = NightAudit.objects.filter(
            property=property_obj
        ).order_by('-business_date').first()
        
        # Statistics
        pending = NightAudit.objects.filter(
            property=property_obj,
            status='PENDING'
        ).count()
        
        # This month statistics
        completed_this_month = NightAudit.objects.filter(
            property=property_obj,
            status='COMPLETED',
            business_date__year=today.year,
            business_date__month=today.month
        )
        
        completed_count = completed_this_month.count()
        
        # Average duration
        avg_duration = 0
        if completed_count > 0:
            audits_with_duration = completed_this_month.filter(
                started_at__isnull=False,
                completed_at__isnull=False
            )
            if audits_with_duration.exists():
                total_seconds = sum([
                    (audit.completed_at - audit.started_at).total_seconds()
                    for audit in audits_with_duration
                ])
                avg_duration = round(total_seconds / audits_with_duration.count() / 60, 2)
        
        # Total revenue this month
        revenue = completed_this_month.aggregate(
            total=Sum('total_revenue')
        )['total'] or 0
        
        data = {
            'last_audit_date': last_audit.business_date if last_audit else None,
            'last_audit_status': last_audit.status if last_audit else 'NONE',
            'pending_audits': pending,
            'completed_this_month': completed_count,
            'avg_duration_minutes': avg_duration,
            'total_revenue_this_month': revenue
        }
        
        serializer = NightAuditSummarySerializer(data)
        return Response(serializer.data)
