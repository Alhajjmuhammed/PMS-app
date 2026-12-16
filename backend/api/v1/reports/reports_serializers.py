"""
Serializers for Reports Module
"""
from rest_framework import serializers
from apps.reports.models import (
    DailyStatistics, MonthlyStatistics, ReportTemplate, NightAudit, AuditLog
)


class DailyStatisticsSerializer(serializers.ModelSerializer):
    """Serializer for daily statistics."""
    property_name = serializers.CharField(source='property.name', read_only=True)
    
    class Meta:
        ref_name = 'DailyStatisticsSerializerExtended'
        model = DailyStatistics
        fields = [
            'id',
            'property',
            'date',
            'total_rooms',
            'rooms_sold',
            'occupancy_percent',
            'available_rooms',
            'complimentary_rooms',
            'room_revenue',
            'other_revenue',
            'total_revenue',
            'adr',
            'revpar',
            'arrivals',
            'departures',
            'created_at',
            'property_name'
        
        ]
        
        read_only_fields = ['id', 'created_at']


class MonthlyStatisticsSerializer(serializers.ModelSerializer):
    """Serializer for monthly statistics."""
    property_name = serializers.CharField(source='property.name', read_only=True)
    
    class Meta:
        ref_name = 'MonthlyStatisticsSerializerExtended'
        model = MonthlyStatistics
        fields = [
            'id',
            'property',
            'year',
            'month',
            'avg_occupancy',
            'avg_adr',
            'avg_revpar',
            'total_revenue',
            'created_at',
            'property_name'
        
        ]
        
        read_only_fields = ['id', 'created_at']


class ReportTemplateSerializer(serializers.ModelSerializer):
    """Serializer for report templates."""
    property_name = serializers.CharField(source='property.name', read_only=True)
    created_by_name = serializers.CharField(source='created_by.get_full_name', read_only=True)
    report_type_display = serializers.CharField(source='get_report_type_display', read_only=True)
    
    class Meta:
        model = ReportTemplate
        fields = [
            'id',
            'property',
            'name',
            'report_type',
            'description',
            'config',
            'is_scheduled',
            'schedule_time',
            'created_by',
            'created_at',
            'property_name', 'created_by_name', 'report_type_display'
        
        ]
        
        read_only_fields = ['id', 'created_by', 'created_at']
    
    def validate_config(self, value):
        """Validate config is a valid JSON object."""
        if not isinstance(value, dict):
            raise serializers.ValidationError("Config must be a JSON object")
        return value


class AuditLogSerializer(serializers.ModelSerializer):
    """Serializer for audit log entries."""
    
    class Meta:
        ref_name = 'AuditLogSerializerExtended'
        model = AuditLog
        fields = [
            'id',
            'night_audit',
            'step',
            'message',
            'is_error',
            'created_at',
        ]
        read_only_fields = ['id', 'created_at']


class NightAuditSerializer(serializers.ModelSerializer):
    """Serializer for night audit."""
    property_name = serializers.CharField(source='property.name', read_only=True)
    completed_by_name = serializers.CharField(
        source='completed_by.get_full_name', read_only=True
    )
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    logs = AuditLogSerializer(many=True, read_only=True)
    duration_minutes = serializers.SerializerMethodField()
    
    class Meta:
        ref_name = 'NightAuditSerializerExtended'
        model = NightAudit
        fields = [
            'id',
            'property',
            'property_name',
            'business_date',
            'status',
            'status_display',
            'no_shows_processed',
            'room_rates_posted',
            'folios_settled',
            'departures_checked',
            'room_revenue',
            'tax_amount',
            'fb_revenue',
            'other_revenue',
            'total_revenue',
            'payments_collected',
            'payments_by_currency',
            'rooms_sold',
            'arrivals_count',
            'departures_count',
            'started_at',
            'completed_at',
            'completed_by',
            'completed_by_name',
            'notes',
            'logs',
            'duration_minutes',
        ]
        
        # Status and every result figure are produced by the start/complete/
        # rollback actions - clients may only create an audit for a date and add notes.
        read_only_fields = [
            'id', 'status', 'no_shows_processed', 'room_rates_posted', 'folios_settled',
            'departures_checked', 'room_revenue', 'tax_amount', 'fb_revenue',
            'other_revenue', 'total_revenue', 'payments_collected', 'payments_by_currency', 'rooms_sold',
            'arrivals_count', 'departures_count', 'started_at', 'completed_at',
            'completed_by',
        ]
        extra_kwargs = {
            'property': {'required': False},
        }

    def to_internal_value(self, data):
        # Optional ADMIN override for today's audit before the cutoff hour.
        # Read here (not a declared field) so the output shape is unchanged.
        force = data.get('force') if hasattr(data, 'get') else None
        self._force = str(force).lower() in ('true', '1', 'yes') if force is not None else False
        return super().to_internal_value(data)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        business_date = attrs.get('business_date')
        if (self.instance is not None and business_date is not None
                and business_date != self.instance.business_date
                and self.instance.status != NightAudit.Status.PENDING):
            # a started / completed audit belongs to its business date (the books)
            raise serializers.ValidationError(
                {'business_date': 'The business date of a started or completed night audit cannot be changed.'})
        if business_date is not None:
            from .serializers import night_audit_date_error
            request = self.context.get('request')
            user = getattr(request, 'user', None)
            prop = (getattr(user, 'assigned_property', None) or attrs.get('property')
                    or getattr(self.instance, 'property', None))
            error = night_audit_date_error(prop, business_date, user, getattr(self, '_force', False))
            if error:
                raise serializers.ValidationError({'business_date': error})
        return attrs
    
    def to_representation(self, obj):
        from apps.poslink.services import report_line
        return {**super().to_representation(obj), **report_line(obj.property, obj.business_date)}

    def get_duration_minutes(self, obj):
        """Calculate audit duration in minutes."""
        if obj.started_at and obj.completed_at:
            duration = obj.completed_at - obj.started_at
            return round(duration.total_seconds() / 60, 2)
        return None


class NightAuditSummarySerializer(serializers.Serializer):
    """Serializer for night audit summary/dashboard."""
    last_audit_date = serializers.DateField(allow_null=True)
    last_audit_status = serializers.CharField()
    pending_audits = serializers.IntegerField()
    completed_this_month = serializers.IntegerField()
    avg_duration_minutes = serializers.FloatField()
    total_revenue_this_month = serializers.DecimalField(max_digits=12, decimal_places=2)


class GenerateReportSerializer(serializers.Serializer):
    """Serializer for report generation requests."""
    report_type = serializers.ChoiceField(choices=ReportTemplate.ReportType.choices)
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    filters = serializers.JSONField(required=False, default=dict)
    
    def validate(self, data):
        """Validate report request."""
        if data['end_date'] < data['start_date']:
            raise serializers.ValidationError(
                "End date must be after start date"
            )
        return data
