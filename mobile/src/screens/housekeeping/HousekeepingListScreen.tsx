import React from 'react';
import { View, StyleSheet, FlatList, RefreshControl } from 'react-native';
import { Card, Text, FAB, Searchbar } from 'react-native-paper';
import { Segments } from '../../components/Segments';
import { useQuery } from '@tanstack/react-query';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { housekeepingApi } from '../../services/api';
import { useNavigation } from '@react-navigation/native';
import { usePermissions } from '../../hooks/usePermissions';
import { ErrorMessage, Loading } from '../../components';
import { t, tCode } from '../../i18n';
import { StatusBadge } from '../../components/StatusBadge';
import { C } from '../../theme';

export default function HousekeepingListScreen() {
  const { canAccessScreen } = usePermissions();
  const navigation = useNavigation<any>();
  const [status, setStatus] = React.useState('PENDING');
  const [search, setSearch] = React.useState('');

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['housekeepingTasks', status],
    queryFn: async () => {
      // Done: also the rooms that were inspected afterwards
      const statuses = status === 'COMPLETED' ? ['COMPLETED', 'INSPECTED'] : [status];
      const lists = await Promise.all(statuses.map((s) => housekeepingApi.getTasks({ status: s })));
      return { data: lists.flatMap((l) => l.data) };
    },
  });

  const { refreshing, onRefresh } = useAutoRefresh([refetch]);

  const tasks: any[] = Array.isArray(data?.data) ? data.data : [];

  const filteredTasks = tasks.filter((task: any) =>
    String(task.room_number ?? '').toLowerCase().includes(search.toLowerCase())
  );

  const renderTask = ({ item }: { item: any }) => (
    <Card
      style={styles.card}
      onPress={() => navigation.navigate('HousekeepingTask', { taskId: item.id })}
    >
      <Card.Content>
        <View style={styles.cardHeader}>
          <Text variant="titleLarge">{t('Room {room_number}', { room_number: item.room_number })}</Text>
          <StatusBadge code={item.status}>
            {tCode(item.status)}
          </StatusBadge>
        </View>
        <Text variant="bodyMedium" style={styles.roomType}>
          {item.room_type || ''}
        </Text>
        <View style={styles.cardFooter}>
          <StatusBadge tone="neutral" icon="broom">
            {tCode(item.task_type)}
          </StatusBadge>
          {!!item.priority && item.priority !== 'NORMAL' && item.priority !== 'LOW' && (
            <StatusBadge code={item.priority} icon="alert">
              {tCode(item.priority)}
            </StatusBadge>
          )}
        </View>
        {!!item.special_instructions && (
          <Text variant="bodySmall" style={styles.instructions}>
            {item.special_instructions}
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
          placeholder={t('Search room...')}
          onChangeText={setSearch}
          value={search}
          style={styles.searchbar}
        />
        <Segments
          value={status}
          onValueChange={setStatus}
          buttons={[
            { value: 'PENDING', label: t('Pending') },
            { value: 'IN_PROGRESS', label: t('In Progress') },
            { value: 'COMPLETED', label: t('Done') },
          ]}
          style={styles.segments}
        />
      </View>

      <FlatList
        data={filteredTasks}
        renderItem={renderTask}
        keyExtractor={(item) => String(item.id)}
        contentContainerStyle={styles.list}
        refreshControl={
          <RefreshControl refreshing={refreshing || isLoading} onRefresh={onRefresh} />
        }
        ListEmptyComponent={
          error ? (
            <ErrorMessage error={error} message={t('Failed to load tasks')} onRetry={refetch} />
          ) : isLoading ? <Loading message={t('Loading...')} /> : (
            <View style={styles.empty}>
              <Text>{t('No tasks found')}</Text>
            </View>
          )
        }
      />

      {canAccessScreen('MyTasks') && (
      <FAB
        icon="clipboard-account"
        style={styles.fabSecondary}
        onPress={() => navigation.navigate('MyTasks')}
        label={t('My Tasks')}
      />
      )}

      <FAB
        icon="floor-plan"
        style={styles.fab}
        onPress={() => navigation.navigate('RoomStatus')}
        label={t('Room Status')}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  fabSecondary: {
    position: 'absolute',
    right: 16,
    bottom: 84,
  },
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
  roomType: {
    color: C.muted,
    marginVertical: 4,
  },
  cardFooter: {
    flexDirection: 'row',
    gap: 8,
    marginTop: 8,
  },
  instructions: {
    marginTop: 8,
    color: C.warn,
    fontStyle: 'italic',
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
