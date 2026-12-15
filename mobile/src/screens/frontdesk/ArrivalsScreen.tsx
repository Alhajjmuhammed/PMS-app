import React from 'react';
import { View, StyleSheet, ScrollView, FlatList } from 'react-native';
import { Text, Card, Button } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { frontdeskApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { usePermissions } from '../../hooks/usePermissions';
import { guestName, roomTypeName } from '../../utils/format';
import { toLocalDateString } from '../../utils/dates';
import { StatusBadge } from '../../components/StatusBadge';
import { t, tCode } from '../../i18n';
import { C } from '../../theme';

export default function ArrivalsScreen({ navigation }: any) {
  // The booking opens only with reservations.view (a custom role may have the front desk lists without it)
  const { canAccessScreen } = usePermissions();
  const openBooking = canAccessScreen('ReservationDetail');
  const today = toLocalDateString(); // local day, not UTC
  
  const { data: arrivals, isLoading, error, refetch } = useQuery({
    queryKey: ['arrivals', today],
    queryFn: () => frontdeskApi.arrivals(today),
  });

  if (isLoading) return <Loading message={t('Loading arrivals...')} />;
  if (error) return <ErrorMessage error={error} message={t('Failed to load arrivals')} onRetry={refetch} />;

  const arrivalsList = arrivals?.data || [];

  const renderArrival = ({ item }: any) => (
    <Card 
      style={styles.card}
      onPress={openBooking ? () => navigation.navigate('ReservationDetail', { id: item.id }) : undefined}
    >
      <Card.Content>
        <View style={styles.header}>
          <Text variant="titleMedium">{guestName(item)}</Text>
          <StatusBadge code={item.status} icon={item.status === 'CHECKED_IN' ? 'check' : 'clock'}>{tCode(item.status)}</StatusBadge>
        </View>
        
        <Text variant="bodyMedium" style={styles.confirmationNumber}>
          #{item.confirmation_number}
        </Text>
        
        <View style={styles.row}>
          <Text variant="bodySmall">{t('Check-in: {date}', { date: item.check_in_date })}</Text>
          <Text variant="bodySmall">{t('Adults: {adults}', { adults: item.adults })}</Text>
        </View>
        
        {!!roomTypeName(item) && (
          <Text variant="bodySmall" style={styles.roomType}>
            {t('Room Type: {type}', { type: roomTypeName(item) })}
          </Text>
        )}
        
        {!!item.special_requests && (
          <Text variant="bodySmall" style={styles.requests}>
            {t('Requests: {special_requests}', { special_requests: item.special_requests })}
          </Text>
        )}
      </Card.Content>
    </Card>
  );

  return (
    <View style={styles.container}>
      <Card style={styles.summaryCard}>
        <Card.Content>
          <Text variant="headlineSmall">{t("Today's Arrivals")}</Text>
          <Text variant="titleLarge" style={styles.count}>{arrivalsList.length}</Text>
          <Text variant="bodyMedium">{today}</Text>
          <View style={styles.navRow}>
            <Button mode="outlined" compact icon="logout" onPress={() => navigation.navigate('Departures')}>
              {t('Departures')}
            </Button>
            <Button mode="outlined" compact icon="bed" onPress={() => navigation.navigate('InHouse')}>
              {t('In-House')}
            </Button>
          </View>
        </Card.Content>
      </Card>

      <FlatList
        data={arrivalsList}
        renderItem={renderArrival}
        keyExtractor={(item: any) => String(item.id)}
        ListEmptyComponent={
          <View style={styles.emptyContainer}>
            <Text variant="bodyLarge">{t('No arrivals today')}</Text>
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
    backgroundColor: C.page,
  },
  summaryCard: {
    margin: 16,
    backgroundColor: C.brand,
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
  roomType: {
    color: C.muted,
    marginBottom: 4,
  },
  requests: {
    color: C.warn,
    fontStyle: 'italic',
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 32,
  },
});
