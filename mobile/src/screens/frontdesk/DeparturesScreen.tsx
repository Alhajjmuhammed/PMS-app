import React from 'react';
import { View, StyleSheet, FlatList } from 'react-native';
import { Text, Card } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { frontdeskApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { usePermissions } from '../../hooks/usePermissions';
import { guestName, roomNumber, money } from '../../utils/format';
import { toLocalDateString } from '../../utils/dates';
import { StatusBadge } from '../../components/StatusBadge';
import { t, tCode } from '../../i18n';
import { C } from '../../theme';

export default function DeparturesScreen({ navigation }: any) {
  // The booking opens only with reservations.view (a custom role may have the front desk lists without it)
  const { canAccessScreen } = usePermissions();
  const openBooking = canAccessScreen('ReservationDetail');
  const today = toLocalDateString(); // local day, not UTC
  
  const { data: departures, isLoading, error, refetch } = useQuery({
    queryKey: ['departures', today],
    queryFn: () => frontdeskApi.departures(today),
  });

  if (isLoading) return <Loading message={t('Loading departures...')} />;
  if (error) return <ErrorMessage error={error} message={t('Failed to load departures')} onRetry={refetch} />;

  const departuresList = departures?.data || [];

  const renderDeparture = ({ item }: any) => (
    <Card 
      style={styles.card}
      onPress={openBooking ? () => navigation.navigate('ReservationDetail', { id: item.id }) : undefined}
    >
      <Card.Content>
        <View style={styles.header}>
          <Text variant="titleMedium">{guestName(item)}</Text>
          <StatusBadge code={item.status} icon={item.status === 'CHECKED_OUT' ? 'check' : 'clock'}>{tCode(item.status)}</StatusBadge>
        </View>
        
        <Text variant="bodyMedium" style={styles.confirmationNumber}>
          #{item.confirmation_number}
        </Text>
        
        <View style={styles.row}>
          <Text variant="bodySmall">{t('Check-out: {date}', { date: item.check_out_date })}</Text>
          {!!roomNumber(item) && <Text variant="bodySmall">{t('Room: {room}', { room: roomNumber(item) })}</Text>}
        </View>
        
        {!!item.total_amount && (
          <Text variant="titleSmall" style={styles.amount}>
            {t('Total: {amount}', { amount: money(item.total_amount) })}
          </Text>
        )}
      </Card.Content>
    </Card>
  );

  return (
    <View style={styles.container}>
      <Card style={styles.summaryCard}>
        <Card.Content>
          <Text variant="headlineSmall">{t("Today's Departures")}</Text>
          <Text variant="titleLarge" style={styles.count}>{departuresList.length}</Text>
          <Text variant="bodyMedium">{today}</Text>
        </Card.Content>
      </Card>

      <FlatList
        data={departuresList}
        renderItem={renderDeparture}
        keyExtractor={(item: any) => String(item.id)}
        ListEmptyComponent={
          <View style={styles.emptyContainer}>
            <Text variant="bodyLarge">{t('No departures today')}</Text>
          </View>
        }
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  summaryCard: {
    margin: 16,
    backgroundColor: C.violet,
  },
  count: {
    color: C.white,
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
    color: C.muted,
    marginBottom: 8,
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 8,
  },
  amount: {
    color: C.err,
    fontWeight: 'bold',
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 32,
  },
});
