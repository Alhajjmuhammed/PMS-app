"""
Permission crawler with real data (Dec 2026 web/API audit).

tests/test_perm_matrix.py checks every endpoint against its rule with objects that do
not exist. This crawler does the same with a full demo world (seed_demo plus one row
of every other model, for two properties) so object rules, serializers and state
checks run too. For every routed endpoint and method, for every person below, on an
object of the person's own property and on the same kind of object of the other
property, with an empty body and a plausible body (and the plausible body pointing
its related ids at the other property), it fails on:

  - any 5xx;
  - a refusal for somebody the endpoint rule lets in, unless the endpoint has an
    object / field rule that explains it (OBJECT_RULE_403 below);
  - an answer other than 401/403 for somebody the endpoint rule keeps out;
  - any database change by a refused request, or by a request on the other
    property's object (every request runs in a savepoint and is rolled back);
  - text of the other property ("Zqxleak" is written into its names, notes, e-mails...)
    in any answer to a person of the home property (also for list endpoints asked
    with ?property= / ?hotel= of the other property);
  - a write that links rows of the home property to rows of the other property;
  - report money figures (financial.FINANCIAL_KEYS) for somebody without
    reports.financial.

The system admin acts on the home property (X-Property-Id); he may reach both.
Rows in the state each action needs (an arrival to check in, an open POS order, a
request on hold ...) come from _states(); hand-written bodies from ACTION_BODIES, the
rest is what the system admin reads at the same URL. Database changes are counted with
db_changes(); every request runs in a savepoint that is rolled back.
PERM_CRAWL_LOG=/path writes every answer (person, target, body kind, status) there.
"""
import io
import os
import re
import uuid
from datetime import time, timedelta
from decimal import Decimal

import pytest
from django.apps import apps
from django.core.management import call_command
from django.db import connection, models, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from api import perms as P
from api.scoping import property_path
from api.v1.reports.financial import FINANCIAL_KEYS, FINANCIAL_PERMISSION
from apps.accounts.models import CustomRole, User
from apps.payroll.defaults import MAINLAND
from apps.properties.models import Property
from tests.test_perm_defaults import routed_views

MARK = 'Zqxleak'

# Fields that get the marker in the other property's rows (free text people type).
MARK_FIELDS = {
    'name', 'first_name', 'last_name', 'title', 'description', 'notes', 'message', 'subject', 'body',
    'bill_to_name', 'guest_name', 'special_requests', 'contact_name', 'preference', 'reason',
    'channel_room_name', 'channel_rate_name', 'comments', 'internal_notes', 'address', 'email',
    'contact_person', 'bill_to_address', 'resolution_notes', 'findings', 'to_email', 'company_name',
}

# Global master data: no property, every property shares it (reachable from both).
GLOBAL_MODELS = {'rooms.RoomAmenity', 'billing.ChargeCode', 'channels.Channel', 'guests.Company'}

CUSTOM_ROLES = {
    # a cashier: takes payments, runs his shift, takes POS orders
    'CUSTOM_CASHIER': ['billing.view', 'billing.payment', 'cashier.shift', 'pos.order', 'guests.view',
                       'reservations.view'],
    # a supervisor: all housekeeping / maintenance work, room status, reports without money
    'CUSTOM_SUPERVISOR': ['housekeeping.supervise', 'housekeeping.work', 'maintenance.supervise',
                          'maintenance.work', 'rooms.status', 'reports.view', 'night_audit.view',
                          'frontdesk.view'],
    # people-manager without roles.manage
    'CUSTOM_HR': ['users.manage', 'audit.view', 'property.view'],
}

PEOPLE = ['SUPERUSER', 'ADMIN', 'MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'MAINTENANCE', 'ACCOUNTANT',
          'POS_STAFF', 'GUEST', 'CUSTOM_CASHIER', 'CUSTOM_SUPERVISOR', 'CUSTOM_HR', 'NO_PROPERTY',
          'INACTIVE', 'OTHER_ADMIN']

# Route parameter -> model of the object it names.
PARAM_MODELS = {
    'audit_id': 'reports.NightAudit', 'category_id': 'pos.MenuCategory',
    'channel_id': 'channels.PropertyChannel', 'check_in_id': 'frontdesk.CheckIn',
    'department_id': 'properties.Department', 'document_id': 'guests.GuestDocument',
    'guest_id': 'guests.Guest', 'image_id': 'rooms.RoomImage', 'order_id': 'pos.POSOrder',
    'outlet_id': 'pos.Outlet', 'program_id': 'guests.LoyaltyProgram',
    'property_channel_id': 'channels.PropertyChannel', 'rate_plan_id': 'rates.RatePlan',
    'request_id': 'maintenance.MaintenanceRequest', 'room_id': 'rooms.Room',
    'room_type_id': 'rooms.RoomType', 'user_id': 'accounts.User',
}

# <int:pk> -> model, by route prefix (longest prefix wins).
PK_MODELS = {
    'auth/users/': 'accounts.User', 'auth/roles/': 'auth.Group',
    'accounts/staff-profiles/': 'accounts.StaffProfile', 'accounts/activity-logs/': 'accounts.ActivityLog',
    'permissions/custom-roles/': 'accounts.CustomRole', 'permissions/users/': 'accounts.User',
    'properties/': 'properties.Property', 'properties/buildings/': 'properties.Building',
    'properties/floors/': 'properties.Floor', 'properties/departments/': 'properties.Department',
    'properties/amenities/': 'properties.PropertyAmenity', 'properties/taxes/': 'properties.TaxConfiguration',
    'rooms/': 'rooms.Room', 'rooms/types/': 'rooms.RoomType', 'rooms/amenities/': 'rooms.RoomAmenity',
    'rooms/type-amenities/': 'rooms.RoomTypeAmenity', 'rooms/images/': 'rooms.RoomImage',
    'rooms/status-logs/': 'rooms.RoomStatusLog', 'rooms/blocks/': 'rooms.RoomBlock',
    'reservations/bookings/': 'reservations.Booking', 'billing/bookings/': 'reservations.Booking',
    'reservations/': 'reservations.Reservation', 'reservations/groups/': 'reservations.GroupBooking',
    'guests/': 'guests.Guest', 'guests/preferences/': 'guests.GuestPreference',
    'guests/documents/': 'guests.GuestDocument', 'guests/companies/': 'guests.Company',
    'guests/loyalty/programs/': 'guests.LoyaltyProgram', 'guests/loyalty/tiers/': 'guests.LoyaltyTier',
    'guests/loyalty/transactions/': 'guests.LoyaltyTransaction',
    'frontdesk/check-ins/': 'frontdesk.CheckIn', 'frontdesk/check-outs/': 'frontdesk.CheckOut',
    'frontdesk/room-moves/': 'frontdesk.RoomMove', 'frontdesk/walk-ins/': 'frontdesk.WalkIn',
    'frontdesk/check-in/': 'reservations.Reservation', 'frontdesk/check-out/': 'reservations.Reservation',
    'frontdesk/messages/': 'frontdesk.GuestMessage',
    'housekeeping/tasks/': 'housekeeping.HousekeepingTask', 'housekeeping/inspections/': 'housekeeping.RoomInspection',
    'housekeeping/inventory/linens/': 'housekeeping.LinenInventory',
    'housekeeping/inventory/amenities/': 'housekeeping.AmenityInventory',
    'housekeeping/inventory/movements/': 'housekeeping.StockMovement',
    'housekeeping/schedules/': 'housekeeping.HousekeepingSchedule',
    'maintenance/': 'maintenance.MaintenanceRequest', 'maintenance/assets/': 'maintenance.Asset',
    'billing/folios/': 'billing.Folio', 'billing/charge-codes/': 'billing.ChargeCode',
    'billing/invoices/': 'billing.Invoice', 'billing/payments/': 'billing.Payment', 'billing/charges/': 'billing.FolioCharge',
    'billing/fiscal-receipts/': 'billing.FiscalReceipt',
    'billing/cashier-shifts/': 'billing.CashierShift', 'billing/discounts/': 'billing.FolioDiscount',
    'billing/company-accounts/': 'billing.CompanyAccount', 'billing/company-settlements/': 'billing.CompanySettlement',
    'payroll/rates/': 'payroll.RateSet', 'payroll/employees/': 'payroll.Employee', 'payroll/items/': 'payroll.PayItem',
    'payroll/advances/': 'payroll.StaffLoan', 'payroll/runs/': 'payroll.PayRun',
    'payroll/payslips/': 'payroll.Payslip', 'payroll/my-payslips/': 'payroll.Payslip',
    'pos/categories/': 'pos.MenuCategory', 'pos/menu-items/': 'pos.MenuItem', 'pos/orders/': 'pos.POSOrder',
    'pos/outlets/': 'pos.Outlet',
    'rates/plans/': 'rates.RatePlan', 'rates/room-rates/': 'rates.RoomRate', 'rates/date-rates/': 'rates.DateRate',
    'rates/yield-rules/': 'rates.YieldRule', 'rates/seasons/': 'rates.Season', 'rates/packages/': 'rates.Package',
    'rates/discounts/': 'rates.Discount',
    'channels/': 'channels.Channel', 'channels/property-channels/': 'channels.PropertyChannel',
    'channels/room-mappings/': 'channels.RoomTypeMapping', 'channels/rate-mappings/': 'channels.RatePlanMapping',
    'channels/availability-updates/': 'channels.AvailabilityUpdate', 'channels/rate-updates/': 'channels.RateUpdate',
    'channels/reservations/': 'channels.ChannelReservation',
    'reports/daily-stats/': 'reports.DailyStatistics', 'reports/monthly-stats/': 'reports.MonthlyStatistics',
    'reports/templates/': 'reports.ReportTemplate', 'reports/night-audits/': 'reports.NightAudit',
    'notifications/guest-emails/reservations/': 'reservations.Reservation',
    'notifications/': 'notifications.Notification', 'notifications/templates/': 'notifications.NotificationTemplate',
    'restaurant-link/links/': 'poslink.PosLink', 'restaurant-link/charges/': 'poslink.RoomCharge', 'restaurant-link/stays/': 'reservations.Reservation',
    'notifications/emails/': 'notifications.EmailLog', 'notifications/sms/': 'notifications.SMSLog',
}

