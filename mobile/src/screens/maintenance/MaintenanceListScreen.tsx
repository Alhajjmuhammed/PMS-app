import React from 'react';
import { View, StyleSheet, FlatList, RefreshControl } from 'react-native';
import { Card, Text, Chip, FAB, Searchbar, SegmentedButtons } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { maintenanceApi } from '../../services/api';
import { useNavigation } from '@react-navigation/native';
import { usePermissions } from '../../hooks/usePermissions';
import { ErrorMessage } from '../../components';
import { t, tCode } from '../../i18n';

export default function MaintenanceListScreen() {
  const { canAccessScreen } = usePermissions();
  const navigation = useNavigation<any>();
  const [status, setStatus] = React.useState('PENDING');
  const [search, setSearch] = React.useState('');

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['maintenanceRequests', status],
    queryFn: () => maintenanceApi.getRequests({ status }),
  });

  const { refreshing, onRefresh } = useAutoRefresh([refetch]);

  const requests: any[] = Array.isArray(data?.data) ? data.data : [];

  const term = search.toLowerCase();
  const filteredRequests = requests.filter(
    (req: any) =>
      String(req.title ?? '').toLowerCase().includes(term) ||
      String(req.room_number ?? '').toLowerCase().includes(term) ||
      String(req.request_number ?? '').toLowerCase().includes(term)
  );

  const getPriorityColor = (priority: string) => {
    switch (priority) {
      case 'EMERGENCY':
        return '#d32f2f';
      case 'HIGH':
        return '#f44336';
      case 'MEDIUM':
        return '#ff9800';
      case 'LOW':
        return '#4caf50';
      default:
        return '#9e9e9e';
    }
  };

  const getStatusColor = (reqStatus: string) => {
    switch (reqStatus) {
      case 'PENDING':
        return '#2196f3';
      case 'ASSIGNED':
        return '#9c27b0';
      case 'IN_PROGRESS':
        return '#ff9800';
      case 'ON_HOLD':
        return '#795548';
      case 'COMPLETED':
        return '#4caf50';
      default:
        return '#9e9e9e';
    }
  };

  const renderRequest = ({ item }: { item: any }) => (
    <Card
      style={styles.card}
      onPress={() => navigation.navigate('MaintenanceRequest', { requestId: item.id })}
    >
      <Card.Content>
        <View style={styles.cardHeader}>
          <Text variant="titleMedium" numberOfLines={1} style={styles.title}>
            {item.title}
          </Text>
          <Chip
            style={{ backgroundColor: getPriorityColor(item.priority) }}
            textStyle={{ color: '#fff' }}
            compact
          >
            {tCode(item.priority)}
          </Chip>
        </View>

        <Text variant="bodySmall" style={styles.requestNumber}>
          {item.request_number}
        </Text>

        <Text variant="bodyMedium" style={styles.location}>
          {item.room_number ? t('Room {room_number}', { room_number: item.room_number }) : item.location || ''}
        </Text>

        <View style={styles.cardFooter}>
          <Chip icon="tag" compact>
            {tCode(item.request_type || item.category || 'GENERAL')}
          </Chip>
          <Chip
            style={{ backgroundColor: getStatusColor(item.status) }}
            textStyle={{ color: '#fff' }}
            compact
          >
            {tCode(item.status)}
          </Chip>
        </View>

        {!!item.assigned_to_name && (
          <Text variant="bodySmall" style={styles.assigned}>
            {t('Assigned to: {assigned_to_name}', { assigned_to_name: item.assigned_to_name })}
          </Text>
        )}
      </Card.Content>
    </Card>
  );

  return (
    <View style={styles.container}>
      <View style={styles.filters}>
        <Searchbar
          placeholder={t('Search requests...')}
          onChangeText={setSearch}
          value={search}
          style={styles.searchbar}
        />
        <SegmentedButtons
          value={status}
          onValueChange={setStatus}
          buttons={[
            { value: 'PENDING', label: t('Open') },
            { value: 'IN_PROGRESS', label: t('In Progress') },
            { value: 'COMPLETED', label: t('Done') },
          ]}
          style={styles.segments}
        />
      </View>

      <FlatList
        data={filteredRequests}
        renderItem={renderRequest}
        keyExtractor={(item) => String(item.id)}
        contentContainerStyle={styles.list}
        refreshControl={
          <RefreshControl refreshing={refreshing || isLoading} onRefresh={onRefresh} />
        }
        ListEmptyComponent={
          error ? (
            <ErrorMessage error={error} message={t('Failed to load requests')} onRetry={refetch} />
          ) : (
            <View style={styles.empty}>
              <Text>{t('No requests found')}</Text>
            </View>
          )
        }
      />

      {canAccessScreen('CreateMaintenance') && (
      <FAB
        icon="plus"
        style={styles.fab}
        onPress={() => navigation.navigate('CreateMaintenance')}
      />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  filters: {
    padding: 16,
    backgroundColor: '#fff',
  },
  searchbar: {
    marginBottom: 12,
  },
  segments: {
    marginBottom: 8,
  },
  list: {
    padding: 16,
  },
  card: {
    marginBottom: 12,
  },
  cardHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  title: {
    flex: 1,
    marginRight: 8,
  },
  requestNumber: {
    color: '#666',
    marginTop: 4,
  },
  location: {
    marginVertical: 8,
  },
  cardFooter: {
    flexDirection: 'row',
    gap: 8,
    marginTop: 8,
  },
  assigned: {
    color: '#666',
    marginTop: 8,
  },
  empty: {
    padding: 32,
    alignItems: 'center',
  },
  fab: {
    position: 'absolute',
    margin: 16,
    right: 0,
    bottom: 0,
    backgroundColor: '#1a73e8',
  },
});
