import React, { useState } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, Card, Button, TextInput, HelperText } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { reservationsApi, frontdeskApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { guestName, roomNumber, money } from '../../utils/format';

export default function CheckOutScreen({ route, navigation }: any) {
  const { reservationId } = route.params;
  const queryClient = useQueryClient();
  const [keys, setKeys] = useState('0');

  const resQuery = useQuery({
    queryKey: ['reservations', reservationId],
    queryFn: () => reservationsApi.get(reservationId),
  });
  const res = resQuery.data?.data;

  const checkOut = useMutation({
    mutationFn: () =>
      frontdeskApi.checkOutReservation(reservationId, {
        key_cards_returned: Math.max(0, parseInt(keys, 10) || 0),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['reservations'] });
      queryClient.invalidateQueries({ queryKey: ['rooms'] });
      queryClient.invalidateQueries({ queryKey: ['departures'] });
      queryClient.invalidateQueries({ queryKey: ['inHouse'] });
      Alert.alert('Checked out', `${guestName(res)} has been checked out. The room is now marked dirty for housekeeping.`);
      navigation.goBack();
    },
    onError: (e: any) => Alert.alert('Check-out failed', e?.message || 'Please try again.'),
  });

  const confirm = () =>
    Alert.alert('Check out guest?', `Check out ${guestName(res)}${roomNumber(res) ? ` from room ${roomNumber(res)}` : ''}?`, [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Check Out', style: 'destructive', onPress: () => checkOut.mutate() },
    ]);

  if (resQuery.isLoading) return <Loading message="Loading reservation..." />;
  if (resQuery.error || !res) return <ErrorMessage error={resQuery.error} message="Failed to load reservation" onRetry={resQuery.refetch} />;

  if (res.status !== 'CHECKED_IN') {
    return <ErrorMessage message={`Only checked-in guests can be checked out (this booking is ${res.status}).`} />;
  }

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Content>
          <Text variant="titleLarge">{guestName(res)}</Text>
          <Text variant="bodyMedium" style={styles.muted}>#{res.confirmation_number}</Text>
          <Text variant="bodyMedium">Room: {roomNumber(res) || '—'}</Text>
          <Text variant="bodyMedium">
            {res.check_in_date} → {res.check_out_date} · {res.nights || 0} night(s)
          </Text>
          <Text variant="titleMedium" style={styles.total}>Booking total: ${money(res.total_amount)}</Text>
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Content>
          <TextInput
            label="Key cards returned"
            value={keys}
            onChangeText={(t) => setKeys(t.replace(/[^0-9]/g, ''))}
            keyboardType="number-pad"
            mode="outlined"
          />
          <HelperText type="info" visible>
            Settle the guest's bill in Billing before checking out. A folio with a zero balance is closed automatically.
          </HelperText>
        </Card.Content>
      </Card>

      <View style={styles.actions}>
        <Button mode="contained" onPress={confirm} loading={checkOut.isPending} disabled={checkOut.isPending}>
          Check Out
        </Button>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  card: { margin: 16, marginBottom: 0 },
  muted: { color: '#666', marginBottom: 4 },
  total: { marginTop: 8 },
  actions: { margin: 16 },
});
