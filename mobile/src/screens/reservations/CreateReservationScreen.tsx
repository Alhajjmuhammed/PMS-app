import React, { useEffect, useMemo, useRef, useState } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, TextInput, Button, Card, Chip, HelperText, List } from 'react-native-paper';
import { Segments } from '../../components/Segments';
import { useMutation, useQueryClient, useQuery } from '@tanstack/react-query';
import { reservationsApi, guestsApi, roomsApi } from '../../services/apiServices';
import { validators, sanitizeInput } from '../../utils/validation';
import { guestName, money, toNumber } from '../../utils/format';
import { sendError, sendOnce } from '../../utils/requestKey';
import { isForbidden } from '../../services/api';
import { createReservationParams, lookupDeniedText } from '../../utils/reservations';
import { C } from '../../theme';
import { msg, t } from '../../i18n';
import { useTypedWork } from '../../hooks/useTypedWork';

type GuestMode = 'existing' | 'new';

const nightsBetween = (a: string, b: string) => {
  const ms = new Date(b).getTime() - new Date(a).getTime();
  return Number.isFinite(ms) ? Math.round(ms / 86400000) : 0;
};

interface Price { room: number; tax: number; error: string | null }

export default function CreateReservationScreen({ navigation, route }: any) {
  const queryClient = useQueryClient();
  // Opened from a guest's or a room's detail screen: start with that guest / room.
  const { guestId, roomId } = createReservationParams(route?.params);
  const [guestMode, setGuestMode] = useState<GuestMode>('existing');
  const [guestSearch, setGuestSearch] = useState('');
  const [guest, setGuest] = useState<any>(null);
  const [newGuest, setNewGuest] = useState({ first_name: '', last_name: '', email: '', phone: '' });
  const [roomTypeId, setRoomTypeId] = useState<number | null>(null);
  const [form, setForm] = useState({
    check_in_date: '',
    check_out_date: '',
    adults: '2',
    children: '0',
    special_requests: '',
  });
  const [availability, setAvailability] = useState<{ count: number } | null>(null);
  const [price, setPrice] = useState<Price | null>(null);
  const saved = useTypedWork(
    [form.check_in_date, form.check_out_date, form.special_requests, ...Object.values(newGuest)].some((text) => text.trim() !== ''),
  );

  const set = (patch: Partial<typeof form>) => {
    setForm({ ...form, ...patch });
    // Dates/guests changed: earlier availability/price no longer apply
    setAvailability(null);
    setPrice(null);
  };

  const { data: roomTypesResp, error: roomTypesError, isLoading: loadingRoomTypes } = useQuery({
    queryKey: ['roomTypes'],
    queryFn: () => roomsApi.types.list(),
  });

  // Preselect the guest passed in (guestId).
  const { data: presetGuest } = useQuery({
    queryKey: ['guest', guestId],
    queryFn: () => guestsApi.get(guestId as number),
    enabled: guestId !== null,
  });
  useEffect(() => {
    if (presetGuest?.data && !guest) {
      setGuestMode('existing');
      setGuest(presetGuest.data);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [presetGuest]);

  // Room passed in (roomId): reservations are made per room type, so its type is
  // preselected; the room itself is assigned at check-in.
  const { data: presetRoom } = useQuery({
    queryKey: ['room', roomId],
    queryFn: () => roomsApi.get(roomId as number),
    enabled: roomId !== null,
  });
  const presetRoomNumber: string | null = presetRoom?.data?.room_number ?? null;
  useEffect(() => {
    const rt = presetRoom?.data?.room_type;
    const rtId = typeof rt === 'object' && rt !== null ? rt.id : rt;
    if (rtId && roomTypeId === null) setRoomTypeId(Number(rtId));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [presetRoom]);
  const roomTypes: any[] = (Array.isArray(roomTypesResp?.data) ? roomTypesResp!.data : []).filter(
    (rt: any) => rt.is_active !== false
  );
  const roomType = roomTypes.find((rt) => rt.id === roomTypeId);

  const { data: guestResults, isFetching: searching, error: guestSearchError } = useQuery({
    queryKey: ['guests', 'search', guestSearch],
    queryFn: () => guestsApi.search(guestSearch),
    enabled: guestMode === 'existing' && !guest && guestSearch.trim().length >= 2,
  });
  const guestsFound: any[] = Array.isArray(guestResults?.data) ? guestResults!.data.slice(0, 8) : [];

  const nights = useMemo(
    () => (form.check_in_date && form.check_out_date ? nightsBetween(form.check_in_date, form.check_out_date) : 0),
    [form.check_in_date, form.check_out_date]
  );

  const sending = useRef(false);   // a second tap before the button is disabled
  const createMutation = useMutation({
    mutationFn: (data: any) => sendOnce('booking', (key) => reservationsApi.create({ ...data, idempotency_key: key })),
    onSuccess: (resp: any) => {
      queryClient.invalidateQueries({ queryKey: ['reservations'] });
      queryClient.invalidateQueries({ queryKey: ['guests'] });
      const conf = resp?.data?.confirmation_number;
      Alert.alert(
        resp?.data?.replayed ? t('This booking was already saved') : t('Reservation created'),
        conf ? t('Confirmation #{number}', { number: conf }) : t('The reservation was created.'),
      );
      saved();
      navigation.goBack();
    },
    onError: (error: any) => {
      Alert.alert(t('Could not create reservation'), sendError(error, t('Please try again.')));
    },
    onSettled: () => { sending.current = false; },
  });

  const validDates = (): boolean => {
    for (const check of [
      validators.dateFormat(form.check_in_date, msg('Check-in date')),
      validators.dateFormat(form.check_out_date, msg('Check-out date')),
      validators.dateRange(form.check_in_date, form.check_out_date),
    ]) {
      if (!check.isValid) {
        Alert.alert(t('Validation Error'), check.error);
        return false;
      }
    }
    return true;
  };

  const checkAvailability = async () => {
    if (!roomTypeId) {
      Alert.alert(t('Validation Error'), t('Choose a room type first'));
      return;
    }
    if (!validDates()) return;
    try {
      const result = await reservationsApi.checkAvailability({
        room_type_id: roomTypeId,
        check_in_date: form.check_in_date,
        check_out_date: form.check_out_date,
      });
      const count = toNumber(result.data?.count);
      setAvailability({ count });
      if (!result.data?.available) {
        Alert.alert(t('Not available'), t('No rooms of this type are free for these dates.'));
      }
      try {
        const p = await reservationsApi.calculatePrice({
          room_type_id: roomTypeId,
          check_in_date: form.check_in_date,
          check_out_date: form.check_out_date,
          adults: parseInt(form.adults, 10) || 1,
          children: parseInt(form.children, 10) || 0,
        });
        setPrice({ room: toNumber(p.data?.subtotal), tax: toNumber(p.data?.tax_amount), error: null });
      } catch (e: any) {
        // e.g. no price set, or the room type is closed on one of the nights
        setPrice({ room: 0, tax: 0, error: e?.message || t('No price for this stay') });
      }
    } catch (error: any) {
      Alert.alert(t('Error'), error?.message || t('Failed to check availability'));
    }
  };

  const handleSubmit = () => {
    if (guestMode === 'existing' && !guest) {
      Alert.alert(t('Validation Error'), t('Search for and select a guest, or add a new guest'));
      return;
    }
    if (guestMode === 'new') {
      for (const check of [
        validators.required(newGuest.first_name, msg('First name')),
        validators.required(newGuest.last_name, msg('Last name')),
        validators.email(newGuest.email),
      ]) {
        if (!check.isValid) {
          Alert.alert(t('Validation Error'), check.error);
          return;
        }
      }
    }
    if (!roomTypeId) {
      Alert.alert(t('Validation Error'), t('Choose a room type'));
      return;
    }
    if (!validDates()) return;
    const adults = parseInt(form.adults, 10);
    const children = parseInt(form.children, 10) || 0;
    const adultsCheck = validators.range(adults, 1, 10, msg('Adults'));
    if (!adultsCheck.isValid) {
      Alert.alert(t('Validation Error'), adultsCheck.error);
      return;
    }
    if (availability && availability.count === 0) {
      Alert.alert(t('Not available'), t('No rooms of this type are free for these dates.'));
      return;
    }

    const guestFields =
      guestMode === 'existing'
        ? { guest_id: guest.id }
        : {
            guest_first_name: sanitizeInput.trim(newGuest.first_name),
            guest_last_name: sanitizeInput.trim(newGuest.last_name),
            guest_email: sanitizeInput.trim(newGuest.email),
            ...(newGuest.phone.trim() ? { guest_phone: sanitizeInput.trim(newGuest.phone) } : {}),
          };

    if (sending.current) return;
    sending.current = true;
    createMutation.mutate({
      ...guestFields,
      room_type_id: roomTypeId,
      check_in_date: form.check_in_date,
      check_out_date: form.check_out_date,
      adults,
      children,
      special_requests: sanitizeInput.trim(form.special_requests),
    });
  };

  return (
    <ScrollView style={styles.container} keyboardShouldPersistTaps="handled">
      <Card style={styles.card}>
        <Card.Title title={t('Guest')} />
        <Card.Content>
          <Segments
            value={guestMode}
            onValueChange={(v) => setGuestMode(v as GuestMode)}
            buttons={[
              { value: 'existing', label: t('Existing guest') },
              { value: 'new', label: t('New guest') },
            ]}
            style={styles.input}
          />
          {guestMode === 'existing' ? (
            guest ? (
              <Chip icon="account" onClose={() => setGuest(null)} style={styles.input}>
                {guestName(guest)}{guest.email ? ` · ${guest.email}` : ''}
              </Chip>
            ) : (
              <>
                <TextInput
                  label={t('Search by name, email or phone')}
                  value={guestSearch}
                  onChangeText={setGuestSearch}
                  mode="outlined"
                  style={styles.input}
                />
                {searching && <HelperText type="info" visible>{t('Searching...')}</HelperText>}
                {guestsFound.map((g: any) => (
                  <List.Item
                    key={g.id}
                    title={guestName(g)}
                    description={[g.email, g.phone].filter(Boolean).join(' · ') || undefined}
                    left={(props) => <List.Icon {...props} icon="account" />}
                    onPress={() => setGuest(g)}
                  />
                ))}
                {isForbidden(guestSearchError) ? (
                  <HelperText type="error" visible>{lookupDeniedText('guests')}</HelperText>
                ) : guestSearchError ? (
                  <HelperText type="error" visible>{(guestSearchError as any)?.message || t('Could not load the guests.')}</HelperText>
                ) : guestSearch.trim().length >= 2 && !searching && guestsFound.length === 0 && (
                  <HelperText type="info" visible>{t('No guests found. Use "New guest" to add one.')}</HelperText>
                )}
              </>
            )
          ) : (
            <>
              <TextInput label={t('First name *')} value={newGuest.first_name} mode="outlined" style={styles.input}
                onChangeText={(v) => setNewGuest({ ...newGuest, first_name: v })} />
              <TextInput label={t('Last name *')} value={newGuest.last_name} mode="outlined" style={styles.input}
                onChangeText={(v) => setNewGuest({ ...newGuest, last_name: v })} />
              <TextInput label={t('Email *')} value={newGuest.email} mode="outlined" style={styles.input}
                keyboardType="email-address" autoCapitalize="none"
                onChangeText={(v) => setNewGuest({ ...newGuest, email: v })} />
              <TextInput label={t('Phone')} value={newGuest.phone} mode="outlined" style={styles.input}
                keyboardType="phone-pad" onChangeText={(v) => setNewGuest({ ...newGuest, phone: v })} />
            </>
          )}
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title={t('Room Type *')} />
        <Card.Content>
          {presetRoomNumber && (
            <HelperText type="info" visible>
              {t('Booking for room {number}: its room type is selected; the room is assigned at check-in.', { number: presetRoomNumber })}
            </HelperText>
          )}
          {isForbidden(roomTypesError) ? (
            <HelperText type="error" visible>{lookupDeniedText('room types')}</HelperText>
          ) : roomTypesError ? (
            <HelperText type="error" visible>{(roomTypesError as any)?.message || t('Could not load the room types.')}</HelperText>
          ) : loadingRoomTypes ? (
            <HelperText type="info" visible>{t('Loading...')}</HelperText>
          ) : roomTypes.length === 0 ? (
            <HelperText type="info" visible>{t('No room types set up for this property.')}</HelperText>
          ) : (
            <View style={styles.chipWrap}>
              {roomTypes.map((rt: any) => (
                <Chip
                  key={rt.id}
                  selected={rt.id === roomTypeId}
                  mode={rt.id === roomTypeId ? 'flat' : 'outlined'}
                  onPress={() => {
                    setRoomTypeId(rt.id);
                    setAvailability(null);
                    setPrice(null);
                  }}
                  style={styles.typeChip}
                >
                  {rt.name} · {money(rt.base_rate)}
                </Chip>
              ))}
            </View>
          )}
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title={t('Stay Dates')} />
        <Card.Content>
          <TextInput
            label={t('Check-in Date (YYYY-MM-DD) *')}
            value={form.check_in_date}
            onChangeText={(text) => set({ check_in_date: text.trim() })}
            placeholder="2027-01-15"
            mode="outlined"
            style={styles.input}
          />
          <TextInput
            label={t('Check-out Date (YYYY-MM-DD) *')}
            value={form.check_out_date}
            onChangeText={(text) => set({ check_out_date: text.trim() })}
            placeholder="2027-01-17"
            mode="outlined"
            style={styles.input}
          />
          {nights > 0 && <HelperText type="info" visible>{t('{count} night(s)', { count: nights })}</HelperText>}

          <Button mode="outlined" onPress={checkAvailability} style={styles.input}>
            {t('Check Availability & Price')}
          </Button>

          {availability !== null && (
            <Chip
              icon={availability.count > 0 ? 'check-circle' : 'close-circle'}
              style={availability.count > 0 ? styles.okChip : styles.badChip}
            >
              {availability.count > 0 ? t('{count} room(s) available', { count: availability.count }) : t('Fully booked')}
            </Chip>
          )}

          {price !== null && (
            <Card style={styles.priceCard}>
              <Card.Content>
                <Text variant="titleMedium">{t('Price of the stay')}</Text>
                {price.error ? (
                  <HelperText type="error" visible>{price.error}</HelperText>
                ) : (
                  <>
                    <Text variant="headlineMedium" style={styles.price}>{money(price.room)}</Text>
                    {price.tax > 0 && (
                      <Text variant="bodySmall">{t('{amount} with tax', { amount: money(price.room + price.tax) })}</Text>
                    )}
                  </>
                )}
              </Card.Content>
            </Card>
          )}
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title={t('Guests')} />
        <Card.Content>
          <TextInput
            label={t('Adults *')}
            value={form.adults}
            onChangeText={(text) => set({ adults: text.replace(/[^0-9]/g, '') })}
            keyboardType="numeric"
            mode="outlined"
            style={styles.input}
          />
          <TextInput
            label={t('Children')}
            value={form.children}
            onChangeText={(text) => set({ children: text.replace(/[^0-9]/g, '') })}
            keyboardType="numeric"
            mode="outlined"
            style={styles.input}
          />
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Title title={t('Special Requests')} />
        <Card.Content>
          <TextInput
            label={t('Special Requests')}
            value={form.special_requests}
            onChangeText={(text) => setForm({ ...form, special_requests: text })}
            multiline
            numberOfLines={4}
            mode="outlined"
            style={styles.input}
          />
        </Card.Content>
      </Card>

      <View style={styles.actions}>
        <Button
          mode="contained"
          onPress={handleSubmit}
          loading={createMutation.isPending}
          disabled={createMutation.isPending}
          style={styles.submitButton}
        >
          {t('Create Reservation')}
        </Button>
        <Button mode="outlined" onPress={() => navigation.goBack()} style={styles.cancelButton}>
          {t('Cancel')}
        </Button>
      </View>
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
  input: {
    marginBottom: 12,
  },
  chipWrap: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
  },
  typeChip: {
    marginBottom: 4,
  },
  okChip: {
    marginTop: 4,
    backgroundColor: C.ok100,
  },
  badChip: {
    marginTop: 4,
    backgroundColor: C.err100,
  },
  priceCard: {
    marginTop: 12,
    backgroundColor: C.ok100,
  },
  price: {
    color: C.ok,
    fontWeight: 'bold',
    marginTop: 8,
  },
  actions: {
    padding: 16,
    gap: 12,
  },
  submitButton: {
    marginVertical: 4,
  },
  cancelButton: {
    marginVertical: 4,
  },
});
