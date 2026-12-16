"""
Permission catalogue of the PMS (Dec 2026).

Every permission is a code ``<module>.<action>``. The module is the part before the
dot; the system admin can switch whole modules off for a property
(Property.disabled_modules), which takes them away from everybody there, the hotel
owner (ADMIN) included.

This file is the only list of permissions. It holds:

- MODULES:      module code -> (label, description)
- PERMISSIONS:  (code, label, description) in display order
- IMPLIES:      code -> codes it includes (manage => edit => view ...)
- ROLE_DEFAULTS: what each built-in role has when the property has not changed
                 the role (RolePermissionSet) - today's backend abilities, minus
                 the abilities judged to be bugs, plus the ones the apps promised
                 (see SPEC "Defaults")

Which endpoint needs which permission is in api/endpoint_perms.py.
"""

MODULES = {
    'property': ('Property', 'Property details, settings, buildings, floors, departments and taxes'),
    'users': ('Users', 'Staff accounts and staff profiles'),
    'roles': ('Roles & Permissions', 'Who may do what at this property'),
    'audit': ('Audit Log', 'History of who did what'),
    'rooms': ('Rooms', 'Rooms, room types, amenities, images, room blocks and room status'),
    'reservations': ('Reservations', 'Bookings, group bookings and availability'),
    'guests': ('Guests', 'Guest profiles, documents, preferences and companies'),
    'loyalty': ('Loyalty', 'Loyalty programs, tiers and points'),
    'frontdesk': ('Front Desk', 'Arrivals, departures, check-in, check-out, walk-ins, room moves and guest messages'),
    'housekeeping': ('Housekeeping', 'Housekeeping tasks, inspections, schedules and linen / amenity stock'),
    'maintenance': ('Maintenance', 'Maintenance requests, work and assets'),
    'billing': ('Billing', 'Folios, charges, payments, invoices and charge codes'),
    'cashier': ('Cashier', 'Cashier shifts and their reconciliation'),
    'payroll': ('Payroll', 'Salaries, monthly pay runs, payslips and statutory contributions'),
    'pos': ('POS', 'Outlets, menus and point-of-sale orders'),
    'rates': ('Rates', 'Rate plans, room rates, date rates, seasons, packages, discounts and yield rules'),
    'channels': ('Channels', 'OTA channel connections, mappings and sync'),
    'reports': ('Reports', 'Statistics, reports and analytics'),
    'night_audit': ('Night Audit', 'End-of-day night audit'),
    'notifications': ('Notifications', 'Notification templates and email / SMS / push sending'),
}

# Modules the system admin cannot switch off (the property could not be run at all).
CORE_MODULES = ('property', 'users', 'roles', 'audit')
SWITCHABLE_MODULES = tuple(m for m in MODULES if m not in CORE_MODULES)

