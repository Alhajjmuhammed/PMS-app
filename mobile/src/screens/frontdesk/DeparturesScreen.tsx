import React from 'react';
import { View, StyleSheet, FlatList, RefreshControl } from 'react-native';
import { Text, Card, Chip } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { frontdeskApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { usePermissions } from '../../hooks/usePermissions';
import { guestName, roomNumber, money } from '../../utils/format';
import { toLocalDateString } from '../../utils/dates';

export default function DeparturesScreen({ navigation }: any) {
  // The booking opens only with reservations.view (a custom role may have the front desk lists without it)
  const { canAccessScreen } = usePermissions();
  const openBooking = canAccessScreen('ReservationDetail');
  const today = toLocalDateString(); // local day, not UTC
  
  const { data: departures, isLoading, error, refetch } = useQuery({
    queryKey: ['departures', today],
    queryFn: () => frontdeskApi.departures(today),
  });

  const { refreshing, onRefresh } = useAutoRefresh([refetch]);

  if (isLoading) return <Loading message="Loading departures..." />;
  if (error && !departures) return <ErrorMessage error={error} message="Failed to load departures" onRetry={refetch} />;

  const departuresList = departures?.data || [];

  const renderDeparture = ({ item }: any) => (
    <Card 
      style={styles.card}
      onPress={openBooking ? () => navigation.navigate('ReservationDetail', { id: item.id }) : undefined}
    >
      <Card.Content>
        <View style={styles.header}>
          <Text variant="titleMedium">{guestName(item)}</Text>
          <Chip 
            icon={item.status === 'CHECKED_OUT' ? 'check' : 'clock'}
            style={{ backgroundColor: item.status === 'CHECKED_OUT' ? '#9e9e9e' : '#4caf50' }}
            textStyle={{ color: 'white' }}
          >
            {item.status}
          </Chip>
        </View>
        
        <Text variant="bodyMedium" style={styles.confirmationNumber}>
          #{item.confirmation_number}
        </Text>
        
        <View style={styles.row}>
          <Text variant="bodySmall">Check-out: {item.check_out_date}</Text>
          {!!roomNumber(item) && <Text variant="bodySmall">Room: {roomNumber(item)}</Text>}
        </View>
        
        {!!item.total_amount && (
          <Text variant="titleSmall" style={styles.amount}>
            Total: ${money(item.total_amount)}
          </Text>
        )}
      </Card.Content>
    </Card>
  );

  return (
    <View style={styles.container}>
      <Card style={styles.summaryCard}>
        <Card.Content>
          <Text variant="headlineSmall">Today's Departures</Text>
          <Text variant="titleLarge" style={styles.count}>{departuresList.length}</Text>
          <Text variant="bodyMedium">{today}</Text>
        </Card.Content>
      </Card>

      <FlatList
        data={departuresList}
        renderItem={renderDeparture}
        keyExtractor={(item: any) => String(item.id)}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
        ListEmptyComponent={
          <View style={styles.emptyContainer}>
            <Text variant="bodyLarge">No departures today</Text>
          </View>
        }
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  summaryCard: {
    margin: 16,
    backgroundColor: '#9c27b0',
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
  amount: {
    color: '#f44336',
    fontWeight: 'bold',
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 32,
  },
});