# Which row to pick for a route (state matters for actions): route regex -> state key
# (rows made by _states for both properties). First match wins.
PICK = [
    (r'^restaurant-link/stays/<int:pk>/', 'res_inhouse'),
    (r'^reservations/<int:pk>/(cancel|confirm|no-show)/', 'res_pending'),
    (r'^reservations/<int:pk>/reinstate/', 'res_noshow'),
    (r'^reservations/<int:pk>/checkout/', 'res_inhouse'),
    (r'^frontdesk/check-out/<int:pk>/', 'res_inhouse'),
    (r'^frontdesk/check-in/<int:pk>/', 'res_confirmed'),
    (r'^reservations/<int:pk>/', 'res_confirmed'),
    (r'^billing/folios/<int:pk>/close/', 'folio_zero'),
    (r'^billing/folios/<int:pk>/', 'folio_inhouse'),
    (r'^billing/cashier-shifts/<int:pk>/reconcile/', 'shift_closed'),
    (r'^billing/cashier-shifts/<int:pk>/', 'shift_open'),
    (r'^payroll/runs/<int:pk>/(paid|reopen|payments)/', 'payrun_approved'),
    (r'^payroll/runs/<int:pk>/', 'payrun_calculated'),
    (r'^payroll/employees/<int:pk>/$', 'payroll_employee'),
    (r'^payroll/my-payslips/', 'payslip_paid'),
    (r'^pos/orders/<int:pk>/', 'pos_open'),
    (r'^pos/orders/<int:order_id>/', 'pos_open'),
    (r'^maintenance/requests/<int:pk>/(claim|assign)/', 'mr_open'),
    (r'^maintenance/(requests/)?<int:pk>/start/', 'mr_assigned'),
    (r'^maintenance/requests/<int:pk>/resume/', 'mr_hold'),
    (r'^maintenance/(requests/)?<int:pk>/(complete|on-hold|resolve)/', 'mr_progress'),
    (r'^reports/night-audits/<int:pk>/(start|complete)/', 'na_progress'),
    (r'^reports/night-audits/<int:pk>/rollback/', 'na_completed'),
    (r'^frontdesk/walk-ins/<int:pk>/', 'walkin'),
    (r'^frontdesk/messages/check-in/', 'checkin_inhouse'),
    (r'^frontdesk/messages/<int:pk>/', 'message_inhouse'),
    (r'^reservations/groups/<int:pk>/', 'group'),
    (r'^guests/companies/<int:pk>/', 'company'),
]

