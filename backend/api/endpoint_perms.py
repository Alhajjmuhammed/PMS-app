"""
Which permission each API endpoint needs (Dec 2026).

    VIEW_PERMS['<module path below api.v1>.<ViewClass>'] = {'<HTTP method>': <policy>, ...}

A policy is
  - a permission code from api/permission_registry.py ('rooms.view'), or a tuple of
    codes (any of them is enough);
  - AUTH:      any signed-in user (self-service endpoints: own profile, own MFA,
               own notifications);
  - PUBLIC:    no sign-in (login, password reset, channel webhooks - they check a
               token / signature themselves);
  - SUPERUSER: the system admin only (global master data, property create/delete,
               Django groups).

HEAD uses the GET policy, OPTIONS needs only a signed-in user.

A view can declare its own policy instead (it wins over this table):

    class MyView(APIView):
        required_perms = {'GET': 'rooms.view', 'POST': 'rooms.edit'}

When you convert a view, prefer putting ``required_perms`` on the view and remove
its line here. tests/test_perm_endpoint_policies.py fails if any routed view has no
policy at all.
"""

AUTH = '@authenticated'
PUBLIC = '@public'
SUPERUSER = '@superuser'
MARKERS = (AUTH, PUBLIC, SUPERUSER)

_W = ('PUT', 'PATCH')


def _crud(view=None, create=None, edit=None, delete=None):
    out = {}
    if view:
        out['GET'] = view
    if create:
        out['POST'] = create
    if edit:
        out['PUT'] = out['PATCH'] = edit
    if delete:
        out['DELETE'] = delete
    return out


