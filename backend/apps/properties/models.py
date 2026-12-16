"""
Property and Hotel Models for Hotel PMS
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from .places import Place
# Re-export SystemSetting so admin.py can import it from this module
from .settings_models import SystemSetting  # noqa: F401


def off_at_first():
    """Modules a new hotel starts without, until the system admin switches them on: payroll
    shows salaries, and changes who may manage the accountant's account."""
    return ['payroll']


class Property(models.Model):
    """Hotel/Property model."""
    
    class PropertyType(models.TextChoices):
        HOTEL = 'HOTEL', _('Hotel')
        RESORT = 'RESORT', _('Resort')
        MOTEL = 'MOTEL', _('Motel')
        HOSTEL = 'HOSTEL', _('Hostel')
        APARTMENT = 'APARTMENT', _('Apartment')
        VILLA = 'VILLA', _('Villa')
        GUESTHOUSE = 'GUESTHOUSE', _('Guest House')

    class Plan(models.TextChoices):
        HOTEL_ONLY = 'hotel_only', _('Hotel only')
        ALL_IN_ONE = 'all_in_one', _('All in one (hotel and restaurant)')
    
    name = models.CharField(_('property name'), max_length=200)
    code = models.CharField(_('property code'), max_length=20, unique=True, blank=True)
    property_type = models.CharField(
        _('property type'),
        max_length=20,
        choices=PropertyType.choices,
        default=PropertyType.HOTEL
    )
    
    # Contact Information
    email = models.EmailField(_('email'), blank=True)
    phone = models.CharField(_('phone'), max_length=20, blank=True)
    fax = models.CharField(_('fax'), max_length=20, blank=True)
    website = models.URLField(_('website'), blank=True)
    
    # Address
    address = models.TextField(_('address'))
    city = models.CharField(_('city'), max_length=100)
    state = models.CharField(_('state/province'), max_length=100, blank=True)
    country = models.CharField(_('country'), max_length=100)
    postal_code = models.CharField(_('postal code'), max_length=20, blank=True)
    
    # Details
    star_rating = models.PositiveSmallIntegerField(_('star rating'), default=3)
    total_rooms = models.PositiveIntegerField(_('total rooms'), default=0)
    total_floors = models.PositiveIntegerField(_('total floors'), default=1)
    check_in_time = models.TimeField(_('check-in time'), default='14:00')
    check_out_time = models.TimeField(_('check-out time'), default='12:00')
    # What the night audit charges a guest who did not come, as a share of the room price.
    no_show_percent = models.DecimalField(_('no-show charge (%)'), max_digits=5, decimal_places=2, default=0,
                                          validators=[MinValueValidator(0), MaxValueValidator(100)])
    
    # Taxes and Settings
    tax_id = models.CharField(_('tax ID'), max_length=50, blank=True)   # TIN in Tanzania
    vrn = models.CharField(_('VAT registration number'), max_length=50, blank=True)
    # Where the hotel is, which decides whose taxes and funds apply (places.py). '': not chosen
    # yet, as on the mainland. Chosen by the owner or the system admin, never guessed.
    location = models.CharField(_('where the hotel is'), max_length=10, choices=Place.choices, blank=True, default='')
    # Any number the ZRA gave the hotel besides TIN and VRN; printed on bills when filled in.
    zra_number = models.CharField(_('ZRA number'), max_length=50, blank=True, default='')
    # The currency of every amount of this property (see apps/core/money.py).
    currency = models.CharField(_('currency'), max_length=3, default='TZS')
    timezone = models.CharField(_('timezone'), max_length=50, default='Africa/Dar_es_Salaam')
    
    # Images
    logo = models.ImageField(_('logo'), upload_to='properties/logos/', blank=True, null=True)
    image = models.ImageField(_('main image'), upload_to='properties/images/', blank=True, null=True)
    
    # Status
    is_active = models.BooleanField(_('active'), default=True)
    # Modules the system admin switched off for this property (module codes from
    # api/permission_registry.py MODULES). Nobody there has their permissions, the
    # owner included. Changed only through the permissions API (superuser).
    disabled_modules = models.JSONField(_('disabled modules'), default=off_at_first, blank=True)
    # What the hotel uses, chosen by the system admin (apps/poslink). Empty: a hotel from
    # before the plans, nothing changed for it.
    plan = models.CharField(_('plan'), max_length=12, choices=Plan.choices, blank=True, default='')
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    updated_at = models.DateTimeField(_('updated at'), auto_now=True)
    
    class Meta:
        verbose_name = _('property')
        verbose_name_plural = _('properties')
        ordering = ['name']
    
    def start_new(self):
        """A hotel made now has the plan "hotel only", without the small restaurant module."""
        self.plan = self.Plan.HOTEL_ONLY
        self.disabled_modules = sorted({*(self.disabled_modules or []), 'pos'})
        self.save(update_fields=['plan', 'disabled_modules', 'updated_at'])

    def save(self, *args, **kwargs):
        if not self.code:
            import re
            import secrets
            words = re.split(r'[\s\-_]+', self.name.upper())
            base = ''.join(w[:3] for w in words if w)[:12] or 'PROP'
            candidate = f"{base}{secrets.token_hex(2).upper()}"[:20]
            while Property.objects.filter(code=candidate).exclude(pk=self.pk).exists():
                candidate = f"{base}{secrets.token_hex(2).upper()}"[:20]
            self.code = candidate
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.code})"


