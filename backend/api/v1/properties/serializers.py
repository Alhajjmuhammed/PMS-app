from rest_framework import serializers
from apps.properties.places import suggested_place
from apps.properties.models import Property, Building, Floor, SystemSetting, Department, PropertyAmenity, TaxConfiguration


def clean_currency(value):
    value = (value or '').strip().upper()
    if len(value) != 3 or not value.isascii() or not value.isalpha():
        raise serializers.ValidationError('Enter a 3-letter currency code, for example TZS.')
    return value


def clean_timezone(value):
    from zoneinfo import ZoneInfo
    value = (value or '').strip()
    try:
        ZoneInfo(value)
    except Exception:
        raise serializers.ValidationError('Choose a time zone from the list, for example Africa/Dar_es_Salaam.')
    return value


def _effective_property(serializer, data):
    """
    The property an object will actually belong to: its current property on
    update, else the caller's assigned property (views force it on create),
    else the client-sent value (global admins only).
    """
    if serializer.instance is not None and getattr(serializer.instance, 'property_id', None):
        return serializer.instance.property
    request = serializer.context.get('request')
    user = getattr(request, 'user', None)
    prop = getattr(user, 'assigned_property', None) if user and not user.is_superuser else None
    return prop or data.get('property')


class FloorSerializer(serializers.ModelSerializer):
    """Serializer for Floor model."""
    building_name = serializers.CharField(source='building.name', read_only=True)
    
    class Meta:
        model = Floor
        fields = ['id', 'building', 'building_name', 'number', 'name', 'description']
        read_only_fields = ['id']
    
    def validate_number(self, value):
        """Validate floor number."""
        if value < -10 or value > 200:
            raise serializers.ValidationError("Floor number must be between -10 and 200.")
        return value
    
    def validate(self, data):
        """Check uniqueness of floor number within building."""
        building = data.get('building')
        number = data.get('number')
        
        if building and number is not None:
            instance = self.instance
            qs = Floor.objects.filter(building=building, number=number)
            if instance:
                qs = qs.exclude(pk=instance.pk)
            if qs.exists():
                raise serializers.ValidationError({
                    'number': f"Floor {number} already exists in this building."
                })
        
        return data


class BuildingSerializer(serializers.ModelSerializer):
    """Serializer for Building model with nested floors."""
    building_floors = FloorSerializer(many=True, read_only=True)
    property_name = serializers.CharField(source='property.name', read_only=True)
    floor_count = serializers.SerializerMethodField()
    
    class Meta:
        model = Building
        fields = [
            'id', 'property', 'property_name', 'name', 'code', 
            'floors', 'description', 'is_active', 'building_floors', 'floor_count'
        ]
        read_only_fields = ['id']
    
    def get_floor_count(self, obj):
        """Return actual count of floor records."""
        return obj.building_floors.count()
    
    def validate_code(self, value):
        """Validate building code."""
        if not value or len(value.strip()) < 1:
            raise serializers.ValidationError("Building code is required.")
        return value.strip().upper()
    
    def validate_name(self, value):
        """Validate building name."""
        if not value or len(value.strip()) < 2:
            raise serializers.ValidationError("Building name must be at least 2 characters.")
        return value.strip()
    
    def validate_floors(self, value):
        """Validate number of floors."""
        if value < 1 or value > 200:
            raise serializers.ValidationError("Number of floors must be between 1 and 200.")
        return value
    
    def validate(self, data):
        """Check uniqueness of building code within property."""
        property_obj = _effective_property(self, data)
        code = data.get('code', getattr(self.instance, 'code', None))
        
        if property_obj and code:
            instance = self.instance
            qs = Building.objects.filter(property=property_obj, code=code)
            if instance:
                qs = qs.exclude(pk=instance.pk)
            if qs.exists():
                raise serializers.ValidationError({
                    'code': f"Building with code '{code}' already exists in this property."
                })
        
        return data


class BuildingListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for building list view."""
    property_name = serializers.CharField(source='property.name', read_only=True)
    
    class Meta:
        model = Building
        fields = ['id', 'property', 'property_name', 'name', 'code', 'floors', 'is_active']


class PropertySerializer(serializers.ModelSerializer):
    buildings = BuildingSerializer(many=True, read_only=True)
    total_rooms = serializers.IntegerField(read_only=True)
    code = serializers.CharField(max_length=20, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    country = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    # a guess from the address, shown to the owner until he has chosen (location '')
    location_suggestion = serializers.SerializerMethodField()

    class Meta:
        model = Property
        fields = [
            'id', 'name', 'code', 'property_type', 'address', 'city',
            'state', 'country', 'postal_code', 'phone', 'email',
            'website', 'check_in_time', 'check_out_time', 'currency',
            'timezone', 'star_rating', 'is_active', 'buildings', 'total_rooms',
            'disabled_modules', 'tax_id', 'vrn', 'no_show_percent',
            'location', 'location_suggestion', 'zra_number',
        ]
        # switched through /api/v1/permissions/modules/ (system admin)
        read_only_fields = ['disabled_modules']

    def validate(self, data):
        # Auto-generate property code from name if not provided (on create only: a
        # PATCH without a code must not change it)
        if not data.get('code') and (self.instance is None or 'code' in data):
            import re
            import secrets
            name = data.get('name', '')
            words = re.split(r'[\s\-_]+', name.upper())
            base = ''.join(w[:3] for w in words if w)[:12] or 'PROP'
            suffix = secrets.token_hex(2).upper()
            data['code'] = f"{base}{suffix}"[:20]
        return data

    def get_location_suggestion(self, prop):
        return '' if prop.location else suggested_place(prop)

    def validate_location(self, value):
        if not value and self.instance is not None and self.instance.location:
            raise serializers.ValidationError('Choose where this hotel is.')
        return value

    def validate_currency(self, value):
        return clean_currency(value)

    def validate_timezone(self, value):
        return clean_timezone(value)

    def validate_code(self, value):
        # The explicit field above drops the model's UniqueValidator: without this a
        # taken code ended in an IntegrityError (500).
        if value:
            taken = Property.objects.filter(code=value)
            if self.instance is not None:
                taken = taken.exclude(pk=self.instance.pk)
            if taken.exists():
                raise serializers.ValidationError('Another property already uses this code.')
        return value


class SystemSettingSerializer(serializers.ModelSerializer):
    class Meta:
        model = SystemSetting
        fields = [
            'id', 'property', 'language', 'timezone', 'currency',
            'date_format', 'time_format', 'theme',
            'email_notifications', 'push_notifications', 'sms_notifications',
            'tax_rate', 'service_charge_rate',
            'check_in_time', 'check_out_time',
            'extra_settings', 'updated_at'
        ]
        # property is always set by SystemSettingView from the caller's property
        read_only_fields = ['id', 'property', 'updated_at']

    def validate_currency(self, value):
        return clean_currency(value)

    def validate_timezone(self, value):
        return clean_timezone(value)

    def to_representation(self, instance):
        # The property's currency and time zone, not a second copy that could differ.
        data = super().to_representation(instance)
        if instance.property_id:
            data['currency'] = instance.property.currency
            data['timezone'] = instance.property.timezone
        return data


class DepartmentSerializer(serializers.ModelSerializer):
    """Serializer for Department model."""
    property_name = serializers.CharField(source='property.name', read_only=True)
    manager_name = serializers.SerializerMethodField()
    staff_count = serializers.SerializerMethodField()
    
    class Meta:
        model = Department
        fields = [
            'id', 'property', 'property_name', 'name', 'code',
            'description', 'manager', 'manager_name', 'staff_count', 'is_active'
        ]
        read_only_fields = ['id']
    
    def get_manager_name(self, obj):
        return obj.manager.get_full_name() if obj.manager else None
    
    def get_staff_count(self, obj):
        return obj.users.count()
    
    def validate(self, data):
        """Check uniqueness of department code within property."""
        property_obj = _effective_property(self, data)
        code = data.get('code', getattr(self.instance, 'code', None))
        
        if property_obj and code:
            instance = self.instance
            qs = Department.objects.filter(property=property_obj, code=code)
            if instance:
                qs = qs.exclude(pk=instance.pk)
            if qs.exists():
                raise serializers.ValidationError({
                    'code': f"Department with code '{code}' already exists in this property."
                })
        
        return data


class PropertyAmenitySerializer(serializers.ModelSerializer):
    """Serializer for PropertyAmenity model."""
    property_name = serializers.CharField(source='property.name', read_only=True)
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    
    class Meta:
        model = PropertyAmenity
        fields = [
            'id', 'property', 'property_name', 'name', 'category',
            'category_display', 'description', 'icon',
            'is_chargeable', 'price'
        ]
        read_only_fields = ['id']
    
    def validate_price(self, value):
        """Validate price is non-negative."""
        if value < 0:
            raise serializers.ValidationError("Price cannot be negative.")
        return value


class TaxConfigurationSerializer(serializers.ModelSerializer):
    """Serializer for TaxConfiguration model."""
    property_name = serializers.CharField(source='property.name', read_only=True)
    
    class Meta:
        model = TaxConfiguration
        fields = [
            'id', 'property', 'property_name', 'name', 'code', 'rate',
            'is_percentage', 'applies_to_room', 'applies_to_services', 'is_active',
            'kind', 'per_person', 'count_children', 'currency', 'own_rate',
        ]
        read_only_fields = ['id']
    
    def validate_currency(self, value):
        return clean_currency(value) if value else ''

    def _check_per_person(self, data, percentage):
        """An amount for each guest and night: only on rooms, and with a way into the hotel's currency."""
        from apps.billing.taxes import conversion

        def now(field, default=None):
            return data.get(field, getattr(self.instance, field, default))
        if not now('per_person', False):
            if now('currency', '') or now('own_rate'):
                raise serializers.ValidationError({'currency': 'Only a tax per person can be in another currency.'})
            return
        if percentage:
            raise serializers.ValidationError({'is_percentage': 'A tax per person is an amount, not a percentage.'})
        if now('rate') <= 0:
            raise serializers.ValidationError({'rate': 'Enter the amount for one guest and night.'})
        data.update(applies_to_room=True, applies_to_services=False)
        prop = _effective_property(self, data)
        tax = TaxConfiguration(property=prop, currency=now('currency', ''), own_rate=now('own_rate'))
        if now('is_active', True) and prop and conversion(tax, prop) is None:
            raise serializers.ValidationError({'own_rate': 'Enter the exchange rate for this tax, or set the exchange rate of the '
                                                           'hotel first.'})

    def validate_rate(self, value):
        """Validate tax rate."""
        if value < 0:
            raise serializers.ValidationError("Tax rate must be between 0 and 100.")
        return value
    
    def validate(self, data):
        """Check uniqueness of tax code within property; a percentage is at most 100."""
        percentage = data.get('is_percentage', getattr(self.instance, 'is_percentage', True))
        if percentage and data.get('rate', getattr(self.instance, 'rate', 0)) > 100:
            raise serializers.ValidationError({'rate': "Tax rate must be between 0 and 100."})
        self._check_per_person(data, percentage)
        property_obj = _effective_property(self, data)
        code = data.get('code', getattr(self.instance, 'code', None))
        
        if property_obj and code:
            instance = self.instance
            qs = TaxConfiguration.objects.filter(property=property_obj, code=code)
            if instance:
                qs = qs.exclude(pk=instance.pk)
            if qs.exists():
                raise serializers.ValidationError({
                    'code': f"Tax with code '{code}' already exists in this property."
                })
        
        return data