# Bodies (POST / PUT / PATCH). Values: '@app.Model' -> a row of that model at the
# target property, '$key' -> a _states row, '%N' -> the date today + N days.
# A key 'METHOD route' wins over 'route'.
RATES = MAINLAND
ACTION_BODIES = {
    'restaurant-link/': {'enabled': True, 'stay_limit': '5000.00', 'receipt_by': 'hotel'},
    'restaurant-link/plan/': {'plan': 'hotel_only', 'confirm': True},
    'restaurant-link/stays/<int:pk>/': {'no_charges': True, 'limit': '10.00'},
    'restaurant-link/links/<int:pk>/disconnect/': {'confirm': True},
    'billing/folios/<int:pk>/add-charge/': {'charge_code_id': '@billing.ChargeCode', 'description': 'Minibar',
                                            'unit_price': '12.50', 'quantity': 1},
    'billing/folios/<int:pk>/payments/': {'amount': '5.00', 'payment_method': 'CASH'},
    'billing/folios/<int:pk>/discounts/': {'discount_type': 'AMOUNT', 'value': '1.00', 'reason': 'crawl'},
    'billing/discounts/<int:pk>/cancel/': {'reason': 'crawl'},
    'billing/company-accounts/': {'name': 'Crawl travel', 'credit_limit': '1000.00'},
    'billing/company-accounts/<int:pk>/': {'credit_limit': '2000.00', 'is_active': True},
    'billing/company-accounts/<int:pk>/settle/': {'amount': '1.00', 'payment_method': 'CASH'},
    'billing/company-settlements/<int:pk>/void/': {'reason': 'crawl'},
    'billing/payments/<int:pk>/void/': {'reason': 'crawl'},
    'billing/charges/<int:pk>/void/': {'reason': 'crawl'},
    'billing/payments/<int:pk>/refund/': {'amount': '1.00', 'reason': 'crawl'},
    'guests/loyalty/point-value/': {'point_value': '50'},
    'properties/<int:pk>/exchange-rate/': {'second_currency': 'TZS', 'unit_currency': 'USD', 'rate': '2500', 'confirm': True},
    'billing/folios/': {'guest': '$guest', 'reservation': '$res_confirmed', 'folio_type': 'GUEST'},
    'billing/invoices/<int:pk>/pay/': {'amount': '5.00', 'payment_method': 'CASH'},
    'billing/folios/<int:pk>/fiscal-receipts/': {'receipt_number': 'C-1', 'verification_code': 'CRAWL1',
                                                 'receipt_date': '%-1', 'receipt_time': '10:00'},
    'billing/fiscal-receipts/<int:pk>/': {'receipt_number': 'C-2', 'reason': 'typed wrong'},
    'billing/fiscal-receipts/<int:pk>/remove/': {'reason': 'wrong folio'},
    'payroll/rates/': {**RATES, 'valid_from': '2026-01'},
    'payroll/rates/confirm/': {},
    'payroll/employees/': {'name': 'Crawl Person', 'start_date': '2026-01-01', 'first_salary': {'basis': 'MONTHLY', 'amount': '500000'}},
    'payroll/employees/<int:pk>/': {'job_title': 'Cook'},
    'payroll/employees/<int:pk>/salary/': {'basis': 'MONTHLY', 'amount': '510000', 'valid_from': '%1'},
    'payroll/items/': {'employee': '$payroll_employee', 'kind': 'EARNING', 'name': 'Housing', 'amount': '50000', 'first_month': '2026-01'},
    'payroll/items/<int:pk>/': {'amount': '60000'},
    'payroll/advances/': {'employee': '$payroll_employee', 'amount': '90000', 'instalment': '30000', 'given_on': '2026-01-05', 'first_month': '2026-01'},
    'payroll/advances/<int:pk>/': {'instalment': '5'},
    'payroll/advances/<int:pk>/repay/': {'amount': '1', 'note': 'cash'},
    'payroll/runs/': {'month': '2026-03'},
    'payroll/runs/<int:pk>/inputs/': {'rows': [{'employee': '$payroll_employee', 'overtime_hours': '2'}]},
    'payroll/runs/<int:pk>/service-charge/': {'total': '1000'},
    'payroll/runs/<int:pk>/paid/': {'method': 'Bank', 'reference': 'R1'},
    'payroll/runs/<int:pk>/reopen/': {'reason': 'wrong hours'},
    'billing/cashier-shifts/open/': {'opening_balance': '100.00'},
    'billing/cashier-shifts/<int:pk>/close/': {'closing_balance': '100.00'},
    'billing/cashier-shifts/<int:pk>/reconcile/': {'actual_cash': '100.00', 'actual_card': '0.00', 'notes': 'ok'},
    'reservations/<int:pk>/cancel/': {'reason': 'guest asked'},
    'reservations/': {'guest_id': '$guest', 'room_type_id': '$room_type', 'check_in_date': '%10',
                      'check_out_date': '%12', 'adults': 1},
    'reservations/create/': {'guest_id': '$guest', 'room_type_id': '$room_type', 'check_in_date': '%10',
                             'check_out_date': '%12', 'adults': 1},
    'reservations/check-availability/': {'check_in_date': '%10', 'check_out_date': '%12',
                                         'room_type_id': '$room_type', 'check_in': '%10', 'check_out': '%12'},
    'reservations/calculate-price/': {'check_in_date': '%10', 'check_out_date': '%12', 'rate_plan_id': '$rate_plan',
                                      'room_type_id': '$room_type', 'check_in': '%10', 'check_out': '%12'},
    'reservations/compare-rates/': {'check_in_date': '%10', 'check_out_date': '%12',
                                    'room_type_id': '$room_type', 'check_in': '%10', 'check_out': '%12'},
    'reservations/bookings/': {'guest_id': '$guest', 'check_in_date': '%10', 'check_out_date': '%12',
                               'rooms': [{'room_type_id': '$room_type'}]},
    'reservations/bookings/<int:pk>/rooms/': {'rooms': [{'room_type_id': '$room_type'}]},
    'reservations/<int:pk>/more-rooms/': {'rooms': [{'room_type_id': '$room_type'}]},
    'billing/bookings/<int:pk>/payments/': {'amount': '1.00', 'payment_method': 'CASH'},
    'reservations/groups/': {'name': 'Crawl group', 'code': 'CRAWLG', 'contact_name': 'Ann', 'check_in_date': '%20',
                             'check_out_date': '%22', 'rooms_blocked': 2},
    'reservations/groups/<int:pk>/': {'name': 'Crawl group 2', 'code': 'CRAWLG2', 'contact_name': 'Ann',
                                      'check_in_date': '%20', 'check_out_date': '%22', 'rooms_blocked': 2},
    'reservations/groups/<int:pk>/pickup/': {'rooms_picked_up': 1},
    'frontdesk/check-in/': {'reservation_id': '$res_confirmed', 'room_id': '$room_free'},
    'frontdesk/check-in/<int:pk>/': {'room_id': '$room_free'},
    'frontdesk/check-out/': {'check_in_id': '$checkin_inhouse'},
    'frontdesk/room-move/': {'check_in_id': '$checkin_inhouse', 'new_room_id': '$room_free', 'reason': 'noise'},
    'frontdesk/check-ins/': {'reservation': '$res_confirmed', 'room': '$room_free', 'guest': '$guest',
                             'expected_check_out': '%2', 'registration_number': 'REG-CRAWL'},
    'frontdesk/check-outs/': {'check_in': '$checkin_inhouse'},
    'frontdesk/room-moves/': {'check_in': '$checkin_inhouse', 'from_room': '$room_inhouse',
                              'to_room': '$room_free', 'reason': 'noise'},
    'frontdesk/walk-ins/': {'property': '$property', 'first_name': 'Walk', 'last_name': 'In', 'phone': '255700000001',
                            'room_type': '$room_type', 'check_in_date': '%0', 'check_out_date': '%2',
                            'rate_per_night': '50.00'},
    'frontdesk/walk-ins/<int:pk>/': {'first_name': 'Walk', 'last_name': 'In', 'phone': '255700000001',
                                     'room_type': '$room_type', 'check_in_date': '%0', 'check_out_date': '%2',
                                     'rate_per_night': '50.00'},
    'frontdesk/walk-ins/<int:pk>/convert/': {'room': '$room_free', 'room_id': '$room_free'},
    'frontdesk/messages/': {'check_in': '$checkin_inhouse', 'message_type': 'PHONE', 'message': 'call back'},
    'guests/<int:guest_id>/loyalty/earn/': {'points': 10, 'description': 'stay'},
    'guests/<int:guest_id>/loyalty/redeem/': {'points': 1, 'description': 'drink'},
    'guests/companies/': {'name': 'Crawl Co', 'code': 'CRAWLCO'},
    'guests/create/': {'first_name': 'Crawl', 'last_name': 'Guest', 'phone': '255700000002'},
    'housekeeping/room-status/<int:room_id>/update/': {'status': 'VC'},
    'housekeeping/tasks/bulk-assign/': {'rooms': ['$room_free'], 'task_type': 'CLEANING',
                                        'assigned_to': '$hk_user', 'scheduled_date': '%0'},
    'housekeeping/inventory/linens/': {'linen_type': 'MATTRESS_PAD', 'quantity_total': 10},
    'housekeeping/schedules/': {'user': '$hk_user', 'date': '%5', 'shift_start': '08:00', 'shift_end': '16:00'},
    'housekeeping/schedules/<int:pk>/': {'user': '$hk_user', 'date': '%6', 'shift_start': '08:00',
                                         'shift_end': '16:00'},
    'rooms/<int:pk>/status/': {'status': 'VC'},
    'rooms/create/': {'room_number': 'C-901', 'room_type': '$room_type'},
    'rooms/type-amenities/bulk/': {'room_type': '$room_type', 'amenities': ['@rooms.RoomAmenity']},
    'rooms/blocks/': {'room': '$room_free', 'reason': 'MAINTENANCE', 'start_date': '%30', 'end_date': '%31'},
    'maintenance/requests/<int:pk>/assign/': {'assigned_to': '$mt_user'},
    'maintenance/requests/bulk-assign/': {'requests': ['$mr_open'], 'assigned_to': '$mt_user'},
    'maintenance/requests/<int:pk>/complete/': {'resolution_notes': 'fixed'},
    'maintenance/<int:pk>/complete/': {'resolution_notes': 'fixed'},
    'maintenance/<int:pk>/resolve/': {'resolution_notes': 'fixed'},
    'maintenance/requests/create/': {'title': 'Leak', 'description': 'tap', 'room': '$room_free'},
    'maintenance/logs/': {'request': '$mr_progress', 'action': 'NOTE', 'notes': 'checked'},
    'maintenance/assets/': {'name': 'Crawl pump', 'code': 'CRAWLP', 'category': 'PLUMBING'},
    'pos/orders/': {'outlet': '$outlet', 'items': [{'menu_item': '$menu_item', 'quantity': 1}]},
    'pos/orders/create/': {'outlet_id': '$outlet', 'table_number': '4'},
    'pos/order-items/': {'order': '$pos_open', 'menu_item': '$menu_item', 'quantity': 1},
    'pos/orders/<int:pk>/': {'table_number': '7', 'discount': '1.00'},
    'pos/orders/<int:pk>/add-item/': {'menu_item_id': '$menu_item', 'quantity': 1},
    'pos/orders/<int:pk>/post-to-room/': {'room_number': '$room_number_inhouse', 'check_in_id': '$checkin_inhouse'},
    'pos/orders/<int:pk>/close/': {'payment_method': 'CASH'},
    'rates/room-rates/bulk/': {'rate_plan': '$rate_plan', 'room_types': ['$room_type'], 'base_rate': '99.00'},
    'rates/date-rates/': {'room_type': '$room_type', 'rate_plan': '$rate_plan', 'date': '%40', 'rate': '80.00'},
    'rates/calculate/': {'room_type': '$room_type', 'check_in': '%10', 'check_out': '%12'},
    'rates/packages/': {'name': 'Crawl pack', 'code': 'CRAWLPK', 'description': 'x', 'valid_from': '%1',
                        'valid_to': '%30', 'rate_plan': '$rate_plan', 'package_price': '150.00'},
    'rates/packages/<int:pk>/': {'name': 'Crawl pack', 'code': 'CRAWLPK2', 'description': 'x', 'valid_from': '%1',
                                 'valid_to': '%30', 'rate_plan': '$rate_plan', 'package_price': '150.00'},
    'rates/discounts/': {'name': 'Crawl disc', 'code': 'CRAWLD', 'discount_type': 'PERCENTAGE', 'value': '5',
                         'valid_from': '%1', 'valid_to': '%30'},
    'rates/discounts/<int:pk>/': {'name': 'Crawl disc', 'code': 'CRAWLD2', 'discount_type': 'PERCENTAGE',
                                  'value': '5', 'valid_from': '%1', 'valid_to': '%30'},
    'channels/availability-updates/': {'property_channel': '$property_channel', 'room_type': '$room_type',
                                       'date': '%3', 'availability': 2},
    'channels/availability-updates/bulk/': {'property_channel': '$property_channel', 'room_type': '$room_type',
                                            'start_date': '%3', 'end_date': '%5', 'availability': 2},
    'channels/rate-updates/': {'property_channel': '$property_channel', 'room_type': '$room_type',
                               'rate_plan': '$rate_plan', 'date': '%3', 'rate': '90.00'},
    'channels/rate-updates/bulk/': {'property_channel': '$property_channel', 'room_type': '$room_type',
                                    'rate_plan': '$rate_plan', 'start_date': '%3', 'end_date': '%5',
                                    'rate': '90.00'},
    'reports/night-audits/': {'business_date': '%-9', 'property': '$property'},
    'reports/night-audit/': {'business_date': '%-9', 'property': '$property'},
    'notifications/register-device/': {'token': 'crawl-token-1', 'platform': 'ANDROID'},
    'notifications/sms/': {'to_number': '255700000003', 'message': 'hi'},
    'notifications/push/send/': {'user_id': '$fd_user', 'title': 'Hi', 'message': 'there'},
    'notifications/send-push/': {'user_id': '$fd_user', 'title': 'Hi', 'body': 'there'},
    'reports/generate/': {'report_type': 'OCCUPANCY', 'start_date': '2026-01-01', 'end_date': '2026-01-31'},
    'permissions/users/<int:pk>/custom-role/': {'custom_role': '@accounts.CustomRole'},
    'permissions/roles/<str:role>/': {'permissions': ['rooms.view', 'reservations.view']},
    'accounts/staff-profiles/': {'user': '$noprofile_user', 'employee_id': 'E-CRAWL'},
    'properties/floors/': {'building': '@properties.Building', 'number': 99},
    'rooms/<int:room_id>/images/': {'image': '!image', 'caption': 'x'},
    'rooms/images/': {'room': '$room_free', 'image': '!image'},
    'rooms/images/<int:pk>/': {'room': '$room_free', 'image': '!image'},
    'rooms/type-amenities/': {'room_type': '$room_type', 'amenity': '$amenity_free'},
    'rates/room-rates/': {'rate_plan': '$rate_plan', 'room_type': '$room_type', 'season': '$season_free',
                          'single_rate': '90.00', 'double_rate': '100.00'},
    'channels/property-channels/': {'channel': '$channel_free', 'property_code': 'CRAWLPC'},
    'channels/room-mappings/': {'property_channel': '$property_channel', 'room_type': '$room_type_unmapped',
                                'channel_room_code': 'R1', 'channel_room_name': 'Room'},
    'channels/rate-mappings/': {'property_channel': '$property_channel', 'rate_plan': '$rate_plan_unmapped',
                                'channel_rate_code': 'P1', 'channel_rate_name': 'Plan'},
    'housekeeping/inventory/linens/<int:pk>/': {'linen_type': 'DUVET_INNER', 'quantity_total': 10},
    'DELETE notifications/register-device/': {'token': 'crawl-token-1'},
}

