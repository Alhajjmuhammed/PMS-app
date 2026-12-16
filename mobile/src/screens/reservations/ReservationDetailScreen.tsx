import React from 'react';
import { View, StyleSheet, ScrollView, Alert, Pressable } from 'react-native';
import { Text, Card, Button, Divider } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { billingApi, reservationsApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { guestName, roomTypeName, roomNumber, money } from '../../utils/format';
import { usePermissions } from '../../hooks/usePermissions';
import { StatusBadge } from '../../components/StatusBadge';
import { t, tCode } from '../../i18n';
import { displayDate } from '../../utils/dates';
import { C } from '../../theme';
import type { Booking } from '../../types/api';

export default function ReservationDetailScreen({ route, navigation }: any) {
  const { id } = route.params;
  const queryClient = useQueryClient();
  const { canDo, canAccessScreen } = usePermissions();

  const { data: reservation, isLoading, error, refetch } = useQuery({
    queryKey: ['reservations', id],
    queryFn: () => reservationsApi.get(id),
  });

  // The guest's bills, for those who may see them. Only those that say they are of this booking.
  const { data: bills } = useQuery({
    queryKey: ['folio', 'reservation', id],
    queryFn: async () => ((await billingApi.folios.list({ reservation: id })).data as any[]).filter((f) => f.reservation === Number(id)),
    enabled: canDo('reservation.bills'),
  });

  // the other rooms that were booked with this one
  const bookingId = reservation?.data?.booking?.id;
  const { data: booking } = useQuery({
    queryKey: ['reservations', 'booking', bookingId],
    queryFn: () => reservationsApi.booking(bookingId),
    enabled: !!bookingId,
  });

  const cancelMutation = useMutation({
    mutationFn: (reason: string) => reservationsApi.cancel(id, reason),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['reservations'] });
      navigation.goBack();
    },
    onError: (e: any) => Alert.alert(t('Could not cancel'), e?.message || t('Please try again.')),
  });

  const confirmMutation = useMutation({
    mutationFn: () => reservationsApi.confirm(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['reservations'] });
    },
    onError: (e: any) => Alert.alert(t('Could not confirm'), e?.message || t('Please try again.')),
  });

  const askCancel = () =>
    Alert.alert(t('Cancel reservation?'), t('This cannot be undone.'), [
      { text: t('Keep'), style: 'cancel' },
      { text: t('Cancel Reservation'), style: 'destructive', onPress: () => cancelMutation.mutate('Cancelled from mobile app') },
    ]);

  if (isLoading) return <Loading message={t('Loading reservation...')} />;
  if (error || !reservation?.data) return <ErrorMessage error={error} message={t('Failed to load reservation')} onRetry={refetch} />;

  const res = reservation.data;
  const otherRooms = ((booking?.data as Booking | undefined)?.rooms ?? []).filter((r) => r.id !== res.id);

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <Text variant="headlineSmall">{guestName(res)}</Text>
            <StatusBadge code={res.status}>{tCode(res.status)}</StatusBadge>
          </View>
          
          <Text variant="titleMedium" style={styles.confirmationNumber}>
            {t('Confirmation: #{number}', { number: res.confirmation_number })}
          </Text>
        </Card.Content>
      </Card>

      {!!res.booking && (
        <Card style={styles.card}>
          <Card.Title title={t('Booking {code}, {count} rooms', { code: res.booking.code, count: res.booking.rooms })} subtitle={t('The other rooms of this booking')} />
          <Card.Content>
            {otherRooms.map((r) => (
              <Pressable key={r.id} accessibilityRole="button" style={styles.row} onPress={() => navigation.push('ReservationDetail', { id: r.id })}>
                <View style={styles.other}>
                  <Text variant="bodyMedium" style={styles.value}>
                    {[r.room_number && t('Room {number}', { number: r.room_number }), r.room_type_name].filter(Boolean).join(' · ')}
                  </Text>
                  <Text variant="bodySmall">{r.guest.name}</Text>
                </View>
                <StatusBadge code={r.status}>{tCode(r.status)}</StatusBadge>
              </Pressable>
            ))}
          </Card.Content>
        </Card>
      )}

      <Card style={styles.card}>
        <Card.Title title={t('Stay Details')} />
        <Card.Content>
          <View style={styles.row}>
            <Text variant="bodyMedium">{t('Check-in:')}</Text>
            <Text variant="bodyMedium" style={styles.value}>{displayDate(res.check_in_date)}</Text>
          </View>
          <View style={styles.row}>
            <Text variant="bodyMedium">{t('Check-out:')}</Text>
            <Text variant="bodyMedium" style={styles.value}>{displayDate(res.check_out_date)}</Text>
          </View>
          <View style={styles.row}>
            <Text variant="bodyMedium">{t('Nights:')}</Text>
            <Text variant="bodyMedium" style={styles.value}>{res.nights || 0}</Text>
          </View>
          <Divider style={styles.divider} />
          <View style={styles.row}>
            <Text variant="bodyMedium">{t('Adults:')}</Text>
            <Text variant="bodyMedium" style={styles.value}>{res.adults}</Text>
          </View>
          <View style={styles.row}>
            <Text variant="bodyMedium">{t('Children:')}</Text>
            <Text variant="bodyMedium" style={styles.value}>{res.children || 0}</Text>
          </View>
        </Card.Content>
      </Card>

      {!!roomTypeName(res) && (
        <Card style={styles.card}>
          <Card.Title title={t('Room Information')} />
          <Card.Content>
            <View style={styles.row}>
              <Text variant="bodyMedium">{t('Room Type:')}</Text>
              <Text variant="bodyMedium" style={styles.value}>{roomTypeName(res)}</Text>
            </View>
            {!!roomNumber(res) && (
              <View style={styles.row}>
                <Text variant="bodyMedium">{t('Room Number:')}</Text>
                <Text variant="bodyMedium" style={styles.value}>{roomNumber(res)}</Text>
              </View>
            )}
          </Card.Content>
        </Card>
      )}

      {!!res.total_amount && (
        <Card style={styles.card}>
          <Card.Title title={t('Pricing')} />
          <Card.Content>
            <View style={styles.row}>
              <Text variant="titleMedium">{t('Total before tax:')}</Text>
              <Text variant="titleLarge" style={styles.totalAmount}>
                {money(res.total_amount)}
              </Text>
            </View>
          </Card.Content>
        </Card>
      )}

      {!!bills?.length && canAccessScreen('FolioDetail') && (
        <Card style={styles.card}>
          <Card.Title title={t('Guest bill')} />
          <Card.Content>
            {bills.map((f) => (
              <View key={f.id} style={styles.row}>
                <Text variant="bodyMedium" style={styles.link} accessibilityRole="link" accessibilityHint={t('Open the guest bill')}
                  onPress={() => navigation.navigate('FolioDetail', { folioId: f.id })}>{t('Folio {number}', { number: f.folio_number })}</Text>
                <Text variant="bodyMedium" style={styles.value}>{money(f.amount_due ?? f.balance)}</Text>
              </View>
            ))}
          </Card.Content>
        </Card>
      )}

      {!!res.special_requests && (
        <Card style={styles.card}>
          <Card.Title title={t('Special Requests')} />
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
            {t('Confirm Reservation')}
          </Button>)}
          {canAccessScreen('ReservationEdit') && (<Button
            mode="outlined"
            onPress={() => navigation.navigate('ReservationEdit', { id })}
            style={styles.button}
          >
            {t('Edit Reservation')}
          </Button>)}
          {canDo('reservation.cancel') && (<Button
            mode="outlined"
            onPress={askCancel}
            style={styles.button}
            buttonColor={C.err}
            textColor={C.white}
          >
            {t('Cancel Reservation')}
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
            {t('Check In')}
          </Button>)}
          {canAccessScreen('ReservationEdit') && (<Button
            mode="outlined"
            onPress={() => navigation.navigate('ReservationEdit', { id })}
            style={styles.button}
          >
            {t('Edit Reservation')}
          </Button>)}
          {canDo('reservation.cancel') && (<Button
            mode="outlined"
            onPress={askCancel}
            style={styles.button}
            buttonColor={C.err}
            textColor={C.white}
          >
            {t('Cancel Reservation')}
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
            {t('Check Out')}
          </Button>)}
        </View>
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: C.page,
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
    color: C.muted,
    marginTop: 8,
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    paddingVertical: 8,
  },
  link: { color: C.brand, textDecorationLine: 'underline', flexShrink: 1 },
  value: {
    fontWeight: 'bold',
  },
  other: {
    flex: 1,
    marginRight: 12,
  },
  divider: {
    marginVertical: 8,
  },
  totalAmount: {
    color: C.ok,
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
