import React from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, Card, Button, Chip } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { roomsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { usePermissions } from '../../hooks/usePermissions';
import { t, tCode } from '../../i18n';

export default function RoomDetailScreen({ route, navigation }: any) {
  const { id } = route.params;
  const queryClient = useQueryClient();
  const { canDo, canAccessScreen } = usePermissions();
  const canStatus = canDo('room.setStatus');
  const canBook = canAccessScreen('CreateReservation'); // reservations.create + guests.view + rooms.view

  const { data: room, isLoading, error, refetch } = useQuery({
    queryKey: ['rooms', id],
    queryFn: () => roomsApi.get(id),
  });

  const updateStatusMutation = useMutation({
    mutationFn: (status: string) => roomsApi.updateStatus(id, status),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['rooms'] });
      Alert.alert(t('Success'), t('Room status updated'));
    },
    onError: (err: any) => {
      Alert.alert(t('Error'), err?.message || t('Failed to update room status'));
    },
  });

  if (isLoading) return <Loading message={t('Loading room...')} />;
  if (error) return <ErrorMessage error={error} message={t('Failed to load room')} onRetry={refetch} />;

  const r = room?.data;
  if (!r) return <ErrorMessage message={t('Room not found')} onRetry={refetch} />;

  const STATUS_LABELS: Record<string, string> = {
    VC: t('Vacant Clean'),
    VD: t('Vacant Dirty'),
    OC: t('Occupied Clean'),
    OD: t('Occupied Dirty'),
    OOO: t('Out of Order'),
    OOS: t('Out of Service'),
  };
  const occupied = r.fo_status === 'OCCUPIED' || r.status === 'OC' || r.status === 'OD';
  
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

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <Text variant="headlineLarge">{r.room_number}</Text>
            <Chip 
              style={{ backgroundColor: getStatusColor(r.status) }}
              textStyle={{ color: 'white', fontSize: 16 }}
            >
              {STATUS_LABELS[r.status] || r.status || ''}
            </Chip>
          </View>
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title={t('Room Information')} />
        <Card.Content>
          <View style={styles.row}>
            <Text variant="bodyMedium">{t('Room Type:')}</Text>
            <Text variant="bodyMedium" style={styles.value}>
              {r.room_type_name || t('Standard')}
            </Text>
          </View>
          <View style={styles.row}>
            <Text variant="bodyMedium">{t('Floor:')}</Text>
            <Text variant="bodyMedium" style={styles.value}>{r.floor_name || '—'}</Text>
          </View>
          <View style={styles.row}>
            <Text variant="bodyMedium">{t('Max Occupancy:')}</Text>
            <Text variant="bodyMedium" style={styles.value}>{Number(r.room_type_detail?.max_occupancy ?? 0)}</Text>
          </View>
          {!!r.fo_status && (
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('Front Office Status:')}</Text>
              <Text variant="bodyMedium" style={styles.value}>
                {tCode(r.fo_status)}
              </Text>
            </View>
          )}
        </Card.Content>
      </Card>

      {Array.isArray(r.features) && r.features.length > 0 && (
        <Card style={styles.card}>
          <Card.Title title={t('Features & Amenities')} />
          <Card.Content>
            <View style={styles.featureContainer}>
              {r.features.map((feature: string, index: number) => (
                <Chip key={index} icon="check" style={styles.featureChip}>
                  {String(feature)}
                </Chip>
              ))}
            </View>
          </Card.Content>
        </Card>
      )}

      {!!r.description && (
        <Card style={styles.card}>
          <Card.Title title={t('Description')} />
          <Card.Content>
            <Text variant="bodyMedium">{r.description}</Text>
          </Card.Content>
        </Card>
      )}

      {(canStatus || canBook) && (
      <Card style={styles.card}>
        <Card.Title title={t('Quick Actions')} />
        <Card.Content>
          <View style={styles.actions}>
            {canStatus && (<>
            <Button 
              mode="contained" 
              icon="broom"
              onPress={() => updateStatusMutation.mutate(occupied ? 'OC' : 'VC')}
              style={[styles.button, { backgroundColor: '#4caf50' }]}
            >
              {t('Mark Clean')}
            </Button>
            <Button 
              mode="contained" 
              icon="alert"
              onPress={() => updateStatusMutation.mutate(occupied ? 'OD' : 'VD')}
              style={[styles.button, { backgroundColor: '#ff9800' }]}
            >
              {t('Mark Dirty')}
            </Button>
            <Button 
              mode="contained" 
              icon="wrench"
              onPress={() => updateStatusMutation.mutate('OOO')}
              style={[styles.button, { backgroundColor: '#f44336' }]}
            >
              {t('Out of Order')}
            </Button>
            </>)}
            {canBook && (
            <Button 
              mode="outlined" 
              icon="calendar-check"
              onPress={() => navigation.navigate('Reservations', { screen: 'CreateReservation', params: { roomId: id } })}
              style={styles.button}
            >
              {t('Create Reservation')}
            </Button>
            )}
          </View>
        </Card.Content>
      </Card>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  card: {
    margin: 16,
    marginBottom: 8,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingVertical: 8,
  },
  value: {
    fontWeight: 'bold',
  },
  featureContainer: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
  },
  featureChip: {
    marginBottom: 4,
  },
  actions: {
    gap: 12,
  },
  button: {
    marginVertical: 4,
  },
});
