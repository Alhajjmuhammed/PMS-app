from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.db import transaction
from django.utils import timezone
from apps.maintenance.models import MaintenanceRequest, MaintenanceLog
from api.permissions import IsMaintenanceStaff
from api.object_perms import check_mt_request, mt_scope
from .serializers import (
    MaintenanceRequestSerializer, MaintenanceRequestCreateSerializer,
    MaintenanceLogSerializer, RequestUpdateSerializer
)


class RequestListView(generics.ListAPIView):
    """Legacy list. Create via /maintenance/requests/ (or requests/create/)."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'GET': 'maintenance.view'}
    serializer_class = MaintenanceRequestSerializer
    
    def get_queryset(self):
        qs = MaintenanceRequest.objects.select_related('room', 'assigned_to', 'reported_by')
        qs = qs.filter(property=self.request.user.assigned_property)
        # Without "All maintenance requests": own (reported / assigned) + the open pool
        qs = mt_scope(self.request.user, qs)

        status_filter = self.request.query_params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter)
        
        priority = self.request.query_params.get('priority')
        if priority:
            qs = qs.filter(priority=priority)
        
        category = self.request.query_params.get('category')
        if category:
            qs = qs.filter(request_type=category)
        
        return qs.order_by('-priority', '-created_at')


class RequestDetailView(generics.RetrieveAPIView):
    """Legacy read-only detail. Edits go through /maintenance/requests/<pk>/ and its actions."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'GET': 'maintenance.view'}
    serializer_class = MaintenanceRequestSerializer
    
    def get_queryset(self):
        qs = MaintenanceRequest.objects.filter(property=self.request.user.assigned_property)
        return mt_scope(self.request.user, qs)
    
    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        logs = MaintenanceLog.objects.filter(request=instance)
        
        return Response({
            'request': MaintenanceRequestSerializer(instance).data,
            'logs': MaintenanceLogSerializer(logs, many=True).data
        })


class RequestCreateView(generics.CreateAPIView):
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    serializer_class = MaintenanceRequestCreateSerializer
    
    def perform_create(self, serializer):
        if self.request.user.assigned_property is None:
            from rest_framework.exceptions import ValidationError as DRFValidationError
            raise DRFValidationError('Your account is not assigned to a property.')
        from .maintenance_views import next_request_number
        serializer.save(
            property=self.request.user.assigned_property,
            reported_by=self.request.user,
            request_number=next_request_number(),
        )


class MyRequestsView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    serializer_class = MaintenanceRequestSerializer

    def get_queryset(self):
        qs = MaintenanceRequest.objects.filter(
            assigned_to=self.request.user,
            status__in=['PENDING', 'ASSIGNED', 'IN_PROGRESS']
        )
        if self.request.user.assigned_property:
            qs = qs.filter(property=self.request.user.assigned_property)
        return qs.order_by('-priority', '-created_at')


class StartRequestView(APIView):
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'POST': 'maintenance.work'}
    
    def post(self, request, pk):
        prop = request.user.assigned_property
        if not prop:
            return Response({'error': 'No property assigned'}, status=status.HTTP_403_FORBIDDEN)
        try:
            maintenance_request = MaintenanceRequest.objects.get(pk=pk, property=prop)
        except MaintenanceRequest.DoesNotExist:
            return Response({'error': 'Request not found'}, status=status.HTTP_404_NOT_FOUND)
        check_mt_request(request.user, maintenance_request, allow_pool=True)
        
        if maintenance_request.status not in ('PENDING', 'ASSIGNED'):
            return Response(
                {'error': f'Request cannot be started from status {maintenance_request.status}'},
                status=status.HTTP_400_BAD_REQUEST
            )

        maintenance_request.status = 'IN_PROGRESS'
        maintenance_request.started_at = timezone.now()
        if not maintenance_request.assigned_to_id:
            # starting a pool request takes it (as /maintenance/requests/<pk>/start/ does)
            maintenance_request.assigned_to = request.user
            maintenance_request.assigned_at = timezone.now()
        
        with transaction.atomic():
            maintenance_request.save()
            MaintenanceLog.objects.create(
                request=maintenance_request,
                action='Started',
                notes='Work started',
                user=request.user
            )
            
            # Put room OOS if needed
            if maintenance_request.room and maintenance_request.priority in ['HIGH', 'EMERGENCY']:
                maintenance_request.room.status = 'OOS'
                maintenance_request.room.save()
        
        return Response(MaintenanceRequestSerializer(maintenance_request).data)


class CompleteRequestView(APIView):
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'POST': 'maintenance.work'}
    
    def post(self, request, pk):
        prop = request.user.assigned_property
        if not prop:
            return Response({'error': 'No property assigned'}, status=status.HTTP_403_FORBIDDEN)
        try:
            maintenance_request = MaintenanceRequest.objects.get(pk=pk, property=prop)
        except MaintenanceRequest.DoesNotExist:
            return Response({'error': 'Request not found'}, status=status.HTTP_404_NOT_FOUND)
        check_mt_request(request.user, maintenance_request)
        
        if maintenance_request.status not in ('PENDING', 'ASSIGNED', 'IN_PROGRESS', 'ON_HOLD'):
            return Response(
                {'error': f'Request cannot be completed from status {maintenance_request.status}'},
                status=status.HTTP_400_BAD_REQUEST
            )

        serializer = RequestUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        maintenance_request.status = 'COMPLETED'
        maintenance_request.completed_at = timezone.now()
        maintenance_request.resolution_notes = serializer.validated_data.get('notes', '')
        
        if 'actual_cost' in serializer.validated_data:
            maintenance_request.parts_cost = serializer.validated_data['actual_cost']
        
        with transaction.atomic():
            maintenance_request.save()
            MaintenanceLog.objects.create(
                request=maintenance_request,
                action='Completed',
                notes=maintenance_request.resolution_notes,
                user=request.user
            )
            
            # Return room to VD if it was OOS
            if maintenance_request.room and maintenance_request.room.status == 'OOS':
                maintenance_request.room.status = 'VD'
                maintenance_request.room.save()
        
        return Response(MaintenanceRequestSerializer(maintenance_request).data)


class ResolveRequestView(APIView):
    """Resolve/close maintenance request."""
    permission_classes = [IsAuthenticated, IsMaintenanceStaff]
    required_perms = {'POST': 'maintenance.work'}
    
    def post(self, request, pk):
        prop = request.user.assigned_property
        if not prop:
            return Response({'error': 'No property assigned'}, status=status.HTTP_403_FORBIDDEN)
        try:
            maintenance_request = MaintenanceRequest.objects.get(pk=pk, property=prop)
        except MaintenanceRequest.DoesNotExist:
            return Response({'error': 'Request not found'}, status=status.HTTP_404_NOT_FOUND)
        check_mt_request(request.user, maintenance_request)
        
        if maintenance_request.status not in ('PENDING', 'ASSIGNED', 'IN_PROGRESS', 'ON_HOLD'):
            return Response(
                {'error': f'Request cannot be resolved from status {maintenance_request.status}'},
                status=status.HTTP_400_BAD_REQUEST
            )

        notes = request.data.get('notes', '')
        
        maintenance_request.status = 'COMPLETED'
        maintenance_request.resolution_notes = notes
        maintenance_request.completed_at = timezone.now()
        
        with transaction.atomic():
            maintenance_request.save()
            MaintenanceLog.objects.create(
            request=maintenance_request,
            action='Resolved',
            notes=notes,
            user=request.user
        )
        
        return Response(MaintenanceRequestSerializer(maintenance_request).data)
