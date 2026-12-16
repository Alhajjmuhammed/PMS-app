"""
Views for Maintenance Module
"""
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from django.utils import timezone
from django.db import transaction
from django.db.models import Q, Count
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from apps.maintenance.models import MaintenanceRequest, Asset, MaintenanceLog
from apps.accounts.models import User
from apps.notifications.events import tell_staff
from .maintenance_serializers import (
    MaintenanceRequestSerializer,
    AssetSerializer,
    MaintenanceLogSerializer,
    MaintenanceDashboardSerializer,
    MaintenanceRequestAssignSerializer
)
from api.permissions import IsAdminOrManager, IsMaintenanceStaff, IsFrontDeskOrMaintenance
from api.object_perms import assignable_staff, check_mt_request, mt_scope, mt_supervises, require_mt_assign
from api.perms import has_perm
from rest_framework.exceptions import ValidationError as DRFValidationError
from api.params import parse_date


def _staff_member(request, assigned_to_id):
    """A user of the request user's property, or a 400."""
    from api.params import to_id
    try:
        return User.objects.get(id=to_id(assigned_to_id), assigned_property=request.user.assigned_property)
    except (User.DoesNotExist, ValueError, TypeError):
        raise DRFValidationError({'assigned_to': 'Staff member not found at your property.'})


def assign_request(request, maintenance_request, assigned_to, set_assigned=False):
    """
    Assign a request (assign endpoint and PUT/PATCH of assigned_to). set_assigned: the
    assign endpoint always moves the request to ASSIGNED; an edit only moves PENDING ones.
    """
    maintenance_request.assigned_to = assigned_to
    maintenance_request.assigned_at = timezone.now()
    if set_assigned or maintenance_request.status == 'PENDING':
        maintenance_request.status = 'ASSIGNED'
    maintenance_request.save()
    MaintenanceLog.objects.create(
        request=maintenance_request,
        action=f"Assigned to {assigned_to.get_full_name()}",
        user=request.user
    )


def next_request_number():
    """Generate the next globally unique maintenance request number (MR-000001)."""
    last_request = MaintenanceRequest.objects.exclude(
        request_number=''
    ).order_by('-id').first()

    if last_request:
        try:
            last_num = int(last_request.request_number.split('-')[-1])
        except (ValueError, IndexError):
            last_num = MaintenanceRequest.objects.exclude(request_number='').count()
        return f"MR-{last_num + 1:06d}"
    return "MR-000001"


# ===== Maintenance Requests =====

class MaintenanceRequestListCreateView(generics.ListCreateAPIView):
    """List all maintenance requests or create new request."""
    serializer_class = MaintenanceRequestSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['status', 'priority', 'request_type', 'assigned_to', 'room']
    search_fields = ['request_number', 'title', 'description', 'location']
    ordering_fields = ['created_at', 'priority', 'status', 'completed_at']
    ordering = ['-created_at']

    required_perms = {'GET': 'maintenance.view', 'POST': 'maintenance.report'}

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), IsFrontDeskOrMaintenance()]
        return [IsAuthenticated(), IsMaintenanceStaff()]
    
    def get_queryset(self):
        queryset = MaintenanceRequest.objects.filter(
            property=self.request.user.assigned_property
        ).select_related(
            'room', 'assigned_to', 'reported_by', 'property'
        ).prefetch_related('logs')

        # Without "All maintenance requests": own (reported / assigned) + the open pool
        queryset = mt_scope(self.request.user, queryset)

        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')

        if start_date:
            queryset = queryset.filter(created_at__date__gte=start_date)
        if end_date:
            queryset = queryset.filter(created_at__date__lte=end_date)

        return queryset
    
    def perform_create(self, serializer):
        request_number = next_request_number()
        
        # Optional inline assignment on create: assigning somebody needs
        # maintenance.assign; a technician may take his own report.
        assigned_to_id = self.request.data.get('assigned_to')
        extra = {}
        if assigned_to_id:
            assigned_user = _staff_member(self.request, assigned_to_id)
            user = self.request.user
            if not (assigned_user.pk == user.pk and has_perm(user, 'maintenance.work')):
                require_mt_assign(user)
            extra['assigned_to'] = assigned_user
            extra['assigned_at'] = timezone.now()
            extra['status'] = 'ASSIGNED'

        serializer.save(
            property=self.request.user.assigned_property,
            reported_by=self.request.user,
            request_number=request_number,
            **extra
        )


class MaintenanceRequestDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update or delete a maintenance request. Without maintenance.supervise
    only requests you reported or are assigned to (plus the pool, read-only); changing
    ``assigned_to`` needs maintenance.assign (api/object_perms.py).
    """
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'GET': 'maintenance.view', 'PUT': 'maintenance.work', 'PATCH': 'maintenance.work',
                      'DELETE': 'maintenance.manage'}
    serializer_class = MaintenanceRequestSerializer
    
    def get_queryset(self):
        qs = MaintenanceRequest.objects.filter(
            property=self.request.user.assigned_property
        ).select_related(
            'room', 'assigned_to', 'reported_by', 'property'
        ).prefetch_related('logs')
        return mt_scope(self.request.user, qs)

    @transaction.atomic
    def perform_update(self, serializer):
        request = self.request
        instance = serializer.instance
        check_mt_request(request.user, instance)
        new_assignee = None
        if 'assigned_to' in request.data:
            require_mt_assign(request.user)
            raw = request.data.get('assigned_to')
            if raw in (None, ''):
                raise DRFValidationError({'assigned_to': 'Choose the staff member to assign.'})
            new_assignee = _staff_member(request, raw)
        obj = serializer.save()
        if new_assignee is not None and new_assignee.pk != instance.assigned_to_id:
            assign_request(request, obj, new_assignee)


class PendingMaintenanceView(generics.ListAPIView):
    """List pending maintenance requests."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'GET': 'maintenance.view'}
    serializer_class = MaintenanceRequestSerializer
    
    def get_queryset(self):
        queryset = MaintenanceRequest.objects.filter(
            property=self.request.user.assigned_property,
            status='PENDING'
        ).select_related('room', 'reported_by')

        # Without "All maintenance requests" only the unassigned pool
        if not mt_supervises(self.request.user):
            queryset = queryset.filter(assigned_to__isnull=True)

        return queryset.order_by('-priority', 'created_at')


class MyMaintenanceTasksView(generics.ListAPIView):
    """List maintenance tasks assigned to current user."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    serializer_class = MaintenanceRequestSerializer
    
    def get_queryset(self):
        qs = MaintenanceRequest.objects.filter(
            assigned_to=self.request.user,
            status__in=['ASSIGNED', 'IN_PROGRESS']
        )
        # Multi-tenancy: defensive filter by property
        if self.request.user.assigned_property:
            qs = qs.filter(property=self.request.user.assigned_property)
        return qs.select_related('room').order_by('-priority', 'created_at')


class EmergencyMaintenanceView(generics.ListAPIView):
    """List emergency maintenance requests."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'GET': 'maintenance.view'}
    serializer_class = MaintenanceRequestSerializer
    
    def get_queryset(self):
        queryset = MaintenanceRequest.objects.filter(
            property=self.request.user.assigned_property,
            priority='EMERGENCY',
            status__in=['PENDING', 'ASSIGNED', 'IN_PROGRESS']
        ).select_related('room', 'assigned_to')

        # Without "All maintenance requests": own + pool
        queryset = mt_scope(self.request.user, queryset)

        return queryset.order_by('created_at')


class AssignMaintenanceView(APIView):
    """Assign maintenance request to a technician."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    required_perms = {'POST': 'maintenance.assign'}

    @transaction.atomic
    def post(self, request, pk):
        try:
            maintenance_request = MaintenanceRequest.objects.get(
                pk=pk,
                property=request.user.assigned_property
            )
            
            assigned_to_id = request.data.get('assigned_to')
            if not assigned_to_id:
                return Response(
                    {'error': 'assigned_to is required'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            from api.params import to_id
            if to_id(assigned_to_id) is None:
                return Response(
                    {'error': 'assigned_to must be a user id'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            try:
                assigned_to = User.objects.get(
                    id=to_id(assigned_to_id),
                    assigned_property=request.user.assigned_property
                )
            except User.DoesNotExist:
                return Response(
                    {'error': 'User not found'},
                    status=status.HTTP_404_NOT_FOUND
                )
            
            assign_request(request, maintenance_request, assigned_to, set_assigned=True)
            
            serializer = MaintenanceRequestSerializer(maintenance_request)
            return Response(serializer.data)
            
        except MaintenanceRequest.DoesNotExist:
            return Response(
                {'error': 'Maintenance request not found'},
                status=status.HTTP_404_NOT_FOUND
            )


class AssignableMaintenanceStaffView(APIView):
    """
    GET /maintenance/assignable-staff/: active staff of the property who can do
    maintenance work (maintenance.work) - the "assign to" picker. Needs maintenance.assign.
    """
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    required_perms = {'GET': 'maintenance.assign'}

    def get(self, request):
        return Response(assignable_staff(request, 'maintenance.work'))


class BulkAssignMaintenanceView(APIView):
    """Bulk assign multiple maintenance requests."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    required_perms = {'POST': 'maintenance.assign'}

    @transaction.atomic
    def post(self, request):
        serializer = MaintenanceRequestAssignSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        data = serializer.validated_data
        try:
            assigned_to = User.objects.get(
                id=data['assigned_to'],
                assigned_property=request.user.assigned_property
            )
        except User.DoesNotExist:
            return Response(
                {'error': 'User not found in your property'},
                status=status.HTTP_404_NOT_FOUND
            )
        
        requests = MaintenanceRequest.objects.filter(
            id__in=data['requests'],
            property=request.user.assigned_property
        )
        
        updated_count = 0
        for req in requests:
            req.assigned_to = assigned_to
            req.assigned_at = timezone.now()
            req.status = 'ASSIGNED'
            req._told_together = True   # one notification for all of them
            req.save()
            
            MaintenanceLog.objects.create(
                request=req,
                action=f"Bulk assigned to {assigned_to.get_full_name()}",
                user=request.user
            )
            updated_count += 1
        tell_staff('requests_given', [req.pk for req in requests], assigned_to.pk, request.user.pk)
        
        return Response({
            'message': f'Assigned {updated_count} requests to {assigned_to.get_full_name()}',
            'count': updated_count
        })


