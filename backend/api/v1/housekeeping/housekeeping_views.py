"""
Comprehensive Views for Housekeeping Module  
"""
from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters
from django.utils import timezone
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.core.exceptions import ValidationError
from django.db import transaction, DatabaseError
import logging

from apps.housekeeping.models import (
    HousekeepingTask,
    RoomInspection,
    LinenInventory,
    AmenityInventory,
    HousekeepingSchedule,
    StockMovement
)
from apps.rooms.models import Room
from apps.accounts.models import User
from apps.notifications.events import tell_staff
from .housekeeping_serializers import (
    HousekeepingTaskSerializer,
    RoomInspectionSerializer,
    LinenInventorySerializer,
    AmenityInventorySerializer,
    HousekeepingScheduleSerializer,
    StockMovementSerializer,
    TaskAssignmentSerializer
)
from api.permissions import IsAdminOrManager, IsHousekeepingStaff
from api.object_perms import assignable_staff, check_hk_task, hk_supervises
from api.perms import has_perm
from api.params import parse_date

logger = logging.getLogger(__name__)


# ===== Housekeeping Tasks =====

def by_urgency(tasks):
    """Work being done, then waiting work with the most urgent first, then what is finished (newest first)."""
    number = {'output_field': IntegerField()}
    return tasks.annotate(
        state_rank=Case(When(status='IN_PROGRESS', then=Value(0)), When(status='PENDING', then=Value(1)),
                        default=Value(2), **number),
        priority_rank=Case(
            When(~Q(status__in=('IN_PROGRESS', 'PENDING')), then=Value(0)),
            *[When(priority=p, then=Value(i)) for i, p in enumerate(('URGENT', 'HIGH', 'NORMAL', 'LOW'))],
            default=Value(9), **number),
    ).order_by(*TASK_ORDER)


TASK_ORDER = ('state_rank', 'priority_rank', '-scheduled_date', 'room__room_number', 'pk')