class Building(models.Model):
    """Building within a property."""
    
    property = models.ForeignKey(
        Property,
        on_delete=models.CASCADE,
        related_name='buildings'
    )
    name = models.CharField(_('building name'), max_length=100)
    code = models.CharField(_('building code'), max_length=20)
    floors = models.PositiveIntegerField(_('number of floors'), default=1)
    description = models.TextField(_('description'), blank=True)
    is_active = models.BooleanField(_('active'), default=True)
    
    class Meta:
        verbose_name = _('building')
        verbose_name_plural = _('buildings')
        unique_together = ['property', 'code']
        ordering = ['property', 'name']
    
    def __str__(self):
        return f"{self.property.name} - {self.name}"


class Floor(models.Model):
    """Floor within a building."""
    
    building = models.ForeignKey(
        Building,
        on_delete=models.CASCADE,
        related_name='building_floors'
    )
    number = models.IntegerField(_('floor number'))
    name = models.CharField(_('floor name'), max_length=50, blank=True)
    description = models.TextField(_('description'), blank=True)
    
    class Meta:
        verbose_name = _('floor')
        verbose_name_plural = _('floors')
        unique_together = ['building', 'number']
        ordering = ['building', 'number']
    
    def __str__(self):
        return f"{self.building.name} - Floor {self.number}"


class Department(models.Model):
    """Department within a property."""
    
    property = models.ForeignKey(
        Property,
        on_delete=models.CASCADE,
        related_name='departments'
    )
    name = models.CharField(_('department name'), max_length=100)
    code = models.CharField(_('department code'), max_length=20)
    description = models.TextField(_('description'), blank=True)
    manager = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='managed_departments'
    )
    is_active = models.BooleanField(_('active'), default=True)
    
    class Meta:
        verbose_name = _('department')
        verbose_name_plural = _('departments')
        unique_together = ['property', 'code']
        ordering = ['property', 'name']
    
    def __str__(self):
        return f"{self.property.name} - {self.name}"


