from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.db import transaction
from decimal import Decimal
from apps.pos.models import Outlet, MenuCategory, MenuItem, POSOrder, POSOrderItem
from apps.billing.models import Folio, FolioCharge, ChargeCode
from apps.frontdesk.models import CheckIn
from api.idempotency import send_once
from api.permissions import IsPOSStaff, IsFrontDeskOrAbove
from .pos_views import order_again
from .serializers import (
    OutletSerializer, MenuCategorySerializer, MenuItemSerializer,
    POSOrderSerializer, OrderCreateSerializer, AddOrderItemSerializer
)


class OutletListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, IsFrontDeskOrAbove]
    serializer_class = OutletSerializer
    
    def get_queryset(self):
        qs = Outlet.objects.filter(is_active=True)
        if self.request.user.assigned_property:
            qs = qs.filter(property=self.request.user.assigned_property)
        return qs


class OutletDetailView(generics.RetrieveAPIView):
    """Get POS outlet details."""
    permission_classes = [IsAuthenticated, IsPOSStaff]
    serializer_class = OutletSerializer
    
    def get_queryset(self):
        prop = self.request.user.assigned_property
        if not prop:
            from apps.pos.models import Outlet as O
            return O.objects.none()
        return Outlet.objects.filter(is_active=True, property=prop)


class MenuView(APIView):
    permission_classes = [IsAuthenticated, IsPOSStaff]
    
    def get(self, request, pk):
        prop = request.user.assigned_property
        if not prop:
            return Response({'error': 'No property assigned'}, status=status.HTTP_403_FORBIDDEN)
        try:
            outlet = Outlet.objects.get(pk=pk, property=prop, is_active=True)
        except Outlet.DoesNotExist:
            return Response({'error': 'Outlet not found'}, status=status.HTTP_404_NOT_FOUND)
        
        categories = MenuCategory.objects.filter(
            outlet=outlet,
            is_active=True
        ).prefetch_related('items')
        
        return Response({
            'outlet': OutletSerializer(outlet).data,
            'categories': MenuCategorySerializer(categories, many=True).data
        })


class OrderListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, IsPOSStaff]
    serializer_class = POSOrderSerializer
    
    def get_queryset(self):
        qs = POSOrder.objects.select_related('outlet').prefetch_related('items')
        
        if self.request.user.assigned_property:
            qs = qs.filter(outlet__property=self.request.user.assigned_property)
        
        status_filter = self.request.query_params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter)
        
        outlet = self.request.query_params.get('outlet')
        if outlet:
            qs = qs.filter(outlet_id=outlet)
        
        return qs.order_by('-created_at')


class OrderDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated, IsPOSStaff]
    serializer_class = POSOrderSerializer
    
    def get_queryset(self):
        qs = POSOrder.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(outlet__property=self.request.user.assigned_property)
        return qs


class OrderCreateView(APIView):
    permission_classes = [IsAuthenticated, IsPOSStaff]
    
    def post(self, request):
        prop = request.user.assigned_property
        return send_once(request, 'order', prop, lambda: self._create(request), lambda pk: order_again(prop, pk))

    def _create(self, request):
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        
        prop = request.user.assigned_property
        if not prop:
            return Response({'error': 'No property assigned'}, status=status.HTTP_403_FORBIDDEN)
        try:
            outlet = Outlet.objects.get(pk=data['outlet_id'], property=prop)
        except Outlet.DoesNotExist:
            return Response({'error': 'Outlet not found'}, status=status.HTTP_404_NOT_FOUND)
        
        order = POSOrder.objects.create(
            outlet=outlet,
            room_number=data.get('room_number', ''),
            guest_name=data.get('guest_name', ''),
            table_number=data.get('table_number', ''),
            covers=data.get('covers', 1),
            server=request.user
        )
        
        return Response(POSOrderSerializer(order).data, status=status.HTTP_201_CREATED)


