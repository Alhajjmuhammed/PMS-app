from rest_framework import serializers
from django.contrib.auth import get_user_model

User = get_user_model()


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class MFAVerifySerializer(serializers.Serializer):
    """Serializer for MFA code verification during login."""
    mfa_token = serializers.CharField(max_length=255, help_text="Temporary MFA session token")
    mfa_code = serializers.CharField(max_length=10, help_text="6-digit MFA code")


class AssignedPropertySerializer(serializers.Serializer):
    """Nested serializer for assigned_property — returns {id, name, currency, timezone} instead of bare PK."""
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    # ISO code the apps show every amount of this property in
    currency = serializers.CharField(read_only=True)
    # the hotel's clock: the apps show times and "today" in this zone
    timezone = serializers.CharField(read_only=True)
    # where the hotel is: the apps name authorities and funds by it; left out until somebody has chosen
    location = serializers.CharField(read_only=True)

    def to_representation(self, prop):
        data = super().to_representation(prop)
        if not data['location']:
            del data['location']
        return data


class UserSerializer(serializers.ModelSerializer):
    # Return assigned_property as {id, name} so the frontend can use
    # user.assigned_property.id and user.assigned_property.name directly.
    assigned_property = AssignedPropertySerializer(read_only=True)

    class Meta:
        model = User
        fields = [
            'id', 'email', 'first_name', 'last_name', 'role',
            'assigned_property', 'phone', 'language', 'is_active',
            'is_superuser', 'last_login', 'date_joined'
        ]
        # role / is_active can only be changed by an admin via the user
        # management endpoints - never by users on their own profile.
        read_only_fields = ['id', 'role', 'is_active', 'is_superuser',
                            'last_login', 'date_joined']


class MeSerializer(UserSerializer):
    """
    The signed-in user (login, MFA verify, /auth/me): the user fields plus what he may
    do. Clients decide what to show ONLY from `permissions` / `modules`.
      permissions:       sorted permission codes (api/permission_registry.py)
      modules:           modules switched on for his property
      custom_role:       {id, name, base_role} or null
      is_property_admin: hotel owner (ADMIN of his property)
      is_system_admin:   superuser
      acting_property:   property chosen with X-Property-Id (system admin), else null
    """
    permissions = serializers.SerializerMethodField()
    modules = serializers.SerializerMethodField()
    custom_role = serializers.SerializerMethodField()
    is_property_admin = serializers.SerializerMethodField()
    is_system_admin = serializers.SerializerMethodField()
    acting_property = serializers.SerializerMethodField()

    class Meta(UserSerializer.Meta):
        fields = UserSerializer.Meta.fields + [
            'permissions', 'modules', 'custom_role', 'is_property_admin', 'is_system_admin', 'acting_property',
        ]

    def to_representation(self, obj):
        data = super().to_representation(obj)
        from apps.poslink.services import feature_on
        if feature_on(obj.assigned_property):   # nothing about it for any other hotel
            data['restaurant_link'] = True
        if obj.is_superuser and not obj.assigned_property:   # looks at all hotels together
            from apps.properties.models import Property
            data['locations'] = sorted(set(Property.objects.order_by().values_list('location', flat=True)))
        return data

    def get_permissions(self, obj):
        from api.perms import effective_permissions
        return sorted(effective_permissions(obj))

    def get_modules(self, obj):
        from api.perms import enabled_modules
        return enabled_modules(obj)

    def get_custom_role(self, obj):
        if not obj.custom_role_id:
            return None
        cr = obj.custom_role
        return {'id': cr.pk, 'name': cr.name, 'base_role': cr.base_role}

    def get_is_property_admin(self, obj):
        from api.perms import is_property_admin
        return is_property_admin(obj)

    def get_is_system_admin(self, obj):
        from api.perms import is_system_admin
        return is_system_admin(obj)

    def get_acting_property(self, obj):
        if getattr(obj, '_acting_property_id', None):
            return {'id': obj.assigned_property.pk, 'name': obj.assigned_property.name}
        return None


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, min_length=8)
    confirm_password = serializers.CharField(write_only=True)
    
    def validate(self, data):
        if data['new_password'] != data['confirm_password']:
            raise serializers.ValidationError("Passwords do not match")
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError as DjangoValidationError
        try:
            validate_password(data['new_password'])
        except DjangoValidationError as e:
            raise serializers.ValidationError({'new_password': list(e.messages)})
        return data


class UserManagementSerializer(serializers.ModelSerializer):
    """
    Serializer for user management (admin operations). Who may set what is checked in
    the views with api/perm_admin.py (role / custom_role / property / status ceilings).
    """
    property_name = serializers.CharField(source='assigned_property.name', read_only=True)
    password = serializers.CharField(write_only=True, required=False)
    custom_role_name = serializers.CharField(source='custom_role.name', read_only=True, default=None)

    class Meta:
        model = User
        fields = [
            'id', 'email', 'first_name', 'last_name', 'role',
            'assigned_property', 'property_name', 'custom_role', 'custom_role_name',
            'phone', 'is_active', 'is_superuser',
            'last_login', 'date_joined', 'password'
        ]
        read_only_fields = ['id', 'last_login', 'date_joined', 'is_superuser']

    def validate_password(self, value):
        from django.contrib.auth.password_validation import validate_password
        validate_password(value)   # the same rules as for a password people choose themselves
        return value

    def create(self, validated_data):
        password = validated_data.pop('password', None)
        # Never allow API-created users to be superusers or staff
        validated_data['is_superuser'] = False
        validated_data['is_staff'] = False
        user = User(**validated_data)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        # Prevent escalation via API
        validated_data.pop('is_superuser', None)
        validated_data.pop('is_staff', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class PermissionSerializer(serializers.Serializer):
    """Serializer for Django permissions."""
    id = serializers.IntegerField()
    name = serializers.CharField()
    codename = serializers.CharField()
    content_type = serializers.SerializerMethodField()
    
    def get_content_type(self, obj):
        return obj.content_type.app_label if obj.content_type else None


class RoleSerializer(serializers.Serializer):
    """Serializer for Django groups (roles)."""
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField()
    description = serializers.CharField(required=False, allow_blank=True)
    permissions = serializers.ListField(
        child=serializers.IntegerField(),
        required=False
    )