STATES = {}   # (property pk, key) -> pk


def _states(prop):
    """Rows in the state each action endpoint needs, at prop."""
    from apps.billing.models import CashierShift, Folio
    from apps.frontdesk.models import CheckIn, GuestMessage, WalkIn
    from apps.guests.models import Company, Guest
    from apps.maintenance.models import MaintenanceRequest
    from apps.pos.models import MenuItem, Outlet, POSOrder, POSOrderItem
    from apps.rates.models import RatePlan
    from apps.reports.models import NightAudit
    from apps.reservations.models import GroupBooking, Reservation, ReservationRoom
    from apps.rooms.models import Room
    from apps.channels.models import PropertyChannel
    today = timezone.now().date()
    mgr = User.objects.filter(assigned_property=prop, role='MANAGER').order_by('pk').first()
    mt = User.objects.filter(assigned_property=prop, role='MAINTENANCE').order_by('pk').first()
    hk = User.objects.filter(assigned_property=prop, role='HOUSEKEEPING').order_by('pk').first()
    fd = User.objects.filter(assigned_property=prop, role='FRONT_DESK', custom_role__isnull=True).order_by('pk').first()
    pos = User.objects.filter(assigned_property=prop, role__in=('POS_STAFF', 'ACCOUNTANT')).order_by('pk').first()
    st = {'mt_user': mt.pk, 'hk_user': hk.pk, 'fd_user': fd.pk, 'property': prop.pk,
          'pos_user': (pos or hk).pk}
    st['noprofile_user'] = User.objects.create(email=f'noprofile@{prop.code.lower()}.test', role='HOUSEKEEPING',
                                               assigned_property=prop, first_name='Nop').pk
    from apps.maintenance.models import Asset
    Asset.objects.filter(property=prop).update(current_value=Decimal('1'), purchase_cost=Decimal('10'))
    guest = Guest.objects.filter(home_property=prop).order_by('pk').first()
    st['guest'] = guest.pk
    busy = set(CheckIn.objects.filter(reservation__status='CHECKED_IN').values_list('room_id', flat=True))
    free = list(Room.objects.filter(hotel=prop, is_active=True).exclude(pk__in=busy).order_by('-pk')[:3])
    room_free, room_stay, room_mt = free
    Room.objects.filter(pk=room_free.pk).update(status='VC')
    st['room_free'] = room_free.pk
    st['room_type'] = room_free.room_type_id
    # an in-house stay of our own (checked in yesterday, open folio)
    stay = Reservation.objects.create(hotel=prop, guest=guest, check_in_date=today - timedelta(1),
                                      check_out_date=today + timedelta(2), status='CHECKED_IN', adults=1,
                                      total_amount=Decimal('300'), created_by=mgr)
    ReservationRoom.objects.create(reservation=stay, room_type=room_stay.room_type, room=room_stay,
                                   rate_per_night=Decimal('100'))
    ci = CheckIn.objects.create(reservation=stay, room=room_stay, guest=guest, checked_in_by=mgr,
                                expected_check_out=today + timedelta(2), registration_number=f'REG-{prop.code}')
    Room.objects.filter(pk=room_stay.pk).update(status='OC')
    st['checkin_inhouse'] = ci.pk
    st['res_inhouse'] = stay.pk
    st['room_inhouse'] = room_stay.pk
    st['room_number_inhouse'] = room_stay.room_number
    st['folio_inhouse'] = Folio.objects.create(reservation=stay, guest=guest, folio_number=f'FI-{prop.code}',
                                               status='OPEN').pk
    st['message_inhouse'] = GuestMessage.objects.create(check_in=ci, message='call', taken_by=mgr).pk

    def res(status, start, nights=2, room=None):
        r = Reservation.objects.create(hotel=prop, guest=guest, check_in_date=today + timedelta(start),
                                       check_out_date=today + timedelta(start + nights), status=status,
                                       adults=1, total_amount=Decimal('200'), created_by=mgr)
        ReservationRoom.objects.create(reservation=r, room_type=room_free.room_type, room=room,
                                       rate_per_night=Decimal('100'))
        return r.pk
    st['res_confirmed'] = res('CONFIRMED', 0, room=room_free)
    st['res_pending'] = res('PENDING', 3)
    st['res_noshow'] = res('NO_SHOW', 0)
    st['folio_zero'] = Folio.objects.create(guest=guest, reservation_id=st['res_pending'],
                                            folio_number=f'FZ-{prop.code}', status='OPEN').pk
    outlet = Outlet.objects.filter(property=prop).order_by('pk').first()
    item = MenuItem.objects.filter(category__outlet=outlet).order_by('pk').first()
    st['outlet'], st['menu_item'] = outlet.pk, item.pk
    order = POSOrder.objects.create(outlet=outlet, order_number=f'CRAWL-{prop.code}', status='OPEN',
                                    room_number=ci.room.room_number, check_in=ci, server=mgr,
                                    subtotal=item.price * 3, total=item.price * 3)
    POSOrderItem.objects.create(order=order, menu_item=item, quantity=1, unit_price=item.price, amount=item.price)
    st['pos_open'] = order.pk

    def mr(status, assigned):
        return MaintenanceRequest.objects.create(
            property=prop, room=room_mt, request_number=f'MR-{prop.code}-{status}', title='Broken lamp',
            description='lamp', status=status, assigned_to=assigned, reported_by=mgr).pk
    st['mr_open'] = mr('PENDING', None)
    st['mr_assigned'] = mr('ASSIGNED', mt)
    st['mr_hold'] = mr('ON_HOLD', mt)
    st['mr_progress'] = mr('IN_PROGRESS', mt)
    st['na_progress'] = NightAudit.objects.create(property=prop, business_date=today - timedelta(5),
                                                  status='IN_PROGRESS').pk
    st['na_completed'] = NightAudit.objects.create(property=prop, business_date=today - timedelta(6),
                                                   status='COMPLETED').pk
    st['shift_open'] = CashierShift.objects.create(user=mgr, property=prop, shift_start=timezone.now()).pk
    st['shift_closed'] = CashierShift.objects.create(user=mgr, property=prop, shift_start=timezone.now(),
                                                     shift_end=timezone.now()).pk
    st['walkin'] = WalkIn.objects.create(property=prop, first_name='Walk', last_name='In', phone='255700000009',
                                         room_type=room_free.room_type, check_in_date=today,
                                         check_out_date=today + timedelta(2), rate_per_night=Decimal('50'),
                                         created_by=mgr).pk
    st['group'] = GroupBooking.objects.create(hotel=prop, name='Group', code=f'G-{prop.code}', contact_name='Bo',
                                              check_in_date=today + timedelta(20),
                                              check_out_date=today + timedelta(22), created_by=mgr,
                                              rooms_blocked=5).pk
    company = Company.objects.create(name=f'Co {prop.code}', code=f'CO-{prop.code}')
    Guest.objects.filter(pk=guest.pk).update(company=company)
    st['company'] = company.pk
    st['rate_plan'] = RatePlan.objects.filter(property=prop).order_by('pk').first().pk
    pc = PropertyChannel.objects.filter(property=prop).order_by('pk').first()
    st['property_channel'] = pc.pk
    from apps.channels.models import Channel
    from apps.rates.models import Season
    from apps.rooms.models import RoomAmenity, RoomType
    st['channel_free'] = Channel.objects.get_or_create(code='CRAWLCH', defaults={
        'name': 'Crawl OTA', 'channel_type': Channel._meta.get_field('channel_type').choices[0][0]})[0].pk
    st['amenity_free'] = RoomAmenity.objects.get_or_create(code='CRAWLAM', defaults={'name': 'Crawl am'})[0].pk
    st['room_type_unmapped'] = RoomType.objects.create(hotel=prop, name='Crawl type', code=f'CT{prop.code}').pk
    st['rate_plan_unmapped'] = RatePlan.objects.create(property=prop, name='Crawl plan', code=f'CP{prop.code}').pk
    st['season_free'] = Season.objects.create(property=prop, name='Crawl season', start_date=today,
                                              end_date=today + timedelta(9)).pk
    st.update(_payroll_states(prop, fd, mgr))
    # a restaurant is connected (without an address: nothing can be called);
    # after the payroll rows, which save the whole property
    Property.objects.filter(pk=prop.pk).update(plan='all_in_one')
    from apps.poslink.models import PosLink
    PosLink.objects.filter(property=prop).update(connected_at=timezone.now(), key='crawl-key', base_url='')
    for k, v in st.items():
        STATES[(prop.pk, k)] = v