class StartMaintenanceView(APIView):
    """Start working on maintenance request."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'POST': 'maintenance.work'}

    @transaction.atomic
    def post(self, request, pk):
        try:
            maintenance_request = MaintenanceRequest.objects.get(
                pk=pk,
                property=request.user.assigned_property
            )
            check_mt_request(request.user, maintenance_request, allow_pool=True)
            
            if maintenance_request.status not in ['PENDING', 'ASSIGNED']:
                return Response(
                    {'error': 'Request cannot be started'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            maintenance_request.status = 'IN_PROGRESS'
            maintenance_request.started_at = timezone.now()
            if not maintenance_request.assigned_to:
                maintenance_request.assigned_to = request.user
                maintenance_request.assigned_at = timezone.now()
            maintenance_request.save()
            
            MaintenanceLog.objects.create(
                request=maintenance_request,
                action="Work started",
                user=request.user
            )
            
            serializer = MaintenanceRequestSerializer(maintenance_request)
            return Response(serializer.data)
            
        except MaintenanceRequest.DoesNotExist:
            return Response(
                {'error': 'Maintenance request not found'},
                status=status.HTTP_404_NOT_FOUND
            )


class CompleteMaintenanceView(APIView):
    """Complete maintenance request."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'POST': 'maintenance.work'}

    @transaction.atomic
    def post(self, request, pk):
        try:
            maintenance_request = MaintenanceRequest.objects.get(
                pk=pk,
                property=request.user.assigned_property
            )
            check_mt_request(request.user, maintenance_request)
            
            if maintenance_request.status not in ('PENDING', 'ASSIGNED', 'IN_PROGRESS', 'ON_HOLD'):
                return Response(
                    {'error': f'Request cannot be completed from status {maintenance_request.status}'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Optional cost details - must be numbers >= 0
            costs = {}
            for field in ('parts_cost', 'labor_hours'):
                raw = request.data.get(field)
                if raw in (None, ''):
                    continue
                try:
                    value = Decimal(str(raw))
                except (InvalidOperation, ValueError, TypeError):
                    value = None
                limit = Decimal('99999999.99') if field == 'parts_cost' else Decimal('999.99')
                if value is None or not value.is_finite() or value < 0 or value > limit:
                    return Response(
                        {'error': f'{field} must be a number between 0 and {limit}'},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                costs[field] = value
            
            resolution_notes = request.data.get('resolution_notes')
            if not resolution_notes:
                return Response(
                    {'error': 'resolution_notes is required'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            maintenance_request.status = 'COMPLETED'
            maintenance_request.completed_at = timezone.now()
            maintenance_request.resolution_notes = resolution_notes
            
            for field, value in costs.items():
                setattr(maintenance_request, field, value)
            
            maintenance_request.save()
            
            # Update room status if needed
            if maintenance_request.room and maintenance_request.room.status == 'OOO':
                maintenance_request.room.status = 'VD'
                maintenance_request.room.save()
            
            MaintenanceLog.objects.create(
                request=maintenance_request,
                action="Work completed",
                notes=resolution_notes,
                user=request.user
            )
            
            serializer = MaintenanceRequestSerializer(maintenance_request)
            return Response(serializer.data)
            
        except MaintenanceRequest.DoesNotExist:
            return Response(
                {'error': 'Maintenance request not found'},
                status=status.HTTP_404_NOT_FOUND
            )


class ClaimMaintenanceView(APIView):
    """Self-assign (claim) an unassigned pool request. Race-condition safe."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'POST': 'maintenance.work'}

    def post(self, request, pk):
        with transaction.atomic():
            try:
                maintenance_request = MaintenanceRequest.objects.select_for_update(no_key=True).get(
                    pk=pk,
                    property=request.user.assigned_property,
                    assigned_to__isnull=True,
                    status='PENDING'
                )
            except MaintenanceRequest.DoesNotExist:
                return Response(
                    {'error': 'Request is no longer available — someone else may have claimed it first.'},
                    status=status.HTTP_409_CONFLICT
                )

            maintenance_request.assigned_to = request.user
            maintenance_request.assigned_at = timezone.now()
            maintenance_request.status = 'ASSIGNED'
            maintenance_request._taken_by_id = request.user.pk   # he knows
            maintenance_request.save()

            MaintenanceLog.objects.create(
                request=maintenance_request,
                action=f"Self-assigned by {request.user.get_full_name() or request.user.email}",
                user=request.user
            )

            serializer = MaintenanceRequestSerializer(maintenance_request)
            return Response(serializer.data)


class OnHoldMaintenanceView(APIView):
    """Put a maintenance request on hold (e.g. waiting for parts)."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'POST': 'maintenance.work'}

    @transaction.atomic
    def post(self, request, pk):
        try:
            maintenance_request = MaintenanceRequest.objects.get(
                pk=pk,
                property=request.user.assigned_property
            )
            check_mt_request(request.user, maintenance_request)

            if maintenance_request.status != 'IN_PROGRESS':
                return Response(
                    {'error': 'Only IN_PROGRESS requests can be put on hold'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            reason = request.data.get('reason', '')
            maintenance_request.status = 'ON_HOLD'
            maintenance_request.save()

            MaintenanceLog.objects.create(
                request=maintenance_request,
                action=f"Put on hold{': ' + reason if reason else ''}",
                user=request.user
            )

            serializer = MaintenanceRequestSerializer(maintenance_request)
            return Response(serializer.data)

        except MaintenanceRequest.DoesNotExist:
            return Response(
                {'error': 'Maintenance request not found'},
                status=status.HTTP_404_NOT_FOUND
            )


class ResumeMaintenanceView(APIView):
    """Resume a maintenance request that was on hold."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'POST': 'maintenance.work'}

    @transaction.atomic
    def post(self, request, pk):
        try:
            maintenance_request = MaintenanceRequest.objects.get(
                pk=pk,
                property=request.user.assigned_property
            )
            check_mt_request(request.user, maintenance_request)

            if maintenance_request.status != 'ON_HOLD':
                return Response(
                    {'error': 'Only ON_HOLD requests can be resumed'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            maintenance_request.status = 'IN_PROGRESS'
            maintenance_request.save()

            MaintenanceLog.objects.create(
                request=maintenance_request,
                action="Work resumed",
                user=request.user
            )

            serializer = MaintenanceRequestSerializer(maintenance_request)
            return Response(serializer.data)

        except MaintenanceRequest.DoesNotExist:
            return Response(
                {'error': 'Maintenance request not found'},
                status=status.HTTP_404_NOT_FOUND
            )


# ===== Assets =====

class AssetListCreateView(generics.ListCreateAPIView):
    """List all assets or create new asset."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    serializer_class = AssetSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['category', 'room', 'is_active']
    search_fields = ['name', 'code', 'brand', 'model', 'serial_number']
    ordering_fields = ['name', 'purchase_date', 'current_value']
    ordering = ['name']
    
    def get_queryset(self):
        return Asset.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('room', 'property')
    
    def perform_create(self, serializer):
        serializer.save(property=self.request.user.assigned_property)


class AssetDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete an asset."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = AssetSerializer
    
    def get_queryset(self):
        return Asset.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('room', 'property')


class AssetsByRoomView(generics.ListAPIView):
    """Get assets for a specific room."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    serializer_class = AssetSerializer
    
    def get_queryset(self):
        room_id = self.kwargs.get('room_id')
        return Asset.objects.filter(
            room_id=room_id,
            property=self.request.user.assigned_property
        )


class AssetsDueMaintenanceView(generics.ListAPIView):
    """List assets due for maintenance."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    serializer_class = AssetSerializer
    
    def get_queryset(self):
        today = timezone.localdate()
        return Asset.objects.filter(
            property=self.request.user.assigned_property,
            is_active=True,
            next_maintenance__lte=today
        ).order_by('next_maintenance')


# ===== Maintenance Logs =====

class MaintenanceLogListView(generics.ListAPIView):
    """List maintenance logs for a request (requests you may see)."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'GET': 'maintenance.view'}
    serializer_class = MaintenanceLogSerializer
    
    def get_queryset(self):
        request_id = self.kwargs.get('request_id')
        visible = mt_scope(self.request.user, MaintenanceRequest.objects.filter(
            property=self.request.user.assigned_property))
        return MaintenanceLog.objects.filter(
            request_id=request_id,
            request__in=visible
        ).select_related('user', 'request').order_by('-timestamp')


class MaintenanceLogCreateView(generics.CreateAPIView):
    """Create a new maintenance log entry (on requests you may work on)."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'POST': 'maintenance.work'}
    serializer_class = MaintenanceLogSerializer

    def perform_create(self, serializer):
        # The linked request must belong to the user's property (the serializer is
        # already limited to it by api/scoping.py) and be one he may work on.
        mr = serializer.validated_data.get('request')
        if mr is not None:
            if mr.property_id != getattr(self.request.user.assigned_property, 'pk', None):
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied('You cannot log against a request from another property.')
            check_mt_request(self.request.user, mr)
        serializer.save(user=self.request.user)


# ===== Dashboard & Stats =====

class MaintenanceDashboardView(APIView):
    """Get maintenance dashboard statistics."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'GET': 'maintenance.view'}
    
    def get(self, request):
        today = timezone.localdate()
        property_obj = request.user.assigned_property
        # Without "All maintenance requests": the user's own assigned requests only
        own_only = not mt_supervises(request.user)

        base_qs = MaintenanceRequest.objects.filter(property=property_obj)
        if own_only:
            base_qs = base_qs.filter(assigned_to=request.user)

        # Request statistics
        request_stats = base_qs.aggregate(
            pending=Count('id', filter=Q(status='PENDING')),
            assigned=Count('id', filter=Q(status='ASSIGNED')),
            in_progress=Count('id', filter=Q(status='IN_PROGRESS')),
            completed_today=Count('id', filter=Q(status='COMPLETED', completed_at__date=today)),
            emergency=Count('id', filter=Q(
                priority='EMERGENCY',
                status__in=['PENDING', 'ASSIGNED', 'IN_PROGRESS']
            ))
        )

        # Count overdue requests (emergency > 1h, high > 24h)
        one_hour_ago = timezone.now() - timedelta(hours=1)
        one_day_ago = timezone.now() - timedelta(days=1)

        overdue_emergency = base_qs.filter(
            priority='EMERGENCY',
            status__in=['PENDING', 'ASSIGNED'],
            created_at__lt=one_hour_ago
        ).count()

        overdue_high = base_qs.filter(
            priority='HIGH',
            status__in=['PENDING', 'ASSIGNED'],
            created_at__lt=one_day_ago
        ).count()

        overdue_requests = overdue_emergency + overdue_high
        
        # Asset statistics
        asset_stats = Asset.objects.filter(
            property=property_obj,
            is_active=True
        ).aggregate(
            total=Count('id'),
            due_maintenance=Count('id', filter=Q(next_maintenance__lte=today)),
            under_warranty=Count('id', filter=Q(warranty_expiry__gte=today))
        )
        
        # Average resolution time
        completed_requests = base_qs.filter(
            status='COMPLETED',
            started_at__isnull=False,
            completed_at__isnull=False
        )
        
        avg_resolution = 0
        if completed_requests.exists():
            total_seconds = sum([
                (req.completed_at - req.started_at).total_seconds()
                for req in completed_requests[:100]  # Limit for performance
            ])
            avg_resolution = round(total_seconds / completed_requests.count() / 3600, 2)
        
        # Pool = unassigned PENDING requests (property-wide, not role-filtered)
        pool_requests = MaintenanceRequest.objects.filter(
            property=property_obj,
            assigned_to__isnull=True,
            status='PENDING'
        ).count()

        data = {
            'pending_requests': request_stats['pending'] or 0,
            'assigned_requests': request_stats['assigned'] or 0,
            'in_progress_requests': request_stats['in_progress'] or 0,
            'completed_today': request_stats['completed_today'] or 0,
            'emergency_requests': request_stats['emergency'] or 0,
            'overdue_requests': overdue_requests,
            'pool_requests': pool_requests,
            'total_assets': asset_stats['total'] or 0,
            'assets_due_maintenance': asset_stats['due_maintenance'] or 0,
            'assets_under_warranty': asset_stats['under_warranty'] or 0,
            'avg_resolution_hours': avg_resolution
        }
        
        serializer = MaintenanceDashboardSerializer(data)
        return Response(serializer.data)
