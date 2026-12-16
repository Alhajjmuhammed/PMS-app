from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.filters import SearchFilter, OrderingFilter
from django_filters.rest_framework import DjangoFilterBackend
from apps.properties.models import Property, SystemSetting, Building, Floor, Department, PropertyAmenity, TaxConfiguration
from api.permissions import (
    CanManageProperties, IsAdminOrManager, IsFrontDeskOrAbove, IsAdminToCreateOrDeleteProperty,
)
from django.db import transaction
from api.audit import audit
from api.perms import PermissionDenied, has_perm, is_full_editor, is_system_admin
from apps.properties.currency import CurrencyRefused, prepare_change
from .serializers import (
    PropertySerializer, SystemSettingSerializer,
    BuildingSerializer, BuildingListSerializer, FloorSerializer,
    DepartmentSerializer, PropertyAmenitySerializer, TaxConfigurationSerializer
)


def currency_refused(request, exc):
    data = dict(exc.data)
    if 'examples' in data and not has_perm(request.user, 'billing.view'):
        data['examples'] = [e for e in data['examples'] if e['kind'] in ('room', 'limit')]
    return Response({'error': str(exc), 'code': exc.code, **data}, status=status.HTTP_409_CONFLICT)


class PropertyListView(generics.ListCreateAPIView):
    """Properties: the system admin sees and creates any; others see their own."""
    permission_classes = [IsAuthenticated, CanManageProperties, IsAdminToCreateOrDeleteProperty]
    serializer_class = PropertySerializer
    
    def get_queryset(self):
        if self.request.user.is_superuser:
            return Property.objects.all()
        if self.request.user.assigned_property_id:
            return Property.objects.filter(pk=self.request.user.assigned_property_id)
        return Property.objects.none()

    def perform_create(self, serializer):
        prop = serializer.save()
        prop.start_new()
        audit(self.request, 'CREATE', f'Property {prop.name} created', target=prop, prop=prop)


class PropertyDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Read: property.view. Change details: property.settings. Deactivate / delete: the
    system admin only (a hotel cannot lock itself out or wipe itself).
    """
    permission_classes = [IsAuthenticated, CanManageProperties, IsAdminToCreateOrDeleteProperty]
    serializer_class = PropertySerializer

    def get_queryset(self):
        if self.request.user.is_superuser:
            return Property.objects.all()
        if self.request.user.assigned_property_id:
            return Property.objects.filter(pk=self.request.user.assigned_property_id)
        return Property.objects.none()

    def update(self, request, *args, **kwargs):
        """
        A new currency for a hotel that already has amounts needs ``confirm_currency``, the
        new currency once more: see apps/properties/currency.py.
        """
        try:
            with transaction.atomic():
                return super().update(request, *args, **kwargs)
        except CurrencyRefused as exc:
            return currency_refused(request, exc)

    def perform_update(self, serializer):
        prop = serializer.instance
        if 'is_active' in serializer.validated_data \
                and serializer.validated_data['is_active'] != prop.is_active \
                and not is_system_admin(self.request.user):
            raise PermissionDenied('system_admin', 'Only the system administrator can activate or deactivate a property.')
        if serializer.validated_data.get('location', prop.location) != prop.location \
                and not is_full_editor(self.request.user, prop.pk):
            raise PermissionDenied(None, 'Only the owner or the system administrator can choose where this hotel is.')
        before = {f: getattr(prop, f) for f in serializer.validated_data}
        currency = serializer.validated_data.get('currency', prop.currency)
        if currency != prop.currency:
            prepare_change(prop, currency, self.request.user, self.request.data.get('confirm_currency') == currency)
        saved = serializer.save()
        changes = {f: [str(before[f]), str(getattr(saved, f))] for f in before if before[f] != getattr(saved, f)}
        if changes:
            audit(self.request, 'UPDATE', f'Property {saved.name} changed: ' + ', '.join(sorted(changes)),
                  target=saved, prop=saved, extra={'changes': changes})

    def destroy(self, request, *args, **kwargs):
        from django.db.models import ProtectedError, RestrictedError
        prop = self.get_object()
        users = prop.users.count()
        if users:
            return Response(
                {'detail': f'This property still has {users} user account(s). Move or delete them first.',
                 'code': 'property_in_use'},
                status=status.HTTP_400_BAD_REQUEST)
        if any(link.is_connected for link in prop.pos_links.all()):
            return Response(
                {'detail': 'A restaurant is connected to this property. Disconnect it first.', 'code': 'property_in_use'},
                status=status.HTTP_400_BAD_REQUEST)
        name, pk = prop.name, prop.pk
        try:
            with transaction.atomic():
                prop.delete()
        except (ProtectedError, RestrictedError) as exc:
            found = getattr(exc, 'protected_objects', None) or getattr(exc, 'restricted_objects', [])
            kinds = sorted({str(type(o)._meta.verbose_name_plural) for o in list(found)[:50]})
            return Response(
                {'detail': 'This property cannot be deleted while it still has: ' + ', '.join(kinds)
                           + '. Deactivate it instead.', 'code': 'property_in_use'},
                status=status.HTTP_400_BAD_REQUEST)
        audit(request, 'DELETE', f'Property {name} deleted', prop=None, model_name='Property', object_id=pk)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SystemSettingView(APIView):
    """Get or update system settings."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def get(self, request):
        # Get settings for user's property or global settings
        property_id = request.user.assigned_property_id if request.user.assigned_property else None
        
        settings = SystemSetting.objects.filter(property_id=property_id).first()
        if settings is None:
            # Defaults (not saved: reading never writes; the first POST creates the row)
            settings = SystemSetting(property_id=property_id)
        
        serializer = SystemSettingSerializer(settings)
        return Response(serializer.data)
    
    def post(self, request):
        # Update settings for user's property or global settings
        property_id = request.user.assigned_property_id if request.user.assigned_property else None
        
        # The settings row always belongs to the caller's property (or the global
        # row for users without one) - a client-sent `property` is ignored so it
        # can't move or create another property's settings.
        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
        data.pop('property', None)

        try:
            settings = SystemSetting.objects.get(property_id=property_id)
            serializer = SystemSettingSerializer(settings, data=data, partial=True)
        except SystemSetting.DoesNotExist:
            serializer = SystemSettingSerializer(data=data)
        
        if serializer.is_valid():
            serializer.validated_data.pop('property', None)
            changed = sorted(serializer.validated_data)
            currency = serializer.validated_data.get('currency')
            extra = {'fields': changed}
            # these two belong to the property itself
            own = [f for f in ('currency', 'timezone') if f in serializer.validated_data]
            try:
                with transaction.atomic():
                    if property_id and currency and currency != request.user.assigned_property.currency:
                        extra['changes'] = {'currency': [request.user.assigned_property.currency, currency]}
                        prepare_change(request.user.assigned_property, currency, request.user,
                                       request.data.get('confirm_currency') == currency)
                    saved = serializer.save(property_id=property_id)
                    if own and saved.property_id:
                        for field in own:
                            setattr(saved.property, field, serializer.validated_data[field])
                        saved.property.save(update_fields=[*own, 'updated_at'])
            except CurrencyRefused as exc:
                return currency_refused(request, exc)
            audit(request, 'UPDATE', 'Property settings changed: ' + ', '.join(changed), target=saved, extra=extra)
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class BuildingListCreateView(generics.ListCreateAPIView):
    """List all buildings or create a new building."""
    permission_classes = [IsAuthenticated, CanManageProperties]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['property', 'is_active']
    search_fields = ['name', 'code']
    ordering_fields = ['name', 'property']
    ordering = ['property', 'name']

    def get_queryset(self):
        queryset = Building.objects.select_related('property')
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset

    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop:
            serializer.save(property=prop)
        else:
            serializer.save()

    def get_serializer_class(self):
        if self.request.method == 'GET':
            return BuildingListSerializer
        return BuildingSerializer


class BuildingDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a building."""
    permission_classes = [IsAuthenticated, CanManageProperties]
    serializer_class = BuildingSerializer
    
    def get_queryset(self):
        queryset = Building.objects.select_related('property').prefetch_related('building_floors')
        
        # Filter by user's property if assigned
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        
        return queryset


class FloorListCreateView(generics.ListCreateAPIView):
    """List all floors or create a new floor."""
    serializer_class = FloorSerializer

    def get_permissions(self):
        # Anyone with front-desk access or above can READ floors (needed for room form dropdowns)
        # Only managers/admins can CREATE floors
        if self.request.method in ('GET', 'HEAD', 'OPTIONS'):
            return [IsAuthenticated(), IsFrontDeskOrAbove()]
        return [IsAuthenticated(), CanManageProperties()]
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_fields = ['building']
    ordering_fields = ['number', 'building']
    ordering = ['building', 'number']
    
    def get_queryset(self):
        queryset = Floor.objects.select_related('building', 'building__property')
        
        # Filter by user's property if assigned
        if self.request.user.assigned_property:
            queryset = queryset.filter(building__property=self.request.user.assigned_property)
        
        return queryset


class FloorDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a floor."""
    permission_classes = [IsAuthenticated, CanManageProperties]
    serializer_class = FloorSerializer
    
    def get_queryset(self):
        queryset = Floor.objects.select_related('building', 'building__property')
        
        # Filter by user's property if assigned
        if self.request.user.assigned_property:
            queryset = queryset.filter(building__property=self.request.user.assigned_property)
        
        return queryset