def _payroll_states(prop, fd, owner):
    """A calculated, an approved and a paid month; the front desk person is linked to the employee."""
    from datetime import date
    from apps.payroll import services
    from apps.payroll.models import Employee, RateSet
    prop.currency = 'TZS'   # payroll works only in shillings
    prop.disabled_modules = []   # and is off at a new hotel
    prop.save()
    Employee.objects.filter(property=prop).update(user=None)   # the row of _fill, started yesterday
    e = Employee.objects.create(property=prop, user=fd, number='P1', name='Pay Person', start_date=date(2026, 7, 1))
    services.change_salary(e, basis='MONTHLY', amount=Decimal('600000'), valid_from=e.start_date, user=owner)
    rates = RateSet.objects.create(property=prop, valid_from=date(2026, 1, 1), **MAINLAND)
    services.confirm_rates(prop, owner, rates.pk)
    runs = []
    for month in (7, 8, 9):
        run = services.create_run(prop, date(2026, month, 1), owner)
        services.calculate(prop, run.pk, owner)
        if month < 9:
            services.approve(prop, run.pk, owner)
        runs.append(run)
    services.mark_paid(prop, runs[0].pk, owner, method='Bank')
    return {'payroll_employee': e.pk, 'payrun_approved': runs[1].pk, 'payrun_calculated': runs[2].pk,
            'payslip_paid': runs[0].slips.first().pk}


# Refusals of people whose endpoint rule lets them in, explained by an object / field
# rule of the endpoint (api/object_perms.py and the views). Key: (route, method, person).
# Value: why. Anything else that answers 403 to a rule-holder is a lost ability.
_MANAGE_USER = 'may_manage_user / may_grant: only people (and permissions) within your own; ' \
               'only the owner gives users.manage / roles.manage'
