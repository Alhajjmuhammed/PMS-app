import React from 'react';
import { Image, useWindowDimensions } from 'react-native';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { Ionicons } from '@expo/vector-icons';
import { useAuth } from '../contexts/AuthContext';
import { visibleTabs, maintenanceStartScreen, type TabName } from '../utils/permissions';
import { guarded, NoAccess } from './guard';
import { splitTabs } from './tabs';
import MoreScreen from './MoreScreen';

// Dashboard
import DashboardScreen from '../screens/dashboard/DashboardScreen';

// Reservations
import ReservationListScreen from '../screens/reservations/ReservationListScreen';
import ReservationDetailScreen from '../screens/reservations/ReservationDetailScreen';
import CreateReservationScreen from '../screens/reservations/CreateReservationScreen';
import ReservationEditScreen from '../screens/reservations/ReservationEditScreen';

// Guests
import GuestListScreen from '../screens/guests/GuestListScreen';
import GuestDetailScreen from '../screens/guests/GuestDetailScreen';
import CreateGuestScreen from '../screens/guests/CreateGuestScreen';
import GuestEditScreen from '../screens/guests/GuestEditScreen';

// Front Desk
import ArrivalsScreen from '../screens/frontdesk/ArrivalsScreen';
import DeparturesScreen from '../screens/frontdesk/DeparturesScreen';
import InHouseScreen from '../screens/frontdesk/InHouseScreen';
import CheckInScreen from '../screens/frontdesk/CheckInScreen';
import CheckOutScreen from '../screens/frontdesk/CheckOutScreen';

// Rooms
import RoomListScreen from '../screens/rooms/RoomListScreen';
import RoomDetailScreen from '../screens/rooms/RoomDetailScreen';

// Housekeeping
import HousekeepingListScreen from '../screens/housekeeping/HousekeepingListScreen';
import HousekeepingTaskScreen from '../screens/housekeeping/HousekeepingTaskScreen';
import RoomStatusScreen from '../screens/housekeeping/RoomStatusScreen';
import TaskListScreen from '../screens/housekeeping/TaskListScreen';

// Maintenance
import MaintenanceListScreen from '../screens/maintenance/MaintenanceListScreen';
import MaintenanceRequestScreen from '../screens/maintenance/MaintenanceRequestScreen';
import CreateMaintenanceScreen from '../screens/maintenance/CreateMaintenanceScreen';

// Billing
import InvoiceListScreen from '../screens/billing/InvoiceListScreen';
import InvoiceDetailScreen from '../screens/billing/InvoiceDetailScreen';
import FolioDetailScreen from '../screens/billing/FolioDetailScreen';
import PaymentScreen from '../screens/billing/PaymentScreen';

// POS
import OrderHistoryScreen from '../screens/pos/OrderHistoryScreen';
import OrderDetailScreen from '../screens/pos/OrderDetailScreen';
import POSScreen from '../screens/POSScreen';

// Reports
import ReportsScreen from '../screens/reports/ReportsScreen';

// Own payslips
import PayslipListScreen from '../screens/payroll/PayslipListScreen';
import PayslipDetailScreen from '../screens/payroll/PayslipDetailScreen';

// Notifications
import NotificationListScreen from '../screens/notifications/NotificationListScreen';
import NotificationDetailScreen from '../screens/notifications/NotificationDetailScreen';
import NotificationPreferencesScreen from '../screens/notifications/NotificationPreferencesScreen';

// Properties
import PropertyListScreen from '../screens/properties/PropertyListScreen';
import PropertyDetailScreen from '../screens/properties/PropertyDetailScreen';

// Profile
import ProfileScreen from '../screens/profile/ProfileScreen';
import { t, msg } from '../i18n';
import { C } from '../theme';


