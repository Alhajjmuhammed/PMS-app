import React, { useState } from 'react';
import { View, StyleSheet, FlatList, RefreshControl } from 'react-native';
import { Text, Card, Searchbar, Chip, SegmentedButtons } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { roomsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';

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
    VC: 'Vacant Clean',
    VD: 'Vacant Dirty',
    OC: 'Occupied Clean',
    OD: 'Occupied Dirty',
    OOO: 'Out of Order',
    OOS: 'Out of Service',
  };

  const getStatusColor = (status: string) => {
    const colors: any = {
      VC: '#4caf50',
      VD: '#ff9800',
      OC: '#2196f3',
      OD: '#9c27b0',
      OOO: '#f44336',
      OOS: '#e91e63',
    };
    return colors[status] || '#9e9e9e';
  };

  if (isLoading) return <Loading message="Loading rooms..." />;
  if (error) return <ErrorMessage error={error} message="Failed to load rooms" onRetry={refetch} />;

  const renderRoom = ({ item }: any) => (
    <Card 
      style={styles.card}
      onPress={() => navigation.navigate('RoomDetail', { id: item.id })}
    >
      <Card.Content>
        <View style={styles.header}>
          <Text variant="titleLarge">{item.room_number}</Text>
          <Chip 
            style={{ backgroundColor: getStatusColor(item.status) }}
            textStyle={{ color: 'white' }}
          >
            {STATUS_LABELS[item.status] || item.status || ''}
          </Chip>
        </View>
        
        <Text variant="titleMedium" style={styles.roomType}>
          {item.room_type_name || 'Standard Room'}
        </Text>
        
        <View style={styles.detailRow}>
          <Text variant="bodySmall">Floor: {item.floor_name || 'N/A'}</Text>
          <Text variant="bodySmall">Max: {Number(item.room_type_detail?.max_occupancy ?? 0)} guests</Text>
        </View>

        {!!item.fo_status && (
          <Chip 
            icon="information"
            style={styles.foChip}
            textStyle={{ fontSize: 12 }}
          >
            FO: {String(item.fo_status).replace(/_/g, ' ')}
          </Chip>
        )}
      </Card.Content>
    </Card>
  );

  return (
    <View style={styles.container}>
      <Searchbar
        placeholder="Search rooms..."
        onChangeText={setSearchQuery}
        value={searchQuery}
        style={styles.searchbar}
      />

      <SegmentedButtons
        value={statusFilter}
        onValueChange={setStatusFilter}
        buttons={[
          { value: 'all', label: 'All' },
          { value: 'available', label: 'Available' },
          { value: 'occupied', label: 'Occupied' },
        ]}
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
            <Text variant="bodyLarge">No rooms found</Text>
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
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  roomType: {
    color: '#666',
    marginBottom: 8,
  },
  detailRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 8,
  },
  foChip: {
    backgroundColor: '#e3f2fd',
    marginTop: 4,
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 32,
  },
});