PERMISSIONS = [
    # property
    ('property.view', 'View property', 'See the property details, settings, buildings, floors, departments and taxes.'),
    ('property.settings', 'Edit property settings',
     'Change the property details and settings, buildings, floors, departments, property amenities and taxes. '
     '(Creating, deleting and deactivating a property is for the system admin only.)'),
    # users / roles / audit
    ('users.view', 'View staff', 'See the staff accounts and staff profiles of the property.'),
    ('users.manage', 'Manage staff',
     'Create, edit, deactivate and delete staff accounts (only people whose permissions are all within yours).'),
    ('roles.manage', 'Manage roles & permissions',
     'Change what each role may do, create custom roles and give them to staff (only permissions you have yourself).'),
    ('audit.view', 'View audit log', 'See who did what (logins, user, role, permission and property changes).'),
    # rooms
    ('rooms.view', 'View rooms', 'See rooms, room types, amenities, images, floors, room blocks and availability.'),
    ('rooms.edit', 'Add and edit rooms', 'Create and change rooms, room types, room-type amenities and room images.'),
    ('rooms.delete', 'Delete rooms', 'Delete rooms, room types, room-type amenities and room images.'),
    ('rooms.status', 'Change room status', 'Set the housekeeping status of a room (clean, dirty, inspected, out of order ...).'),
    ('rooms.blocks', 'Manage room blocks', 'Block rooms for maintenance or other reasons and release them.'),
    # reservations
    ('reservations.view', 'View reservations', 'See reservations, group bookings, arrivals, departures and availability; calculate prices.'),
    ('reservations.create', 'Create reservations', 'Create reservations and group bookings.'),
    ('reservations.edit', 'Edit reservations', 'Change and confirm reservations and group bookings, pick up group rooms.'),
    ('reservations.cancel', 'Cancel reservations', 'Cancel reservations and group bookings, mark no-shows.'),
    ('reservations.reinstate', 'Undo no-shows', 'Reinstate a reservation that was marked as a no-show.'),
    # guests
    ('guests.view', 'View guests', 'See guest profiles, preferences and companies (not their ID details).'),
    ('guests.documents', 'Guest ID documents', 'See guest ID details (ID type and number) and download ID documents (passports, ID cards, registration cards).'),
    ('guests.edit', 'Add and edit guests', 'Create and change guests, guest documents and preferences; add companies.'),
    ('guests.delete', 'Delete guests', 'Delete guests, guest documents and preferences.'),
    ('guests.companies', 'Manage companies', 'Change and delete company (corporate) accounts.'),
    # loyalty
    ('loyalty.view', 'View loyalty', 'See loyalty programs, tiers, points balances and transactions.'),
    ('loyalty.redeem', 'Redeem points', 'Redeem a guest\'s loyalty points.'),
    ('loyalty.adjust', 'Add points', 'Give a guest any number of loyalty points (manual points transactions).'),
    ('loyalty.manage', 'Manage loyalty programs', 'Create, change and delete loyalty programs and tiers.'),
    # front desk
    ('frontdesk.view', 'Front desk', 'Open the front desk: dashboard, arrivals, departures, in-house guests, check-ins, check-outs, walk-ins, room moves and messages.'),
    ('frontdesk.checkin', 'Check in', 'Check guests in and register walk-ins.'),
    ('frontdesk.checkout', 'Check out', 'Check guests out.'),
    ('frontdesk.checkout_unpaid', 'Check out with an unpaid bill',
     'Let a guest leave while the bill is not fully paid (a reason is required; the debt stays on the folio).'),
    ('frontdesk.room_move', 'Move rooms', 'Move an in-house guest to another room.'),
    ('frontdesk.convert', 'Convert walk-ins', 'Turn a walk-in into a reservation.'),
    ('frontdesk.messages', 'Guest messages', 'Take, change, deliver and delete messages for in-house guests.'),
    # housekeeping
    ('housekeeping.view', 'View housekeeping', 'See housekeeping tasks, inspections, room status board and stock.'),
    ('housekeeping.work', 'Do housekeeping tasks', 'Start and complete housekeeping tasks.'),
    ('housekeeping.tasks', 'Create and edit tasks', 'Create, change and delete housekeeping tasks.'),
    ('housekeeping.inspect', 'Inspect rooms', 'Record, change and delete room inspections.'),
    ('housekeeping.stock', 'Record stock movements', 'Record linen and amenity stock movements.'),
    ('housekeeping.inventory', 'Manage stock items', 'Create, change and delete linen and amenity stock items.'),
    ('housekeeping.supervise', 'All housekeeping work',
     'Change, start and complete tasks of other people, see every room in the room list, the whole-property '
     'housekeeping dashboard and every stock movement. Without it a housekeeper works only on tasks assigned to '
     'or created by him and sees only his own rooms, dashboard and stock movements.'),
    ('housekeeping.manage', 'Manage housekeeping', 'Assign tasks in bulk and manage housekeeping schedules.'),
    # maintenance
    ('maintenance.view', 'View maintenance', 'See maintenance requests, their logs, assets and the maintenance dashboard.'),
    ('maintenance.report', 'Report problems', 'Create maintenance requests.'),
    ('maintenance.work', 'Do maintenance work',
     'Claim, start, pause, resume, complete and resolve requests, add work logs, edit requests and register assets.'),
    ('maintenance.supervise', 'All maintenance requests',
     'See and work on every maintenance request and the whole-property maintenance dashboard. Without it a '
     'technician sees and works only on requests he reported or is assigned to (plus the open, unassigned pool).'),
    ('maintenance.assign', 'Assign maintenance', 'Assign maintenance requests to technicians (also by editing a request).'),
    ('maintenance.manage', 'Manage maintenance', 'Delete maintenance requests; change and delete assets.'),
    # billing
    ('billing.view', 'View billing', 'See folios, their charges, invoices, payments and charge codes; print folios.'),
    ('billing.edit', 'Create folios and invoices', 'Open and change folios, create invoices.'),
    ('billing.charge', 'Post charges', 'Add charges to a folio.'),
    ('billing.payment', 'Take payments', 'Record payments on folios and invoices.'),
    ('billing.close', 'Close folios', 'Close (settle) a folio.'),
    ('billing.void', 'Void payments and charges',
     'Take back a payment or a charge that was recorded by mistake (a reason is required).'),
    ('billing.refund', 'Refund payments', 'Record money given back to a guest (a reason is required).'),
    ('billing.discount', 'Give discounts', 'Give and cancel discounts on a folio (a reason is required).'),
    ('billing.fiscal_correct', 'Correct TRA receipts',
     'Correct or remove a TRA receipt number recorded on a folio. Whoever takes payments or closes folios can record one.'),
    # cashier
    ('cashier.shift', 'Cashier shift', 'Open and close your own cashier shift and see shifts.'),
    ('cashier.reconcile', 'Reconcile shifts', 'Reconcile cashier shifts and see shift summaries.'),
    ('cashier.close_others', "Close other people's shifts", 'Close a cashier shift opened by somebody else.'),
    # payroll
    ('payroll.own', 'See own payslips', 'See and print your own payslips after they are paid. The account must be linked to an employee.'),
    ('payroll.view', 'View payroll', "See everybody's salaries, pay runs, payslips and payroll reports."),
    ('payroll.employees', 'Manage employees and salaries', 'Add and change employees, salaries, allowances, deductions and salary advances.'),
    ('payroll.run', 'Prepare pay runs', 'Start a monthly pay run, enter days and hours and calculate it.'),
    ('payroll.approve', 'Approve pay runs', 'Approve a calculated pay run. It cannot be changed after that.'),
    ('payroll.pay', 'Mark salaries as paid', 'Download the payment list and mark an approved pay run as paid.'),
    ('payroll.rates', 'Change payroll rates', 'Change the tax and contribution rates and the payroll settings.'),
    # pos
    ('pos.view', 'View POS', 'See outlets, menus and POS orders.'),
    ('pos.order', 'Take POS orders', 'Create and change orders, add items, close orders and post them to a room.'),
    ('pos.discount', 'Change order discounts', 'Change the discount of an existing POS order.'),
    ('pos.void', 'Delete POS orders', 'Delete open POS orders.'),
    ('pos.menu', 'Manage menus', 'Create, change and delete menu categories and items.'),
    # rates
    ('rates.view', 'View rates', 'See active rate plans and room / date rates, calculate a rate.'),
    ('rates.manage', 'Manage rates',
     'Create, change and delete rate plans, room rates, date rates, seasons, packages, discounts and yield rules.'),
    # channels
    ('channels.updates', 'View availability updates', 'See the availability updates sent to the channels.'),
    ('channels.view', 'View channels', 'See channel connections, mappings, rate updates and channel reservations.'),
    ('channels.manage', 'Manage channels', 'Connect channels, change mappings and send rates / availability to the channels.'),
    # reports
    ('reports.view', 'View reports', 'See the dashboard, occupancy, guest, daily and summary reports and statistics.'),
    ('reports.financial', 'Financial reports', 'See revenue reports and the revenue forecast.'),
    ('reports.export', 'Generate reports', 'Generate and export reports and manage report templates.'),
    # night audit
    ('night_audit.view', 'View night audits', 'See night audits, their logs and the night audit dashboard.'),
    ('night_audit.run', 'Run night audit', 'Create, start and complete the night audit.'),
    ('night_audit.rollback', 'Roll back night audit', 'Roll back or delete a night audit.'),
    ('night_audit.force', "Run today's audit early",
     "Run the night audit for today before the cutoff hour (\"force\")."),
    # notifications
    ('notifications.templates', 'Notification templates', 'Create, change and delete notification templates.'),
    ('notifications.logs', 'View sent messages', 'See the email and SMS log of the property.'),
    ('notifications.send', 'Send messages', 'Send emails, SMS and push notifications.'),
]