// Every stack screen is guarded by its permission (utils/permissions.ts SCREEN_PERMS).
const G = {
  ReservationList: guarded('ReservationList', ReservationListScreen),
  ReservationDetail: guarded('ReservationDetail', ReservationDetailScreen),
  ReservationEdit: guarded('ReservationEdit', ReservationEditScreen),
  CreateReservation: guarded('CreateReservation', CreateReservationScreen),
  CheckIn: guarded('CheckIn', CheckInScreen),
  CheckOut: guarded('CheckOut', CheckOutScreen),
  GuestList: guarded('GuestList', GuestListScreen),
  GuestDetail: guarded('GuestDetail', GuestDetailScreen),
  GuestEdit: guarded('GuestEdit', GuestEditScreen),
  CreateGuest: guarded('CreateGuest', CreateGuestScreen),
  Arrivals: guarded('Arrivals', ArrivalsScreen),
  Departures: guarded('Departures', DeparturesScreen),
  InHouse: guarded('InHouse', InHouseScreen),
  RoomList: guarded('RoomList', RoomListScreen),
  RoomDetail: guarded('RoomDetail', RoomDetailScreen),
  HousekeepingList: guarded('HousekeepingList', HousekeepingListScreen),
  HousekeepingTask: guarded('HousekeepingTask', HousekeepingTaskScreen),
  RoomStatus: guarded('RoomStatus', RoomStatusScreen),
  MyTasks: guarded('MyTasks', TaskListScreen),
  MaintenanceList: guarded('MaintenanceList', MaintenanceListScreen),
  MaintenanceRequest: guarded('MaintenanceRequest', MaintenanceRequestScreen),
  CreateMaintenance: guarded('CreateMaintenance', CreateMaintenanceScreen),
  InvoiceList: guarded('InvoiceList', InvoiceListScreen),
  InvoiceDetail: guarded('InvoiceDetail', InvoiceDetailScreen),
  FolioDetail: guarded('FolioDetail', FolioDetailScreen),
  PaymentScreen: guarded('PaymentScreen', PaymentScreen),
  OrderHistory: guarded('OrderHistory', OrderHistoryScreen),
  OrderDetailScreen: guarded('OrderDetailScreen', OrderDetailScreen),
  POSScreen: guarded('POSScreen', POSScreen),
  PayslipList: guarded('PayslipList', PayslipListScreen),
  PayslipDetail: guarded('PayslipDetail', PayslipDetailScreen),
  NotificationList: guarded('NotificationList', NotificationListScreen),
  NotificationDetail: guarded('NotificationDetail', NotificationDetailScreen),
  NotificationPreferences: guarded('NotificationPreferences', NotificationPreferencesScreen),
  PropertyList: guarded('PropertyList', PropertyListScreen),
  PropertyDetail: guarded('PropertyDetail', PropertyDetailScreen),
};
const GuardedDashboard = guarded('Dashboard', DashboardScreen);
const GuardedReports = guarded('Reports', ReportsScreen);
const GuardedProfile = guarded('Profile', ProfileScreen);

const Tab = createBottomTabNavigator();
const ReservationsStack = createNativeStackNavigator();
const GuestsStack = createNativeStackNavigator();
const FrontDeskStack = createNativeStackNavigator();
const RoomsStack = createNativeStackNavigator();
const HousekeepingStack = createNativeStackNavigator();
const MaintenanceStack = createNativeStackNavigator();
const BillingStack = createNativeStackNavigator();
const POSStack = createNativeStackNavigator();
const PayslipsStack = createNativeStackNavigator();
const NotificationsStack = createNativeStackNavigator();
const PropertiesStack = createNativeStackNavigator();