OBJECT_RULE_403 = {
    ('auth/users/', 'POST'): ({'MANAGER', 'CUSTOM_HR'}, _MANAGE_USER),
    ('auth/users/<int:pk>/', 'PUT'): ({'CUSTOM_HR'}, _MANAGE_USER),
    ('auth/users/<int:pk>/', 'PATCH'): ({'CUSTOM_HR'}, _MANAGE_USER),
    ('auth/users/<int:pk>/', 'DELETE'): ({'CUSTOM_HR'}, _MANAGE_USER),
    ('accounts/staff-profiles/<int:pk>/', 'PUT'): ({'CUSTOM_HR'}, _MANAGE_USER),
    ('accounts/staff-profiles/<int:pk>/', 'PATCH'): ({'CUSTOM_HR'}, _MANAGE_USER),
    ('accounts/staff-profiles/<int:pk>/', 'DELETE'): ({'CUSTOM_HR'}, _MANAGE_USER),
    ('permissions/users/<int:pk>/custom-role/', 'POST'): ({'CUSTOM_HR'}, _MANAGE_USER),
    ('maintenance/requests/<int:pk>/', 'PUT'): ({'MAINTENANCE', 'CUSTOM_SUPERVISOR'},
                                               'changing assigned_to needs maintenance.assign'),
    ('maintenance/requests/<int:pk>/', 'PATCH'): ({'MAINTENANCE', 'CUSTOM_SUPERVISOR'},
                                                 'changing assigned_to needs maintenance.assign'),
    ('maintenance/requests/', 'POST'): ({'FRONT_DESK', 'CUSTOM_SUPERVISOR'},
                                       'a report naming assigned_to needs maintenance.assign'),
    ('pos/orders/<int:pk>/', 'PUT'): ({'POS_STAFF', 'CUSTOM_CASHIER'}, 'changing the discount needs pos.discount'),
    ('pos/orders/<int:pk>/', 'PATCH'): ({'POS_STAFF', 'CUSTOM_CASHIER'}, 'changing the discount needs pos.discount'),
    ('billing/cashier-shifts/<int:pk>/close/', 'POST'): ({'ACCOUNTANT', 'POS_STAFF', 'CUSTOM_CASHIER'},
                                                        "somebody else's shift needs cashier.close_others"),
}

# Models owned through their user (api.scoping does not infer a property for them).
USER_OWNED = {'notifications.Notification': 'user__assigned_property',
              'notifications.PushDeviceToken': 'user__assigned_property'}

QUERY_PARAMS = 'property={o}&hotel={o}&property_id={o}&hotel_id={o}'


# ── world ─────────────────────────────────────────────────────────────────────

def _home_and_other():
    return Property.objects.get(code='GRAND'), Property.objects.get(code='AZURE')


def _scope(model, prop):
    label = model._meta.label
    if label in GLOBAL_MODELS or model is Property:
        return model.objects.filter(pk=prop.pk) if model is Property else model.objects.all()
    path = USER_OWNED.get(label) or property_path(model)
    if path is None:
        return model.objects.all()
    return model.objects.filter(**{path: prop})


_counter = [0]


def _value(f, prop):
    _counter[0] += 1
    n = _counter[0]
    if f.choices:
        return f.choices[0][0]
    if isinstance(f, models.EmailField):
        return f'x{n}@example.test'
    if isinstance(f, (models.FileField,)):
        return f'tests/x{n}.jpg'
    if isinstance(f, (models.CharField, models.SlugField)):
        return f'{f.name[:6]}{n}'[:f.max_length]
    if isinstance(f, models.TextField):
        return f'{f.name} {n}'
    if isinstance(f, models.DecimalField):
        return Decimal('10')
    if isinstance(f, (models.IntegerField,)):
        return 1 if f.name not in ('month',) else 1
    if isinstance(f, models.FloatField):
        return 1.0
    if isinstance(f, models.DateTimeField):
        return timezone.now()
    if isinstance(f, models.DateField):
        return timezone.now().date() - timedelta(days=1)
    if isinstance(f, models.TimeField):
        return time(9, 0)
    if isinstance(f, models.BooleanField):
        return False
    if isinstance(f, models.JSONField):
        return {}
    if isinstance(f, models.UUIDField):
        return uuid.uuid4()
    raise AssertionError(f'no value for {f!r}')


def _make(model, prop, staff, depth=0):
    """One row of model at prop, related rows taken from prop (created when missing)."""
    assert depth < 6, model
    kw = {}
    for f in model._meta.concrete_fields:
        if f.primary_key or getattr(f, 'auto_now', False) or getattr(f, 'auto_now_add', False):
            continue
        if f.is_relation:
            rel = f.related_model
            if rel is model:
                continue
            if rel is Property:
                kw[f.name] = prop
            elif rel is User:
                kw[f.name] = staff
            elif rel._meta.label == 'auth.Group' or rel._meta.app_label in ('contenttypes', 'auth'):
                continue
            else:
                row = _scope(rel, prop).order_by('pk').first()
                if row is None:
                    if f.null:
                        continue
                    row = _make(rel, prop, staff, depth + 1)
                kw[f.name] = row
            continue
        if f.null or f.blank or f.has_default():
            continue
        kw[f.name] = _value(f, prop)
    return model.objects.create(**kw)


def _fill(prop, staff):
    for model in apps.get_models():
        if not model.__module__.startswith('apps.') or model is Property:
            continue
        if model._meta.label in ('accounts.RolePermissionSet', 'accounts.CustomRole'):
            continue
        if model._meta.label in GLOBAL_MODELS:
            if not model.objects.exists():
                _make(model, prop, staff)
            continue
        if not _scope(model, prop).exists():
            _make(model, prop, staff)


def _mark(prop):
    """Write the marker into the free text of every row of prop."""
    for model in apps.get_models():
        if not model.__module__.startswith('apps.') or model._meta.label in GLOBAL_MODELS:
            continue
        if property_path(model) is None and model._meta.label not in USER_OWNED:
            continue
        fields = [f for f in model._meta.concrete_fields
                  if f.name in MARK_FIELDS and isinstance(f, (models.CharField, models.TextField))
                  and not f.choices]
        if not fields:
            continue
        for row in _scope(model, prop):
            changes = {}
            for f in fields:
                val = getattr(row, f.name) or ''
                if isinstance(f, models.EmailField):
                    new = (MARK.lower() + (val or 'a@example.test'))
                else:
                    new = f'{MARK} {val}'
                changes[f.name] = new[:f.max_length] if f.max_length else new
            model.objects.filter(pk=row.pk).update(**changes)


def build_world():
    call_command('seed_demo', stdout=io.StringIO())
    home, other = _home_and_other()
    people = {}
    people['SUPERUSER'] = User.objects.get(email='admin@hotelpms.com')
    for prop, tag in ((home, ''), (other, 'OTHER_')):
        owner = User.objects.create(email=f'owner{tag.lower()}@{prop.code.lower()}.test', role='ADMIN',
                                    assigned_property=prop, first_name='Owner')
        if tag:
            people['OTHER_ADMIN'] = owner
        else:
            people['ADMIN'] = owner
    by_role = {u.role: u for u in User.objects.filter(assigned_property=home).order_by('pk')
               if u.role != 'ADMIN'}
    for r in ('MANAGER', 'FRONT_DESK', 'HOUSEKEEPING', 'MAINTENANCE', 'ACCOUNTANT', 'POS_STAFF'):
        people[r] = User.objects.filter(assigned_property=home, role=r).order_by('pk').first()
    people['GUEST'] = User.objects.create(email='guest@grand.test', role='GUEST', assigned_property=home)
    for key, perms in CUSTOM_ROLES.items():
        cr = CustomRole.objects.create(property=home, name=key.title(), base_role='FRONT_DESK',
                                       permissions=perms)
        people[key] = User.objects.create(email=f'{key.lower()}@grand.test', role='FRONT_DESK',
                                          assigned_property=home, custom_role=cr, first_name=key.title())
    CustomRole.objects.create(property=other, name='Other role', base_role='FRONT_DESK', permissions=['rooms.view'])
    people['NO_PROPERTY'] = User.objects.create(email='noprop@grand.test', role='MANAGER')
    people['INACTIVE'] = User.objects.create(email='gone@grand.test', role='MANAGER', assigned_property=home,
                                             is_active=False)
    del by_role
    from apps.accounts.models import StaffProfile
    for prop in (home, other):
        fd = User.objects.filter(assigned_property=prop, role='FRONT_DESK', custom_role__isnull=True).first()
        StaffProfile.objects.get_or_create(user=fd, defaults={'employee_id': f'E-{prop.code}'})
    for prop in (home, other):
        staff = User.objects.filter(assigned_property=prop, role='MANAGER').order_by('pk').first()
        _fill(prop, staff)
    _untangle(home, other)
    for prop in (home, other):
        _states(prop)
    _mark(other)
    return home, other, people


