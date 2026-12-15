import React from 'react';
import { View, StyleSheet, ScrollView, FlatList, RefreshControl } from 'react-native';
import { Text, Card, Chip, Button } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { frontdeskApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { usePermissions } from '../../hooks/usePermissions';
import { guestName, roomTypeName } from '../../utils/format';
import { toLocalDateString } from '../../utils/dates';

export default function ArrivalsScreen({ navigation }: any) {
  // The booking opens only with reservations.view (a custom role may have the front desk lists without it)
  const { canAccessScreen } = usePermissions();
  const openBooking = canAccessScreen('ReservationDetail');
  const today = toLocalDateString(); // local day, not UTC
  
  const { data: arrivals, isLoading, error, refetch } = useQuery({
    queryKey: ['arrivals', today],
    queryFn: () => frontdeskApi.arrivals(today),
  });

  const { refreshing, onRefresh } = useAutoRefresh([refetch]);

  if (isLoading) return <Loading message="Loading arrivals..." />;
  if (error && !arrivals) return <ErrorMessage error={error} message="Failed to load arrivals" onRetry={refetch} />;

  const arrivalsList = arrivals?.data || [];

  const renderArrival = ({ item }: any) => (
    <Card 
      style={styles.card}
      onPress={openBooking ? () => navigation.navigate('ReservationDetail', { id: item.id }) : undefined}
    >
      <Card.Content>
        <View style={styles.header}>
          <Text variant="titleMedium">{guestName(item)}</Text>
          <Chip 
            icon={item.status === 'CHECKED_IN' ? 'check' : 'clock'}
            style={{ backgroundColor: item.status === 'CHECKED_IN' ? '#4caf50' : '#ff9800' }}
            textStyle={{ color: 'white' }}
          >
            {item.status}
          </Chip>
        </View>
        
        <Text variant="bodyMedium" style={styles.confirmationNumber}>
          #{item.confirmation_number}
        </Text>
        
        <View style={styles.row}>
          <Text variant="bodySmall">Check-in: {item.check_in_date}</Text>
          <Text variant="bodySmall">Adults: {item.adults}</Text>
        </View>
        
        {!!roomTypeName(item) && (
          <Text variant="bodySmall" style={styles.roomType}>
            Room Type: {roomTypeName(item)}
          </Text>
        )}
        
        {!!item.special_requests && (
          <Text variant="bodySmall" style={styles.requests}>
            Requests: {item.special_requests}
          </Text>
        )}
      </Card.Content>
    </Card>
  );

  return (
    <View style={styles.container}>
      <Card style={styles.summaryCard}>
        <Card.Content>
          <Text variant="headlineSmall">Today's Arrivals</Text>
          <Text variant="titleLarge" style={styles.count}>{arrivalsList.length}</Text>
          <Text variant="bodyMedium">{today}</Text>
          <View style={styles.navRow}>
            <Button mode="outlined" compact icon="logout" onPress={() => navigation.navigate('Departures')}>
              Departures
            </Button>
            <Button mode="outlined" compact icon="bed" onPress={() => navigation.navigate('InHouse')}>
              In-House
            </Button>
          </View>
        </Card.Content>
      </Card>

      <FlatList
        data={arrivalsList}
        renderItem={renderArrival}
        keyExtractor={(item: any) => String(item.id)}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
        ListEmptyComponent={
          <View style={styles.emptyContainer}>
            <Text variant="bodyLarge">No arrivals today</Text>
          </View>
        }
      />
    </View>
  );
}

const styles = StyleSheet.create({
  navRow: {
    flexDirection: 'row',
    gap: 8,
    marginTop: 12,
  },
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  summaryCard: {
    margin: 16,
    backgroundColor: '#1a73e8',
  },
  count: {
    color: 'white',
    fontWeight: 'bold',
    marginVertical: 8,
  },
  card: {
    marginHorizontal: 16,
    marginBottom: 12,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  confirmationNumber: {
    color: '#666',
    marginBottom: 8,
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 8,
  },
  roomType: {
    color: '#666',
    marginBottom: 4,
  },
  requests: {
    color: '#ff9800',
    fontStyle: 'italic',
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 32,
  },
});