class AddItemView(APIView):
    permission_classes = [IsAuthenticated, IsPOSStaff]
    
    @transaction.atomic
    def post(self, request, pk):
        prop = request.user.assigned_property
        if not prop:
            return Response({'error': 'No property assigned'}, status=status.HTTP_403_FORBIDDEN)
        try:
            order = POSOrder.objects.get(pk=pk, outlet__property=prop)
        except POSOrder.DoesNotExist:
            return Response({'error': 'Order not found'}, status=status.HTTP_404_NOT_FOUND)
        
        if order.status != 'OPEN':
            return Response({'error': 'Order is not open'}, status=status.HTTP_400_BAD_REQUEST)
        
        serializer = AddOrderItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        
        try:
            menu_item = MenuItem.objects.get(
                pk=data['menu_item_id'],
                category__outlet__property=prop
            )
        except MenuItem.DoesNotExist:
            return Response({'error': 'Menu item not found'}, status=status.HTTP_404_NOT_FOUND)
        if menu_item.category.outlet_id != order.outlet_id:
            # Each outlet sells its own menu (and books its own revenue)
            return Response(
                {'error': f"Menu item {menu_item.id} is not on the menu of outlet {order.outlet.name}"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        POSOrderItem.objects.create(
            order=order,
            menu_item=menu_item,
            quantity=data.get('quantity', 1),
            unit_price=menu_item.price,
            notes=data.get('notes', '')
        )
        
        # Recalculate totals with the property's configured service tax
        from .pos_views import recalculate_order_totals
        recalculate_order_totals(order)
        
        return Response(POSOrderSerializer(order).data)


class PostToRoomView(APIView):
    permission_classes = [IsAuthenticated, IsPOSStaff]
    
    @transaction.atomic
    def post(self, request, pk):
        prop = request.user.assigned_property
        try:
            order_qs = POSOrder.objects.all()
            if prop:
                order_qs = order_qs.filter(outlet__property=prop)
            order = order_qs.get(pk=pk)
        except POSOrder.DoesNotExist:
            return Response({'error': 'Order not found'}, status=status.HTTP_404_NOT_FOUND)
        
        if not order.room_number:
            return Response({'error': 'No room number specified'}, status=status.HTTP_400_BAD_REQUEST)
        
        # Find guest check-in — scope to this property to prevent cross-property leak
        check_in_qs = CheckIn.objects.filter(
            room__room_number=order.room_number,
            check_out__isnull=True
        )
        if prop:
            check_in_qs = check_in_qs.filter(room__hotel=prop)
        check_in = check_in_qs.first()
        
        if not check_in:
            return Response({'error': 'No active check-in found for room'}, status=status.HTTP_400_BAD_REQUEST)
        
        # Find folio
        folio = Folio.objects.filter(reservation=check_in.reservation).first()
        if not folio:
            return Response({'error': 'No folio found'}, status=status.HTTP_400_BAD_REQUEST)
        
        # Get F&B charge code — use get_or_create to avoid IntegrityError on duplicate code
        charge_code = ChargeCode.objects.filter(category='FOOD').first()
        if not charge_code:
            charge_code, _ = ChargeCode.objects.get_or_create(
                code='FB',
                defaults={'name': 'Food & Beverage', 'category': 'FOOD'},
            )
        
        # Create folio charge
        FolioCharge.objects.create(
            folio=folio,
            charge_code=charge_code,
            description=f'POS: {order.outlet.name} - {order.order_number}',
            quantity=1,
            unit_price=order.total,
            posted_by=request.user
        )
        
        # Update order
        order.is_posted_to_room = True
        order.posted_at = timezone.now()
        order.check_in = check_in
        order.status = 'CLOSED'
        order.save()
        
        # Recalculate folio
        folio.recalculate_totals()
        
        return Response({'message': 'Posted to room successfully'})


class MenuCategoryListView(generics.ListCreateAPIView):
    """List and create menu categories."""
    permission_classes = [IsAuthenticated, IsPOSStaff]
    serializer_class = MenuCategorySerializer
    
    def get_queryset(self):
        outlet_id = self.kwargs.get('outlet_id')
        qs = MenuCategory.objects.filter(outlet_id=outlet_id, is_active=True)
        if self.request.user.assigned_property:
            qs = qs.filter(outlet__property=self.request.user.assigned_property)
        return qs
    
    def perform_create(self, serializer):
        outlet_id = self.kwargs.get('outlet_id')
        prop = self.request.user.assigned_property
        outlet_qs = Outlet.objects.filter(property=prop) if prop else Outlet.objects.all()
        outlet = get_object_or_404(outlet_qs, pk=outlet_id)
        serializer.save(outlet=outlet)


class MenuCategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a menu category."""
    permission_classes = [IsAuthenticated, IsPOSStaff]
    serializer_class = MenuCategorySerializer
    
    def get_queryset(self):
        qs = MenuCategory.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(outlet__property=self.request.user.assigned_property)
        return qs


class MenuItemListView(generics.ListCreateAPIView):
    """List and create menu items."""
    permission_classes = [IsAuthenticated, IsPOSStaff]
    serializer_class = MenuItemSerializer
    
    def get_queryset(self):
        qs = MenuItem.objects.select_related('category__outlet')
        
        if self.request.user.assigned_property:
            qs = qs.filter(category__outlet__property=self.request.user.assigned_property)
        
        # Filter by outlet if specified
        outlet_id = self.request.query_params.get('outlet')
        if outlet_id:
            qs = qs.filter(category__outlet_id=outlet_id)
        
        # Filter by category if specified
        category_id = self.request.query_params.get('category')
        if category_id:
            qs = qs.filter(category_id=category_id)
        
        return qs


class MenuItemDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a menu item."""
    permission_classes = [IsAuthenticated, IsPOSStaff]
    serializer_class = MenuItemSerializer
    
    def get_queryset(self):
        qs = MenuItem.objects.all()
        if self.request.user.assigned_property:
            qs = qs.filter(category__outlet__property=self.request.user.assigned_property)
        return qs