class HousekeepingTaskListCreateView(generics.ListCreateAPIView):
    """List all tasks or create new task."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    required_perms = {'GET': 'housekeeping.view', 'POST': 'housekeeping.tasks'}
    serializer_class = HousekeepingTaskSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['status', 'priority', 'task_type', 'assigned_to', 'room']
    search_fields = ['room__room_number', 'description', 'notes']
    ordering_fields = ['scheduled_date', 'priority', 'created_at']
    ordering = TASK_ORDER
    
    def get_queryset(self):
        queryset = HousekeepingTask.objects.filter(
            room__hotel=self.request.user.assigned_property
        ).select_related('room', 'assigned_to', 'created_by', 'inspected_by')
        
        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        
        if start_date:
            queryset = queryset.filter(scheduled_date__gte=start_date)
        if end_date:
            queryset = queryset.filter(scheduled_date__lte=end_date)
        
        return by_urgency(queryset)
    
    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class HousekeepingTaskDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update or delete a task. Changing / deleting somebody else's task needs
    housekeeping.supervise (api/object_perms.py).
    """
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    required_perms = {'GET': 'housekeeping.view', 'PUT': 'housekeeping.tasks', 'PATCH': 'housekeeping.tasks',
                      'DELETE': 'housekeeping.tasks'}
    serializer_class = HousekeepingTaskSerializer
    
    def get_queryset(self):
        return HousekeepingTask.objects.filter(
            room__hotel=self.request.user.assigned_property
        ).select_related('room', 'assigned_to', 'created_by', 'inspected_by')

    def perform_update(self, serializer):
        check_hk_task(self.request.user, serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        check_hk_task(self.request.user, instance)
        instance.delete()


class TodayTasksView(generics.ListAPIView):
    """List today's tasks."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    serializer_class = HousekeepingTaskSerializer
    
    def get_queryset(self):
        today = timezone.localdate()
        return by_urgency(HousekeepingTask.objects.filter(
            room__hotel=self.request.user.assigned_property,
            scheduled_date=today
        ).select_related('room', 'assigned_to', 'created_by', 'inspected_by'))


class MyTasksView(generics.ListAPIView):
    """List tasks assigned to current user."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    serializer_class = HousekeepingTaskSerializer
    
    def get_queryset(self):
        qs = HousekeepingTask.objects.filter(
            assigned_to=self.request.user,
            status__in=['PENDING', 'IN_PROGRESS']
        )
        # Multi-tenancy: defensive filter by property
        if self.request.user.assigned_property:
            qs = qs.filter(room__hotel=self.request.user.assigned_property)
        return by_urgency(qs.select_related('room', 'assigned_to', 'created_by', 'inspected_by'))


class StartTaskView(APIView):
    """Mark task as started (own tasks only unless housekeeping.supervise)."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    required_perms = {'POST': 'housekeeping.work'}
    
    def post(self, request, pk):
        try:
            task = HousekeepingTask.objects.get(
                pk=pk,
                room__hotel=request.user.assigned_property
            )
            check_hk_task(request.user, task, allow_unassigned=True)
            
            if task.status != 'PENDING':
                return Response(
                    {'error': 'Task is not in pending status'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            task.status = 'IN_PROGRESS'
            task.started_at = timezone.now()
            if task.assigned_to_id is None:
                task.assigned_to = request.user   # taking an unassigned task
            task.save()
            
            serializer = HousekeepingTaskSerializer(task)
            return Response(serializer.data)
            
        except HousekeepingTask.DoesNotExist:
            return Response(
                {'error': 'Task not found'},
                status=status.HTTP_404_NOT_FOUND
            )


class CompleteTaskView(APIView):
    """Mark task as completed (own tasks only unless housekeeping.supervise)."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    required_perms = {'POST': 'housekeeping.work'}

    @transaction.atomic
    def post(self, request, pk):
        try:
            task = HousekeepingTask.objects.get(
                pk=pk,
                room__hotel=request.user.assigned_property
            )
            check_hk_task(request.user, task)
            
            if task.status not in ('PENDING', 'IN_PROGRESS'):
                return Response(
                    {'error': f'Task cannot be completed from status {task.status}'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            task.status = 'COMPLETED'
            task.completed_at = timezone.now()

            # Update room status to Clean when a cleaning task completes
            if task.task_type == 'CLEANING':
                if task.room.status == 'VD':
                    task.room.status = 'VC'
                    task.room.save()
                elif task.room.status == 'OD':
                    task.room.status = 'OC'
                    task.room.save()

            task.save()
            
            serializer = HousekeepingTaskSerializer(task)
            return Response(serializer.data)
            
        except HousekeepingTask.DoesNotExist:
            return Response(
                {'error': 'Task not found'},
                status=status.HTTP_404_NOT_FOUND
            )


class AssignableHousekeepingStaffView(APIView):
    """
    GET /housekeeping/assignable-staff/: active staff of the property who can do
    housekeeping tasks (housekeeping.work) - the "assign to" picker. Needs
    housekeeping.tasks (whoever may create / assign tasks; housekeeping.manage implies it).
    """
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    required_perms = {'GET': 'housekeeping.tasks'}

    def get(self, request):
        return Response(assignable_staff(request, 'housekeeping.work'))


class BulkTaskAssignView(APIView):
    """Assign tasks to multiple rooms."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def post(self, request):
        serializer = TaskAssignmentSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        data = serializer.validated_data
        rooms = Room.objects.filter(
            id__in=data['rooms'],
            hotel=request.user.assigned_property
        )
        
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
        
        created_tasks = []
        with transaction.atomic():
            for room in rooms:
                task = HousekeepingTask(
                    room=room,
                    task_type=data['task_type'],
                    assigned_to=assigned_to,
                    scheduled_date=data['scheduled_date'],
                    priority=data['priority'],
                    notes=data.get('description', ''),
                    created_by=request.user
                )
                task._told_together = True   # one notification for all of them
                task.save()
                created_tasks.append(task)
        tell_staff('tasks_given', [task.pk for task in created_tasks], assigned_to.pk, request.user.pk)
        
        response_serializer = HousekeepingTaskSerializer(created_tasks, many=True)
        return Response({
            'message': f'Created {len(created_tasks)} tasks',
            'tasks': response_serializer.data
        }, status=status.HTTP_201_CREATED)


# ===== Room Inspections =====

class RoomInspectionListCreateView(generics.ListCreateAPIView):
    """List all inspections or create new inspection."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    serializer_class = RoomInspectionSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['room', 'inspector', 'passed']
    ordering_fields = ['inspection_date']
    ordering = ['-inspection_date']
    
    def get_queryset(self):
        queryset = RoomInspection.objects.filter(
            room__hotel=self.request.user.assigned_property
        ).select_related('room', 'inspector')
        
        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        
        if start_date:
            queryset = queryset.filter(inspection_date__gte=start_date)
        if end_date:
            queryset = queryset.filter(inspection_date__lte=end_date)
        
        return queryset


class RoomInspectionDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete an inspection."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    serializer_class = RoomInspectionSerializer
    
    def get_queryset(self):
        return RoomInspection.objects.filter(
            room__hotel=self.request.user.assigned_property
        ).select_related('room', 'inspector')


class InspectionsByRoomView(generics.ListAPIView):
    """Get inspection history for a specific room."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    serializer_class = RoomInspectionSerializer
    
    def get_queryset(self):
        room_id = self.kwargs.get('room_id')
        return RoomInspection.objects.filter(
            room_id=room_id,
            room__hotel=self.request.user.assigned_property
        ).select_related('room', 'inspector').order_by('-inspection_date')


# ===== Linen Inventory =====

class LinenInventoryListCreateView(generics.ListCreateAPIView):
    """List all linen inventory or create new item."""
    serializer_class = LinenInventorySerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), IsAdminOrManager()]
        return [IsAuthenticated(), IsHousekeepingStaff()]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['linen_type']
    search_fields = ['linen_type']
    ordering_fields = ['linen_type', 'quantity_total']
    ordering = ['linen_type']
    
    def get_queryset(self):
        return LinenInventory.objects.filter(
            hotel=self.request.user.assigned_property
        )
    
    def perform_create(self, serializer):
        if self.request.user.assigned_property is None:
            from rest_framework.exceptions import ValidationError as DRFValidationError
            raise DRFValidationError('Your account is not assigned to a property.')
        serializer.save(hotel=self.request.user.assigned_property)


class LinenInventoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete linen inventory."""
    serializer_class = LinenInventorySerializer

    def get_permissions(self):
        if self.request.method in ('PUT', 'PATCH', 'DELETE'):
            return [IsAuthenticated(), IsAdminOrManager()]
        return [IsAuthenticated(), IsHousekeepingStaff()]

    def get_queryset(self):
        return LinenInventory.objects.filter(
            hotel=self.request.user.assigned_property
        )


class LowLinenStockView(generics.ListAPIView):
    """List linen items below reorder level."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    serializer_class = LinenInventorySerializer
    
    def get_queryset(self):
        from django.db.models import F
        return LinenInventory.objects.filter(
            hotel=self.request.user.assigned_property,
            quantity_total__lte=F('reorder_level')
        )


# ===== Amenity Inventory =====

class AmenityInventoryListCreateView(generics.ListCreateAPIView):
    """List all amenity inventory or create new item."""
    serializer_class = AmenityInventorySerializer

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), IsAdminOrManager()]
        return [IsAuthenticated(), IsHousekeepingStaff()]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['category']
    search_fields = ['name', 'code']
    ordering_fields = ['name', 'quantity']
    ordering = ['name']
    
    def get_queryset(self):
        return AmenityInventory.objects.filter(
            hotel=self.request.user.assigned_property
        )
    
    def perform_create(self, serializer):
        if self.request.user.assigned_property is None:
            from rest_framework.exceptions import ValidationError as DRFValidationError
            raise DRFValidationError('Your account is not assigned to a property.')
        serializer.save(hotel=self.request.user.assigned_property)


class AmenityInventoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete amenity inventory."""
    serializer_class = AmenityInventorySerializer

    def get_permissions(self):
        if self.request.method in ('PUT', 'PATCH', 'DELETE'):
            return [IsAuthenticated(), IsAdminOrManager()]
        return [IsAuthenticated(), IsHousekeepingStaff()]

    def get_queryset(self):
        return AmenityInventory.objects.filter(
            hotel=self.request.user.assigned_property
        )


class LowAmenityStockView(generics.ListAPIView):
    """List amenity items that need reordering."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    serializer_class = AmenityInventorySerializer
    
    def get_queryset(self):
        from django.db.models import F
        return AmenityInventory.objects.filter(
            hotel=self.request.user.assigned_property,
            quantity__lte=F('reorder_level')
        ).order_by('quantity')


# ===== Housekeeping Schedules =====

class HousekeepingScheduleListCreateView(generics.ListCreateAPIView):
    """List all schedules or create new schedule."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = HousekeepingScheduleSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['user', 'assigned_floor']
    ordering_fields = ['date', 'shift_start']
    ordering = ['date', 'shift_start']
    
    def get_queryset(self):
        queryset = HousekeepingSchedule.objects.filter(
            user__assigned_property=self.request.user.assigned_property
        ).select_related('user')
        
        # Filter by date range
        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')
        
        if start_date:
            queryset = queryset.filter(date__gte=start_date)
        if end_date:
            queryset = queryset.filter(date__lte=end_date)
        
        return queryset


class HousekeepingScheduleDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a schedule."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = HousekeepingScheduleSerializer
    
    def get_queryset(self):
        return HousekeepingSchedule.objects.filter(
            user__assigned_property=self.request.user.assigned_property
        ).select_related('user')


# ===== Stock Movements =====

class StockMovementListCreateView(generics.ListCreateAPIView):
    """List all stock movements or create new movement."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    required_perms = {'GET': 'housekeeping.view', 'POST': 'housekeeping.stock'}
    serializer_class = StockMovementSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = ['movement_type', 'created_by']
    ordering_fields = ['created_at']
    ordering = ['-created_at']
    
    def get_queryset(self):
        queryset = StockMovement.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('created_by', 'amenity_inventory', 'linen_inventory')

        # Without "All housekeeping work" / stock management people only see the
        # movements they recorded themselves
        if not sees_all_stock_movements(self.request.user):
            queryset = queryset.filter(created_by=self.request.user)

        start_date = parse_date(self.request.query_params, 'start_date')
        end_date = parse_date(self.request.query_params, 'end_date')

        if start_date:
            queryset = queryset.filter(created_at__date__gte=start_date)
        if end_date:
            queryset = queryset.filter(created_at__date__lte=end_date)

        return queryset
    
    @transaction.atomic
    def perform_create(self, serializer):
        movement_type = serializer.validated_data.get('movement_type')
        # User always submits a positive number; we store it signed so the log
        # is self-describing: +N = stock increased, -N = stock decreased.
        abs_qty = abs(serializer.validated_data.get('quantity', 0))
        REDUCES_STOCK = ('ISSUE', 'DAMAGE')
        signed_qty = -abs_qty if movement_type in REDUCES_STOCK else abs_qty

        amenity_inv = serializer.validated_data.get('amenity_inventory')
        linen_inv = serializer.validated_data.get('linen_inventory')

        # Never touch another property's stock (defence in depth; the serializer
        # querysets are already scoped by api.scoping)
        prop = self.request.user.assigned_property
        from rest_framework.exceptions import ValidationError as DRFValidationError
        if prop is None:
            raise DRFValidationError('Your account is not assigned to a property.')
        for inv in (amenity_inv, linen_inv):
            if inv is not None and inv.hotel_id != prop.id:
                raise DRFValidationError('Inventory item does not belong to your property.')

        if amenity_inv:
            if movement_type in ('RECEIVE', 'RETURN'):
                amenity_inv.quantity += abs_qty
            elif movement_type in REDUCES_STOCK:
                amenity_inv.quantity = max(0, amenity_inv.quantity - abs_qty)
            elif movement_type == 'ADJUST':
                amenity_inv.quantity = abs_qty
            # TRANSFER: quantity unchanged
            amenity_inv.save(update_fields=['quantity'])
            balance_after = amenity_inv.quantity

        elif linen_inv:
            if movement_type == 'RECEIVE':
                linen_inv.quantity_total += abs_qty
            elif movement_type == 'ISSUE':
                linen_inv.quantity_in_use = min(
                    linen_inv.quantity_in_use + abs_qty,
                    linen_inv.quantity_total,
                )
            elif movement_type == 'RETURN':
                linen_inv.quantity_in_use = max(0, linen_inv.quantity_in_use - abs_qty)
            elif movement_type == 'DAMAGE':
                linen_inv.quantity_damaged = min(
                    linen_inv.quantity_damaged + abs_qty,
                    linen_inv.quantity_total,
                )
            elif movement_type == 'ADJUST':
                linen_inv.quantity_total = abs_qty
            # TRANSFER: no change
            linen_inv.save(update_fields=[
                'quantity_total', 'quantity_in_use',
                'quantity_in_laundry', 'quantity_damaged',
            ])
            balance_after = (
                linen_inv.quantity_total
                - linen_inv.quantity_in_use
                - linen_inv.quantity_in_laundry
                - linen_inv.quantity_damaged
            )
        else:
            balance_after = 0
            signed_qty = 0

        serializer.save(
            property=self.request.user.assigned_property,
            created_by=self.request.user,
            quantity=signed_qty,          # overwrite with signed value
            balance_after=max(0, balance_after),
        )


class StockMovementDetailView(generics.RetrieveAPIView):
    """
    Retrieve a stock movement. Movements are an append-only ledger: deleting
    one would not reverse its effect on inventory, so corrections are made by
    posting an ADJUST movement instead.
    """
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    serializer_class = StockMovementSerializer

    def get_queryset(self):
        qs = StockMovement.objects.filter(
            property=self.request.user.assigned_property
        ).select_related('created_by', 'amenity_inventory', 'linen_inventory')
        if not sees_all_stock_movements(self.request.user):
            qs = qs.filter(created_by=self.request.user)
        return qs


def sees_all_stock_movements(user):
    """Without "All housekeeping work" / stock management: only the movements you recorded."""
    return hk_supervises(user) or has_perm(user, 'housekeeping.inventory')


# ===== Dashboard & Stats =====

class HousekeepingDashboardView(APIView):
    """Get housekeeping dashboard statistics."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]
    required_perms = {'GET': 'housekeeping.view'}
    
    def get(self, request):
        today = timezone.localdate()
        property_obj = request.user.assigned_property
        
        # Simplified dashboard data with safe defaults
        data = {
            'pending_tasks': 0,
            'in_progress_tasks': 0,
            'completed_today': 0,
            'inspections_today': 0,
            'failed_inspections': 0,
            'clean_rooms': 0,
            'dirty_rooms': 0,
            'inspecting_rooms': 0,
            'out_of_order_rooms': 0,
            'low_stock_items': 0
        }
        
        # Without "All housekeeping work": rooms / tasks assigned to this user only.
        # With it (managers, owner): the whole property.
        own_only = not hk_supervises(request.user)

        try:
            if property_obj:
                if own_only:
                    # Only rooms this user has work in now, or finished today
                    assigned_room_ids = HousekeepingTask.objects.filter(
                        Q(status__in=('PENDING', 'IN_PROGRESS')) | Q(completed_at__date=today),
                        assigned_to=request.user,
                    ).values_list('room_id', flat=True).distinct()
                    room_qs = Room.objects.filter(
                        id__in=assigned_room_ids, hotel=property_obj, is_active=True
                    )
                else:
                    room_qs = Room.objects.filter(hotel=property_obj, is_active=True)

                total_rooms = room_qs.count()
                room_stats = room_qs.aggregate(
                    clean=Count('id', filter=Q(status__in=('VC', 'OC'))),
                    dirty=Count('id', filter=Q(status__in=('VD', 'OD'))),
                    inspecting=Count('id', filter=Q(status='INSPECTING')),
                    out_of_order=Count('id', filter=Q(status__in=('OOO', 'OOS')))
                )
                data.update({
                    'total_rooms': total_rooms,
                    'clean_rooms': room_stats.get('clean', 0),
                    'dirty_rooms': room_stats.get('dirty', 0),
                    'inspecting_rooms': room_stats.get('inspecting', 0),
                    'out_of_order_rooms': room_stats.get('out_of_order', 0),
                })
        except (DatabaseError, ValidationError, AttributeError) as e:
            logger.warning(f"Failed to fetch room statistics: {str(e)}")

        # Tasks: scope to assigned user for HOUSEKEEPING, full property otherwise
        try:
            if property_obj:
                if own_only:
                    task_qs = HousekeepingTask.objects.filter(
                        assigned_to=request.user, room__hotel=property_obj
                    )
                else:
                    task_qs = HousekeepingTask.objects.filter(room__hotel=property_obj)
                data['pending_tasks'] = task_qs.filter(status='PENDING').count()
                data['in_progress_tasks'] = task_qs.filter(status='IN_PROGRESS').count()
                data['completed_today'] = task_qs.filter(
                    status='COMPLETED', completed_at__date=today
                ).count()
        except (DatabaseError, AttributeError):
            pass

        return Response(data)


# ===== Choices =====

class HousekeepingChoicesView(APIView):
    """Return all enum choices for housekeeping module dynamically."""
    permission_classes = [IsAuthenticated, IsHousekeepingStaff]

    def get(self, request):
        return Response({
            'task_types': [
                {'value': v, 'label': l}
                for v, l in HousekeepingTask.TaskType.choices
            ],
            'priorities': [
                {'value': v, 'label': l}
                for v, l in HousekeepingTask.Priority.choices
            ],
            'statuses': [
                {'value': v, 'label': l}
                for v, l in HousekeepingTask.Status.choices
            ],
            'movement_types': [
                {'value': v, 'label': l}
                for v, l in StockMovement.MovementType.choices
            ],
            'linen_types': [
                {'value': v, 'label': l}
                for v, l in LinenInventory.LinenType.choices
            ],
        })
