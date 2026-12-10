from rest_framework import serializers
from apps.frontdesk.models import GuestMessage


class GuestMessageSerializer(serializers.ModelSerializer):
    """Serializer for guest messages."""
    guest_name = serializers.SerializerMethodField()
    room_number = serializers.CharField(source='check_in.room.room_number', read_only=True)
    taken_by_name = serializers.SerializerMethodField()
    message_type_display = serializers.CharField(source='get_message_type_display', read_only=True)
    
    class Meta:
        model = GuestMessage
        fields = [
            'id',
            'check_in',
            'message_type',
            'message',
            'from_name',
            'from_contact',
            'is_delivered',
            'delivered_at',
            'taken_by',
            'created_at',
            'guest_name', 'room_number', 'taken_by_name', 'message_type_display'
        
        ]
        
        # Delivery is recorded via the deliver action; who took the message and
        # which stay it belongs to are fixed at creation.
        read_only_fields = ['id', 'check_in', 'is_delivered', 'delivered_at', 'taken_by', 'created_at']
    
    def get_guest_name(self, obj):
        return obj.check_in.guest.full_name if obj.check_in.guest else ''
    
    def get_taken_by_name(self, obj):
        return obj.taken_by.get_full_name() if obj.taken_by else None


class GuestMessageCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating guest messages."""
    
    class Meta:
        model = GuestMessage
        fields = [
            'check_in', 'message_type', 'message',
            'from_name', 'from_contact'
        ]
    
    def validate_check_in(self, value):
        """Ensure check_in is valid and guest is in-house."""
        if hasattr(value, 'check_out'):
            raise serializers.ValidationError("Cannot send message to a checked-out guest.")
        return value
    
    def create(self, validated_data):
        # Auto-set taken_by from request
        if self.context.get('request'):
            validated_data['taken_by'] = self.context['request'].user
        return super().create(validated_data)


class GuestMessageReplySerializer(serializers.Serializer):
    """Serializer for replying to guest messages."""
    reply = serializers.CharField(max_length=1000)