ALL_CODES = frozenset(p[0] for p in PERMISSIONS)
LABELS = {p[0]: p[1] for p in PERMISSIONS}
DESCRIPTIONS = {p[0]: p[2] for p in PERMISSIONS}


def module_of(code):
    return code.split('.', 1)[0]


# code -> codes it includes. Transitive (see api.perms.expand).
IMPLIES = {
    'property.settings': ('property.view',),
    'users.manage': ('users.view',),
    'roles.manage': ('users.view',),
    'rooms.edit': ('rooms.view',),
    'rooms.delete': ('rooms.edit',),
    'rooms.status': ('rooms.view',),
    'rooms.blocks': ('rooms.view',),
    'reservations.create': ('reservations.view',),
    'reservations.edit': ('reservations.view',),
    'reservations.cancel': ('reservations.view',),
    'reservations.reinstate': ('reservations.cancel',),
    'guests.documents': ('guests.view',),
    'guests.edit': ('guests.view',),
    'guests.delete': ('guests.edit',),
    'guests.companies': ('guests.edit',),
    'loyalty.redeem': ('loyalty.view',),
    'loyalty.adjust': ('loyalty.redeem',),
    'loyalty.manage': ('loyalty.adjust',),
    'frontdesk.checkin': ('frontdesk.view',),
    'frontdesk.checkout': ('frontdesk.view',),
    'frontdesk.checkout_unpaid': ('frontdesk.checkout',),
    'frontdesk.room_move': ('frontdesk.view',),
    'frontdesk.messages': ('frontdesk.view',),
    'frontdesk.convert': ('frontdesk.checkin',),
    'housekeeping.work': ('housekeeping.view',),
    'housekeeping.tasks': ('housekeeping.work',),
    'housekeeping.inspect': ('housekeeping.view',),
    'housekeeping.stock': ('housekeeping.view',),
    'housekeeping.inventory': ('housekeeping.stock',),
    'housekeeping.supervise': ('housekeeping.view',),
    'housekeeping.manage': ('housekeeping.tasks', 'housekeeping.inspect', 'housekeeping.inventory',
                            'housekeeping.supervise'),
    'maintenance.work': ('maintenance.view', 'maintenance.report'),
    'maintenance.supervise': ('maintenance.view',),
    'maintenance.assign': ('maintenance.work', 'maintenance.supervise'),
    'maintenance.manage': ('maintenance.assign',),
    'billing.edit': ('billing.view',),
    'billing.charge': ('billing.view',),
    'billing.payment': ('billing.view',),
    'billing.close': ('billing.view',),
    'billing.void': ('billing.view',),
    'billing.refund': ('billing.view',),
    'billing.discount': ('billing.view',),
    'billing.fiscal_correct': ('billing.view',),
    'cashier.reconcile': ('cashier.shift',),
    'cashier.close_others': ('cashier.shift',),
    'payroll.employees': ('payroll.view',),
    'payroll.run': ('payroll.view',),
    'payroll.approve': ('payroll.view',),
    'payroll.pay': ('payroll.view',),
    'payroll.rates': ('payroll.view',),
    'pos.order': ('pos.view',),
    'pos.discount': ('pos.order',),
    'pos.void': ('pos.order',),
    'pos.menu': ('pos.view',),
    'rates.manage': ('rates.view',),
    'channels.view': ('channels.updates',),
    'channels.manage': ('channels.view',),
    'reports.financial': ('reports.view',),
    'reports.export': ('reports.view',),
    'night_audit.run': ('night_audit.view',),
    'night_audit.rollback': ('night_audit.run',),
    'night_audit.force': ('night_audit.run',),
    'notifications.send': ('notifications.logs',),
}

