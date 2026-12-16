import React, { useState } from 'react';
import { View, StyleSheet, RefreshControl, FlatList } from 'react-native';
import { Text, Card, Searchbar, FAB, Button } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { reservationsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { guestName, money } from '../../utils/format';
import { usePermissions } from '../../hooks/usePermissions';
import { StatusBadge } from '../../components/StatusBadge';
import { t, tCode } from '../../i18n';
import { FilterChips } from '../../components/FilterChips';
import { displayDate } from '../../utils/dates';
import { C } from '../../theme';

export default function ReservationListScreen({ navigation }: any) {
  const { can, canAccessScreen } = usePermissions();
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');

  const { data: reservations, isLoading, error, refetch } = useQuery({
    queryKey: ['reservations', statusFilter !== 'all' ? { status: statusFilter } : {}],
    queryFn: () => reservationsApi.list(statusFilter !== 'all' ? { status: statusFilter } : {}),
  });

  // (a long list: asked for less often than the others)
  const { refreshing, onRefresh } = useAutoRefresh([refetch], { interval: 3 * 60 * 1000 });

  const filteredReservations = reservations?.data?.filter((res: any) =>
    guestName(res).toLowerCase().includes(searchQuery.toLowerCase()) ||
    res.confirmation_number?.toLowerCase().includes(searchQuery.toLowerCase()) ||
    res.booking?.code.toLowerCase().includes(searchQuery.trim().toLowerCase())
  ) || [];


  if (isLoading) return <Loading message={t('Loading reservations...')} />;
  if (error && !reservations) return <ErrorMessage error={error} message={t('Failed to load reservations')} onRetry={refetch} />;

  const renderReservation = ({ item }: any) => (
    <Card 
      style={styles.card} 
      onPress={() => navigation.navigate('ReservationDetail', { id: item.id })}
    >
      <Card.Content>
        <View style={styles.cardHeader}>
          <Text variant="titleMedium">{guestName(item)}</Text>
          <StatusBadge code={item.status}>{tCode(item.status)}</StatusBadge>
        </View>
        
        <Text variant="bodyMedium" style={styles.confirmationNumber}>
          #{item.confirmation_number}
        </Text>
        {!!item.booking && (
          <Text variant="bodySmall" style={styles.booking}>
            {t('Booking {code}, {count} rooms', { code: item.booking.code, count: item.booking.rooms })}
          </Text>
        )}
        
        <View style={styles.dateRow}>
          <Text variant="bodySmall" style={styles.dateText}>
            {t('Check-in: {date}', { date: displayDate(item.check_in_date) })}
          </Text>
          <Text variant="bodySmall" style={styles.dateText}>
            {t('Check-out: {date}', { date: displayDate(item.check_out_date) })}
          </Text>
        </View>
        
        <View style={styles.detailRow}>
          <Text variant="bodySmall">{t('Adults: {adults}', { adults: item.adults })}</Text>
          {item.children > 0 && <Text variant="bodySmall">{t('Children: {children}', { children: item.children })}</Text>}
          <Text variant="bodySmall">{t('Nights: {nights}', { nights: item.nights || 0 })}</Text>
        </View>

        {!!item.total_amount && (
          <Text variant="titleSmall" style={styles.amount}>
            {money(item.total_amount)}
          </Text>
        )}
      </Card.Content>
    </Card>
  );

  return (
    <View style={styles.container}>
      <Searchbar
        searchAccessibilityLabel={t('Search')}
        clearAccessibilityLabel={t('Clear')}
        placeholder={t('Search by name or confirmation...')}
        onChangeText={setSearchQuery}
        value={searchQuery}
        style={styles.searchbar}
      />

      <FilterChips
        value={statusFilter}
        onChange={setStatusFilter}
        options={[
          { value: 'all', label: t('All') },
          { value: 'CONFIRMED', label: t('Confirmed') },
          { value: 'CHECKED_IN', label: t('In-House') },
        ]}
      />

      <FlatList
        data={filteredReservations}
        renderItem={renderReservation}
        keyExtractor={(item: any) => String(item.id)}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
        ListEmptyComponent={
          <View style={styles.emptyContainer}>
            <Text variant="bodyLarge">{t('No reservations found')}</Text>
          </View>
        }
      />

      {canAccessScreen('CreateReservation') && (
      <FAB
        icon="plus"
        style={styles.fab}
        onPress={() => navigation.navigate('CreateReservation')}
      />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  searchbar: {
    margin: 16,
    marginBottom: 8,
  },
  card: {
    marginHorizontal: 16,
    marginBottom: 12,
  },
  cardHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  confirmationNumber: {
    color: C.muted,
    marginBottom: 8,
  },
  booking: {
    color: C.brand,
    marginBottom: 8,
  },
  dateRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 8,
  },
  dateText: {
    color: C.muted,
  },
  detailRow: {
    flexDirection: 'row',
    gap: 16,
    marginBottom: 8,
  },
  amount: {
    color: C.ok,
    fontWeight: 'bold',
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 32,
  },
  fab: {
    position: 'absolute',
    margin: 16,
    right: 0,
    bottom: 0,
    backgroundColor: C.brand,
  },
});