class PropertyAmenity(models.Model):
    """Amenities available at property level."""
    
    class AmenityCategory(models.TextChoices):
        GENERAL = 'GENERAL', _('General')
        SERVICES = 'SERVICES', _('Services')
        DINING = 'DINING', _('Dining')
        RECREATION = 'RECREATION', _('Recreation')
        BUSINESS = 'BUSINESS', _('Business')
        WELLNESS = 'WELLNESS', _('Wellness')
        ACCESSIBILITY = 'ACCESSIBILITY', _('Accessibility')
    
    property = models.ForeignKey(
        Property,
        on_delete=models.CASCADE,
        related_name='amenities'
    )
    name = models.CharField(_('amenity name'), max_length=100)
    category = models.CharField(
        _('category'),
        max_length=20,
        choices=AmenityCategory.choices,
        default=AmenityCategory.GENERAL
    )
    description = models.TextField(_('description'), blank=True)
    icon = models.CharField(_('icon'), max_length=50, blank=True)
    is_chargeable = models.BooleanField(_('chargeable'), default=False)
    price = models.DecimalField(_('price'), max_digits=10, decimal_places=2, default=0)
    
    class Meta:
        verbose_name = _('property amenity')
        verbose_name_plural = _('property amenities')
        ordering = ['property', 'category', 'name']
    
    def __str__(self):
        return f"{self.property.name} - {self.name}"


class TaxConfiguration(models.Model):
    """Tax settings for a property."""
    
    property = models.ForeignKey(
        Property,
        on_delete=models.CASCADE,
        related_name='taxes'
    )
    name = models.CharField(_('tax name'), max_length=100)
    code = models.CharField(_('tax code'), max_length=20)
    # a percentage, or an amount per charge (a levy per night) in the property's currency
    rate = models.DecimalField(_('rate (%) or amount'), max_digits=12, decimal_places=2,
                               validators=[MinValueValidator(0)])
    is_percentage = models.BooleanField(_('is percentage'), default=True)
    class Kind(models.TextChoices):
        VAT = 'VAT', _('VAT')
        LEVY = 'LEVY', _('Hotel levy')
        INFRASTRUCTURE = 'INFRASTRUCTURE', _('Infrastructure tax')

    # Which known tax this is (tax_suggestions.py), for the warnings; '' any other.
    kind = models.CharField(max_length=15, choices=Kind.choices, blank=True, default='')
    # An amount for each guest and night of a room (apps/billing/taxes.py), in ``currency``
    # ('': the hotel's own) at ``own_rate`` ("1 currency = own_rate of the hotel's"; None: the
    # hotel's exchange rate).
    per_person = models.BooleanField(_('per person and night'), default=False)
    count_children = models.BooleanField(_('children count'), default=True)
    currency = models.CharField(_('currency of the amount'), max_length=3, blank=True, default='')
    own_rate = models.DecimalField(_('exchange rate for this tax'), max_digits=18, decimal_places=6, null=True,
                                   blank=True, validators=[MinValueValidator(Decimal('0.000001'))])
    applies_to_room = models.BooleanField(_('applies to room'), default=True)
    applies_to_services = models.BooleanField(_('applies to services'), default=True)
    is_active = models.BooleanField(_('active'), default=True)
    
    class Meta:
        verbose_name = _('tax configuration')
        verbose_name_plural = _('tax configurations')
        unique_together = ['property', 'code']
    
    def __str__(self):
        return f"{self.property.name} - {self.name} ({self.rate}{'%' if self.is_percentage else ''})"

    def clean(self):
        if self.is_percentage and self.rate is not None and self.rate > 100:
            raise ValidationError({'rate': _('Tax rate must be between 0 and 100.')})


class SentRequest(models.Model):
    """
    What a request with an ``idempotency_key`` has made, so that the same request sent
    again after a lost answer gets that entry back instead of a second one
    (api/idempotency.py). Old rows are cleaned up with the activity logs.
    """

    property = models.ForeignKey(Property, on_delete=models.CASCADE, null=True, related_name='+')
    kind = models.CharField(max_length=20)
    key = models.CharField(max_length=64)
    digest = models.CharField(max_length=64)   # of everything that was sent
    object_id = models.PositiveBigIntegerField(null=True)
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['kind', 'key'], name='sent_request_once')]
