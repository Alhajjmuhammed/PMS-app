from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from django.utils import timezone
from django.db.models import Q
from django.shortcuts import get_object_or_404
from apps.notifications.models import (
    Notification, PushDeviceToken, NotificationTemplate,
    EmailLog, SMSLog, GuestEmailSettings, NotificationPreference
)
from apps.notifications import guest_email, mailer, push
from apps.notifications.events import KINDS, PUSH_TASK
from apps.core.background import run_later
from apps.accounts.models import User
from apps.reservations.models import Reservation
from api.endpoint_perms import AUTH
from api.permissions import IsAdminOrManager
from api.perms import HasPerm, has_any
from .serializers import (
    NotificationSerializer, PushDeviceTokenSerializer,
    NotificationTemplateSerializer, NotificationTemplateCreateSerializer,
    EmailLogSerializer, EmailLogCreateSerializer,
    SMSLogSerializer, SMSLogCreateSerializer,
    PushNotificationSerializer, GuestEmailSettingsSerializer, ReservationEmailSerializer
)


def my_notifications(user):
    """
    A person's own notifications, without those about a hotel he no longer works at (or,
    for the system admin, about a hotel he is not looking at now).
    """
    qs = Notification.objects.filter(user=user)
    if user.assigned_property is not None:
        return qs.filter(Q(property__isnull=True) | Q(property=user.assigned_property))
    return qs if user.is_superuser else qs.filter(property__isnull=True)


class NotificationListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer
    
    def get_queryset(self):
        return my_notifications(self.request.user).order_by('-created_at')


class UnreadNotificationListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer
    
    def get_queryset(self):
        return my_notifications(self.request.user).filter(is_read=False).order_by('-created_at')


class NotificationDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = NotificationSerializer
    
    def get_queryset(self):
        # Return empty queryset for swagger schema generation
        if getattr(self, 'swagger_fake_view', False):
            return Notification.objects.none()
        return my_notifications(self.request.user)


class MarkNotificationReadView(APIView):
    permission_classes = [IsAuthenticated]
    
    def post(self, request, pk):
        try:
            notification = my_notifications(request.user).get(pk=pk)
            notification.is_read = True
            notification.read_at = timezone.now()
            notification.save()
            return Response(NotificationSerializer(notification).data, status=status.HTTP_200_OK)
        except Notification.DoesNotExist:
            return Response({'error': 'Notification not found'}, status=status.HTTP_404_NOT_FOUND)


class MarkAllNotificationsReadView(APIView):
    permission_classes = [IsAuthenticated, HasPerm]
    required_perms = {'POST': AUTH}

    def post(self, request):
        count = my_notifications(request.user).filter(is_read=False).update(is_read=True, read_at=timezone.now())
        return Response({'marked': count})