VIEW_PERMS = {
    # ---- auth --------------------------------------------------------------------
    'auth.views.LoginView': {'POST': PUBLIC},
    'auth.views.MFAVerifyView': {'POST': PUBLIC},
    'auth.views.LogoutView': {'POST': AUTH},
    'auth.views.ProfileView': {'GET': AUTH, 'PUT': AUTH, 'PATCH': AUTH},
    'auth.views.ChangePasswordView': {'POST': AUTH},
    'auth.views.UserListCreateView': _crud('users.view', 'users.manage'),
    'auth.views.UserDetailView': _crud('users.view', None, 'users.manage', 'users.manage'),
    # Django groups / permissions: unused by the apps, global -> system admin only
    'auth.views.PermissionListView': {'GET': SUPERUSER},
    'auth.views.RoleListCreateView': {'GET': SUPERUSER, 'POST': SUPERUSER},
    'auth.views.RoleDetailView': {'GET': SUPERUSER, 'PATCH': SUPERUSER, 'DELETE': SUPERUSER},

    # ---- accounts ----------------------------------------------------------------
    'accounts.views.MFASetupView': {'POST': AUTH},
    'accounts.views.MFAEnableView': {'POST': AUTH},
    'accounts.views.MFADisableView': {'POST': AUTH},
    'accounts.views.MFAVerifyView': {'POST': AUTH},
    'accounts.views.MFAStatusView': {'GET': AUTH},
    'accounts.views.MFAResendCodeView': {'POST': AUTH},
    'accounts.views.StaffProfileListCreateView': _crud('users.view', 'users.manage'),
    'accounts.views.StaffProfileDetailView': _crud('users.view', None, 'users.manage', 'users.manage'),
    'accounts.views.StaffProfileByDepartmentView': {'GET': 'users.view'},
    'accounts.views.StaffProfileByRoleView': {'GET': 'users.view'},
    'accounts.views.ActivityLogListCreateView': {'GET': 'audit.view'},
    'accounts.views.ActivityLogDetailView': {'GET': 'audit.view'},
    'accounts.views.ActivityLogByUserView': {'GET': 'audit.view'},
    'accounts.views.ActivityLogExportView': {'GET': 'audit.view'},
    'accounts.views.PasswordResetRequestView': {'POST': PUBLIC},
    'accounts.views.PasswordResetConfirmView': {'POST': PUBLIC},

    # ---- permissions management (new) --------------------------------------------
    'permissions.views.CatalogueView': {'GET': AUTH},
    'permissions.views.MyPermissionsView': {'GET': AUTH},
    'permissions.views.RoleSetListView': {'GET': 'roles.manage'},
    'permissions.views.RoleSetDetailView': {'GET': 'roles.manage', 'PUT': 'roles.manage', 'DELETE': 'roles.manage'},
    'permissions.views.CustomRoleListCreateView': {'GET': ('roles.manage', 'users.manage'), 'POST': 'roles.manage'},
    'permissions.views.CustomRoleDetailView': {'GET': ('roles.manage', 'users.manage'), 'PUT': 'roles.manage',
                                               'PATCH': 'roles.manage', 'DELETE': 'roles.manage'},
    'permissions.views.AssignCustomRoleView': {'POST': ('roles.manage', 'users.manage')},
    'permissions.views.UserPermissionsPreviewView': {'GET': ('roles.manage', 'users.manage')},
    'permissions.views.ModuleSwitchView': {'GET': ('roles.manage', 'property.view'), 'PUT': SUPERUSER},

    # ---- properties --------------------------------------------------------------
    # create / delete / deactivate: system admin only (checked again in the view)
    'properties.views.PropertyListView': {'GET': 'property.view', 'POST': SUPERUSER},
    'properties.views.PropertyDetailView': _crud('property.view', None, 'property.settings', SUPERUSER),
    'properties.views.SystemSettingView': {'GET': 'property.view', 'POST': 'property.settings'},
    'properties.views.BuildingListCreateView': _crud('property.view', 'property.settings'),
    'properties.views.BuildingDetailView': _crud('property.view', None, 'property.settings', 'property.settings'),
    # floors are read by the room forms
    'properties.views.FloorListCreateView': {'GET': 'rooms.view', 'POST': 'property.settings'},
    'properties.views.FloorDetailView': _crud('property.view', None, 'property.settings', 'property.settings'),
    'properties.views.DepartmentListCreateView': _crud('property.view', 'property.settings'),
    'properties.views.DepartmentDetailView': _crud('property.view', None, 'property.settings', 'property.settings'),
    'properties.views.DepartmentStaffView': {'GET': 'users.view'},
    'properties.views.PropertyAmenityListCreateView': _crud('property.view', 'property.settings'),
    'properties.views.PropertyAmenityDetailView': _crud('property.view', None, 'property.settings', 'property.settings'),
    'properties.views.TaxConfigurationListCreateView': _crud('property.view', 'property.settings'),
    'properties.views.TaxConfigurationDetailView': _crud('property.view', None, 'property.settings', 'property.settings'),
    # taxes are read when pricing a reservation
    'properties.views.ActiveTaxesView': {'GET': 'reservations.view'},

    # ---- rooms -------------------------------------------------------------------
    'rooms.views.RoomListView': {'GET': 'rooms.view'},
    'rooms.views.RoomCreateView': {'POST': 'rooms.edit'},
    'rooms.views.RoomDetailView': _crud('rooms.view', None, 'rooms.edit', 'rooms.delete'),
    'rooms.views.UpdateRoomStatusView': {'POST': 'rooms.status'},
    'rooms.views.RoomImageListView': {'GET': 'rooms.view', 'POST': 'rooms.edit'},
    'rooms.views.RoomImageDetailView': {'GET': 'rooms.view', 'DELETE': 'rooms.delete'},
    'rooms.room_config_views.RoomTypeListCreateView': _crud('rooms.view', 'rooms.edit'),
    'rooms.room_config_views.RoomTypeDetailView': _crud('rooms.view', None, 'rooms.edit', 'rooms.delete'),
    'rooms.room_config_views.ActiveRoomTypesView': {'GET': 'rooms.view'},
    # RoomAmenity is global master data (no property): changes by the system admin only
    'rooms.room_config_views.RoomAmenityListCreateView': _crud('rooms.view', SUPERUSER),
    'rooms.room_config_views.RoomAmenityDetailView': _crud('rooms.view', None, SUPERUSER, SUPERUSER),
    'rooms.room_config_views.ActiveRoomAmenitiesView': {'GET': 'rooms.view'},
    'rooms.room_config_views.RoomTypeAmenityListCreateView': _crud('rooms.view', 'rooms.edit'),
    'rooms.room_config_views.RoomTypeAmenityDetailView': _crud('rooms.view', None, 'rooms.edit', 'rooms.delete'),
    'rooms.room_config_views.RoomTypeAmenitiesByTypeView': {'GET': 'rooms.view'},
    'rooms.room_config_views.BulkAmenityAssignView': {'POST': 'rooms.edit'},
    'rooms.room_config_views.RoomImageListCreateView': _crud('rooms.view', 'rooms.edit'),
    'rooms.room_config_views.RoomImageDetailView': _crud('rooms.view', None, 'rooms.edit', 'rooms.delete'),
    'rooms.room_config_views.RoomImagesByRoomView': {'GET': 'rooms.view'},
    'rooms.room_config_views.RoomStatusLogListCreateView': {'GET': 'rooms.view', 'POST': 'rooms.status'},
    'rooms.room_config_views.RoomStatusLogDetailView': {'GET': 'rooms.view'},
    'rooms.room_config_views.RoomStatusLogsByRoomView': {'GET': 'rooms.view'},
    'rooms.room_config_views.RoomConfigStatsView': {'GET': 'rooms.view'},
    'rooms.room_block_views.RoomBlockListCreateView': _crud('rooms.view', 'rooms.blocks'),
    'rooms.room_block_views.RoomBlockDetailView': _crud('rooms.view', None, 'rooms.blocks', 'rooms.blocks'),
    'rooms.room_block_views.RoomBlocksByDateView': {'GET': 'rooms.view'},
    'rooms.room_block_views.ActiveRoomBlocksView': {'GET': 'rooms.view'},
    'rooms.room_block_views.RoomBlockStatsView': {'GET': 'rooms.view'},
    'rooms.views.AvailabilityView': {'GET': 'rooms.view'},
    'rooms.views.AvailableRoomsView': {'GET': 'rooms.view'},

    # ---- reservations ------------------------------------------------------------
    'reservations.views.ReservationListView': _crud('reservations.view', 'reservations.create'),
    'reservations.views.ReservationCreateView': {'POST': 'reservations.create'},
    'reservations.views.ReservationDetailView': _crud('reservations.view', None, 'reservations.edit'),
    'reservations.views.CancelReservationView': {'POST': 'reservations.cancel'},
    'reservations.views.ConfirmReservationView': {'POST': 'reservations.edit'},
    'reservations.views.NoShowView': {'POST': 'reservations.cancel'},
    'reservations.views.ReinstateNoShowView': {'POST': 'reservations.reinstate'},
    'reservations.views.ReservationCheckoutView': {'POST': 'frontdesk.checkout'},
    'reservations.views.ArrivalsView': {'GET': 'reservations.view'},
    'reservations.views.DeparturesView': {'GET': 'reservations.view'},
    # price / availability calculations write nothing
    'reservations.views.CheckAvailabilityView': {'POST': 'reservations.view'},
    'reservations.views.AvailabilityCalendarView': {'GET': 'reservations.view'},
    'reservations.views.CalculatePriceView': {'POST': 'reservations.view'},
    'reservations.views.CompareRatesView': {'POST': 'reservations.view'},
    'reservations.views.GroupBookingListCreateView': _crud('reservations.view', 'reservations.create'),
    'reservations.views.GroupBookingDetailView': _crud('reservations.view', None, 'reservations.edit',
                                                       'reservations.cancel'),
    'reservations.views.GroupBookingRoomPickupView': {'POST': 'reservations.edit'},
    'reservations.views.GroupBookingConfirmView': {'POST': 'reservations.edit'},
    'reservations.views.GroupBookingCancelView': {'POST': 'reservations.cancel'},

    # ---- guests ------------------------------------------------------------------
    # guest ID document files
    'guests.media_views.ProtectedMediaView': {'GET': 'guests.documents'},
    'guests.guests_views.GuestPreferenceListCreateView': _crud('guests.view', 'guests.edit'),
    'guests.guests_views.GuestPreferenceDetailView': _crud('guests.view', None, 'guests.edit', 'guests.delete'),
    'guests.guests_views.GuestPreferencesByGuestView': {'GET': 'guests.view'},
    'guests.guests_views.GuestDocumentListCreateView': _crud('guests.documents', 'guests.edit'),
    'guests.guests_views.GuestDocumentDetailView': _crud('guests.documents', None, 'guests.edit', 'guests.delete'),
    'guests.guests_views.GuestDocumentsByGuestView': {'GET': 'guests.documents'},
    'guests.guests_views.CompanyListCreateView': _crud('guests.view', 'guests.edit'),
    'guests.guests_views.CompanyDetailView': _crud('guests.view', None, 'guests.companies', 'guests.companies'),
    'guests.guests_views.ActiveCompaniesView': {'GET': 'guests.view'},
    'guests.views.GuestListView': _crud('guests.view', 'guests.edit'),
    'guests.views.GuestCreateView': {'POST': 'guests.edit'},
    'guests.views.GuestDetailView': _crud('guests.view', None, 'guests.edit', 'guests.delete'),
    'guests.views.GuestDocumentDetailView': {'GET': 'guests.documents', 'DELETE': 'guests.delete'},
    'guests.views.GuestSearchView': {'GET': 'guests.view'},

    # ---- loyalty -----------------------------------------------------------------
    'guests.guests_views.LoyaltyProgramListCreateView': _crud('loyalty.manage', 'loyalty.manage'),
    'guests.guests_views.LoyaltyProgramDetailView': _crud('loyalty.manage', None, 'loyalty.manage', 'loyalty.manage'),
    'guests.guests_views.ActiveLoyaltyProgramsView': {'GET': 'loyalty.view'},
    'guests.guests_views.LoyaltyTierListCreateView': _crud('loyalty.manage', 'loyalty.manage'),
    'guests.guests_views.LoyaltyTierDetailView': _crud('loyalty.manage', None, 'loyalty.manage', 'loyalty.manage'),
    'guests.guests_views.LoyaltyTiersByProgramView': {'GET': 'loyalty.view'},
    # a manual transaction / "earn" can give any number of points
    'guests.guests_views.LoyaltyTransactionListCreateView': {'GET': 'loyalty.view', 'POST': 'loyalty.adjust'},
    'guests.guests_views.LoyaltyTransactionDetailView': {'GET': 'loyalty.view'},
    'guests.guests_views.LoyaltyTransactionsByGuestView': {'GET': 'loyalty.view'},
    'guests.guests_views.EarnLoyaltyPointsView': {'POST': 'loyalty.adjust'},
    'guests.guests_views.RedeemLoyaltyPointsView': {'POST': 'loyalty.redeem'},
    'guests.guests_views.GuestLoyaltyDashboardView': {'GET': 'loyalty.view'},
    'guests.views.GuestLoyaltyBalanceView': {'GET': 'loyalty.view'},

    # ---- front desk --------------------------------------------------------------
    'frontdesk.views.DashboardView': {'GET': 'frontdesk.view'},
    'frontdesk.checkin_views.CheckInListCreateView': _crud('frontdesk.view', 'frontdesk.checkin'),
    'frontdesk.checkin_views.CheckInDetailView': _crud('frontdesk.view', None, 'frontdesk.checkin'),
    'frontdesk.checkin_views.TodayCheckInsView': {'GET': 'frontdesk.view'},
    'frontdesk.checkin_views.CheckOutListCreateView': _crud('frontdesk.view', 'frontdesk.checkout'),
    'frontdesk.checkin_views.CheckOutDetailView': _crud('frontdesk.view', None, 'frontdesk.checkout'),
    'frontdesk.checkin_views.TodayCheckOutsView': {'GET': 'frontdesk.view'},
    'frontdesk.checkin_views.RoomMoveListCreateView': _crud('frontdesk.view', 'frontdesk.room_move'),
    'frontdesk.checkin_views.RoomMoveDetailView': _crud('frontdesk.view', None, 'frontdesk.room_move'),
    'frontdesk.checkin_views.WalkInListCreateView': _crud('frontdesk.view', 'frontdesk.checkin'),
    'frontdesk.checkin_views.WalkInDetailView': _crud('frontdesk.view', None, 'frontdesk.checkin', 'frontdesk.checkin'),
    'frontdesk.checkin_views.ConvertWalkInView': {'POST': 'frontdesk.convert'},
    'frontdesk.checkin_views.FrontDeskDashboardView': {'GET': 'frontdesk.view'},
    'frontdesk.views.CheckInView': {'POST': 'frontdesk.checkin'},
    'frontdesk.views.CheckInWithIDView': {'POST': 'frontdesk.checkin'},
    'frontdesk.views.CheckOutView': {'POST': 'frontdesk.checkout'},
    'frontdesk.views.CheckOutWithIDView': {'POST': 'frontdesk.checkout'},
    'frontdesk.views.ArrivalsView': {'GET': 'frontdesk.view'},
    'frontdesk.views.DeparturesView': {'GET': 'frontdesk.view'},
    'frontdesk.views.InHouseView': {'GET': 'frontdesk.view'},
    'frontdesk.views.RoomMoveView': {'POST': 'frontdesk.room_move'},
    'frontdesk.guest_message_views.GuestMessageListCreateView': _crud('frontdesk.view', 'frontdesk.messages'),
    'frontdesk.guest_message_views.GuestMessageDetailView': _crud('frontdesk.view', None, 'frontdesk.messages',
                                                                  'frontdesk.messages'),
    'frontdesk.guest_message_views.MarkMessageDeliveredView': {'POST': 'frontdesk.messages'},
    'frontdesk.guest_message_views.UndeliveredMessagesView': {'GET': 'frontdesk.view'},
    'frontdesk.guest_message_views.MessagesByCheckInView': {'GET': 'frontdesk.view'},
    'frontdesk.guest_message_views.MessagesByRoomView': {'GET': 'frontdesk.view'},
    'frontdesk.guest_message_views.GuestMessageStatsView': {'GET': 'frontdesk.view'},

    # ---- housekeeping ------------------------------------------------------------
    'housekeeping.housekeeping_views.HousekeepingTaskListCreateView': _crud('housekeeping.view', 'housekeeping.tasks'),
    'housekeeping.housekeeping_views.HousekeepingTaskDetailView': _crud('housekeeping.view', None, 'housekeeping.tasks',
                                                                        'housekeeping.tasks'),
    'housekeeping.housekeeping_views.TodayTasksView': {'GET': 'housekeeping.view'},
    'housekeeping.housekeeping_views.MyTasksView': {'GET': 'housekeeping.view'},
    'housekeeping.housekeeping_views.StartTaskView': {'POST': 'housekeeping.work'},
    'housekeeping.housekeeping_views.CompleteTaskView': {'POST': 'housekeeping.work'},
    'housekeeping.housekeeping_views.BulkTaskAssignView': {'POST': 'housekeeping.manage'},
    'housekeeping.housekeeping_views.RoomInspectionListCreateView': _crud('housekeeping.view', 'housekeeping.inspect'),
    'housekeeping.housekeeping_views.RoomInspectionDetailView': _crud('housekeeping.view', None, 'housekeeping.inspect',
                                                                      'housekeeping.inspect'),
    'housekeeping.housekeeping_views.InspectionsByRoomView': {'GET': 'housekeeping.view'},
    'housekeeping.housekeeping_views.LinenInventoryListCreateView': _crud('housekeeping.view', 'housekeeping.inventory'),
    'housekeeping.housekeeping_views.LinenInventoryDetailView': _crud('housekeeping.view', None,
                                                                      'housekeeping.inventory', 'housekeeping.inventory'),
    'housekeeping.housekeeping_views.LowLinenStockView': {'GET': 'housekeeping.view'},
    'housekeeping.housekeeping_views.AmenityInventoryListCreateView': _crud('housekeeping.view', 'housekeeping.inventory'),
    'housekeeping.housekeeping_views.AmenityInventoryDetailView': _crud('housekeeping.view', None,
                                                                        'housekeeping.inventory',
                                                                        'housekeeping.inventory'),
    'housekeeping.housekeeping_views.LowAmenityStockView': {'GET': 'housekeeping.view'},
    'housekeeping.housekeeping_views.StockMovementListCreateView': _crud('housekeeping.view', 'housekeeping.stock'),
    'housekeeping.housekeeping_views.StockMovementDetailView': {'GET': 'housekeeping.view'},
    'housekeeping.views.RoomStatusView': {'GET': 'housekeeping.view'},
    'housekeeping.views.UpdateRoomStatusView': {'POST': 'rooms.status'},
    'housekeeping.housekeeping_views.HousekeepingScheduleListCreateView': _crud('housekeeping.manage',
                                                                                'housekeeping.manage'),
    'housekeeping.housekeeping_views.HousekeepingScheduleDetailView': _crud('housekeeping.manage', None,
                                                                            'housekeeping.manage',
                                                                            'housekeeping.manage'),
    'housekeeping.housekeeping_views.HousekeepingDashboardView': {'GET': 'housekeeping.view'},
    'housekeeping.housekeeping_views.HousekeepingChoicesView': {'GET': 'housekeeping.view'},

    # ---- maintenance -------------------------------------------------------------
    'maintenance.maintenance_views.MaintenanceRequestListCreateView': _crud('maintenance.view', 'maintenance.report'),
    'maintenance.maintenance_views.MaintenanceRequestDetailView': _crud('maintenance.view', None, 'maintenance.work',
                                                                        'maintenance.manage'),
    'maintenance.maintenance_views.PendingMaintenanceView': {'GET': 'maintenance.view'},
    'maintenance.maintenance_views.MyMaintenanceTasksView': {'GET': 'maintenance.view'},
    'maintenance.maintenance_views.EmergencyMaintenanceView': {'GET': 'maintenance.view'},
    'maintenance.maintenance_views.AssignMaintenanceView': {'POST': 'maintenance.assign'},
    'maintenance.maintenance_views.ClaimMaintenanceView': {'POST': 'maintenance.work'},
    'maintenance.maintenance_views.BulkAssignMaintenanceView': {'POST': 'maintenance.assign'},
    'maintenance.maintenance_views.StartMaintenanceView': {'POST': 'maintenance.work'},
    'maintenance.maintenance_views.CompleteMaintenanceView': {'POST': 'maintenance.work'},
    'maintenance.maintenance_views.OnHoldMaintenanceView': {'POST': 'maintenance.work'},
    'maintenance.maintenance_views.ResumeMaintenanceView': {'POST': 'maintenance.work'},
    'maintenance.maintenance_views.AssetListCreateView': _crud('maintenance.view', 'maintenance.work'),
    'maintenance.maintenance_views.AssetDetailView': _crud('maintenance.view', None, 'maintenance.manage',
                                                           'maintenance.manage'),
    'maintenance.maintenance_views.AssetsByRoomView': {'GET': 'maintenance.view'},
    'maintenance.maintenance_views.AssetsDueMaintenanceView': {'GET': 'maintenance.view'},
    'maintenance.maintenance_views.MaintenanceLogListView': {'GET': 'maintenance.view'},
    'maintenance.maintenance_views.MaintenanceLogCreateView': {'POST': 'maintenance.work'},
    'maintenance.maintenance_views.MaintenanceDashboardView': {'GET': 'maintenance.view'},
    'maintenance.views.RequestListView': {'GET': 'maintenance.view'},
    'maintenance.views.RequestDetailView': {'GET': 'maintenance.view'},
    'maintenance.views.StartRequestView': {'POST': 'maintenance.work'},
    'maintenance.views.CompleteRequestView': {'POST': 'maintenance.work'},
    'maintenance.views.ResolveRequestView': {'POST': 'maintenance.work'},
    'maintenance.views.RequestCreateView': {'POST': 'maintenance.report'},
    # shadowed by maintenance_views.AssignMaintenanceView (same URL, listed first)
    'maintenance.views.AssignRequestView': {'POST': 'maintenance.assign'},
    'maintenance.views.MyRequestsView': {'GET': 'maintenance.view'},

    # ---- billing -----------------------------------------------------------------
    'billing.views.FolioListCreateView': _crud('billing.view', 'billing.edit'),
    'billing.views.FolioDetailView': _crud('billing.view', None, 'billing.edit'),
    'billing.views.FolioChargesView': {'GET': 'billing.view'},
    'billing.views.AddChargeView': {'POST': 'billing.charge'},
    'billing.views.AddPaymentView': {'POST': 'billing.payment'},
    'billing.views.CloseFolioView': {'POST': 'billing.close', 'PATCH': 'billing.close'},
    'billing.views.FolioExportView': {'GET': 'billing.view'},
    # ChargeCode is global master data (no property): changes by the system admin only
    'billing.views.ChargeCodeListCreateView': _crud('billing.view', SUPERUSER),
    'billing.views.ChargeCodeDetailView': _crud('billing.view', None, SUPERUSER, SUPERUSER),
    'billing.views.InvoiceListView': _crud('billing.view', 'billing.edit'),
    'billing.views.InvoiceDetailView': {'GET': 'billing.view'},
    'billing.views.InvoicePayView': {'POST': 'billing.payment'},
    'billing.views.PaymentListView': {'GET': 'billing.view'},
    'billing.views.PaymentDetailView': {'GET': 'billing.view'},
    'billing.views.FolioChargeListView': {'GET': 'billing.view'},
    'billing.cashier_shift_views.CashierShiftListView': {'GET': 'cashier.shift'},
    'billing.cashier_shift_views.CashierShiftDetailView': {'GET': 'cashier.shift'},
    'billing.cashier_shift_views.OpenCashierShiftView': {'POST': 'cashier.shift'},
    'billing.cashier_shift_views.CloseCashierShiftView': {'POST': 'cashier.shift'},
    'billing.cashier_shift_views.ReconcileCashierShiftView': {'POST': 'cashier.reconcile'},
    'billing.cashier_shift_views.CashierShiftSummaryView': {'GET': 'cashier.reconcile'},
    'billing.cashier_shift_views.CurrentShiftView': {'GET': 'cashier.shift'},

    # ---- pos ---------------------------------------------------------------------
    'pos.pos_views.OutletListView': {'GET': 'pos.view'},
    'pos.pos_views.MenuCategoryListCreateView': _crud('pos.view', 'pos.menu'),
    'pos.pos_views.MenuCategoryDetailView': _crud('pos.view', None, 'pos.menu', 'pos.menu'),
    'pos.pos_views.MenuItemListCreateView': _crud('pos.view', 'pos.menu'),
    'pos.pos_views.MenuItemDetailView': _crud('pos.view', None, 'pos.menu', 'pos.menu'),
    'pos.pos_views.MenuItemsByCategoryView': {'GET': 'pos.view'},
    'pos.pos_views.AvailableMenuItemsView': {'GET': 'pos.view'},
    'pos.pos_views.POSOrderListCreateView': _crud('pos.view', 'pos.order'),
    # changing the discount of an existing order also needs pos.discount (checked in the view)
    'pos.pos_views.POSOrderDetailView': _crud('pos.view', None, 'pos.order', 'pos.void'),
    'pos.pos_views.OpenPOSOrdersView': {'GET': 'pos.view'},
    'pos.pos_views.ClosePOSOrderView': {'POST': 'pos.order'},
    'pos.pos_views.PostToRoomView': {'POST': 'pos.order'},
    'pos.pos_views.POSOrderItemListView': {'GET': 'pos.view'},
    'pos.pos_views.POSOrderItemCreateView': {'POST': 'pos.order'},
    'pos.pos_views.POSDashboardView': {'GET': 'pos.view'},
    'pos.views.OutletDetailView': {'GET': 'pos.view'},
    'pos.views.MenuView': {'GET': 'pos.view'},
    'pos.views.OrderCreateView': {'POST': 'pos.order'},
    'pos.views.AddItemView': {'POST': 'pos.order'},

    # ---- rates -------------------------------------------------------------------
    'rates.rate_plan_views.RatePlanListCreateView': _crud('rates.manage', 'rates.manage'),
    'rates.rate_plan_views.RatePlanDetailView': _crud('rates.manage', None, 'rates.manage', 'rates.manage'),
    'rates.rate_plan_views.ActiveRatePlansView': {'GET': 'rates.view'},
    'rates.rate_plan_views.RoomRateListCreateView': _crud('rates.manage', 'rates.manage'),
    'rates.rate_plan_views.RoomRateDetailView': _crud('rates.manage', None, 'rates.manage', 'rates.manage'),
    'rates.rate_plan_views.RoomRateByPlanView': {'GET': 'rates.view'},
    'rates.rate_plan_views.BulkRoomRateCreateView': {'POST': 'rates.manage'},
    'rates.rate_plan_views.DateRateListCreateView': _crud('rates.manage', 'rates.manage'),
    'rates.rate_plan_views.DateRateDetailView': _crud('rates.manage', None, 'rates.manage', 'rates.manage'),
    'rates.rate_plan_views.DateRateByDateView': {'GET': 'rates.view'},
    'rates.rate_plan_views.YieldRuleListCreateView': _crud('rates.manage', 'rates.manage'),
    'rates.rate_plan_views.YieldRuleDetailView': _crud('rates.manage', None, 'rates.manage', 'rates.manage'),
    'rates.rate_plan_views.ActiveYieldRulesView': {'GET': 'rates.manage'},
    'rates.rate_plan_views.CalculateRateView': {'POST': 'rates.view'},
    'rates.rate_plan_views.RateStatsView': {'GET': 'rates.manage'},
    'rates.views.SeasonListView': _crud('rates.manage', 'rates.manage'),
    'rates.views.SeasonDetailView': _crud('rates.manage', None, 'rates.manage', 'rates.manage'),
    'rates.views.PackageListCreateView': _crud('rates.manage', 'rates.manage'),
    'rates.views.PackageDetailView': _crud('rates.manage', None, 'rates.manage', 'rates.manage'),
    'rates.views.DiscountListCreateView': _crud('rates.manage', 'rates.manage'),
    'rates.views.DiscountDetailView': _crud('rates.manage', None, 'rates.manage', 'rates.manage'),

    # ---- channels ----------------------------------------------------------------
    # Channel is global master data (no property): changes by the system admin only
    'channels.channels_views.ChannelListView': {'GET': 'channels.view', 'POST': SUPERUSER},
    'channels.channels_views.PropertyChannelListCreateView': _crud('channels.view', 'channels.manage'),
    'channels.channels_views.PropertyChannelDetailView': _crud('channels.view', None, 'channels.manage',
                                                               'channels.manage'),
    'channels.channels_views.ActivePropertyChannelsView': {'GET': 'channels.view'},
    'channels.channels_views.SyncPropertyChannelView': {'POST': 'channels.manage'},
    'channels.channels_views.RoomTypeMappingListCreateView': _crud('channels.view', 'channels.manage'),
    'channels.channels_views.RoomTypeMappingDetailView': _crud('channels.view', None, 'channels.manage',
                                                               'channels.manage'),
    'channels.channels_views.RoomTypeMappingsByChannelView': {'GET': 'channels.view'},
    'channels.channels_views.RatePlanMappingListCreateView': _crud('channels.view', 'channels.manage'),
    'channels.channels_views.RatePlanMappingDetailView': _crud('channels.view', None, 'channels.manage',
                                                               'channels.manage'),
    'channels.channels_views.RatePlanMappingsByChannelView': {'GET': 'channels.view'},
    'channels.channels_views.AvailabilityUpdateListCreateView': {'GET': 'channels.updates', 'POST': 'channels.manage'},
    'channels.channels_views.AvailabilityUpdateDetailView': {'GET': 'channels.updates'},
    'channels.channels_views.BulkAvailabilityUpdateView': {'POST': 'channels.manage'},
    'channels.channels_views.RateUpdateListCreateView': _crud('channels.view', 'channels.manage'),
    'channels.channels_views.RateUpdateDetailView': {'GET': 'channels.view'},
    'channels.channels_views.BulkRateUpdateView': {'POST': 'channels.manage'},
    'channels.channels_views.ChannelReservationListView': {'GET': 'channels.view'},
    'channels.channels_views.ChannelReservationDetailView': {'GET': 'channels.view'},
    'channels.channels_views.UnprocessedChannelReservationsView': {'GET': 'channels.view'},
    'channels.channels_views.ChannelDashboardView': {'GET': 'channels.view'},
    'channels.views.SyncChannelRatesView': {'POST': 'channels.manage'},
    'channels.views.SyncChannelAvailabilityView': {'POST': 'channels.manage'},
    # OTA pushes: authenticated by the per-connection webhook secret, not a user
    'channels.views.ChannelWebhookView': {'POST': PUBLIC},
    'channels.views.ChannelListView': {'GET': 'channels.view'},
    'channels.views.ChannelDetailView': {'GET': 'channels.view'},

    # ---- reports -----------------------------------------------------------------
    'reports.reports_views.DailyStatisticsListCreateView': {'GET': 'reports.view'},
    'reports.reports_views.DailyStatisticsDetailView': {'GET': 'reports.view'},
    'reports.reports_views.DailyStatisticsByDateView': {'GET': 'reports.view'},
    'reports.reports_views.MonthlyStatisticsListCreateView': {'GET': 'reports.view'},
    'reports.reports_views.MonthlyStatisticsDetailView': {'GET': 'reports.view'},
    'reports.reports_views.ReportTemplateListCreateView': _crud('reports.export', 'reports.export'),
    'reports.reports_views.ReportTemplateDetailView': _crud('reports.export', None, 'reports.export', 'reports.export'),
    'reports.reports_views.GenerateReportView': {'POST': 'reports.export'},
    'reports.views.SummaryReportView': {'GET': 'reports.view'},
    'reports.views.GuestReportView': {'GET': 'reports.view'},
    'reports.views.DashboardStatsView': {'GET': 'reports.view'},
    'reports.views.AdvancedAnalyticsView': {'GET': 'reports.view'},
    'reports.views.OccupancyReportView': {'GET': 'reports.view'},
    'reports.views.DailyReportView': {'GET': 'reports.view'},
    'reports.views.RevenueForecastView': {'GET': 'reports.financial'},
    'reports.views.RevenueReportView': {'GET': 'reports.financial'},

    # ---- night audit -------------------------------------------------------------
    'reports.reports_views.NightAuditListCreateView': _crud('night_audit.view', 'night_audit.run'),
    'reports.reports_views.NightAuditDetailView': _crud('night_audit.view', None, 'night_audit.run',
                                                        'night_audit.rollback'),
    'reports.reports_views.PendingNightAuditsView': {'GET': 'night_audit.view'},
    'reports.views.StartNightAuditView': {'POST': 'night_audit.run'},
    'reports.views.CompleteNightAuditView': {'POST': 'night_audit.run'},
    'reports.reports_views.AuditLogListView': {'GET': 'night_audit.view'},
    'reports.reports_views.NightAuditDashboardView': {'GET': 'night_audit.view'},
    'reports.views.RollbackNightAuditView': {'POST': 'night_audit.rollback'},

    # ---- notifications -----------------------------------------------------------
    # own notifications / own devices
    'notifications.views.NotificationListView': {'GET': AUTH},
    'notifications.views.NotificationDetailView': {'GET': AUTH},
    'notifications.views.MarkNotificationReadView': {'POST': AUTH},
    'notifications.views.UnreadNotificationListView': {'GET': AUTH},
    'notifications.views.RegisterDeviceView': {'POST': AUTH, 'DELETE': AUTH},
    'notifications.views.NotificationTemplateListCreateView': _crud('notifications.templates',
                                                                     'notifications.templates'),
    'notifications.views.NotificationTemplateDetailView': _crud('notifications.templates', None,
                                                                'notifications.templates', 'notifications.templates'),
    'notifications.views.EmailLogListCreateView': {'GET': 'notifications.logs', 'POST': 'notifications.send'},
    'notifications.views.EmailLogDetailView': {'GET': 'notifications.logs'},
    'notifications.views.SMSLogListCreateView': {'GET': 'notifications.logs', 'POST': 'notifications.send'},
    'notifications.views.SMSLogDetailView': {'GET': 'notifications.logs'},
    'notifications.views.SendPushNotificationView': {'POST': 'notifications.send'},
}