# Built-in roles. ADMIN (hotel owner) always has every permission of his property
# that is not switched off; GUEST has none; neither can be configured.
CONFIGURABLE_ROLES = (
    ('MANAGER', 'Manager'),
    ('FRONT_DESK', 'Front Desk'),
    ('HOUSEKEEPING', 'Housekeeping'),
    ('MAINTENANCE', 'Maintenance'),
    ('ACCOUNTANT', 'Accountant'),
    ('POS_STAFF', 'POS Staff'),
)
CONFIGURABLE_ROLE_CODES = tuple(r for r, _ in CONFIGURABLE_ROLES)
OWNER_ROLE = 'ADMIN'
NO_PERMISSION_ROLES = ('GUEST',)

# Only the owner (ADMIN) has these by default; he can give them to managers.
#   roles.manage          - changing roles & permissions
#   cashier.close_others  - closing somebody else's cashier shift (was ADMIN-only)
#   night_audit.force     - running today's night audit before the cutoff (was ADMIN-only)
#   payroll.*             - salaries; the accountant has some of them (below), managers none
OWNER_ONLY_BY_DEFAULT = frozenset({
    'roles.manage', 'cashier.close_others', 'night_audit.force',
    'payroll.own', 'payroll.view', 'payroll.employees', 'payroll.run', 'payroll.approve', 'payroll.pay', 'payroll.rates',
})

