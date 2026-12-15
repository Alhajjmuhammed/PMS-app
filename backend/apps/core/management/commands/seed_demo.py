"""
Management command: seed_demo
Creates a complete, realistic demo dataset for the Hotel PMS.

Usage:
    python manage.py seed_demo           # full seed
    python manage.py seed_demo --reset   # wipe all demo data first

--reset deletes ALL properties, reservations, folios, guests and non-superuser
users. It only runs when settings.DEBUG is True; anywhere else it also needs
--i-know-this-is-production and the database name typed at the prompt.
"""

import sys

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.contrib.auth import get_user_model
from django.utils import timezone
from decimal import Decimal
from datetime import timedelta, date, time
import random

User = get_user_model()


class Command(BaseCommand):
    help = "Seeds the database with realistic demo data for the Hotel PMS"

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset', action='store_true',
            help='Delete all existing data before seeding (DEBUG only, see below)'
        )
        parser.add_argument(
            '--i-know-this-is-production', action='store_true', dest='i_know_this_is_production',
            help='Allow --reset when DEBUG is False (asks for the database name to confirm)'
        )

    def _confirm_reset(self, options):
        """Refuse to wipe a non-DEBUG database unless explicitly confirmed."""
        if settings.DEBUG:
            return
        if not options.get('i_know_this_is_production'):
            raise CommandError(
                '--reset deletes all properties, reservations, folios, guests and users. '
                'Refusing because DEBUG is False. If you really mean to wipe this database, '
                'add --i-know-this-is-production.'
            )
        db_name = str(connection.settings_dict.get('NAME', ''))
        if not sys.stdin.isatty():
            raise CommandError('--reset with DEBUG=False needs an interactive terminal to confirm.')
        typed = input(
            f'This will DELETE ALL DATA in database "{db_name}". '
            f'Type the database name to continue: '
        )
        if typed.strip() != db_name:
            raise CommandError('Confirmation did not match; nothing was deleted.')

    def handle(self, *args, **options):
        from apps.notifications.signals import quiet
        with quiet():   # no emails to the made-up guests
            self._seed(options)

    def _seed(self, options):
        if options['reset']:
            self._confirm_reset(options)
            self._reset_data()

        self.stdout.write(self.style.MIGRATE_HEADING(
            "\n╔══════════════════════════════════════════╗\n"
            "║     HOTEL PMS  –  DEMO DATA SEEDER      ║\n"
            "╚══════════════════════════════════════════╝\n"
        ))

        today        = timezone.now().date()
        props        = self._create_properties()
        users        = self._create_users(props)
        room_data    = self._create_rooms(props)
        charge_codes = self._create_charge_codes()
        self._create_rates(props, room_data)
        guests       = self._create_guests(props)
        self._create_reservations(props, guests, room_data, users, charge_codes, today)
        self._create_housekeeping_tasks(props, room_data, users, today)
        self._create_maintenance_requests(props, room_data, users, today)
        self._create_pos_data(props, users, today)
        self._create_notification_templates(props)
        self._print_summary()

    # ──────────────────────────────────────────────────────────────────────────
    def _reset_data(self):
        from apps.billing.models import FolioCharge, Payment, Folio
        from apps.reservations.models import Reservation
        from apps.frontdesk.models import CheckIn, CheckOut
        from apps.housekeeping.models import HousekeepingTask
        from apps.maintenance.models import MaintenanceRequest
        from apps.pos.models import POSOrder
        from apps.guests.models import Guest
        from apps.rooms.models import Room, RoomType
        from apps.rates.models import RatePlan, RoomRate, Season
        from apps.properties.models import Property, Department, Floor, Building
        from apps.notifications.models import NotificationTemplate

        self.stdout.write("  Resetting demo data...")
        for model in [FolioCharge, Payment, Folio, CheckOut, CheckIn,
                      POSOrder, HousekeepingTask, MaintenanceRequest,
                      Reservation, Guest, RoomRate, RatePlan, Season,
                      Room, RoomType, NotificationTemplate,
                      Department, Floor, Building]:
            model.objects.all().delete()
        Property.objects.all().delete()
        User.objects.filter(is_superuser=False).delete()
        self.stdout.write(self.style.SUCCESS("  ✓ Reset complete\n"))

    # ──────────────────────────────────────────────────────────────────────────
    # PROPERTIES
    # ──────────────────────────────────────────────────────────────────────────
    def _create_properties(self):
        from apps.properties.models import Property, Building, Floor, Department

        self.stdout.write("► Creating properties...")

        p1, _ = Property.objects.get_or_create(
            code='GRAND',
            defaults=dict(
                name='Grand Palace Hotel', property_type='HOTEL', star_rating=5,
                total_rooms=80, total_floors=8,
                email='info@grandpalace.com', phone='+1-555-0100',
                address='123 Grand Avenue', city='New York',
                state='NY', country='US', postal_code='10001',
                check_in_time=time(14, 0), check_out_time=time(11, 0),
                currency='USD', timezone='America/New_York',
            )
        )

        p2, _ = Property.objects.get_or_create(
            code='AZURE',
            defaults=dict(
                name='Azure Boutique Hotel', property_type='HOTEL', star_rating=4,
                total_rooms=40, total_floors=4,
                email='info@azureboutique.com', phone='+1-555-0200',
                address='456 Ocean Drive', city='Miami',
                state='FL', country='US', postal_code='33139',
                check_in_time=time(15, 0), check_out_time=time(12, 0),
                currency='USD', timezone='America/New_York',
            )
        )

        for prop in [p1, p2]:
            b, _ = Building.objects.get_or_create(
                property=prop, name='Main Building',
                defaults={'code': 'MAIN', 'floors': prop.total_floors}
            )
            for fn in range(1, prop.total_floors + 1):
                Floor.objects.get_or_create(
                    building=b, number=fn,
                    defaults={'name': f'Floor {fn}'}
                )
            for dept_name, dept_code in [
                ('Front Desk', 'FD'), ('Housekeeping', 'HK'),
                ('Maintenance', 'MT'), ('Food & Beverage', 'FB'),
                ('Accounting', 'AC'), ('Management', 'MG'),
            ]:
                Department.objects.get_or_create(
                    property=prop, code=dept_code,
                    defaults={'name': dept_name}
                )

        self.stdout.write(self.style.SUCCESS(f"  ✓ {p1.name}  |  {p2.name}"))
        return [p1, p2]

    # ──────────────────────────────────────────────────────────────────────────
    # USERS
    # ──────────────────────────────────────────────────────────────────────────
    def _create_users(self, props):
        self.stdout.write("► Creating users...")
        p1, p2 = props

        su   = self._uoc('admin@hotelpms.com',           'Admin@2026!',     'Super',   'Admin',     'ADMIN',        True,  None)
        gm1  = self._uoc('manager@grandpalace.com',      'Manager@2026!',   'James',   'Wilson',    'MANAGER',      False, p1)
        gf1  = self._uoc('frontdesk@grandpalace.com',    'FrontDesk@2026!', 'Sarah',   'Johnson',   'FRONT_DESK',   False, p1)
        gf2  = self._uoc('frontdesk2@grandpalace.com',   'FrontDesk@2026!', 'Michael', 'Brown',     'FRONT_DESK',   False, p1)
        gh1  = self._uoc('hk@grandpalace.com',           'HK@2026!',        'Maria',   'Garcia',    'HOUSEKEEPING', False, p1)
        gh2  = self._uoc('hk2@grandpalace.com',          'HK@2026!',        'Anna',    'Martinez',  'HOUSEKEEPING', False, p1)
        gmt  = self._uoc('maintenance@grandpalace.com',  'Maint@2026!',     'Robert',  'Davis',     'MAINTENANCE',  False, p1)
        ga   = self._uoc('accounts@grandpalace.com',     'Accounts@2026!',  'Linda',   'Thompson',  'ACCOUNTANT',   False, p1)
        gpos = self._uoc('pos@grandpalace.com',          'POS@2026!',       'Kevin',   'White',     'POS_STAFF',    False, p1)
        am1  = self._uoc('manager@azure.com',            'Manager@2026!',   'Emma',    'Collins',   'MANAGER',      False, p2)
        af1  = self._uoc('frontdesk@azure.com',          'FrontDesk@2026!', 'Carlos',  'Rodriguez', 'FRONT_DESK',   False, p2)
        ah1  = self._uoc('hk@azure.com',                 'HK@2026!',        'Fatima',  'Okafor',    'HOUSEKEEPING', False, p2)
        amt  = self._uoc('maintenance@azure.com',        'Maint@2026!',     'Tom',     'Baker',     'MAINTENANCE',  False, p2)

        self.stdout.write(self.style.SUCCESS(f"  ✓ {User.objects.count()} users created"))
        return {
            'superadmin': su,
            'p1_manager': gm1, 'p1_fd': gf1, 'p1_fd2': gf2,
            'p1_hk': gh1, 'p1_hk2': gh2, 'p1_maint': gmt,
            'p1_accounts': ga, 'p1_pos': gpos,
            'p2_manager': am1, 'p2_fd': af1,
            'p2_hk': ah1, 'p2_maint': amt,
        }

    def _uoc(self, email, password, first_name, last_name,
             role='FRONT_DESK', is_superuser=False, prop=None):
        user, created = User.objects.get_or_create(
            email=email,
            defaults=dict(
                first_name=first_name, last_name=last_name, role=role,
                is_superuser=is_superuser,
                is_staff=is_superuser or role in ('ADMIN', 'MANAGER'),
                assigned_property=prop,
            )
        )
        if created:
            user.set_password(password)
            user.save()
        return user

    # ──────────────────────────────────────────────────────────────────────────
    # ROOMS
    # ──────────────────────────────────────────────────────────────────────────
    def _create_rooms(self, props):
        from apps.rooms.models import Room, RoomType, RoomAmenity, RoomTypeAmenity

        self.stdout.write("► Creating room types & rooms...")
        p1, p2 = props

        amenities = {}
        for code, name, cat in [
            ('WIFI',       'Free WiFi',        'TECHNOLOGY'),
            ('AC',         'Air Conditioning', 'COMFORT'),
            ('TV',         'Smart TV',         'TECHNOLOGY'),
            ('MINIBAR',    'Minibar',           'DINING'),
            ('SAFE',       'In-room Safe',     'SECURITY'),
            ('BATH',       'Bathtub',          'BATHROOM'),
            ('BALCONY',    'Balcony',          'OUTDOOR'),
            ('OCEAN_VIEW', 'Ocean View',       'VIEW'),
        ]:
            a, _ = RoomAmenity.objects.get_or_create(
                code=code, defaults={'name': name, 'category': cat}
            )
            amenities[code] = a

        def make_rt(prop, code, name, max_occ, max_adults, base_rate,
                    bed_type, size_sqm, amenity_codes):
            rt, _ = RoomType.objects.get_or_create(
                hotel=prop, code=code,
                defaults=dict(
                    name=name, max_occupancy=max_occ, max_adults=max_adults, max_children=2,
                    base_rate=Decimal(str(base_rate)),
                    extra_adult_rate=Decimal('50.00'), extra_child_rate=Decimal('25.00'),
                    bed_type=bed_type, size_sqm=size_sqm,
                    description=f'{name} at {prop.name}', is_active=True,
                )
            )
            for ac in amenity_codes:
                if ac in amenities:
                    RoomTypeAmenity.objects.get_or_create(room_type=rt, amenity=amenities[ac])
            return rt

        p1_std  = make_rt(p1, 'STD',  'Standard Room',   2, 2, 120, 'QUEEN', 28, ['WIFI','AC','TV','SAFE'])
        p1_dlx  = make_rt(p1, 'DLX',  'Deluxe Room',     2, 2, 180, 'KING',  35, ['WIFI','AC','TV','MINIBAR','SAFE'])
        p1_ste  = make_rt(p1, 'STE',  'Junior Suite',    3, 2, 280, 'KING',  52, ['WIFI','AC','TV','MINIBAR','SAFE','BATH'])
        p1_pnth = make_rt(p1, 'PNTH', 'Penthouse Suite', 4, 2, 550, 'KING',  95, ['WIFI','AC','TV','MINIBAR','SAFE','BATH','BALCONY'])

        p2_std  = make_rt(p2, 'STD',  'Standard Room',   2, 2, 100, 'QUEEN', 24, ['WIFI','AC','TV'])
        p2_ocn  = make_rt(p2, 'OCN',  'Ocean View Room', 2, 2, 160, 'KING',  30, ['WIFI','AC','TV','BALCONY','OCEAN_VIEW'])
        p2_ste  = make_rt(p2, 'STE',  'Deluxe Suite',    3, 2, 240, 'KING',  48, ['WIFI','AC','TV','MINIBAR','SAFE','BATH','OCEAN_VIEW'])

        from apps.properties.models import Floor, Building

        # Room.RoomStatus codes; occupied rooms come from the seeded check-ins
        statuses = ['VC'] * 6 + ['VD'] * 2 + ['OOO'] * 1
        p1_fl   = {1: p1_std, 2: p1_std, 3: p1_std, 4: p1_dlx,
                   5: p1_dlx, 6: p1_dlx, 7: p1_ste, 8: p1_pnth}
        p2_fl   = {1: p2_std, 2: p2_std, 3: p2_ocn, 4: p2_ste}

        # Pre-fetch Floor objects keyed by (hotel, floor_number)
        def get_floor(prop, fl_num):
            bldg = Building.objects.filter(property=prop).first()
            if bldg:
                f = Floor.objects.filter(building=bldg, number=fl_num).first()
                if f:
                    return f
            return None

        rooms_p1, rooms_p2 = [], []
        for fl in range(1, 9):
            floor_obj = get_floor(p1, fl)
            for unit in range(1, 11):
                r, _ = Room.objects.get_or_create(
                    hotel=p1, room_number=f"{fl}{unit:02d}",
                    defaults=dict(room_type=p1_fl[fl], floor=floor_obj,
                                  status=random.choice(statuses), is_active=True)
                )
                rooms_p1.append(r)

        for fl in range(1, 5):
            floor_obj = get_floor(p2, fl)
            for unit in range(1, 11):
                r, _ = Room.objects.get_or_create(
                    hotel=p2, room_number=f"{fl}{unit:02d}",
                    defaults=dict(room_type=p2_fl[fl], floor=floor_obj,
                                  status=random.choice(statuses), is_active=True)
                )
                rooms_p2.append(r)

        self.stdout.write(self.style.SUCCESS(
            f"  ✓ {len(rooms_p1)} rooms (Grand Palace)  |  {len(rooms_p2)} rooms (Azure)"))
        return {
            'p1': rooms_p1, 'p2': rooms_p2,
            'p1_types': [p1_std, p1_dlx, p1_ste, p1_pnth],
            'p2_types': [p2_std, p2_ocn, p2_ste],
        }

    # ──────────────────────────────────────────────────────────────────────────
    # CHARGE CODES
    # ──────────────────────────────────────────────────────────────────────────
    def _create_charge_codes(self):
        from apps.billing.models import ChargeCode

        self.stdout.write("► Creating charge codes...")
        data = [
            ('ROOM',    'Room Rate',        'ROOM',      Decimal('150.00'), True),
            ('FB',      'Food & Beverage',  'FOOD',      Decimal('35.00'),  True),
            ('MINIBAR', 'Minibar',          'MINIBAR',   Decimal('20.00'),  True),
            ('LAUNDRY', 'Laundry Service',  'LAUNDRY',   Decimal('25.00'),  True),
            ('PARKING', 'Valet Parking',    'PARKING',   Decimal('40.00'),  False),
            ('PHONE',   'Phone Charges',    'TELEPHONE', Decimal('10.00'),  True),
            ('SPA',     'Spa & Wellness',   'SPA',       Decimal('80.00'),  True),
            ('XFER',    'Airport Transfer', 'OTHER',     Decimal('75.00'),  False),
        ]
        result = {}
        for code, name, cat, amt, taxable in data:
            cc, _ = ChargeCode.objects.get_or_create(
                code=code,
                defaults=dict(name=name, category=cat, default_amount=amt,
                              is_taxable=taxable, is_active=True)
            )
            result[code] = cc
        self.stdout.write(self.style.SUCCESS(f"  ✓ {len(result)} charge codes"))
        return result

    # ──────────────────────────────────────────────────────────────────────────
    # RATES
    # ──────────────────────────────────────────────────────────────────────────
    def _create_rates(self, props, room_data):
        from apps.rates.models import RatePlan, Season, RoomRate

        self.stdout.write("► Creating rate plans & rates...")
        today = timezone.now().date()

        for prop, types_key in [(props[0], 'p1_types'), (props[1], 'p2_types')]:
            plans_data = [
                ('RACK', 'Rack Rate',           'RACK',      Decimal('1.00')),
                ('BAR',  'Best Available Rate', 'BAR',       Decimal('0.85')),
                ('CORP', 'Corporate Rate',      'CORPORATE', Decimal('0.75')),
                ('OTA',  'OTA / Online',        'OTA',       Decimal('0.90')),
                ('PKG',  'Bed & Breakfast',     'PACKAGE',   Decimal('1.10')),
            ]
            plans = []
            for code, name, rtype, mult in plans_data:
                plan, _ = RatePlan.objects.get_or_create(
                    property=prop, code=code,
                    defaults=dict(
                        name=name, rate_type=rtype,
                        valid_from=today, valid_to=today + timedelta(days=365),
                        min_nights=1, is_refundable=(code != 'OTA'),
                        cancellation_policy='Free cancellation 24h before arrival',
                        is_active=True,
                    )
                )
                plans.append((plan, mult))

            season_defs = [
                ('Low Season',     date(today.year, 1,  1),  date(today.year, 5, 31)),
                ('High Season',    date(today.year, 6,  1),  date(today.year, 8, 31)),
                ('Peak / Holiday', date(today.year, 12, 15), date(today.year, 12, 31)),
            ]
            seasons = []
            for sname, sd, ed in season_defs:
                s, _ = Season.objects.get_or_create(
                    property=prop, name=sname,
                    defaults=dict(start_date=sd, end_date=ed, is_active=True)
                )
                seasons.append(s)

            s_mults = [Decimal('0.85'), Decimal('1.20'), Decimal('1.50')]

            for rt in room_data[types_key]:
                for plan, plan_mult in plans:
                    for season, s_mult in zip(seasons, s_mults):
                        base = (rt.base_rate * plan_mult * s_mult).quantize(Decimal('0.01'))
                        RoomRate.objects.get_or_create(
                            room_type=rt, rate_plan=plan, season=season,
                            defaults=dict(
                                single_rate=base,
                                double_rate=(base * Decimal('1.10')).quantize(Decimal('0.01')),
                                extra_adult=Decimal('50.00'),
                                extra_child=Decimal('25.00'),
                                is_active=True,
                            )
                        )

        self.stdout.write(self.style.SUCCESS("  ✓ Rate plans, seasons & room rates created"))

    # ──────────────────────────────────────────────────────────────────────────
    # GUESTS
    # ──────────────────────────────────────────────────────────────────────────
    def _create_guests(self, props):
        from apps.guests.models import Guest

        self.stdout.write("► Creating guest profiles...")
        p1, p2 = props

        # vip_level is PositiveSmallIntegerField: 0=none, 1=bronze, 2=silver, 3=gold, 4=platinum
        # guest_type choices: INDIVIDUAL, CORPORATE, VIP
        guest_data = [
            ('James',    'Anderson',  'j.anderson@email.com',   '+1-555-1001',  'US', 'VIP',        3, p1),
            ('Sophia',   'Chen',      'sophia.chen@email.com',  '+1-555-1002',  'CN', 'VIP',        2, p1),
            ('Mohammed', 'Al-Rashid', 'm.alrashid@email.com',   '+971-50-1003', 'AE', 'VIP',        4, p1),
            ('Emily',    'Brown',     'e.brown@email.com',      '+44-20-1004',  'GB', 'INDIVIDUAL', 0, p1),
            ('Carlos',   'Rodriguez', 'c.rodriguez@email.com',  '+1-555-1005',  'MX', 'CORPORATE',  0, p1),
            ('Aisha',    'Patel',     'a.patel@email.com',      '+91-98-1006',  'IN', 'INDIVIDUAL', 0, p1),
            ('David',    'Kim',       'd.kim@email.com',        '+82-10-1007',  'KR', 'VIP',        1, p1),
            ('Fatima',   'Okonkwo',   'f.okonkwo@email.com',    '+234-80-1008', 'NG', 'INDIVIDUAL', 0, p1),
            ('Lucas',    'Meyer',     'l.meyer@email.com',      '+49-30-1009',  'DE', 'CORPORATE',  0, p2),
            ('Yuki',     'Tanaka',    'y.tanaka@email.com',     '+81-90-1010',  'JP', 'VIP',        2, p2),
            ('Isabella', 'Rossi',     'i.rossi@email.com',      '+39-06-1011',  'IT', 'INDIVIDUAL', 0, p2),
            ('Ahmad',    'Hassan',    'a.hassan@email.com',     '+20-10-1012',  'EG', 'VIP',        1, p2),
            ('Grace',    'Williams',  'g.williams@email.com',   '+1-555-1013',  'US', 'INDIVIDUAL', 0, p1),
            ('Pierre',   'Dupont',    'p.dupont@email.com',     '+33-1-1014',   'FR', 'CORPORATE',  0, p1),
            ('Mei',      'Wang',      'm.wang@email.com',       '+86-13-1015',  'CN', 'INDIVIDUAL', 0, p2),
        ]

        guests = []
        for fn, ln, email, phone, nat, gtype, vip_level, home_prop in guest_data:
            g, _ = Guest.objects.get_or_create(
                email=email,
                defaults=dict(
                    first_name=fn, last_name=ln, phone=phone,
                    nationality=nat, guest_type=gtype, vip_level=vip_level,
                    loyalty_points=random.randint(100, 5000) if vip_level > 0 else 0,
                    total_stays=random.randint(1, 20),
                    home_property=home_prop,
                )
            )
            guests.append(g)

        self.stdout.write(self.style.SUCCESS(f"  ✓ {len(guests)} guest profiles"))
        return guests

    # ──────────────────────────────────────────────────────────────────────────
    # RESERVATIONS, CHECK-INS & BILLING
    # ──────────────────────────────────────────────────────────────────────────
    def _create_reservations(self, props, guests, room_data, users, charge_codes, today):
        from apps.reservations.models import Reservation
        from apps.billing.models import Folio, FolioCharge, Payment
        from apps.frontdesk.models import CheckIn

        self.stdout.write("► Creating reservations & folios...")
        p1, p2    = props
        p1_rooms  = room_data['p1']
        p2_rooms  = room_data['p2']
        cc_room   = charge_codes['ROOM']
        cc_fb     = charge_codes['FB']
        cc_mini   = charge_codes['MINIBAR']
        res_count = 0
        ci_count  = 0

        def make_res(prop, guest, check_in, check_out, status, source, adults, amount, created_by):
            if Reservation.objects.filter(hotel=prop, guest=guest, check_in_date=check_in).exists():
                return None
            return Reservation.objects.create(
                hotel=prop, guest=guest,
                check_in_date=check_in, check_out_date=check_out,
                status=status, source=source, adults=adults,
                total_amount=Decimal(str(round(amount, 2))),
                deposit_amount=Decimal(str(round(amount * 0.3, 2))),
                deposit_paid=status in ('CONFIRMED', 'CHECKED_IN', 'CHECKED_OUT'),
                created_by=created_by,
            )

        # ── Active check-ins at Grand Palace ──
        checkin_scenarios = [
            (guests[0],  p1_rooms[3],  today - timedelta(1), today + timedelta(2), 2),
            (guests[1],  p1_rooms[10], today - timedelta(2), today + timedelta(1), 2),
            (guests[2],  p1_rooms[20], today,                today + timedelta(4), 1),
            (guests[3],  p1_rooms[30], today - timedelta(1), today + timedelta(1), 2),
            (guests[4],  p1_rooms[40], today,                today + timedelta(3), 2),
            (guests[5],  p1_rooms[50], today - timedelta(3), today,                2),
        ]

        for guest, room, ci, co, adults in checkin_scenarios:
            nights = max((co - ci).days, 1)
            amount = float(room.room_type.base_rate) * nights
            res = make_res(p1, guest, ci, co, 'CHECKED_IN', 'DIRECT', adults, amount, users['p1_fd'])
            if not res:
                continue
            res_count += 1

            folio = Folio.objects.create(
                reservation=res, guest=guest,
                folio_number=f"F{res.id:05d}", status='OPEN',
            )
            for n in range(nights):
                FolioCharge.objects.create(
                    folio=folio, charge_code=cc_room,
                    description=f'Room {room.room_number} – Night {n+1}',
                    unit_price=room.room_type.base_rate,
                    quantity=1, charge_date=ci + timedelta(n),
                    amount=room.room_type.base_rate,
                )
            if guest.guest_type in ('VIP', 'LOYALTY'):
                FolioCharge.objects.create(
                    folio=folio, charge_code=cc_fb,
                    description='Breakfast', unit_price=Decimal('45.00'),
                    quantity=adults, charge_date=today,
                    amount=Decimal('45.00') * adults,
                )
            if random.random() > 0.5:
                FolioCharge.objects.create(
                    folio=folio, charge_code=cc_mini,
                    description='Minibar', unit_price=Decimal('35.00'),
                    quantity=1, charge_date=ci, amount=Decimal('35.00'),
                )
            Payment.objects.create(
                folio=folio, payment_method='CREDIT_CARD',
                amount=Decimal(str(round(amount * 0.3, 2))),
                received_by=users['p1_fd'],
                reference=f'Deposit – reservation #{res.id}',
            )
            CheckIn.objects.get_or_create(
                reservation=res,
                defaults=dict(
                    room=room, guest=guest,
                    check_in_time=timezone.now() - timedelta(hours=random.randint(1, 12)),
                    expected_check_out=co,
                    registration_number=f'REG{res.id:05d}',
                    keys_issued=2,
                    checked_in_by=users['p1_fd'],
                )
            )
            ci_count += 1

        # ── Upcoming confirmed reservations ──
        upcoming = [
            (guests[6],  p1_rooms[5],  today + timedelta(1), today + timedelta(3), p1),
            (guests[7],  p1_rooms[15], today + timedelta(2), today + timedelta(5), p1),
            (guests[8],  p2_rooms[2],  today + timedelta(1), today + timedelta(2), p2),
            (guests[9],  p2_rooms[12], today + timedelta(3), today + timedelta(7), p2),
            (guests[10], p2_rooms[22], today + timedelta(2), today + timedelta(4), p2),
            (guests[11], p1_rooms[25], today + timedelta(4), today + timedelta(6), p1),
            (guests[12], p1_rooms[35], today + timedelta(1), today + timedelta(4), p1),
            (guests[13], p1_rooms[45], today + timedelta(5), today + timedelta(8), p1),
            (guests[14], p2_rooms[5],  today + timedelta(2), today + timedelta(5), p2),
        ]
        for guest, room, ci, co, prop in upcoming:
            amount = float(room.room_type.base_rate) * max((co - ci).days, 1)
            mgr    = users['p1_manager'] if prop == p1 else users['p2_manager']
            res = make_res(prop, guest, ci, co, 'CONFIRMED',
                           random.choice(['DIRECT', 'OTA', 'CORPORATE']), 2, amount, mgr)
            if res:
                res_count += 1

        # ── Today arrivals pending check-in ──
        for guest, room in [(guests[6], p1_rooms[60]), (guests[11], p1_rooms[61])]:
            amount = float(room.room_type.base_rate) * 2
            res = make_res(p1, guest, today, today + timedelta(2), 'CONFIRMED',
                           'DIRECT', 2, amount, users['p1_fd'])
            if res:
                res_count += 1

        # ── Historical checked-out ──
        for guest, room in zip(guests[:5], p1_rooms[65:70]):
            ci = today - timedelta(days=random.randint(5, 20))
            co = ci + timedelta(days=random.randint(1, 5))
            nights = max((co - ci).days, 1)
            amount = float(room.room_type.base_rate) * nights
            res = make_res(p1, guest, ci, co, 'CHECKED_OUT', 'DIRECT', 2, amount, users['p1_fd'])
            if not res:
                continue
            res_count += 1
            folio = Folio.objects.create(
                reservation=res, guest=guest,
                folio_number=f"FH{res.id:05d}", status='CLOSED',
            )
            for n in range(nights):
                FolioCharge.objects.create(
                    folio=folio, charge_code=cc_room,
                    description=f'Room {room.room_number} Night {n+1}',
                    unit_price=room.room_type.base_rate,
                    quantity=1, charge_date=ci + timedelta(n),
                    amount=room.room_type.base_rate,
                )
            Payment.objects.create(
                folio=folio, payment_method='CREDIT_CARD',
                amount=Decimal(str(amount)),
                received_by=users['p1_fd'],
                reference='Full payment at checkout',
            )

        self.stdout.write(self.style.SUCCESS(
            f"  ✓ {res_count} reservations  |  {ci_count} active check-ins"))

    # ──────────────────────────────────────────────────────────────────────────
    # HOUSEKEEPING
    # ──────────────────────────────────────────────────────────────────────────
    def _create_housekeeping_tasks(self, props, room_data, users, today):
        from apps.housekeeping.models import HousekeepingTask, LinenInventory, AmenityInventory

        self.stdout.write("► Creating housekeeping tasks & inventory...")
        p1 = props[0]
        hk_staff = [users['p1_hk'], users['p1_hk2']]

        task_templates = [
            ('CLEANING',        'NORMAL', 'PENDING',     'Morning cleaning'),
            ('CLEANING',        'HIGH',   'IN_PROGRESS', 'Deep clean after late checkout'),
            ('TURNDOWN',        'NORMAL', 'PENDING',     'Evening turndown service'),
            ('INSPECTION',      'NORMAL', 'PENDING',     'Post-cleaning inspection'),
            ('LINEN_CHANGE',    'NORMAL', 'COMPLETED',   'Full linen change'),
            ('AMENITY_REFILL',  'LOW',    'PENDING',     'Restock bathroom amenities'),
            ('SPECIAL_REQUEST', 'HIGH',   'PENDING',     'Guest requested extra pillows'),
            ('DEEP_CLEAN',      'NORMAL', 'PENDING',     'Weekly deep clean'),
        ]

        for i, room in enumerate(room_data['p1'][:15]):
            task_type, priority, status, notes = task_templates[i % len(task_templates)]
            HousekeepingTask.objects.get_or_create(
                room=room, task_type=task_type, scheduled_date=today,
                defaults=dict(
                    priority=priority, status=status,
                    assigned_to=hk_staff[i % 2], notes=notes,
                    started_at=timezone.now() - timedelta(hours=2) if status == 'IN_PROGRESS' else None,
                    completed_at=timezone.now() - timedelta(hours=1) if status == 'COMPLETED' else None,
                )
            )

        for linen_type, total, in_use, in_laundry, reorder in [
            ('SHEETS',     500, 125, 25, 100),
            ('PILLOWCASES',300,  75, 15,  60),
            ('BATH_TOWELS',400, 100, 20,  80),
            ('HAND_TOWELS',400, 100, 20,  80),
            ('POOL_TOWELS',200,  50, 10,  40),
            ('BATHROBES',  100,  25,  5,  20),
        ]:
            LinenInventory.objects.get_or_create(
                hotel=p1, linen_type=linen_type,
                defaults=dict(quantity_total=total, quantity_in_use=in_use,
                              quantity_in_laundry=in_laundry, quantity_damaged=0,
                              reorder_level=reorder)
            )

        for code, name, cat, qty, reorder, cost in [
            ('SHAMPOO',    'Shampoo Bottles',  'TOILETRIES', 300, 50,  Decimal('1.50')),
            ('COND',       'Conditioner',      'TOILETRIES', 300, 50,  Decimal('1.50')),
            ('SOAP',       'Soap Bars',        'TOILETRIES', 400, 80,  Decimal('0.80')),
            ('TOOTHBRUSH', 'Toothbrush Kits',  'TOILETRIES', 150, 30,  Decimal('2.00')),
            ('SLIPPERS',   'Slippers (pairs)', 'CLOTHING',   200, 40,  Decimal('3.50')),
            ('COFFEE_PKT', 'Coffee Sachets',   'BEVERAGE',   500, 100, Decimal('0.50')),
        ]:
            AmenityInventory.objects.get_or_create(
                hotel=p1, code=code,
                defaults=dict(name=name, category=cat, quantity=qty,
                              reorder_level=reorder, unit_cost=cost)
            )

        self.stdout.write(self.style.SUCCESS("  ✓ Housekeeping tasks, linen & amenity inventory"))

    # ──────────────────────────────────────────────────────────────────────────
    # MAINTENANCE
    # ──────────────────────────────────────────────────────────────────────────
    def _create_maintenance_requests(self, props, room_data, users, today):
        from apps.maintenance.models import MaintenanceRequest, Asset

        self.stdout.write("► Creating maintenance requests & assets...")
        p1       = props[0]
        maint    = users['p1_maint']
        mgr      = users['p1_manager']
        p1_rooms = room_data['p1']

        requests_data = [
            ('PLUMBING',   'HIGH',      'IN_PROGRESS', p1_rooms[2],  'Leaking faucet in bathroom'),
            ('ELECTRICAL', 'MEDIUM',    'PENDING',     p1_rooms[8],  'AC not cooling properly'),
            ('HVAC',       'MEDIUM',    'ASSIGNED',    p1_rooms[15], 'Thermostat malfunction'),
            ('FURNITURE',  'LOW',       'PENDING',     p1_rooms[22], 'Chair leg broken'),
            ('APPLIANCE',  'HIGH',      'COMPLETED',   p1_rooms[30], 'TV not powering on'),
            ('GENERAL',    'LOW',       'PENDING',     p1_rooms[38], 'Door squeaking'),
            ('ELECTRICAL', 'EMERGENCY', 'IN_PROGRESS', None,         'Hallway lighting – Floor 5 out'),
            ('PLUMBING',   'HIGH',      'PENDING',     p1_rooms[44], 'Shower drain blocked'),
            ('STRUCTURAL', 'LOW',       'PENDING',     None,         'Lobby ceiling paint peeling'),
            ('PREVENTIVE', 'LOW',       'PENDING',     None,         'Monthly elevator inspection'),
        ]

        for idx, (req_type, priority, status, room, title) in enumerate(requests_data, start=1):
            req_num = f"MR-DEMO{idx:04d}"
            MaintenanceRequest.objects.get_or_create(
                property=p1, request_number=req_num,
                defaults=dict(title=title,
                    request_type=req_type, priority=priority, status=status,
                    room=room, description=title, reported_by=mgr,
                    assigned_to=maint if status in ('ASSIGNED', 'IN_PROGRESS', 'COMPLETED') else None,
                    assigned_at=timezone.now() - timedelta(hours=4) if status != 'PENDING' else None,
                    started_at=timezone.now() - timedelta(hours=2) if status in ('IN_PROGRESS', 'COMPLETED') else None,
                    completed_at=timezone.now() - timedelta(hours=1) if status == 'COMPLETED' else None,
                    resolution_notes='Resolved' if status == 'COMPLETED' else '',
                    labor_hours=Decimal('2.0') if status == 'COMPLETED' else Decimal('0'),
                    parts_cost=Decimal('45.00') if status == 'COMPLETED' else Decimal('0'),
                )
            )

        for serial, code, name, cat, loc, brand, mdl in [
            ('HVAC-001', 'HVAC-001', 'HVAC System – Floor 1', 'HVAC',      'Basement',     'Carrier', 'XR15'),
            ('ELEV-001', 'ELEV-001', 'Main Elevator',          'ELEVATOR',  'Lobby',        'Otis',    'Gen2'),
            ('GEN-001',  'GEN-001',  'Backup Generator',       'ELECTRICAL','Basement',     'Cummins', 'C200'),
            ('WASH-001', 'WASH-001', 'Commercial Washer',      'APPLIANCE', 'Laundry Room', 'Maytag',  'MHW'),
            ('PUMP-001', 'PUMP-001', 'Pool Pump',              'EQUIPMENT', 'Pool Area',    'Pentair', 'WhisperFlo'),
        ]:
            Asset.objects.get_or_create(
                property=p1, code=code,
                defaults=dict(
                    name=name, category=cat, location=loc, brand=brand, model=mdl,
                    serial_number=serial,
                    purchase_date=today - timedelta(days=random.randint(365, 1825)),
                    warranty_expiry=today + timedelta(days=random.randint(180, 1095)),
                    purchase_cost=Decimal(str(random.randint(2000, 50000))),
                    current_value=Decimal(str(random.randint(1000, 40000))),
                    is_active=True,
                )
            )

        self.stdout.write(self.style.SUCCESS("  ✓ Maintenance requests & assets"))

    # ──────────────────────────────────────────────────────────────────────────
    # POS
    # ──────────────────────────────────────────────────────────────────────────
    def _create_pos_data(self, props, users, today):
        from apps.pos.models import Outlet, MenuCategory, MenuItem, POSOrder, POSOrderItem

        self.stdout.write("► Creating POS outlets, menus & orders...")
        p1, p2 = props

        outlet_defs = [
            (p1, 'CROWN',  'Crown Restaurant', 'RESTAURANT',  time(7, 0),  time(23, 0),  120),
            (p1, 'SKYBAR', 'Sky Lounge Bar',   'BAR',         time(11, 0), time(23, 59),  60),
            (p1, 'RSVC',   'Room Service',     'ROOM_SERVICE',time(0, 0),  time(23, 59),   0),
            (p1, 'CAFE',   'The Coffee Nook',  'CAFE',        time(6, 0),  time(22, 0),   40),
            (p2, 'AZURE',  'Azure Restaurant', 'RESTAURANT',  time(7, 0),  time(23, 0),   80),
            (p2, 'POOL',   'Pool Bar',         'BAR',         time(10, 0), time(20, 0),   30),
        ]
        outlets = {}
        for prop, code, name, otype, open_t, close_t, cap in outlet_defs:
            o, _ = Outlet.objects.get_or_create(
                property=prop, code=code,
                defaults=dict(name=name, outlet_type=otype,
                              opening_time=open_t, closing_time=close_t,
                              capacity=cap, is_active=True)
            )
            outlets[code] = o

        restaurant = outlets.get('CROWN')
        pos_user   = users.get('p1_pos')

        if restaurant:
            menu_data = {
                'Breakfast':   [('Full English Breakfast',Decimal('24')),('Continental',Decimal('18')),
                                ('Avocado Toast',Decimal('16')),('Eggs Benedict',Decimal('22'))],
                'Starters':    [('Caesar Salad',Decimal('14')),('Shrimp Cocktail',Decimal('22')),
                                ('Soup of the Day',Decimal('10'))],
                'Main Course': [('Grilled Salmon',Decimal('42')),('Beef Tenderloin',Decimal('58')),
                                ('Chicken Parmesan',Decimal('34')),('Pasta Carbonara',Decimal('28'))],
                'Desserts':    [('Chocolate Lava Cake',Decimal('14')),('Crème Brûlée',Decimal('12')),
                                ('Tiramisu',Decimal('13'))],
                'Beverages':   [('Fresh Orange Juice',Decimal('8')),('Espresso',Decimal('6')),
                                ('Mineral Water',Decimal('5'))],
            }
            all_items = []
            for sort_idx, (cat_name, items) in enumerate(menu_data.items(), start=1):
                cat, _ = MenuCategory.objects.get_or_create(
                    outlet=restaurant, name=cat_name,
                    defaults={'sort_order': sort_idx}
                )
                for item_name, price in items:
                    item, _ = MenuItem.objects.get_or_create(
                        category=cat, name=item_name,
                        defaults=dict(price=price,
                                      cost=(price * Decimal('0.35')).quantize(Decimal('0.01')),
                                      is_available=True, is_taxable=True)
                    )
                    all_items.append(item)

            if all_items and pos_user:
                for i in range(6):
                    selected = random.sample(all_items, random.randint(2, 4))
                    subtotal = sum(it.price for it in selected)
                    tax      = (subtotal * Decimal('0.10')).quantize(Decimal('0.01'))
                    order, _ = POSOrder.objects.get_or_create(
                        order_number=f'ORD{today.strftime("%Y%m%d")}{i+1:03d}',
                        defaults=dict(
                            outlet=restaurant, status='CLOSED',
                            guest_name=f'Table {i+1}',
                            subtotal=subtotal, tax_amount=tax,
                            total=subtotal + tax,
                            server=pos_user,
                        )
                    )
                    for item in selected:
                        POSOrderItem.objects.get_or_create(
                            order=order, menu_item=item,
                            defaults=dict(quantity=1, unit_price=item.price,
                                          amount=item.price)
                        )

        self.stdout.write(self.style.SUCCESS("  ✓ POS outlets, menus & sample orders"))

    # ──────────────────────────────────────────────────────────────────────────
    # NOTIFICATION TEMPLATES
    # ──────────────────────────────────────────────────────────────────────────
    def _create_notification_templates(self, props):
        from apps.notifications.models import NotificationTemplate

        self.stdout.write("► Creating notification templates...")
        templates = [
            ('Reservation Confirmed', 'EMAIL', 'RESERVATION_CONFIRMED',
             'Your reservation is confirmed',
             'Dear {{guest_name}}, reservation {{confirmation_number}} at {{hotel_name}} confirmed. '
             'Check-in: {{check_in_date}}.'),

            ('Pre-Arrival Reminder', 'EMAIL', 'PRE_ARRIVAL',
             'Your stay at {{hotel_name}} is tomorrow!',
             'Dear {{guest_name}}, we look forward to welcoming you tomorrow. '
             'Check-in time: {{check_in_time}}.'),

            ('Welcome Message', 'IN_APP', 'CHECK_IN',
             'Welcome to {{hotel_name}}!',
             'Welcome {{guest_name}}! Room {{room_number}} is ready. Enjoy your stay!'),

            ('Thank You – Post Stay', 'EMAIL', 'POST_STAY',
             'Thank you for staying with us',
             'Dear {{guest_name}}, thank you for choosing {{hotel_name}}. '
             'We hope to see you again soon.'),

            ('Cancellation Confirmed', 'EMAIL', 'RESERVATION_CANCELLED',
             'Reservation Cancellation – {{confirmation_number}}',
             'Dear {{guest_name}}, your reservation {{confirmation_number}} has been cancelled.'),

            ('Task Assigned', 'IN_APP', 'HOUSEKEEPING_TASK',
             'New task: Room {{room_number}}',
             '{{task_type}} task assigned for Room {{room_number}}. Priority: {{priority}}.'),

            ('Maintenance Updated', 'IN_APP', 'MAINTENANCE_UPDATE',
             'Request #{{request_number}} updated',
             'Maintenance request status: {{status}}. Notes: {{notes}}'),
        ]

        for prop in props:
            for name, ntype, trigger, subject, body in templates:
                NotificationTemplate.objects.get_or_create(
                    property=prop, name=name, template_type=ntype,
                    defaults=dict(trigger_event=trigger, subject=subject,
                                  body=body, is_active=True)
                )

        self.stdout.write(self.style.SUCCESS(
            f"  ✓ {len(templates) * len(props)} notification templates"))

    # ──────────────────────────────────────────────────────────────────────────
    def _print_summary(self):
        self.stdout.write(self.style.MIGRATE_HEADING(
            "\n╔══════════════════════════════════════════════════════════╗\n"
            "║                 DEMO SETUP COMPLETE!                    ║\n"
            "╚══════════════════════════════════════════════════════════╝"
        ))
        self.stdout.write(self.style.SUCCESS("""
  ┌──────────────────────────────────┬────────────────────────────────────┐
  │  ROLE                            │  EMAIL  /  PASSWORD                │
  ├──────────────────────────────────┼────────────────────────────────────┤
  │  Super Admin                     │  admin@hotelpms.com                │
  │                                  │  Admin@2026!                       │
  ├──────────────────────────────────┼────────────────────────────────────┤
  │  Manager – Grand Palace          │  manager@grandpalace.com           │
  │                                  │  Manager@2026!                     │
  ├──────────────────────────────────┼────────────────────────────────────┤
  │  Front Desk – Grand Palace       │  frontdesk@grandpalace.com         │
  │                                  │  FrontDesk@2026!                   │
  ├──────────────────────────────────┼────────────────────────────────────┤
  │  Housekeeping – Grand Palace     │  hk@grandpalace.com / HK@2026!     │
  ├──────────────────────────────────┼────────────────────────────────────┤
  │  Maintenance – Grand Palace      │  maintenance@grandpalace.com       │
  │                                  │  Maint@2026!                       │
  ├──────────────────────────────────┼────────────────────────────────────┤
  │  POS Staff – Grand Palace        │  pos@grandpalace.com / POS@2026!   │
  ├──────────────────────────────────┼────────────────────────────────────┤
  │  Manager – Azure Boutique        │  manager@azure.com                 │
  │                                  │  Manager@2026!                     │
  ├──────────────────────────────────┼────────────────────────────────────┤
  │  Front Desk – Azure              │  frontdesk@azure.com               │
  │                                  │  FrontDesk@2026!                   │
  └──────────────────────────────────┴────────────────────────────────────┘

  Django Admin:  http://localhost:8000/admin/
  REST API:      http://localhost:8000/api/v1/
  Swagger UI:    http://localhost:8000/swagger/
  Web Frontend:  http://localhost:3000/
"""))
