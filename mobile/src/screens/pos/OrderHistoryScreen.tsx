import React, { useState } from 'react';
import { View, StyleSheet, FlatList } from 'react-native';
import { Card, Text, Chip, Searchbar, FAB } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { posApi } from '../../services/apiServices';
import { useNavigation } from '@react-navigation/native';
import { money } from '../../utils/format';
import { usePermissions } from '../../hooks/usePermissions';
import { StatusBadge } from '../../components/StatusBadge';
import { t, tCode } from '../../i18n';
import { displayDate } from '../../utils/dates';
import { C } from '../../theme';

export default function OrderHistoryScreen() {
  const { canAccessScreen } = usePermissions();
  const navigation = useNavigation();
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');

  const { data, isLoading, isRefetching, error, refetch } = useQuery({
    queryKey: ['posOrders', searchQuery, statusFilter],
    queryFn: async () => {
      const params: any = {};
      if (searchQuery) params.search = searchQuery;
      if (statusFilter !== 'all') params.status = statusFilter;
      const response = await posApi.listOrders(params);
      const body = response.data;
      return Array.isArray(body) ? body : body?.results || [];
    },
  });

  const orders: any[] = data || [];


  const renderOrder = ({ item }: any) => (
    <Card
      style={styles.card}
      onPress={() => (navigation as any).navigate('OrderDetailScreen', { orderId: item.id })}
    >
      <Card.Content>
        <View style={styles.orderHeader}>
          <View style={styles.orderInfo}>
            <Text variant="titleMedium">{item.order_number}</Text>
            <Text variant="bodySmall" style={styles.orderDate}>
              {displayDate(item.created_at, true)}
            </Text>
          </View>
          <StatusBadge code={item.status}>{tCode(item.status)}</StatusBadge>
        </View>

        {!!(item.guest_name || item.room_number) && (
          <Text variant="bodyMedium" style={styles.guestName}>
            {[item.guest_name, item.room_number ? t('Room {number}', { number: item.room_number }) : null]
              .filter(Boolean)
              .join(' - ')}
          </Text>
        )}

        <View style={styles.orderDetails}>
          <Text variant="bodySmall" style={styles.itemCount}>
            {t('{count} items', { count: Number(item.items_count) || 0 })}
          </Text>
          <Text variant="titleMedium" style={styles.totalAmount}>
            {money(item.total)}
          </Text>
        </View>
      </Card.Content>
    </Card>
  );

  if (isLoading) {
    return (
      <View style={styles.loading}>
        <Text>{t('Loading orders...')}</Text>
      </View>
    );
  }

  return (
    <View style={styles.container}>
      <Searchbar
        placeholder={t('Search orders...')}
        onChangeText={setSearchQuery}
        value={searchQuery}
        style={styles.searchbar}
      />

      <View style={styles.filters}>
        <Chip
          selected={statusFilter === 'all'}
          mode={statusFilter === 'all' ? 'flat' : 'outlined'}
          onPress={() => setStatusFilter('all')}
          style={styles.filterChip}
        >
          {t('All')}
        </Chip>
        <Chip
          selected={statusFilter === 'OPEN'}
          mode={statusFilter === 'OPEN' ? 'flat' : 'outlined'}
          onPress={() => setStatusFilter('OPEN')}
          style={styles.filterChip}
        >
          {t('Open')}
        </Chip>
        <Chip
          selected={statusFilter === 'CLOSED'}
          mode={statusFilter === 'CLOSED' ? 'flat' : 'outlined'}
          onPress={() => setStatusFilter('CLOSED')}
          style={styles.filterChip}
        >
          {t('Closed')}
        </Chip>
        <Chip
          selected={statusFilter === 'VOIDED'}
          mode={statusFilter === 'VOIDED' ? 'flat' : 'outlined'}
          onPress={() => setStatusFilter('VOIDED')}
          style={styles.filterChip}
        >
          {t('Voided')}
        </Chip>
      </View>

      <FlatList
        data={orders}
        renderItem={renderOrder}
        keyExtractor={(item, index) => String(item.id ?? index)}
        contentContainerStyle={styles.listContent}
        refreshing={isRefetching}
        onRefresh={refetch}
        ListEmptyComponent={
          <View style={styles.emptyContainer}>
            <Text variant="bodyLarge" style={styles.emptyText}>
              {error ? (error as any)?.message || t('Failed to load orders') : t('No orders found')}
            </Text>
          </View>
        }
      />

      {canAccessScreen('POSScreen') && (
      <FAB
        style={styles.fab}
        icon="plus"
        onPress={() => navigation.navigate('POSScreen' as never)}
        label={t('New Order')}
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
  loading: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
  },
  searchbar: {
    margin: 16,
    marginBottom: 8,
  },
  filters: {
    flexDirection: 'row',
    paddingHorizontal: 16,
    paddingBottom: 8,
    gap: 8,
  },
  filterChip: {
    marginRight: 4,
  },
  listContent: {
    padding: 16,
    paddingTop: 8,
  },
  card: {
    marginBottom: 12,
  },
  orderHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
    marginBottom: 8,
  },
  orderInfo: {
    flex: 1,
  },
  orderDate: {
    color: C.muted,
    marginTop: 4,
  },
  guestName: {
    color: C.sky,
    marginBottom: 8,
  },
  orderDetails: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: 8,
  },
  itemCount: {
    color: C.muted,
  },
  totalAmount: {
    color: C.ok,
    fontWeight: '600',
  },
  emptyContainer: {
    padding: 32,
    alignItems: 'center',
  },
  emptyText: {
    color: C.muted,
  },
  fab: {
    position: 'absolute',
    right: 16,
    bottom: 16,
  },
});