ROLE_DEFAULTS = {
    # Everything except the owner-only codes above.
    'MANAGER': sorted(ALL_CODES - OWNER_ONLY_BY_DEFAULT),
    'FRONT_DESK': [
        'rooms.view',
        'reservations.view', 'reservations.create', 'reservations.edit', 'reservations.cancel',
        'guests.view', 'guests.documents', 'guests.edit', 'guests.delete',
        'loyalty.view', 'loyalty.redeem',
        'frontdesk.view', 'frontdesk.checkin', 'frontdesk.checkout', 'frontdesk.room_move', 'frontdesk.messages',
        'billing.view', 'billing.close',
        'maintenance.report',
        'pos.view',
        'rates.view',
        'channels.updates',
    ],
    'HOUSEKEEPING': [
        'rooms.view', 'rooms.status',
        'housekeeping.view', 'housekeeping.work', 'housekeeping.tasks', 'housekeeping.inspect',
        'housekeeping.stock',
    ],
    'MAINTENANCE': [
        'rooms.view',
        'maintenance.view', 'maintenance.report', 'maintenance.work',
    ],
    'ACCOUNTANT': [
        'billing.view', 'billing.edit', 'billing.charge', 'billing.payment', 'billing.close',
        'cashier.shift', 'cashier.reconcile',
        'reports.view', 'reports.financial', 'reports.export',
        'night_audit.view',
        'guests.view', 'reservations.view',
        # prepares the salaries; approving and the rates stay with the owner
        'payroll.own', 'payroll.view', 'payroll.employees', 'payroll.run', 'payroll.pay',
    ],
    'POS_STAFF': [
        'pos.view', 'pos.order',
        'cashier.shift',
    ],
}