function ReservationsNavigator() {
  return (
    <ReservationsStack.Navigator>
      <ReservationsStack.Screen
        name="ReservationList"
        component={G.ReservationList}
        options={{ title: t('Reservations') }}
      />
      <ReservationsStack.Screen
        name="ReservationDetail"
        component={G.ReservationDetail}
        options={{ title: t('Reservation Details') }}
      />
      <ReservationsStack.Screen
        name="ReservationEdit"
        component={G.ReservationEdit}
        options={{ title: t('Edit Reservation') }}
      />
      <ReservationsStack.Screen
        name="CreateReservation"
        component={G.CreateReservation}
        options={{ title: t('New Reservation') }}
      />
      <ReservationsStack.Screen
        name="CheckIn"
        component={G.CheckIn}
        options={{ title: t('Check In') }}
      />
      <ReservationsStack.Screen
        name="CheckOut"
        component={G.CheckOut}
        options={{ title: t('Check Out') }}
      />
      <ReservationsStack.Screen
        name="FolioDetail"
        component={G.FolioDetail}
        options={{ title: t('Guest bill') }}
      />
      <ReservationsStack.Screen
        name="PaymentScreen"
        component={G.PaymentScreen}
        options={{ title: t('Record Payment') }}
      />
    </ReservationsStack.Navigator>
  );
}

function GuestsNavigator() {
  return (
    <GuestsStack.Navigator>
      <GuestsStack.Screen
        name="GuestList"
        component={G.GuestList}
        options={{ title: t('Guests') }}
      />
      <GuestsStack.Screen
        name="GuestDetail"
        component={G.GuestDetail}
        options={{ title: t('Guest Details') }}
      />
      <GuestsStack.Screen
        name="GuestEdit"
        component={G.GuestEdit}
        options={{ title: t('Edit Guest') }}
      />
      <GuestsStack.Screen
        name="CreateGuest"
        component={G.CreateGuest}
        options={{ title: t('New Guest') }}
      />
    </GuestsStack.Navigator>
  );
}

function FrontDeskNavigator() {
  return (
    <FrontDeskStack.Navigator>
      <FrontDeskStack.Screen
        name="Arrivals"
        component={G.Arrivals}
        options={{ title: t('Arrivals') }}
      />
      <FrontDeskStack.Screen
        name="Departures"
        component={G.Departures}
        options={{ title: t('Departures') }}
      />
      <FrontDeskStack.Screen
        name="InHouse"
        component={G.InHouse}
        options={{ title: t('In-House') }}
      />
      <FrontDeskStack.Screen
        name="ReservationDetail"
        component={G.ReservationDetail}
        options={{ title: t('Reservation Details') }}
      />
      <FrontDeskStack.Screen
        name="ReservationEdit"
        component={G.ReservationEdit}
        options={{ title: t('Edit Reservation') }}
      />
      <FrontDeskStack.Screen
        name="CheckIn"
        component={G.CheckIn}
        options={{ title: t('Check In') }}
      />
      <FrontDeskStack.Screen
        name="CheckOut"
        component={G.CheckOut}
        options={{ title: t('Check Out') }}
      />
      <FrontDeskStack.Screen
        name="FolioDetail"
        component={G.FolioDetail}
        options={{ title: t('Guest bill') }}
      />
      <FrontDeskStack.Screen
        name="PaymentScreen"
        component={G.PaymentScreen}
        options={{ title: t('Record Payment') }}
      />
    </FrontDeskStack.Navigator>
  );
}

function RoomsNavigator() {
  return (
    <RoomsStack.Navigator>
      <RoomsStack.Screen
        name="RoomList"
        component={G.RoomList}
        options={{ title: t('Rooms') }}
      />
      <RoomsStack.Screen
        name="RoomDetail"
        component={G.RoomDetail}
        options={{ title: t('Room Details') }}
      />
    </RoomsStack.Navigator>
  );
}

function HousekeepingNavigator() {
  return (
    <HousekeepingStack.Navigator>
      <HousekeepingStack.Screen
        name="HousekeepingList"
        component={G.HousekeepingList}
        options={{ title: t('Housekeeping') }}
      />
      <HousekeepingStack.Screen
        name="HousekeepingTask"
        component={G.HousekeepingTask}
        options={{ title: t('Task Details') }}
      />
      <HousekeepingStack.Screen
        name="RoomStatus"
        component={G.RoomStatus}
        options={{ title: t('Room Status') }}
      />
      <HousekeepingStack.Screen
        name="MyTasks"
        component={G.MyTasks}
        options={{ title: t('My Tasks') }}
      />
    </HousekeepingStack.Navigator>
  );
}

