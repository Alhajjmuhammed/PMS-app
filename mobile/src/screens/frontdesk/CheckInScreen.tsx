import React, { useMemo, useState } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, Card, Button, RadioButton, Chip, Switch, HelperText } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { reservationsApi, roomsApi, frontdeskApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { guestName, roomTypeName, roomNumber, roomTypeId } from '../../utils/format';
import { displayDate } from '../../utils/dates';
import { C } from '../../theme';
import { msg, t, tCode } from '../../i18n';

const STATUS_LABEL: Record<string, string> = { VC: msg('Clean'), VD: msg('Dirty') };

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
      Alert.alert(t('Checked in'), t('{name} is now checked in.', { name: guestName(res) }));
      navigation.goBack();
    },
    onError: (e: any) => Alert.alert(t('Check-in failed'), e?.message || t('Please try again.')),
  });

  if (resQuery.isLoading) return <Loading message={t('Loading reservation...')} />;
  if (resQuery.error || !res) return <ErrorMessage error={resQuery.error} message={t('Failed to load reservation')} onRetry={resQuery.refetch} />;

  if (res.status !== 'CONFIRMED') {
    return <ErrorMessage message={t('Only confirmed reservations can be checked in (this one is {status}).', { status: tCode(res.status) })} />;
  }

  return (
    <ScrollView style={styles.container}>
      <Card style={styles.card}>
        <Card.Content>
          <Text variant="titleLarge">{guestName(res)}</Text>
          <Text variant="bodyMedium" style={styles.muted}>#{res.confirmation_number}</Text>
          <Text variant="bodyMedium">
            {`${displayDate(res.check_in_date)} → ${displayDate(res.check_out_date)} · ${t('{count} night(s)', { count: res.nights || 0 })}`}
          </Text>
          {!!roomTypeName(res) && <Text variant="bodyMedium">{t('Room type: {type}', { type: roomTypeName(res) })}</Text>}
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title={t('Choose a room')} />
        <Card.Content>
          <View style={styles.switchRow}>
            <Text variant="bodyMedium">{t('Show all room types')}</Text>
            <Switch value={allTypes} onValueChange={setAllTypes} />
          </View>
          {roomsQuery.isLoading ? (
            <Text style={styles.muted}>{t('Loading rooms...')}</Text>
          ) : roomsQuery.error ? (
            // e.g. 403: say why instead of "no free rooms"
            <HelperText type="error" visible>
              {(roomsQuery.error as any)?.message || t('Could not load the free rooms.')}
            </HelperText>
          ) : rooms.length === 0 ? (
            <HelperText type="error" visible>
              {allTypes ? t('No free rooms for these dates.') : t('No free rooms of this type for these dates.')}
            </HelperText>
          ) : (
            <RadioButton.Group onValueChange={(v) => setRoomId(Number(v))} value={selected ? String(selected) : ''}>
              {rooms.map((room: any) => (
                <View key={room.id} style={styles.roomRow}>
                  <View style={styles.radioBox}>
                    <RadioButton.Item
                      label={`${t('Room {number}', { number: room.room_number })}${room.room_type_name ? ` · ${room.room_type_name}` : ''}`}
                      value={String(room.id)}
                      style={styles.radio}
                    />
                  </View>
                  {!!STATUS_LABEL[room.status] && (
                    <Chip compact style={room.status === 'VD' ? styles.dirty : styles.clean}>
                      {t(STATUS_LABEL[room.status])}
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
        {t('Check In')}
      </Button>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.page },
  card: { margin: 16, marginBottom: 0 },
  muted: { color: C.muted, marginBottom: 4 },
  switchRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 },
  roomRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  radioBox: { flex: 1 },
  radio: { paddingHorizontal: 0, paddingVertical: 4 },
  clean: { backgroundColor: C.ok100 },
  dirty: { backgroundColor: C.warn100 },
  button: { margin: 16 },
});
