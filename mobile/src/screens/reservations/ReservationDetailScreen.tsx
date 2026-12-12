import React from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, Card, Button, Chip, Divider } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { reservationsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { guestName, roomTypeName, roomNumber, money } from '../../utils/format';
import { usePermissions } from '../../hooks/usePermissions';

export default function ReservationDetailScreen({ route, navigation }: any) {
  const { id } = route.params;
  const queryClient = useQueryClient();
  const { canDo, canAccessScreen } = usePermissions();

  const { data: reservation, isLoading, error, refetch } = useQuery({
    queryKey: ['reservations', id],
    queryFn: () => reservationsApi.get(id),
  });

  const cancelMutation = useMutation({
    mutationFn: (reason: string) => reservationsApi.cancel(id, reason),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['reservations'] });
      navigation.goBack();
    },
    onError: (e: any) => Alert.alert('Could not cancel', e?.message || 'Please try again.'),
  });

  const confirmMutation = useMutation({
    mutationFn: () => reservationsApi.confirm(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['reservations'] });
    },
    onError: (e: any) => Alert.alert('Could not confirm', e?.message || 'Please try again.'),
  });

  const askCancel = () =>
    Alert.alert('Cancel reservation?', 'This cannot be undone.', [
      { text: 'Keep', style: 'cancel' },
      { text: 'Cancel Reservation', style: 'destructive', onPress: () => cancelMutation.mutate('Cancelled from mobile app') },
    ]);

  if (isLoading) return <Loading message="Loading reservation..." />;
  if (error || !reservation?.data) return <ErrorMessage error={error} message="Failed to load reservation" onRetry={refetch} />;

  const res = reservation.data;
  const getStatusColor = (status: string) => {
    const colors: any = {
      PENDING: '#ff9800',
      CONFIRMED: '#2196f3',
      CHECKED_IN: '#4caf50',
      CHECKED_OUT: '#9e9e9e',
      CANCELLED: '#f44336',
      NO_SHOW: '#e91e63',
    };
    return colors[status] || '#9e9e9e';
  };

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <Text variant="headlineSmall">{guestName(res)}</Text>
            <Chip 
              style={{ backgroundColor: getStatusColor(res.status) }}
              textStyle={{ color: 'white' }}
            >
              {res.status}
            </Chip>
          </View>
          
          <Text variant="titleMedium" style={styles.confirmationNumber}>
            Confirmation: #{res.confirmation_number}
          </Text>
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title="Stay Details" />
        <Card.Content>
          <View style={styles.row}>
            <Text variant="bodyMedium">Check-in:</Text>
            <Text variant="bodyMedium" style={styles.value}>{res.check_in_date}</Text>
          </View>
          <View style={styles.row}>
            <Text variant="bodyMedium">Check-out:</Text>
            <Text variant="bodyMedium" style={styles.value}>{res.check_out_date}</Text>
          </View>
          <View style={styles.row}>
            <Text variant="bodyMedium">Nights:</Text>
            <Text variant="bodyMedium" style={styles.value}>{res.nights || 0}</Text>
          </View>
          <Divider style={styles.divider} />
          <View style={styles.row}>
            <Text variant="bodyMedium">Adults:</Text>
            <Text variant="bodyMedium" style={styles.value}>{res.adults}</Text>
          </View>
          <View style={styles.row}>
            <Text variant="bodyMedium">Children:</Text>
            <Text variant="bodyMedium" style={styles.value}>{res.children || 0}</Text>
          </View>
        </Card.Content>
      </Card>

      {!!roomTypeName(res) && (
        <Card style={styles.card}>
          <Card.Title title="Room Information" />
          <Card.Content>
            <View style={styles.row}>
              <Text variant="bodyMedium">Room Type:</Text>
              <Text variant="bodyMedium" style={styles.value}>{roomTypeName(res)}</Text>
            </View>
            {!!roomNumber(res) && (
              <View style={styles.row}>
                <Text variant="bodyMedium">Room Number:</Text>
                <Text variant="bodyMedium" style={styles.value}>{roomNumber(res)}</Text>
              </View>
            )}
          </Card.Content>
        </Card>
      )}

      {!!res.total_amount && (
        <Card style={styles.card}>
          <Card.Title title="Pricing" />
          <Card.Content>
            <View style={styles.row}>
              <Text variant="titleMedium">Total Amount:</Text>
              <Text variant="titleLarge" style={styles.totalAmount}>
                ${money(res.total_amount)}
              </Text>
            </View>
          </Card.Content>
        </Card>
      )}

      {!!res.special_requests && (
        <Card style={styles.card}>
          <Card.Title title="Special Requests" />
          <Card.Content>
            <Text variant="bodyMedium">{res.special_requests}</Text>
          </Card.Content>
        </Card>
      )}

      {res.status === 'PENDING' && (
        <View style={styles.actions}>
          {canDo('reservation.confirm') && (<Button
            mode="contained"
            onPress={() => confirmMutation.mutate()}
            loading={confirmMutation.isPending}
            disabled={confirmMutation.isPending}
            style={styles.button}
          >
            Confirm Reservation
          </Button>)}
          {canAccessScreen('ReservationEdit') && (<Button
            mode="outlined"
            onPress={() => navigation.navigate('ReservationEdit', { id })}
            style={styles.button}
          >
            Edit Reservation
          </Button>)}
          {canDo('reservation.cancel') && (<Button
            mode="outlined"
            onPress={askCancel}
            style={styles.button}
            buttonColor="#f44336"
            textColor="white"
          >
            Cancel Reservation
          </Button>)}
        </View>
      )}

      {res.status === 'CONFIRMED' && (
        <View style={styles.actions}>
          {canAccessScreen('CheckIn') && (<Button
            mode="contained"
            onPress={() => navigation.navigate('CheckIn', { reservationId: id })}
            style={styles.button}
          >
            Check In
          </Button>)}
          {canAccessScreen('ReservationEdit') && (<Button
            mode="outlined"
            onPress={() => navigation.navigate('ReservationEdit', { id })}
            style={styles.button}
          >
            Edit Reservation
          </Button>)}
          {canDo('reservation.cancel') && (<Button
            mode="outlined"
            onPress={askCancel}
            style={styles.button}
            buttonColor="#f44336"
            textColor="white"
          >
            Cancel Reservation
          </Button>)}
        </View>
      )}

      {res.status === 'CHECKED_IN' && (
        <View style={styles.actions}>
          {canAccessScreen('CheckOut') && (<Button
            mode="contained"
            onPress={() => navigation.navigate('CheckOut', { reservationId: id })}
            style={styles.button}
          >
            Check Out
          </Button>)}
        </View>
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
    marginBottom: 8,
  },
  confirmationNumber: {
    color: '#666',
    marginTop: 8,
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingVertical: 8,
  },
  value: {
    fontWeight: 'bold',
  },
  divider: {
    marginVertical: 8,
  },
  totalAmount: {
    color: '#4caf50',
    fontWeight: 'bold',
  },
  actions: {
    padding: 16,
    gap: 12,
  },
  button: {
    marginVertical: 4,
  },
});
