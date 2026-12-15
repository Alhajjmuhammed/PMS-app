import React from 'react';
import { View, StyleSheet, FlatList, RefreshControl } from 'react-native';
import { Text, Card } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { frontdeskApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { usePermissions } from '../../hooks/usePermissions';
import { guestName, roomTypeName, roomNumber } from '../../utils/format';
import { StatusBadge } from '../../components/StatusBadge';
import { t, tCode } from '../../i18n';
import { displayDate } from '../../utils/dates';
import { SummaryBand } from '../../components/SummaryBand';
import { C } from '../../theme';

export default function InHouseScreen({ navigation }: any) {
  // The booking opens only with reservations.view (a custom role may have the front desk lists without it)
  const { canAccessScreen } = usePermissions();
  const openBooking = canAccessScreen('ReservationDetail');
  const { data: inHouseGuests, isLoading, error, refetch } = useQuery({
    queryKey: ['inHouse'],
    queryFn: () => frontdeskApi.inHouse(),
  });

  const { refreshing, onRefresh } = useAutoRefresh([refetch]);

  if (isLoading) return <Loading message={t('Loading in-house guests...')} />;
  if (error && !inHouseGuests) return <ErrorMessage error={error} message={t('Failed to load in-house guests')} onRetry={refetch} />;

  const guestsList = inHouseGuests?.data || [];

  const renderGuest = ({ item }: any) => (
    <Card 
      style={styles.card}
      onPress={openBooking ? () => navigation.navigate('ReservationDetail', { id: item.id }) : undefined}
    >
      <Card.Content>
        <View style={styles.header}>
          <Text variant="titleMedium" style={styles.name}>{guestName(item)}</Text>
          <StatusBadge code="CHECKED_IN" icon="bed">{tCode('CHECKED_IN')}</StatusBadge>
        </View>
        
        <View style={styles.row}>
          <Text variant="bodyMedium">{t('Room: {room}', { room: roomNumber(item) || t('not assigned yet') })}</Text>
          <Text variant="bodyMedium">#{item.confirmation_number}</Text>
        </View>
        
        <View style={styles.row}>
          <Text variant="bodySmall">{t('Check-in: {date}', { date: displayDate(item.check_in_date) })}</Text>
          <Text variant="bodySmall">{t('Check-out: {date}', { date: displayDate(item.check_out_date) })}</Text>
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
      <SummaryBand title={t('In-House Guests')} count={guestsList.length} note={t('Currently staying')} />

      <FlatList
        data={guestsList}
        renderItem={renderGuest}
        keyExtractor={(item: any) => String(item.id)}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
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
  name: {
    flex: 1,
  },
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  card: {
    marginHorizontal: 16,
    marginBottom: 12,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: 8,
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