# ── helpers ───────────────────────────────────────────────────────────────────

def db_changes():
    """
    Rows inserted, updated or deleted on this connection so far, those of a savepoint that
    was rolled back included. PostgreSQL keeps that count for the open transaction only.
    """
    if connection.vendor == 'postgresql':
        assert connection.in_atomic_block, 'without a transaction the count is always 0'
        sql = 'SELECT COALESCE(SUM(n_tup_ins + n_tup_upd + n_tup_del), 0) FROM pg_stat_xact_user_tables'
    else:
        sql = 'SELECT total_changes()'
    with connection.cursor() as c:
        c.execute(sql)
        return int(c.fetchone()[0])


@pytest.mark.django_db
def test_every_kind_of_change_is_counted():
    """The crawl finds forbidden writes with this count, so it may not miss one on either database."""
    from apps.rooms.models import RoomAmenity
    start = db_changes()
    sp = transaction.savepoint()
    rows = [RoomAmenity.objects.create(code=f'CNT{i}', name='x') for i in range(3)]
    assert db_changes() - start == 3
    RoomAmenity.objects.filter(pk__in=[x.pk for x in rows]).update(name='y')
    assert db_changes() - start == 6
    RoomAmenity.objects.filter(pk=rows[0].pk).delete()
    assert db_changes() - start == 7
    transaction.savepoint_rollback(sp)
    assert db_changes() - start == 7
    list(RoomAmenity.objects.all())
    assert db_changes() - start == 7


def _untangle(home, other):
    """seed_demo books a few guests of one property at the other: point such rows at
    a row of their own property, so any cross link the crawl sees is made by a request."""
    for model in apps.get_models():
        if not model.__module__.startswith('apps.'):
            continue
        p = property_path(model)
        if p is None or model._meta.label in GLOBAL_MODELS:
            continue
        for f in model._meta.concrete_fields:
            if (not f.is_relation or f.related_model in (Property, User) or f.related_model is None
                    or p.startswith(f.name + '__')):
                continue
            q = property_path(f.related_model)
            if q is None or f.related_model._meta.label in GLOBAL_MODELS:
                continue
            for a, b in ((home, other), (other, home)):
                own = _scope(f.related_model, a).order_by('pk').first()
                model.objects.filter(**{p: a, f'{f.name}__{q}': b}).update(**{f.name: own})


def cross_links(home, other):
    """Rows of one property pointing at rows of the other (model, field, count)."""
    out = []
    for model in apps.get_models():
        if not model.__module__.startswith('apps.'):
            continue
        p = property_path(model)
        if p is None or model._meta.label in GLOBAL_MODELS:
            continue
        for f in model._meta.concrete_fields:
            if not f.is_relation or f.related_model in (Property, User) or f.related_model is None:
                continue
            if p.startswith(f.name + '__'):
                continue   # the path to the property itself
            q = property_path(f.related_model)
            if q is None or f.related_model._meta.label in GLOBAL_MODELS:
                continue
            for a, b in ((home, other), (other, home)):
                n = model.objects.filter(**{p: a, f'{f.name}__{q}': b}).count()
                if n:
                    out.append((model._meta.label, f.name, n))
    return out


def pk_model(route):
    best = None
    for prefix, label in PK_MODELS.items():
        if route.startswith(prefix) and (best is None or len(prefix) > len(best[0])):
            best = (prefix, label)
    return best[1] if best else None


def pick(label, prop, route=None):
    if label == 'auth.Group':
        from django.contrib.auth.models import Group
        g, _ = Group.objects.get_or_create(name='crawl group')
        return g.pk
    model = apps.get_model(label)
    qs = _scope(model, prop).order_by('pk')
    if label == 'accounts.User':
        qs = qs.filter(role='FRONT_DESK', custom_role__isnull=True)
    if label == 'accounts.StaffProfile':
        qs = qs.filter(user__role='FRONT_DESK', user__custom_role__isnull=True) or qs
    if label == 'properties.Property':
        return prop.pk
    if route:
        for rx, key in PICK:
            if re.search(rx, route):
                if (prop.pk, key) in STATES:
                    return STATES[(prop.pk, key)]
                break
    row = qs.first()
    return row.pk if row else 987654


def build_url(route, prop):
    def sub(m):
        kind, name = m.group(1), m.group(2)
        if kind == 'int':
            label = pk_model(route) if name == 'pk' else PARAM_MODELS[name]
            return str(pick(label, prop, route))
        if name == 'role':
            return 'FRONT_DESK'
        if name == 'date':
            return (timezone.now().date() - timedelta(days=1)).isoformat()
        if name == 'name':
            from apps.guests.models import GuestDocument
            doc = _scope(GuestDocument, prop).exclude(document_file='').first()
            return str(doc.document_file) if doc and doc.document_file else 'missing/file.pdf'
        return 'x'
    return '/api/v1/' + re.sub(r'<(\w+):(\w+)>', sub, route)


def resolve_body(body, prop):
    def one(v):
        if isinstance(v, str) and v[:1] == '@':
            return pick(v[1:], prop)
        if isinstance(v, str) and v[:1] == '$':
            return STATES[(prop.pk, v[1:])]
        if isinstance(v, str) and v[:1] == '%':
            return (timezone.now().date() + timedelta(days=int(v[1:]))).isoformat()
        if isinstance(v, list):
            return [one(x) for x in v]
        if isinstance(v, dict):
            return {k: one(x) for k, x in v.items()}
        return v
    return one(body)


def _rows(data):
    if isinstance(data, dict) and isinstance(data.get('results'), list):
        return data['results']
    return data if isinstance(data, list) else None


def plausible_body(route, method, prop, su):
    """A body built from what the system admin reads at the same place."""
    hand = ACTION_BODIES.get(f'{method} {route}', ACTION_BODIES.get(route))
    if hand is not None:
        return resolve_body(hand, prop)
    c = APIClient()
    c.force_authenticate(su)
    url = build_url(route, prop)
    r = c.get(url, HTTP_X_PROPERTY_ID=str(prop.pk))
    if r.status_code != 200:
        return None
    data = r.data
    if method == 'POST':
        rows = _rows(data)
        if not rows:
            return None
        data = rows[0]
    if not isinstance(data, dict):
        return None
    body = {}
    for k, v in data.items():
        if k in ('id', 'created_at', 'updated_at', 'pk'):
            continue
        if isinstance(v, (dict, list)) and v:
            continue
        body[k] = v
    for k in ('code', 'room_number', 'email', 'name', 'confirmation_number', 'folio_number', 'order_number'):
        if k in body and isinstance(body[k], str) and method == 'POST':
            body[k] = (body[k] + 'C')[:20] if k != 'email' else 'c' + body[k]
    return body


def cross_body(body, other):
    """The same body with every id-looking value moved to the other property's row."""
    if not body:
        return None
    out = dict(body)
    moved = False
    for k, v in body.items():
        if not isinstance(v, int) or isinstance(v, bool):
            continue
        name = k[:-3] if k.endswith('_id') else k
        label = {
            'room': 'rooms.Room', 'room_type': 'rooms.RoomType', 'guest': 'guests.Guest',
            'reservation': 'reservations.Reservation', 'folio': 'billing.Folio', 'outlet': 'pos.Outlet',
            'category': 'pos.MenuCategory', 'menu_item': 'pos.MenuItem', 'check_in': 'frontdesk.CheckIn',
            'rate_plan': 'rates.RatePlan', 'season': 'rates.Season', 'building': 'properties.Building',
            'floor': 'properties.Floor', 'department': 'properties.Department', 'assigned_to': 'accounts.User',
            'user': 'accounts.User', 'property_channel': 'channels.PropertyChannel', 'program': 'guests.LoyaltyProgram',
            'request': 'maintenance.MaintenanceRequest', 'linen_inventory': 'housekeeping.LinenInventory',
            'amenity_inventory': 'housekeeping.AmenityInventory', 'new_room': 'rooms.Room',
            'to_room': 'rooms.Room', 'from_room': 'rooms.Room', 'assigned_floor': 'properties.Floor',
            'property': 'properties.Property', 'hotel': 'properties.Property', 'group': 'reservations.GroupBooking',
            'template': 'notifications.NotificationTemplate', 'night_audit': 'reports.NightAudit',
            'asset': 'maintenance.Asset', 'server': 'accounts.User', 'inspector': 'accounts.User',
        }.get(name)
        if label:
            out[k] = pick(label, other)
            moved = True
    return out if moved else None


