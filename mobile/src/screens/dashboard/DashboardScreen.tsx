import React from 'react';
import { View, StyleSheet, ScrollView, RefreshControl } from 'react-native';
import { Card, Text, Title, Paragraph, Chip, Divider, Button } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { reportsApi, housekeepingApi, maintenanceApi, frontdeskApi, isForbidden } from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { usePermissions } from '../../hooks/usePermissions';
import { dashboardSource } from '../../utils/dashboard';
import { needsPropertyChoice } from '../../utils/permissions';
import { t, tCode } from '../../i18n';

export default function DashboardScreen({ navigation }: any) {
  const { user } = useAuth();
  const { canDo, canAccessScreen, isSystemAdmin } = usePermissions();

  // Only endpoints the user may call: the reports dashboard (reports.view), else
  // the front desk summary (frontdesk.view), else no figures at all.
  const source = dashboardSource(user);
  const { data: stats, error: statsError, refetch } = useQuery({
    queryKey: ['dashboardStats', source],
    enabled: source !== null,
    queryFn: async () => {
      if (source === 'reports') return reportsApi.getDashboardStats();
      const resp = await frontdeskApi.getDashboard();
      const d = resp.data || {};
      const rooms = d.rooms || {};
      const total = Number(rooms.total ?? 0);
      const occupied = Number(rooms.occupied_clean ?? 0) + Number(rooms.occupied_dirty ?? 0);
      return {
        ...resp,
        data: {
          occupied,
          arrivals: d.arrivals,
          departures: d.departures,
          occupancy_percent: total ? (occupied / total) * 100 : 0,
        },
      };
    },
  });

  // System admin without a chosen property: no hotel data until he picks one.
  const noProperty = needsPropertyChoice(user, 'HotelData');
  const showMyTasks = canDo('dashboard.myTasks') && !noProperty;
  const { data: myTasks, refetch: refetchTasks } = useQuery({
    queryKey: ['myHousekeepingTasks'],
    queryFn: () => housekeepingApi.getMyTasks(),
    enabled: showMyTasks,
  });

  const showMyRequests = canDo('dashboard.myRequests') && !noProperty;
  const { data: myRequests, refetch: refetchRequests } = useQuery({
    queryKey: ['myMaintenanceRequests'],
    queryFn: () => maintenanceApi.getMyRequests(),
    enabled: showMyRequests,
  });

  const { refreshing, onRefresh } = useAutoRefresh(
    [source !== null && refetch, showMyTasks && refetchTasks, showMyRequests && refetchRequests], { interval: 2 * 60 * 1000 });

  const propertyName = user?.acting_property?.name || user?.assigned_property?.name
    || (isSystemAdmin ? t('No property chosen') : '');
  const dashboardData = stats?.data;
  const occupancy = Number(dashboardData?.occupancy_percent ?? 0).toFixed(1);
  const occupied = Number(dashboardData?.rooms_sold ?? dashboardData?.occupied ?? 0);
  const arrivals = Number(dashboardData?.arrivals ?? 0);
  const departures = Number(dashboardData?.departures ?? 0);
  const taskList: any[] = Array.isArray(myTasks?.data) ? myTasks.data : [];
  const requestList: any[] = Array.isArray(myRequests?.data) ? myRequests.data : [];

  return (
    <ScrollView
      style={styles.container}
      refreshControl={
        <RefreshControl refreshing={refreshing} onRefresh={onRefresh} />
      }
    >
      <View style={styles.header}>
        <Text variant="headlineSmall" accessible={true} accessibilityLabel={t('Welcome, {first_name}', { first_name: user?.first_name || '' })}>
          {t('Welcome, {first_name}!', { first_name: user?.first_name || '' })}
        </Text>
        {!!propertyName && (
          <Chip
            icon="office-building"
            accessible={true}
            accessibilityLabel={t('Current property: {propertyName}', { propertyName })}
          >
            {propertyName}
          </Chip>
        )}
      </View>

      {noProperty && (
        <Card style={styles.card}>
          <Card.Title title={t('Choose a property')} />
          <Card.Content>
            <Text>
              {t('Reservations, rooms, guests and the other hotel screens open once you choose the property you work on. You can change it at any time under Properties.')}
            </Text>
          </Card.Content>
          {canAccessScreen('PropertyList') && (
            <Card.Actions>
              <Button onPress={() => navigation?.navigate('Properties', { screen: 'PropertyList' })}>
                {t('Choose property')}
              </Button>
            </Card.Actions>
          )}
        </Card>
      )}

      {source !== null && !!statsError && !stats && (
        <Card style={styles.card}>
          <Card.Title title={isForbidden(statsError) ? t('No access to the figures') : t('Figures not loaded')} />
          <Card.Content>
            <Text>{(statsError as any)?.message || t('Pull down to try again.')}</Text>
          </Card.Content>
        </Card>
      )}

      {source !== null && (!statsError || !!stats) && (<>
      {/* Stats Cards */}
      <View style={styles.statsRow}>
        <Card style={styles.statCard} accessible={true} accessibilityLabel={t('Occupancy rate: {occupancy} percent', { occupancy })}>
          <Card.Content>
            <Title style={styles.statNumber}>
              {occupancy}%
            </Title>
            <Paragraph>{t('Occupancy')}</Paragraph>
          </Card.Content>
        </Card>

        <Card style={styles.statCard} accessible={true} accessibilityLabel={t('Occupied rooms: {occupied}', { occupied })}>
          <Card.Content>
            <Title style={styles.statNumber}>
              {occupied}
            </Title>
            <Paragraph>{t('Occupied')}</Paragraph>
          </Card.Content>
        </Card>
      </View>

      <View style={styles.statsRow}>
        <Card style={styles.statCard} accessible={true} accessibilityLabel={t('Today\'s arrivals: {arrivals}', { arrivals })}>
          <Card.Content>
            <Title style={styles.statNumber}>
              {arrivals}
            </Title>
            <Paragraph>{t('Arrivals')}</Paragraph>
          </Card.Content>
        </Card>

        <Card style={styles.statCard} accessible={true} accessibilityLabel={t('Today\'s departures: {departures}', { departures })}>
          <Card.Content>
            <Title style={styles.statNumber}>
              {departures}
            </Title>
            <Paragraph>{t('Departures')}</Paragraph>
          </Card.Content>
        </Card>
      </View>

      <Divider style={styles.divider} />
      </>)}

      {/* What the user works on */}
      {showMyTasks && !!myTasks && (
        <Card style={styles.card}>
          <Card.Title title={t('My Housekeeping Tasks')} />
          <Card.Content>
            {taskList.length === 0 ? (
              <Text>{t('No pending tasks')}</Text>
            ) : (
              taskList.slice(0, 5).map((task: any) => (
                <View key={task.id} style={styles.taskItem}>
                  <Text variant="bodyLarge">{t('Room {room_number}', { room_number: task.room_number })}</Text>
                  <Chip compact>
                    {tCode(task.status)}
                  </Chip>
                </View>
              ))
            )}
          </Card.Content>
        </Card>
      )}

      {showMyRequests && !!myRequests && (
        <Card style={styles.card}>
          <Card.Title title={t('My Maintenance Requests')} />
          <Card.Content>
            {requestList.length === 0 ? (
              <Text>{t('No pending requests')}</Text>
            ) : (
              requestList.slice(0, 5).map((request: any) => (
                <View key={request.id} style={styles.taskItem}>
                  <View>
                    <Text variant="bodyLarge">{request.title || ''}</Text>
                    <Text variant="bodySmall">{request.room_number ? t('Room {room_number}', { room_number: request.room_number }) : request.location || ''}</Text>
                  </View>
                  <Chip compact mode={request.priority === 'HIGH' || request.priority === 'EMERGENCY' ? 'flat' : 'outlined'}>
                    {tCode(request.priority)}
                  </Chip>
                </View>
              ))
            )}
          </Card.Content>
        </Card>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    padding: 16,
    backgroundColor: '#fff',
  },
  statsRow: {
    flexDirection: 'row',
    paddingHorizontal: 8,
    marginTop: 8,
  },
  statCard: {
    flex: 1,
    margin: 8,
  },
  statNumber: {
    fontSize: 28,
    fontWeight: 'bold',
    color: '#1a73e8',
  },
  divider: {
    marginVertical: 16,
  },
  card: {
    margin: 16,
    marginTop: 0,
  },
  taskItem: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderBottomColor: '#eee',
  },
});