class RegisterDeviceView(APIView):
    """
    Register the phone somebody signed in on (the app repeats this at every start) and
    forget it at sign-out. A phone gets the notifications of one person: whoever signed
    in on it last.
    """
    permission_classes = [IsAuthenticated]
    
    def post(self, request):
        serializer = PushDeviceTokenSerializer(data=request.data)
        if serializer.is_valid():
            token = serializer.validated_data['token']
            
            device, created = PushDeviceToken.objects.update_or_create(
                token=token,
                defaults={
                    'user': request.user,
                    'platform': serializer.validated_data['platform'],
                    'device_name': serializer.validated_data.get('device_name', ''),
                    'is_active': True
                }
            )
            
            return Response(
                PushDeviceTokenSerializer(device).data,
                status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    def delete(self, request):
        """Unregister device."""
        token = request.data.get('token')
        if not token:
            return Response({'error': 'Token required'}, status=status.HTTP_400_BAD_REQUEST)
        
        deleted_count = PushDeviceToken.objects.filter(
            user=request.user,
            token=token
        ).delete()[0]
        
        if deleted_count > 0:
            return Response({'message': 'Device unregistered'}, status=status.HTTP_200_OK)
        return Response({'error': 'Device not found'}, status=status.HTTP_404_NOT_FOUND)


# ============= Enhanced Notification Views =============

class NotificationTemplateListCreateView(generics.ListCreateAPIView):
    """List all notification templates or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['property', 'template_type', 'trigger_event', 'is_active']
    search_fields = ['name', 'subject']
    ordering = ['name']
    
    def get_queryset(self):
        queryset = NotificationTemplate.objects.select_related('property')
        if hasattr(self.request.user, 'assigned_property') and self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return NotificationTemplateCreateSerializer
        return NotificationTemplateSerializer

    def perform_create(self, serializer):
        # Templates always belong to the creator's property; only superusers /
        # global admins (no property) may create shared (property-less) ones.
        user = self.request.user
        if not user.is_superuser and user.assigned_property:
            serializer.save(property=user.assigned_property)
        else:
            serializer.save()


class NotificationTemplateDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a notification template."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def get_queryset(self):
        queryset = NotificationTemplate.objects.select_related('property')
        if hasattr(self.request.user, 'assigned_property') and self.request.user.assigned_property:
            queryset = queryset.filter(property=self.request.user.assigned_property)
        return queryset
    
    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return NotificationTemplateCreateSerializer
        return NotificationTemplateSerializer


def _log_scope(user):
    """
    Property a log query must be limited to, or None for global users.

    EmailLog/SMSLog carry a ``property`` (set when created through this API).
    Property-bound staff only see their own property's logs: rows with that
    property, plus older rows without one whose template belongs to the
    property. Rows that can't be attributed to a property are visible to the
    system admin only, when he is not working on one property (X-Property-Id).
    Returns _NOTHING for a non-superuser without a property (fail closed; the
    permission engine already refuses them).
    """
    if user.is_superuser:
        # working on one property through X-Property-Id: that property only
        if getattr(user, '_acting_property_id', None):
            return user.assigned_property
        return None
    return getattr(user, 'assigned_property', None) or _NOTHING


_NOTHING = object()


def _email_logs_for(user):
    qs = EmailLog.objects.select_related('template')
    prop = _log_scope(user)
    if prop is _NOTHING:
        return qs.none()
    if prop is not None:
        qs = qs.filter(Q(property=prop) | Q(property__isnull=True, template__property=prop))
    return qs


def _sms_logs_for(user):
    qs = SMSLog.objects.all()
    prop = _log_scope(user)
    if prop is _NOTHING:
        return qs.none()
    if prop is not None:
        qs = qs.filter(property=prop)
    return qs


class EmailLogListCreateView(generics.ListCreateAPIView):
    """List email logs of the user's property or create a new one."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    required_perms = {'GET': 'notifications.logs', 'POST': 'notifications.send'}
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    # related_object_type__in: 'reservation,booking' are all emails to guests about a booking
    filterset_fields = {'template': ['exact'], 'status': ['exact'], 'kind': ['exact'],
                        'related_object_type': ['exact', 'in'], 'related_object_id': ['exact']}
    search_fields = ['to_email', 'subject']
    ordering = ['-created_at']
    
    def get_queryset(self):
        return _email_logs_for(self.request.user)
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return EmailLogCreateSerializer
        return EmailLogSerializer

    def perform_create(self, serializer):
        log = serializer.save(property=self.request.user.assigned_property, requested_by=self.request.user)
        mailer.enqueue(log)
        log.refresh_from_db()


class EmailLogDetailView(generics.RetrieveAPIView):
    """Retrieve an email log (same scoping as the list)."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    required_perms = {'GET': 'notifications.logs'}
    serializer_class = EmailLogSerializer

    def get_queryset(self):
        return _email_logs_for(self.request.user)


class SMSLogListCreateView(generics.ListCreateAPIView):
    """
    List SMS logs of the user's property or create a new one.

    SMS logs have no template, so rows created before ``property`` existed are
    visible to global admins only.
    """
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    required_perms = {'GET': 'notifications.logs', 'POST': 'notifications.send'}
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['status']
    search_fields = ['to_number']
    ordering = ['-created_at']
    
    def get_queryset(self):
        return _sms_logs_for(self.request.user)
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return SMSLogCreateSerializer
        return SMSLogSerializer

    def perform_create(self, serializer):
        # There is no SMS provider behind this: say so instead of leaving it "pending".
        serializer.save(property=self.request.user.assigned_property, status=SMSLog.Status.FAILED,
                        error_message='SMS is not set up on this server, so nothing was sent.')


class SMSLogDetailView(generics.RetrieveAPIView):
    """Retrieve an SMS log (same scoping as the list)."""
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    required_perms = {'GET': 'notifications.logs'}
    serializer_class = SMSLogSerializer
    
    def get_queryset(self):
        return _sms_logs_for(self.request.user)


class SendPushNotificationView(APIView):
    """
    Write a message to staff: it appears in their notification list, and their phone says
    that there is one (the text itself is never shown on a locked screen).
    """
    permission_classes = [IsAuthenticated, IsAdminOrManager]
    
    def post(self, request):
        serializer = PushNotificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        
        # Scoped to the caller's property
        prop = request.user.assigned_property
        users = User.objects.filter(is_active=True)
        if prop:
            users = users.filter(assigned_property=prop)
        if data.get('user_id'):
            users = list(users.filter(id=data['user_id']))
            if not users:
                return Response({'error': 'User not found'}, status=status.HTTP_404_NOT_FOUND)
        else:
            users = list(users.filter(id__in=data['user_ids']))
            if not users:
                return Response({'error': 'No valid users specified'}, status=status.HTTP_400_BAD_REQUEST)
        
        Notification.objects.bulk_create([
            Notification(user=user, property=prop, title=data['title'], message=data['message'],
                         priority=data.get('priority', 'NORMAL'), push_status='PENDING')
            for user in users])
        phones = [token for token in PushDeviceToken.objects.filter(
            user__in=users, is_active=True).values_list('token', flat=True) if push.is_expo_token(token)]
        if not push.push_ready():
            delivery = {'success': False, 'error': 'Phone notifications are not set up on this server.'}
        elif not phones:
            delivery = {'success': False, 'error': 'None of them has the app on a phone with notifications on.'}
        else:
            run_later(PUSH_TASK)
            delivery = {'success': True, 'queued': len(phones)}

        return Response({
            'message': 'Saved in their notification list',
            'recipients': len(users),
            'device_tokens_targeted': len(phones),
            'push_delivery': delivery,
        }, status=status.HTTP_200_OK)


# ============= Emails to guests =============

NO_PROPERTY = {'error': 'Choose a property first.', 'code': 'NO_PROPERTY'}


class GuestEmailSettingsView(APIView):
    """Which emails the hotel sends to its guests, and whether the server can send any."""
    permission_classes = [IsAuthenticated, HasPerm]
    required_perms = {'GET': ('property.settings', 'notifications.logs', 'notifications.templates'),
                      'PATCH': 'property.settings'}

    def _answer(self, prop, choice):
        ready = mailer.email_ready()
        return Response({
            **GuestEmailSettingsSerializer(choice).data,
            'email_ready': ready,
            'email_problem': '' if ready else mailer.NOT_SET_UP_TEXT,
            'reply_to': mailer.valid_address(prop.email),
        })

    def get(self, request):
        prop = request.user.assigned_property
        if prop is None:
            return Response(NO_PROPERTY, status=status.HTTP_400_BAD_REQUEST)
        return self._answer(prop, guest_email.settings_for(prop))

    def patch(self, request):
        prop = request.user.assigned_property
        if prop is None:
            return Response(NO_PROPERTY, status=status.HTTP_400_BAD_REQUEST)
        choice, _created = GuestEmailSettings.objects.get_or_create(property=prop)
        serializer = GuestEmailSettingsSerializer(choice, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return self._answer(prop, choice)


class ReservationEmailsView(APIView):
    """
    GET: the emails about one booking. POST: send the one that fits the booking now
    ("Send again"); refused with a code while email is not set up, the guest has no
    address or the booking is not confirmed.
    """
    permission_classes = [IsAuthenticated, HasPerm]
    required_perms = {'GET': 'reservations.view', 'POST': 'reservations.edit'}

    def _reservation(self, request, pk):
        qs = Reservation.objects.select_related('hotel', 'guest', 'channel__connector_user')
        if request.user.assigned_property:
            qs = qs.filter(hotel=request.user.assigned_property)
        return get_object_or_404(qs, pk=pk)

    def _answer(self, reservation, code=status.HTTP_200_OK):
        ready = mailer.email_ready()
        return Response({
            'email_ready': ready,
            'email_problem': '' if ready else mailer.NOT_SET_UP_TEXT,
            'address': guest_email.guest_address(guest_email.about(reservation)),
            'emails': ReservationEmailSerializer(
                guest_email.logs_of(reservation).select_related('requested_by')[:20], many=True).data,
        }, status=code)

    def get(self, request, pk):
        return self._answer(self._reservation(request, pk))

    def post(self, request, pk):
        reservation = self._reservation(request, pk)
        try:
            guest_email.send_again(reservation, request.user)
        except guest_email.CannotSend as e:
            return Response({'error': str(e), 'code': e.code}, status=status.HTTP_409_CONFLICT)
        return self._answer(reservation, status.HTTP_202_ACCEPTED)


# ============= What I want to be told =============

class NotificationPreferencesView(APIView):
    """
    The kinds of notifications the signed-in person can get (by permissions), each on or
    off. PATCH {"kinds": {"NEW_BOOKING": false}}.
    """
    permission_classes = [IsAuthenticated, HasPerm]
    required_perms = {'GET': AUTH, 'PATCH': AUTH}

    def _answer(self, user, muted):
        return Response({
            'push_ready': push.push_ready(),
            'phones': PushDeviceToken.objects.filter(user=user, is_active=True).count(),
            'kinds': [
                {'kind': kind, 'name': name, 'description': text, 'on': kind not in muted}
                for kind, (name, text, codes, _push) in KINDS.items() if has_any(user, *codes)],
        })

    def get(self, request):
        row = NotificationPreference.objects.filter(user=request.user).first()
        return self._answer(request.user, row.muted if row else [])

    def patch(self, request):
        kinds = request.data.get('kinds') if hasattr(request.data, 'get') else None
        if not isinstance(kinds, dict) or not all(
                kind in KINDS and isinstance(on, bool) for kind, on in kinds.items()):
            return Response({'error': 'Send {"kinds": {"NAME": true or false}}.'}, status=status.HTTP_400_BAD_REQUEST)
        row, _created = NotificationPreference.objects.get_or_create(user=request.user)
        muted = set(row.muted)
        for kind, on in kinds.items():
            (muted.discard if on else muted.add)(kind)
        row.muted = sorted(muted)
        row.save()
        return self._answer(request.user, row.muted)
