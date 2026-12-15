import React from 'react';
import { View, StyleSheet, FlatList } from 'react-native';
import { Text, Card } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { frontdeskApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { usePermissions } from '../../hooks/usePermissions';
import { guestName, roomTypeName, roomNumber } from '../../utils/format';
import { StatusBadge } from '../../components/StatusBadge';
import { t, tCode } from '../../i18n';
import { C } from '../../theme';

export default function InHouseScreen({ navigation }: any) {
  // The booking opens only with reservations.view (a custom role may have the front desk lists without it)
  const { canAccessScreen } = usePermissions();
  const openBooking = canAccessScreen('ReservationDetail');
  const { data: inHouseGuests, isLoading, error, refetch } = useQuery({
    queryKey: ['inHouse'],
    queryFn: () => frontdeskApi.inHouse(),
  });

  if (isLoading) return <Loading message={t('Loading in-house guests...')} />;
  if (error) return <ErrorMessage error={error} message={t('Failed to load in-house guests')} onRetry={refetch} />;

  const guestsList = inHouseGuests?.data || [];

  const renderGuest = ({ item }: any) => (
    <Card 
      style={styles.card}
      onPress={openBooking ? () => navigation.navigate('ReservationDetail', { id: item.id }) : undefined}
    >
      <Card.Content>
        <View style={styles.header}>
          <Text variant="titleMedium">{guestName(item)}</Text>
          <StatusBadge code="CHECKED_IN" icon="bed">{t('In-House')}</StatusBadge>
        </View>
        
        <View style={styles.row}>
          <Text variant="bodyMedium">{t('Room: {room}', { room: roomNumber(item) || t('not assigned yet') })}</Text>
          <Text variant="bodyMedium">#{item.confirmation_number}</Text>
        </View>
        
        <View style={styles.row}>
          <Text variant="bodySmall">{t('Check-in: {date}', { date: item.check_in_date })}</Text>
          <Text variant="bodySmall">{t('Check-out: {date}', { date: item.check_out_date })}</Text>
        </View>
        
        <View style={styles.row}>
          <Text variant="bodySmall">{t('Adults: {adults}', { adults: item.adults })}</Text>
          {item.children > 0 && <Text variant="bodySmall">{t('Children: {children}', { children: item.children })}</Text>}
          <Text variant="bodySmall">{t('Nights: {nights}', { nights: item.nights || 0 })}</Text>
        </View>

        {!!roomTypeName(item) && (
          <Text variant="bodySmall" style={styles.roomType}>
            {roomTypeName(item)}
          </Text>
        )}
      </Card.Content>
    </Card>
  );

  return (
    <View style={styles.container}>
      <Card style={styles.summaryCard}>
        <Card.Content>
          <Text variant="headlineSmall">{t('In-House Guests')}</Text>
          <Text variant="titleLarge" style={styles.count}>{guestsList.length}</Text>
          <Text variant="bodyMedium">{t('Currently staying')}</Text>
        </Card.Content>
      </Card>

      <FlatList
        data={guestsList}
        renderItem={renderGuest}
        keyExtractor={(item: any) => String(item.id)}
        ListEmptyComponent={
          <View style={styles.emptyContainer}>
            <Text variant="bodyLarge">{t('No guests in-house')}</Text>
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
    backgroundColor: C.ok,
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
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 4,
  },
  roomType: {
    color: C.muted,
    marginTop: 4,
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 32,
  },
});
