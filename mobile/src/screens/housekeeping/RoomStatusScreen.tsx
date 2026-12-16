import React from 'react';
import { View, StyleSheet, ScrollView, RefreshControl } from 'react-native';
import { Card, Text, SegmentedButtons } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { housekeepingApi } from '../../services/api';
import { ErrorMessage, Loading } from '../../components';
import { t } from '../../i18n';
import { StatusBadge } from '../../components/StatusBadge';
import { C, TONES, toneOf } from '../../theme';

export default function RoomStatusScreen() {
  const [floor, setFloor] = React.useState('all');

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['roomStatus', floor],
    queryFn: () => housekeepingApi.getRoomStatus(floor !== 'all' ? parseInt(floor) : undefined),
  });

  const { refreshing, onRefresh } = useAutoRefresh([refetch]);

  const rooms = data?.data?.rooms || [];

  const getStatusLabel = (status: string) => {
    switch (status) {
      case 'VC':
        return t('Vacant Clean');
      case 'VD':
        return t('Vacant Dirty');
      case 'OC':
        return t('Occupied Clean');
      case 'OD':
        return t('Occupied Dirty');
      case 'OOO':
        return t('Out of Order');
      case 'OOS':
        return t('Out of Service');
      default:
        return status;
    }
  };

  // Group rooms by status for summary
  const statusSummary = rooms.reduce((acc: any, room: any) => {
    acc[room.status] = (acc[room.status] || 0) + 1;
    return acc;
  }, {});

  if (error && !data) return <ErrorMessage error={error} message={t('Failed to load room status')} onRetry={refetch} />;
  if (isLoading) return <Loading message={t('Loading rooms...')} />;   // not a hotel without rooms

  return (
    <ScrollView
      style={styles.container}
      refreshControl={
        <RefreshControl refreshing={refreshing || isLoading} onRefresh={onRefresh} />
      }
    >
      {/* Summary */}
      <View style={styles.summary}>
        <Text variant="titleMedium" style={styles.sectionTitle}>{t('Summary')}</Text>
        <View style={styles.summaryList}>
          {Object.entries(statusSummary).map(([status, count]) => (
            <StatusBadge key={status} code={status} style={styles.summaryBadge}>
              {status}: {count as number}
            </StatusBadge>
          ))}
        </View>
      </View>

      {/* Legend */}
      <Card style={styles.legend}>
        <Card.Content>
          <Text variant="titleSmall" style={styles.legendTitle}>{t('Legend')}</Text>
          <View style={styles.legendItems}>
            {['VC', 'VD', 'OC', 'OD', 'OOO', 'OOS'].map((status) => (
              <View key={status} style={styles.legendItem}>
                <View
                  style={[styles.legendDot, { backgroundColor: TONES[toneOf(status)].fg }]}
                />
                <Text variant="bodySmall">{getStatusLabel(status)}</Text>
              </View>
            ))}
          </View>
        </Card.Content>
      </Card>

      {/* Room Grid */}
      <View style={styles.roomGrid}>
        {rooms.map((room: any) => (
          <View
            key={room.id}
            style={[styles.roomCard, { borderColor: TONES[toneOf(room.status)].fg }]}
          >
            <Text variant="titleMedium" style={styles.roomNumber}>
              {room.room_number}
            </Text>
            <StatusBadge code={room.status} style={styles.center}>{room.status}</StatusBadge>
            <Text variant="bodySmall" style={styles.roomType}>
              {room.room_type}
            </Text>
            {room.has_pending_task && (
              <StatusBadge tone="brand" icon="broom" style={styles.center}>
                {t('Task')}
              </StatusBadge>
            )}
          </View>
        ))}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  summary: {
    padding: 16,
    backgroundColor: C.white,
  },
  sectionTitle: {
    marginBottom: 12,
  },
  summaryBadge: {
    marginRight: 8,
    marginBottom: 8,
  },
  center: {
    alignSelf: 'center',
    marginTop: 4,
  },
  summaryList: {
    flexDirection: 'row',
    flexWrap: 'wrap',
  },
  legend: {
    margin: 16,
    marginTop: 0,
  },
  legendTitle: {
    marginBottom: 8,
  },
  legendItems: {
    flexDirection: 'row',
    flexWrap: 'wrap',
  },
  legendItem: {
    flexDirection: 'row',
    alignItems: 'center',
    width: '50%',
    marginBottom: 4,
  },
  legendDot: {
    width: 12,
    height: 12,
    borderRadius: 6,
    marginRight: 8,
  },
  roomGrid: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    padding: 8,
  },
  roomCard: {
    width: '30%',
    margin: '1.5%',
    padding: 12,
    backgroundColor: C.white,
    borderRadius: 8,
    borderWidth: 3,
    alignItems: 'center',
  },
  roomNumber: {
    fontWeight: 'bold',
  },
  roomType: {
    color: C.muted,
    fontSize: 10,
    textAlign: 'center',
  },
});