class DepartmentListCreateView(generics.ListCreateAPIView):
    """List all departments or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = DepartmentSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['is_active']
    search_fields = ['name', 'code', 'description']
    ordering_fields = ['name', 'code']
    ordering = ['name']
    
    def get_queryset(self):
        queryset = Department.objects.select_related('property', 'manager')
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop:
            serializer.save(property=prop)
        else:
            serializer.save()


class DepartmentDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a department."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = DepartmentSerializer
    
    def get_queryset(self):
        queryset = Department.objects.select_related('property', 'manager')
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset


class DepartmentStaffView(generics.ListAPIView):
    """Get all staff in a department."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def get(self, request, pk):
        from django.contrib.auth import get_user_model
        from api.v1.auth.serializers import UserSerializer
        
        User = get_user_model()
        staff = User.objects.filter(
            department_id=pk,
            assigned_property=request.user.assigned_property
        ).select_related('assigned_property', 'department')
        
        serializer = UserSerializer(staff, many=True)
        return Response(serializer.data)


class PropertyAmenityListCreateView(generics.ListCreateAPIView):
    """List all property amenities or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = PropertyAmenitySerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['category', 'is_chargeable']
    search_fields = ['name', 'description']
    ordering_fields = ['name', 'category', 'price']
    ordering = ['category', 'name']
    
    def get_queryset(self):
        queryset = PropertyAmenity.objects.select_related('property')
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        if prop:
            serializer.save(property=prop)
        else:
            serializer.save()


class PropertyAmenityDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a property amenity."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = PropertyAmenitySerializer
    
    def get_queryset(self):
        queryset = PropertyAmenity.objects.select_related('property')
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset


class _TaxAudit:
    """Who changed a tax, and how: it goes on every bill from then on."""
    FIELDS = ('name', 'rate', 'is_percentage', 'applies_to_room', 'applies_to_services', 'is_active', 'per_person',
              'count_children', 'currency', 'own_rate')

    def log_tax(self, action, tax, before=None):
        now = {f: str(getattr(tax, f)) for f in self.FIELDS}
        changes = {f: [(before or {}).get(f, ''), v] for f, v in now.items() if (before or {}).get(f, '') != v}
        if changes:
            audit(self.request, action, f'Tax {tax.name} changed', target=tax, prop=tax.property, extra={'changes': changes})

    def perform_update(self, serializer):
        before = {f: str(getattr(serializer.instance, f)) for f in self.FIELDS}
        self.log_tax('UPDATE', serializer.save(), before)


class TaxConfigurationListCreateView(_TaxAudit, generics.ListCreateAPIView):
    """List all tax configurations or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = TaxConfigurationSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['is_active', 'applies_to_room', 'applies_to_services']
    search_fields = ['name', 'code']
    ordering_fields = ['name', 'code', 'rate']
    ordering = ['name']
    
    def get_queryset(self):
        queryset = TaxConfiguration.objects.select_related('property')
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def perform_create(self, serializer):
        prop = self.request.user.assigned_property
        self.log_tax('CREATE', serializer.save(property=prop) if prop else serializer.save())


class TaxConfigurationDetailView(_TaxAudit, generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a tax configuration."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    serializer_class = TaxConfigurationSerializer
    
    def get_queryset(self):
        queryset = TaxConfiguration.objects.select_related('property')
        if self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset


class ActiveTaxesView(generics.ListAPIView):
    """Get all active tax configurations for the property."""
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = TaxConfigurationSerializer
    
    def get_queryset(self):
        return TaxConfiguration.objects.filter(
            property=self.request.user.assigned_property,
            is_active=True
        )