function MaintenanceNavigator() {
  const { user } = useAuth();
  // People who may only report problems start on the report form
  return (
    <MaintenanceStack.Navigator initialRouteName={maintenanceStartScreen(user)}>
      <MaintenanceStack.Screen
        name="MaintenanceList"
        component={G.MaintenanceList}
        options={{ title: t('Maintenance') }}
      />
      <MaintenanceStack.Screen
        name="MaintenanceRequest"
        component={G.MaintenanceRequest}
        options={{ title: t('Request Details') }}
      />
      <MaintenanceStack.Screen
        name="CreateMaintenance"
        component={G.CreateMaintenance}
        options={{ title: t('New Request') }}
      />
    </MaintenanceStack.Navigator>
  );
}

function BillingNavigator() {
  return (
    <BillingStack.Navigator>
      <BillingStack.Screen
        name="InvoiceList"
        component={G.InvoiceList}
        options={{ title: t('Invoices') }}
      />
      <BillingStack.Screen
        name="InvoiceDetail"
        component={G.InvoiceDetail}
        options={{ title: t('Invoice Details') }}
      />
      <BillingStack.Screen
        name="FolioDetail"
        component={G.FolioDetail}
        options={{ title: t('Guest bill') }}
      />
      <BillingStack.Screen
        name="PaymentScreen"
        component={G.PaymentScreen}
        options={{ title: t('Record Payment') }}
      />
    </BillingStack.Navigator>
  );
}

function POSNavigator() {
  return (
    <POSStack.Navigator>
      <POSStack.Screen
        name="OrderHistory"
        component={G.OrderHistory}
        options={{ title: t('POS Orders') }}
      />
      <POSStack.Screen
        name="OrderDetailScreen"
        component={G.OrderDetailScreen}
        options={{ title: t('Order Details') }}
      />
      <POSStack.Screen
        name="POSScreen"
        component={G.POSScreen}
        options={{ title: t('New Order') }}
      />
    </POSStack.Navigator>
  );
}

function PayslipsNavigator() {
  return (
    <PayslipsStack.Navigator>
      <PayslipsStack.Screen
        name="PayslipList"
        component={G.PayslipList}
        options={{ title: t('My Payslips') }}
      />
      <PayslipsStack.Screen
        name="PayslipDetail"
        component={G.PayslipDetail}
        options={{ title: t('Payslip') }}
      />
    </PayslipsStack.Navigator>
  );
}

function NotificationsNavigator() {
  return (
    <NotificationsStack.Navigator>
      <NotificationsStack.Screen
        name="NotificationList"
        component={G.NotificationList}
        options={{ title: t('Notifications') }}
      />
      <NotificationsStack.Screen
        name="NotificationDetail"
        component={G.NotificationDetail}
        options={{ title: t('Notification Details') }}
      />
      <NotificationsStack.Screen
        name="NotificationPreferences"
        component={G.NotificationPreferences}
        options={{ title: t('What to tell me') }}
      />
    </NotificationsStack.Navigator>
  );
}

function PropertiesNavigator() {
  return (
    <PropertiesStack.Navigator>
      <PropertiesStack.Screen
        name="PropertyList"
        component={G.PropertyList}
        options={{ title: t('Properties') }}
      />
      <PropertiesStack.Screen
        name="PropertyDetail"
        component={G.PropertyDetail}
        options={{ title: t('Property') }}
      />
    </PropertiesStack.Navigator>
  );
}

const TAB_ICONS: Record<TabName, [keyof typeof Ionicons.glyphMap, keyof typeof Ionicons.glyphMap]> = {
  Dashboard: ['home', 'home-outline'],
  Properties: ['briefcase', 'briefcase-outline'],
  Reservations: ['calendar', 'calendar-outline'],
  Guests: ['people', 'people-outline'],
  FrontDesk: ['desktop', 'desktop-outline'],
  Rooms: ['business', 'business-outline'],
  Housekeeping: ['bed', 'bed-outline'],
  Maintenance: ['construct', 'construct-outline'],
  Billing: ['card', 'card-outline'],
  POS: ['restaurant', 'restaurant-outline'],
  Reports: ['bar-chart', 'bar-chart-outline'],
  Payslips: ['document-text', 'document-text-outline'],
  Notifications: ['notifications', 'notifications-outline'],
  Profile: ['person', 'person-outline'],
};

