import React from 'react';
import { View, StyleSheet, ScrollView, RefreshControl } from 'react-native';
import { Card, Text, Title, Paragraph, Chip, Divider } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { reportsApi, housekeepingApi, maintenanceApi, frontdeskApi } from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { isAdminOrManager, type User } from '../../utils/permissions';

export default function DashboardScreen() {
  const { user } = useAuth();

  // Reports are Admin/Manager only on the backend; front desk uses its own summary
  const useReports = isAdminOrManager(user as User);
  const { data: stats, isLoading, refetch } = useQuery({
    queryKey: ['dashboardStats', useReports],
    queryFn: async () => {
      if (useReports) return reportsApi.getDashboardStats();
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

  const { data: myTasks } = useQuery({
    queryKey: ['myHousekeepingTasks'],
    queryFn: () => housekeepingApi.getMyTasks(),
    enabled: user?.role === 'HOUSEKEEPING',
  });

  const { data: myRequests } = useQuery({
    queryKey: ['myMaintenanceRequests'],
    queryFn: () => maintenanceApi.getMyRequests(),
    enabled: user?.role === 'MAINTENANCE',
  });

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
        <RefreshControl refreshing={isLoading} onRefresh={refetch} />
      }
    >
      <View style={styles.header}>
        <Text variant="headlineSmall" accessible={true} accessibilityLabel={`Welcome, ${user?.first_name || ''}`}>
          Welcome, {user?.first_name || ''}!
        </Text>
        <Chip 
          icon="office-building"
          accessible={true}
          accessibilityLabel={`Current property: ${user?.assigned_property?.name || 'All Properties'}`}
        >
          {user?.assigned_property?.name || 'All Properties'}
        </Chip>
      </View>

      {/* Stats Cards */}
      <View style={styles.statsRow}>
        <Card style={styles.statCard} accessible={true} accessibilityLabel={`Occupancy rate: ${occupancy} percent`}>
          <Card.Content>
            <Title style={styles.statNumber}>
              {occupancy}%
            </Title>
            <Paragraph>Occupancy</Paragraph>
          </Card.Content>
        </Card>

        <Card style={styles.statCard} accessible={true} accessibilityLabel={`Occupied rooms: ${occupied}`}>
          <Card.Content>
            <Title style={styles.statNumber}>
              {occupied}
            </Title>
            <Paragraph>Occupied</Paragraph>
          </Card.Content>
        </Card>
      </View>

      <View style={styles.statsRow}>
        <Card style={styles.statCard} accessible={true} accessibilityLabel={`Today's arrivals: ${arrivals}`}>
          <Card.Content>
            <Title style={styles.statNumber}>
              {arrivals}
            </Title>
            <Paragraph>Arrivals</Paragraph>
          </Card.Content>
        </Card>

        <Card style={styles.statCard} accessible={true} accessibilityLabel={`Today's departures: ${departures}`}>
          <Card.Content>
            <Title style={styles.statNumber}>
              {departures}
            </Title>
            <Paragraph>Departures</Paragraph>
          </Card.Content>
        </Card>
      </View>

      <Divider style={styles.divider} />

      {/* Role-specific content */}
      {user?.role === 'HOUSEKEEPING' && !!myTasks && (
        <Card style={styles.card}>
          <Card.Title title="My Housekeeping Tasks" />
          <Card.Content>
            {taskList.length === 0 ? (
              <Text>No pending tasks</Text>
            ) : (
              taskList.slice(0, 5).map((task: any) => (
                <View key={task.id} style={styles.taskItem}>
                  <Text variant="bodyLarge">Room {task.room_number}</Text>
                  <Chip compact>
                    {task.status}
                  </Chip>
                </View>
              ))
            )}
          </Card.Content>
        </Card>
      )}

      {user?.role === 'MAINTENANCE' && !!myRequests && (
        <Card style={styles.card}>
          <Card.Title title="My Maintenance Requests" />
          <Card.Content>
            {requestList.length === 0 ? (
              <Text>No pending requests</Text>
            ) : (
              requestList.slice(0, 5).map((request: any) => (
                <View key={request.id} style={styles.taskItem}>
                  <View>
                    <Text variant="bodyLarge">{request.title || ''}</Text>
                    <Text variant="bodySmall">{request.room_number ? `Room ${request.room_number}` : request.location || ''}</Text>
                  </View>
                  <Chip compact mode={request.priority === 'HIGH' || request.priority === 'EMERGENCY' ? 'flat' : 'outlined'}>
                    {request.priority}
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
