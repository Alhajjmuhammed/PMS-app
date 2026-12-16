import React, { useState } from 'react';
import { View, StyleSheet, FlatList, RefreshControl } from 'react-native';
import { Text, Card, Searchbar, FAB } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { guestsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { usePermissions } from '../../hooks/usePermissions';
import { money } from '../../utils/format';
import { t } from '../../i18n';
import { StatusBadge } from '../../components/StatusBadge';
import { C } from '../../theme';

export default function GuestListScreen({ navigation }: any) {
  const { canAccessScreen } = usePermissions();
  const [searchQuery, setSearchQuery] = useState('');
  const [refreshing, setRefreshing] = useState(false);

  const { data: guests, isLoading, error, refetch } = useQuery({
    queryKey: ['guests'],
    queryFn: () => guestsApi.list(),
  });

  const onRefresh = async () => {
    setRefreshing(true);
    await refetch();
    setRefreshing(false);
  };

  const term = searchQuery.toLowerCase();
  const allGuests: any[] = Array.isArray(guests?.data) ? guests.data : [];
  const filteredGuests = allGuests.filter((guest: any) =>
    `${guest.first_name ?? ''} ${guest.last_name ?? ''}`.toLowerCase().includes(term.trim()) ||
    String(guest.email ?? '').toLowerCase().includes(term) ||
    String(guest.phone ?? '').includes(searchQuery)
  );

  if (isLoading) return <Loading message={t('Loading guests...')} />;
  if (error) return <ErrorMessage error={error} message={t('Failed to load guests')} onRetry={refetch} />;

  const renderGuest = ({ item }: any) => (
    <Card 
      style={styles.card} 
      onPress={() => navigation.navigate('GuestDetail', { id: item.id })}
    >
      <Card.Content>
        <View style={styles.cardHeader}>
          <Text variant="titleMedium">{item.full_name || `${item.first_name || ''} ${item.last_name || ''}`}</Text>
          {Number(item.vip_level) > 0 && (
            <StatusBadge tone="warn" icon="star">{t('VIP')}</StatusBadge>
          )}
        </View>
        
        <Text variant="bodyMedium" style={styles.email}>{item.email || ''}</Text>
        {!!item.phone && <Text variant="bodySmall" style={styles.phone}>{item.phone}</Text>}
        
        <View style={styles.statsRow}>
          <View style={styles.stat}>
            <Text variant="labelSmall">{t('Total Stays')}</Text>
            <Text variant="titleMedium">{Number(item.total_stays ?? 0)}</Text>
          </View>
          {Number(item.total_revenue) > 0 && (
            <View style={styles.stat}>
              <Text variant="labelSmall">{t('Total Revenue')}</Text>
              <Text variant="titleMedium" style={styles.revenue}>
                {money(item.total_revenue)}
              </Text>
            </View>
          )}
        </View>
      </Card.Content>
    </Card>
  );

  return (
    <View style={styles.container}>
      <Searchbar
        searchAccessibilityLabel={t('Search')}
        clearAccessibilityLabel={t('Clear')}
        placeholder={t('Search guests...')}
        onChangeText={setSearchQuery}
        value={searchQuery}
        style={styles.searchbar}
      />

      <FlatList
        data={filteredGuests}
        renderItem={renderGuest}
        keyExtractor={(item) => String(item.id)}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
        ListEmptyComponent={
          <View style={styles.emptyContainer}>
            <Text variant="bodyLarge">{t('No guests found')}</Text>
          </View>
        }
      />

      {canAccessScreen('CreateGuest') && (
      <FAB
        icon="plus"
        style={styles.fab}
        onPress={() => navigation.navigate('CreateGuest')}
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
  email: {
    color: C.muted,
    marginBottom: 4,
  },
  phone: {
    color: C.muted,
    marginBottom: 12,
  },
  statsRow: {
    flexDirection: 'row',
    gap: 24,
  },
  stat: {
    flex: 1,
  },
  revenue: {
    color: C.ok,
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
  },
});