const HeaderMark = () => <Image source={require('../../assets/mark.png')} style={{ width: 30, height: 30, marginLeft: 12 }} />;

/** Tab -> component and options. Each tab is shown only with its permission. */
const TABS: Record<TabName, { component: React.ComponentType<any>; options: { title: string; headerShown?: boolean; headerLeft?: () => React.ReactNode } }> = {
  Dashboard: { component: GuardedDashboard, options: { title: msg('Dashboard'), headerLeft: HeaderMark } },
  Properties: { component: PropertiesNavigator, options: { headerShown: false, title: msg('Properties') } },
  Reservations: { component: ReservationsNavigator, options: { headerShown: false, title: msg('Reservations') } },
  Guests: { component: GuestsNavigator, options: { headerShown: false, title: msg('Guests') } },
  FrontDesk: { component: FrontDeskNavigator, options: { headerShown: false, title: msg('Front Desk') } },
  Rooms: { component: RoomsNavigator, options: { headerShown: false, title: msg('Rooms') } },
  Housekeeping: { component: HousekeepingNavigator, options: { headerShown: false, title: msg('Housekeeping') } },
  Maintenance: { component: MaintenanceNavigator, options: { headerShown: false, title: msg('Maintenance') } },
  Billing: { component: BillingNavigator, options: { headerShown: false, title: msg('Billing') } },
  POS: { component: POSNavigator, options: { headerShown: false, title: msg('POS') } },
  Reports: { component: GuardedReports, options: { title: msg('Reports') } },
  Payslips: { component: PayslipsNavigator, options: { headerShown: false, title: msg('My Payslips') } },
  Notifications: { component: NotificationsNavigator, options: { headerShown: false, title: msg('Notifications') } },
  Profile: { component: GuardedProfile, options: { title: msg('Profile') } },
};

export default function MainNavigator() {
  const { user } = useAuth();
  // Tabs come only from the user's permissions (re-read on app foreground)
  const tabs = visibleTabs(user);

  const { more } = splitTabs(tabs, useWindowDimensions().width);

  if (tabs.length === 0) return <NoAccess />;

  return (
    <Tab.Navigator
      screenOptions={({ route }) => ({
        tabBarIcon: ({ focused, color, size }) => {
          const icons = TAB_ICONS[route.name as TabName];
          const iconName = icons ? icons[focused ? 0 : 1] : 'menu';
          return <Ionicons name={iconName} size={size} color={color} />;
        },
        tabBarInactiveTintColor: C.muted,
        tabBarLabelPosition: 'below-icon',
      })}
    >
      {tabs.map((name) => (
        <Tab.Screen key={name} name={name} component={TABS[name].component} options={{
          ...TABS[name].options,
          title: t(TABS[name].options.title),
          // Every tab stays registered (screens open each other by tab name); only its button moves to "More"
          ...(more.includes(name) && { tabBarButton: () => null, tabBarItemStyle: { display: 'none' } }),
        }} />
      ))}
      {more.length > 0 && (
        <Tab.Screen name="More" options={({ navigation }) => {
          // Green while one of its sections is open
          const { routes, index } = navigation.getState();
          const inside = more.includes(routes[index].name as TabName);
          return {
            title: t('More'),
            ...(inside && {
              tabBarIcon: ({ size }) => <Ionicons name="menu" size={size} color={C.brand} />,
              tabBarLabelStyle: { color: C.brand },
            }),
          };
        }}>
          {({ navigation }) => (
            <MoreScreen
              items={more.map((name) => ({ name, title: t(TABS[name].options.title), icon: TAB_ICONS[name][1] }))}
              onOpen={(name) => navigation.navigate(name)}
            />
          )}
        </Tab.Screen>
      )}
    </Tab.Navigator>
  );
}
