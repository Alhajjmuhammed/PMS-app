import React, { useMemo, useState } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, Card, Button, RadioButton, Chip, Switch, HelperText } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { reservationsApi, roomsApi, frontdeskApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { guestName, roomTypeName, roomNumber, roomTypeId } from '../../utils/format';

const STATUS_LABEL: Record<string, string> = { VC: 'Clean', VD: 'Dirty' };

export default function CheckInScreen({ route, navigation }: any) {
  const { reservationId } = route.params;
  const queryClient = useQueryClient();
  const [roomId, setRoomId] = useState<number | null>(null);
  const [allTypes, setAllTypes] = useState(false);

  const resQuery = useQuery({
    queryKey: ['reservations', reservationId],
    queryFn: () => reservationsApi.get(reservationId),
  });
  const res = resQuery.data?.data;

  const roomsQuery = useQuery({
    queryKey: ['rooms', 'available', res?.check_in_date, res?.check_out_date],
    queryFn: () => roomsApi.getAvailable({ check_in: res.check_in_date, check_out: res.check_out_date }),
    enabled: !!res,
  });

  const typeId = roomTypeId(res);
  const assignedRoomId: number | null = res?.rooms?.find((r: any) => r.room)?.room ?? null;

  const rooms = useMemo(() => {
    const list: any[] = Array.isArray(roomsQuery.data?.data) ? roomsQuery.data!.data : [];
    const filtered = allTypes || !typeId ? list : list.filter((r) => r.room_type === typeId);
    // A room already assigned to this booking is "booked" by it, so add it back first
    if (assignedRoomId && !filtered.some((r) => r.id === assignedRoomId)) {
      return [{ id: assignedRoomId, room_number: roomNumber(res), room_type_name: roomTypeName(res), status: '' }, ...filtered];
    }
    return filtered;
  }, [roomsQuery.data, allTypes, typeId, assignedRoomId, res]);

  const selected = roomId ?? assignedRoomId;

  const checkIn = useMutation({
    mutationFn: () => frontdeskApi.checkInReservation(reservationId, { room_id: selected as number }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['reservations'] });
      queryClient.invalidateQueries({ queryKey: ['rooms'] });
      queryClient.invalidateQueries({ queryKey: ['arrivals'] });
      queryClient.invalidateQueries({ queryKey: ['inHouse'] });
      Alert.alert('Checked in', `${guestName(res)} is now checked in.`);
      navigation.goBack();
    },
    onError: (e: any) => Alert.alert('Check-in failed', e?.message || 'Please try again.'),
  });

  if (resQuery.isLoading) return <Loading message="Loading reservation..." />;
  if (resQuery.error || !res) return <ErrorMessage error={resQuery.error} message="Failed to load reservation" onRetry={resQuery.refetch} />;

  if (res.status !== 'CONFIRMED') {
    return <ErrorMessage message={`Only confirmed reservations can be checked in (this one is ${res.status}).`} />;
  }

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Content>
          <Text variant="titleLarge">{guestName(res)}</Text>
          <Text variant="bodyMedium" style={styles.muted}>#{res.confirmation_number}</Text>
          <Text variant="bodyMedium">
            {res.check_in_date} → {res.check_out_date} · {res.nights || 0} night(s)
          </Text>
          {!!roomTypeName(res) && <Text variant="bodyMedium">Room type: {roomTypeName(res)}</Text>}
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title="Choose a room" />
        <Card.Content>
          <View style={styles.switchRow}>
            <Text variant="bodyMedium">Show all room types</Text>
            <Switch value={allTypes} onValueChange={setAllTypes} />
          </View>
          {roomsQuery.isLoading ? (
            <Text style={styles.muted}>Loading rooms...</Text>
          ) : roomsQuery.error ? (
            // e.g. 403: say why instead of "no free rooms"
            <HelperText type="error" visible>
              {(roomsQuery.error as any)?.message || 'Could not load the free rooms.'}
            </HelperText>
          ) : rooms.length === 0 ? (
            <HelperText type="error" visible>
              No free rooms{allTypes ? '' : ' of this type'} for these dates.
            </HelperText>
          ) : (
            <RadioButton.Group onValueChange={(v) => setRoomId(Number(v))} value={selected ? String(selected) : ''}>
              {rooms.map((room: any) => (
                <View key={room.id} style={styles.roomRow}>
                  <RadioButton.Item
                    label={`Room ${room.room_number}${room.room_type_name ? ` · ${room.room_type_name}` : ''}`}
                    value={String(room.id)}
                    style={styles.radio}
                  />
                  {!!STATUS_LABEL[room.status] && (
                    <Chip compact style={room.status === 'VD' ? styles.dirty : styles.clean}>
                      {STATUS_LABEL[room.status]}
                    </Chip>
                  )}
                </View>
              ))}
            </RadioButton.Group>
          )}
        </Card.Content>
      </Card>

      <Button
        mode="contained"
        style={styles.button}
        disabled={!selected || checkIn.isPending}
        loading={checkIn.isPending}
        onPress={() => checkIn.mutate()}
      >
        Check In
      </Button>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f5f5f5' },
  card: { margin: 16, marginBottom: 0 },
  muted: { color: '#666', marginBottom: 4 },
  switchRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 },
  roomRow: { flexDirection: 'row', alignItems: 'center' },
  radio: { flex: 1, paddingHorizontal: 0 },
  clean: { backgroundColor: '#e8f5e9' },
  dirty: { backgroundColor: '#fff3e0' },
  button: { margin: 16 },
});
