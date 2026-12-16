import React from 'react';
import { View, StyleSheet, FlatList, RefreshControl } from 'react-native';
import { Card, Text, FAB, Searchbar } from 'react-native-paper';
import { Segments } from '../../components/Segments';
import { useQuery } from '@tanstack/react-query';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { maintenanceApi } from '../../services/api';
import { useNavigation } from '@react-navigation/native';
import { usePermissions } from '../../hooks/usePermissions';
import { ErrorMessage, Loading } from '../../components';
import { t, tCode } from '../../i18n';
import { StatusBadge } from '../../components/StatusBadge';
import { C } from '../../theme';

export default function MaintenanceListScreen() {
  const { canAccessScreen } = usePermissions();
  const navigation = useNavigation<any>();
  const [status, setStatus] = React.useState('PENDING');
  const [search, setSearch] = React.useState('');

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['maintenanceRequests', status],
    queryFn: async () => {
      // Open = not started yet: also the ones given to somebody or put on hold
      const statuses = status === 'PENDING' ? ['PENDING', 'ASSIGNED', 'ON_HOLD'] : [status];
      const lists = await Promise.all(statuses.map((s) => maintenanceApi.getRequests({ status: s })));
      return { data: lists.flatMap((l) => l.data) };
    },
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
          <StatusBadge code={item.priority}>
            {tCode(item.priority)}
          </StatusBadge>
        </View>

        <Text variant="bodySmall" style={styles.requestNumber}>
          {item.request_number}
        </Text>

        <Text variant="bodyMedium" style={styles.location}>
          {item.room_number ? t('Room {room_number}', { room_number: item.room_number }) : item.location || ''}
        </Text>

        <View style={styles.cardFooter}>
          <StatusBadge tone="neutral" icon="tag">
            {tCode(item.request_type || item.category || 'GENERAL')}
          </StatusBadge>
          <StatusBadge code={item.status}>
            {tCode(item.status)}
          </StatusBadge>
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
        searchAccessibilityLabel={t('Search')}
        clearAccessibilityLabel={t('Clear')}
          placeholder={t('Search requests...')}
          onChangeText={setSearch}
          value={search}
          style={styles.searchbar}
        />
        <Segments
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
          ) : isLoading ? <Loading message={t('Loading...')} /> : (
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
    backgroundColor: C.page,
  },
  filters: {
    padding: 16,
    backgroundColor: C.white,
  },
  searchbar: {
    backgroundColor: C.fill,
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
    color: C.muted,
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
    color: C.muted,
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
  },
});