def money_leaks(data, path=''):
    out = []
    if isinstance(data, dict):
        for k, v in data.items():
            if k in FINANCIAL_KEYS and v not in (None, 0, '0', '0.00', 0.0):
                out.append(f'{path}.{k}={v!r}')
            else:
                out.extend(money_leaks(v, f'{path}.{k}'))
    elif isinstance(data, list):
        for i, v in enumerate(data[:5]):
            out.extend(money_leaks(v, f'{path}[{i}]'))
    return out


def _png():
    import base64
    from django.core.files.uploadedfile import SimpleUploadedFile
    data = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==')
    return SimpleUploadedFile('crawl.png', data, content_type='image/png')


def request(user, method, url, body=None, prop=None):
    from django.core.cache import cache
    cache.clear()
    c = APIClient()
    c.raise_request_exception = False
    if user is not None:
        c.force_authenticate(user)
    extra = {}
    if user is not None and user.is_superuser and prop is not None:
        extra['HTTP_X_PROPERTY_ID'] = str(prop.pk)
    fn = getattr(c, method.lower())
    if method in ('POST', 'PUT', 'PATCH'):
        if isinstance(body, dict) and '!image' in body.values():
            return fn(url, {k: (_png() if v == '!image' else v) for k, v in body.items()},
                      format='multipart', **extra)
        return fn(url, body or {}, format='json', **extra)
    return fn(url, **extra)


ROUTES = list(routed_views())


@pytest.fixture(scope='module')
def world(django_db_setup, django_db_blocker, tmp_path_factory):
    from django.test import override_settings
    media = override_settings(MEDIA_ROOT=str(tmp_path_factory.mktemp('crawl_media')))
    media.enable()
    try:
        yield from _world(django_db_blocker)
    finally:
        media.disable()


def _world(django_db_blocker):
    with django_db_blocker.unblock():
        with transaction.atomic():
            home, other, people = build_world()
            su = people['SUPERUSER']
            bodies = {}
            for route, method, _cls in ROUTES:
                if method in ('POST', 'PUT', 'PATCH'):
                    for tag, prop in (('home', home), ('other', other)):
                        sp = transaction.savepoint()
                        bodies[(route, method, tag)] = plausible_body(route, method, prop, su)
                        transaction.savepoint_rollback(sp)
            assert not cross_links(home, other), cross_links(home, other)
            yield home, other, people, bodies
            transaction.set_rollback(True)


def _text(resp):
    try:
        return resp.content.decode('utf-8', 'replace')
    except Exception:
        return ''


def check_route(route, method, cls, world):
    home, other, people, bodies = world
    policy = P.view_policy(cls(), method)
    assert policy is not P._MISSING, f'{route} {method}: no permission rule'
    has_ids = '<int:' in route or '<path:' in route
    targets = [('home', home), ('other', other)] if has_ids else [('home', home)]
    is_write = method in ('POST', 'PUT', 'PATCH', 'DELETE')
    problems, log = [], []
    for who in PEOPLE:
        user = User.objects.get(pk=people[who].pk)
        allowed_by_rule, _ = P.check_policy(user, policy)
        if who == 'OTHER_ADMIN':
            targets_here = [('home', home)]   # a person of the other property on home objects
        else:
            targets_here = targets
        for tname, prop in targets_here:
            url = build_url(route, prop)
            variants = [('empty', {})] if is_write else [('-', None)]
            if is_write and allowed_by_rule and method != 'DELETE':
                b = bodies.get((route, method, 'home'))
                hand = f'{method} {route}' in ACTION_BODIES or route in ACTION_BODIES
                # a body naming the other property's rows: the hand body built there, or
                # the home body with its ids moved there
                xb = bodies.get((route, method, 'other')) if hand else cross_body(b, other)
                if b:
                    variants.append(('plausible', b if tname == 'home' else (xb or b)))
                    if xb and tname == 'home' and who != 'OTHER_ADMIN':
                        variants.append(('crossbody', xb))
            if not is_write and not has_ids and who not in ('SUPERUSER', 'OTHER_ADMIN'):
                variants.append(('q', None))
            for vname, body in variants:
                u = url + ('?' + QUERY_PARAMS.format(o=other.pk) if vname == 'q' else '')
                sp = transaction.savepoint()
                before = db_changes()
                user = User.objects.get(pk=user.pk)   # a fresh object per request, like the token login
                resp = request(user, method, u, body, prop if who != 'SUPERUSER' else home)
                after_changed = db_changes() - before
                links = []
                if is_write and 200 <= resp.status_code < 300 and after_changed and (
                        vname == 'crossbody' or tname == 'other' or who == 'OTHER_ADMIN'):
                    links = cross_links(home, other)
                transaction.savepoint_rollback(sp)
                st = resp.status_code
                tag = f'{who} {tname} {vname}: {st}'
                log.append(tag)
                refused = st in (401, 403)
                # the object named in the URL belongs to another property than the person's
                foreign = has_ids and ((who == 'OTHER_ADMIN') or (tname == 'other' and who != 'SUPERUSER'))
                if st >= 500:
                    problems.append(f'{tag} SERVER ERROR {_text(resp)[:200]}')
                    continue
                if not allowed_by_rule and not refused:
                    problems.append(f'{tag} rule refuses ({policy!r}) but answered {st}')
                if allowed_by_rule and st == 403 and not foreign:
                    if who not in OBJECT_RULE_403.get((route, method), ((),))[0]:
                        problems.append(f'{tag} LOST? rule allows ({policy!r}) {_text(resp)[:200]}')
                if refused and after_changed:
                    problems.append(f'{tag} refused but changed {after_changed} rows')
                if foreign and after_changed and not refused:
                    problems.append(f'{tag} CROSS-PROPERTY WRITE changed {after_changed} rows')
                if foreign and 200 <= st < 300 and is_write:
                    problems.append(f'{tag} CROSS-PROPERTY write answered {st}')
                if links:
                    problems.append(f'{tag} CROSS-PROPERTY LINK {links}')
                if who not in ('SUPERUSER', 'OTHER_ADMIN') and MARK in _text(resp):
                    problems.append(f'{tag} LEAK of other property data: '
                                    f'{_text(resp)[max(0, _text(resp).find(MARK) - 120):][:240]}')
                if (200 <= st < 300 and who not in ('SUPERUSER', 'OTHER_ADMIN') and not P.has_perm(user, FINANCIAL_PERMISSION)
                        and route.startswith('reports/')):
                    leaks = money_leaks(getattr(resp, 'data', None))
                    if leaks:
                        problems.append(f'{tag} MONEY without {FINANCIAL_PERMISSION}: {leaks[:4]}')
    return problems, log


@pytest.mark.parametrize('route,method,cls', ROUTES, ids=[f'{r} {m}' for r, m, _ in ROUTES])
def test_crawl(route, method, cls, world):
    problems, log = check_route(route, method, cls, world)
    out = os.environ.get('PERM_CRAWL_LOG')   # optional: every answer, for reviewing the crawl
    if out:
        with open(out, 'a') as fh:
            fh.write(f'{route} {method} | ' + ' ; '.join(log) + '\n')
    assert not problems, f'{route} {method}:\n' + '\n'.join(problems)
