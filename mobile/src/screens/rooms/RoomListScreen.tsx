import React, { useState } from 'react';
import { View, StyleSheet, FlatList, RefreshControl } from 'react-native';
import { Text, Card, Searchbar, SegmentedButtons } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { roomsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { t, tCode } from '../../i18n';
import { StatusBadge } from '../../components/StatusBadge';
import { C } from '../../theme';

export default function RoomListScreen({ navigation }: any) {
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [refreshing, setRefreshing] = useState(false);

  const { data: rooms, isLoading, error, refetch } = useQuery({
    queryKey: ['rooms', {}],
    queryFn: () => roomsApi.list({}),
  });

  const onRefresh = async () => {
    setRefreshing(true);
    await refetch();
    setRefreshing(false);
  };

  const isOccupied = (room: any) =>
    room.fo_status === 'OCCUPIED' || room.status === 'OC' || room.status === 'OD';

  const allRooms: any[] = Array.isArray(rooms?.data) ? rooms.data : [];
  const term = searchQuery.toLowerCase();
  const filteredRooms = allRooms.filter((room: any) => {
    if (statusFilter === 'available' && (room.status !== 'VC' || isOccupied(room))) return false;
    if (statusFilter === 'occupied' && !isOccupied(room)) return false;
    return (
      String(room.room_number ?? '').toLowerCase().includes(term) ||
      String(room.room_type_name ?? '').toLowerCase().includes(term)
    );
  });

  const STATUS_LABELS: Record<string, string> = {
    VC: t('Vacant Clean'),
    VD: t('Vacant Dirty'),
    OC: t('Occupied Clean'),
    OD: t('Occupied Dirty'),
    OOO: t('Out of Order'),
    OOS: t('Out of Service'),
  };

  if (isLoading) return <Loading message={t('Loading rooms...')} />;
  if (error) return <ErrorMessage error={error} message={t('Failed to load rooms')} onRetry={refetch} />;

  const renderRoom = ({ item }: any) => (
    <Card 
      style={styles.card}
      onPress={() => navigation.navigate('RoomDetail', { id: item.id })}
    >
      <Card.Content>
        <View style={styles.header}>
          <Text variant="titleLarge">{item.room_number}</Text>
          <StatusBadge code={item.status}>
            {STATUS_LABELS[item.status] || item.status || ''}
          </StatusBadge>
        </View>
        
        <Text variant="titleMedium" style={styles.roomType}>
          {item.room_type_name || t('Standard Room')}
        </Text>
        
        <View style={styles.detailRow}>
          <Text variant="bodySmall">{t('Floor: {floor_name}', { floor_name: item.floor_name || '—' })}</Text>
          <Text variant="bodySmall">{t('Max: {max_occupancy} guests', { max_occupancy: Number(item.room_type_detail?.max_occupancy ?? 0) })}</Text>
        </View>

        {!!item.fo_status && (
          <StatusBadge tone="neutral">
            {t('FO: {fo_status}', { fo_status: tCode(item.fo_status) })}
          </StatusBadge>
        )}
      </Card.Content>
    </Card>
  );

  return (
    <View style={styles.container}>
      <Searchbar
        placeholder={t('Search rooms...')}
        onChangeText={setSearchQuery}
        value={searchQuery}
        style={styles.searchbar}
      />

      <SegmentedButtons
        value={statusFilter}
        onValueChange={setStatusFilter}
        buttons={[
          { value: 'all', label: t('All') },
          { value: 'available', label: t('Available') },
          { value: 'occupied', label: t('Occupied') },
        ].map((b) => ({ ...b, labelStyle: styles.segmentLabel }))}
        style={styles.segmented}
      />

      <FlatList
        data={filteredRooms}
        renderItem={renderRoom}
        keyExtractor={(item) => String(item.id)}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
        numColumns={2}
        columnWrapperStyle={styles.row}
        ListEmptyComponent={
          <View style={styles.emptyContainer}>
            <Text variant="bodyLarge">{t('No rooms found')}</Text>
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
  searchbar: {
    margin: 16,
    marginBottom: 8,
  },
  segmented: {
    marginHorizontal: 16,
    marginBottom: 16,
  },
  row: {
    justifyContent: 'space-between',
    paddingHorizontal: 16,
  },
  card: {
    flex: 1,
    marginBottom: 12,
    marginHorizontal: 4,
  },
  header: {
    gap: 4,
    marginBottom: 8,
  },
  roomType: {
    color: C.muted,
    marginBottom: 8,
  },
  detailRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    columnGap: 12,
    marginBottom: 8,
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 32,
  },
  // room for the longer Swahili words on a narrow phone
  segmentLabel: {
    fontSize: 13,
    marginHorizontal: -8,
  },
});
