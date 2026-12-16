import React, { useCallback, useState } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Text, Card, Button, Checkbox, TextInput, HelperText } from 'react-native-paper';
import { useFocusEffect } from '@react-navigation/native';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { reservationsApi, frontdeskApi } from '../../services/apiServices';
import { Loading, ErrorMessage } from '../../components';
import { guestName, roomNumber, money, toNumber } from '../../utils/format';
import { inSecondCurrency } from '../../utils/payments';
import { usePermissions } from '../../hooks/usePermissions';
import { displayDate } from '../../utils/dates';
import { C } from '../../theme';
import { t, tCode, tServer } from '../../i18n';

export default function CheckOutScreen({ route, navigation }: any) {
  const { reservationId } = route.params;
  const queryClient = useQueryClient();
  const { canAccessScreen } = usePermissions();
  const [keys, setKeys] = useState('0');
  const [allowing, setAllowing] = useState(false);
  const [reason, setReason] = useState('');
  // The answer of the restaurants the person has checked; a new answer asks again
  const [checkedFor, setCheckedFor] = useState('');

  const resQuery = useQuery({
    queryKey: ['reservations', reservationId],
    queryFn: () => reservationsApi.get(reservationId),
  });
  const res = resQuery.data?.data;
  const inHouse = res?.status === 'CHECKED_IN';

  // What the guest owes if he leaves now; read again when coming back from the payment
  const billQuery = useQuery({
    queryKey: ['checkOutBill', reservationId],
    queryFn: async () => (await reservationsApi.checkOutBill(reservationId)).data,
    enabled: inHouse,
  });
  const refetchBill = billQuery.refetch;
  useFocusEffect(useCallback(() => { if (inHouse) refetchBill(); }, [inHouse, refetchBill]));
  const bill = billQuery.data;
  const restaurants: any[] = bill?.restaurants || [];
  const restaurantState = JSON.stringify(restaurants);
  const unchecked = restaurants.length > 0 && checkedFor !== restaurantState;

  const checkOut = useMutation({
    mutationFn: () =>
      frontdeskApi.checkOutReservation(reservationId, {
        key_cards_returned: Math.max(0, parseInt(keys, 10) || 0),
        ...(allowing ? { allow_unpaid: true, reason: reason.trim() } : {}),
        ...(restaurants.length > 0 ? { restaurant_checked: true } : {}),
      }),
    onSuccess: (resp: any) => {
      queryClient.invalidateQueries({ queryKey: ['reservations'] });
      queryClient.invalidateQueries({ queryKey: ['rooms'] });
      queryClient.invalidateQueries({ queryKey: ['departures'] });
      queryClient.invalidateQueries({ queryKey: ['inHouse'] });
      const warning = resp?.data?.warnings?.[0]?.message;
      Alert.alert(
        t('Checked out'),
        t('{name} has been checked out. The room is now marked dirty for housekeeping.', { name: guestName(res) }) + (warning ? `\n\n${tServer(warning)}` : ''),
      );
      navigation.goBack();
    },
    onError: (e: any) => {
      refetchBill();
      Alert.alert(t('Check-out failed'), e?.message || t('Please try again.'));
    },
  });

  // Nights that are not on the folio yet are put there first, so the whole bill can be paid
  const takePayment = useMutation({
    mutationFn: async () => (await reservationsApi.prepareCheckOut(reservationId)).data,
    onSuccess: (ready: any) =>
      navigation.navigate('PaymentScreen', { folioId: ready.folio_id, balance: ready.amount }),
    onError: (e: any) => Alert.alert(t('Could not open the bill'), e?.message || t('Please try again.')),
  });

  const confirm = () =>
    Alert.alert(t('Check out guest?'), roomNumber(res)
      ? t('Check out {name} from room {room}?', { name: guestName(res), room: roomNumber(res) })
      : t('Check out {name}?', { name: guestName(res) }), [
      { text: t('Cancel'), style: 'cancel' },
      { text: t('Check Out'), style: 'destructive', onPress: () => checkOut.mutate() },
    ]);

  if (resQuery.isLoading) return <Loading message={t('Loading reservation...')} />;
  if (resQuery.error || !res) return <ErrorMessage error={resQuery.error} message={t('Failed to load reservation')} onRetry={resQuery.refetch} />;

  if (!inHouse) {
    return <ErrorMessage message={t('Only checked-in guests can be checked out (this booking is {status}).', { status: tCode(res.status) })} />;
  }
  if (billQuery.isLoading) return <Loading message={t('Loading the bill...')} />;
  if (!bill) return <ErrorMessage error={billQuery.error} message={t('Failed to load the bill')} onRetry={refetchBill} />;

  const owes = toNumber(bill.amount) > 0;
  const orders: any[] = bill.open_orders || [];
  const nights: any[] = bill.unposted_nights || [];
  const blocked = owes || orders.length > 0;
  const canTakePayment = canAccessScreen('PaymentScreen');
  const busy = checkOut.isPending || takePayment.isPending;

  return (
    <ScrollView style={styles.container} keyboardShouldPersistTaps="handled">
      <Card style={styles.card}>
        <Card.Content>
          <Text variant="titleLarge">{guestName(res)}</Text>
          <Text variant="bodyMedium" style={styles.muted}>#{res.confirmation_number}</Text>
          <Text variant="bodyMedium">{t('Room: {room}', { room: roomNumber(res) || '—' })}</Text>
          <Text variant="bodyMedium">
            {`${displayDate(res.check_in_date)} → ${displayDate(res.check_out_date)} · ${t('{count} night(s)', { count: res.nights || 0 })}`}
          </Text>
          <Text variant="titleMedium" style={styles.total}>{t('Booking total: {amount}', { amount: money(res.total_amount) })}</Text>
        </Card.Content>
      </Card>

      {bill.billing && (
        <Card style={styles.card}>
          <Card.Content>
            <View style={styles.row}>
              <Text variant="titleMedium">{t('Still to pay')}</Text>
              <Text variant="titleMedium" style={owes ? styles.due : styles.paid}>{money(bill.amount)}</Text>
            </View>
            {owes && !!inSecondCurrency(bill.second_currency) && (
              <View style={styles.row}>
                <Text variant="bodyMedium">{t('In {currency}', { currency: bill.second_currency.currency })}</Text>
                <Text variant="bodyMedium">{inSecondCurrency(bill.second_currency)}</Text>
              </View>
            )}
            {(bill.folios || []).map((f: any) => (
              <View key={f.id} style={styles.row}>
                {canAccessScreen('FolioDetail') ? (
                  <Text variant="bodySmall" style={styles.link} accessibilityRole="link" accessibilityHint={t('Open the guest bill')}
                    onPress={() => navigation.navigate('FolioDetail', { folioId: f.id })}>{t('Folio {number}', { number: f.folio_number })}</Text>
                ) : <Text variant="bodySmall" style={styles.muted}>{t('Folio {number}', { number: f.folio_number })}</Text>}
                <Text variant="bodySmall" style={styles.muted}>{money(f.balance)}</Text>
              </View>
            ))}
            {nights.length > 0 && <Text variant="bodySmall" style={styles.heading}>{t('Nights not charged yet (counted above)')}</Text>}
            {nights.map((n) => (
              <View key={`${n.date}-${n.room}`} style={styles.row}>
                <Text variant="bodySmall">{displayDate(n.date)}{n.room ? ` · ${t('Room {number}', { number: n.room })}` : ''}</Text>
                <Text variant="bodySmall">{money(n.amount)}</Text>
              </View>
            ))}
            {orders.length > 0 && <Text variant="bodySmall" style={styles.heading}>{t('Restaurant orders not on the bill')}</Text>}
            {orders.map((o) => (
              <View key={o.id} style={styles.row}>
                <Text variant="bodySmall">{o.outlet} · {o.order_number}</Text>
                <Text variant="bodySmall">{money(o.total)}</Text>
              </View>
            ))}
            {orders.length > 0 && (
              <HelperText type="error" visible>{t('Post these orders to the room or have them paid before the guest leaves.')}</HelperText>
            )}
            {toNumber(bill.credit) > 0 && (
              <HelperText type="error" visible>
                {t('The hotel owes the guest {amount}. Refund it before the guest leaves, or the folio stays open until it is refunded.', { amount: money(bill.credit) })}
              </HelperText>
            )}
            {owes && !canTakePayment && (
              <HelperText type="info" visible>
                {t('Ask the cashier to take the payment on folio {number}, then check the guest out.', { number: bill.folio_number })}
              </HelperText>
            )}
            {blocked && !bill.can_allow_unpaid && (
              <HelperText type="info" visible>{t('Only a manager can let the guest leave without paying.')}</HelperText>
            )}
          </Card.Content>
        </Card>
      )}

      {restaurants.length > 0 && (
        <Card style={[styles.card, styles.warning]}>
          <Card.Content>
            {restaurants.map((r, n) => (
              <View key={n}>
                <Text variant="titleMedium">{r.restaurant}</Text>
                {!r.asked && <Text variant="bodyMedium">{t('Could not check the restaurant. Ask them before the guest leaves.')}</Text>}
                {(r.orders || []).length > 0 && <Text variant="bodySmall" style={styles.heading}>{t('Open orders that are not paid')}</Text>}
                {(r.orders || []).map((o: any) => (
                  <View key={o.number} style={styles.row}>
                    <Text variant="bodySmall">{o.number}</Text>
                    <Text variant="bodySmall">{money(o.total, r.currency)}</Text>
                  </View>
                ))}
                {(r.pending || []).length > 0 && <Text variant="bodySmall" style={styles.heading}>{t('Charges on their way to this bill')}</Text>}
                {(r.pending || []).map((p: any, i: number) => (
                  <Text key={i} variant="bodySmall" style={styles.amount}>{money(p.amount, r.currency)}</Text>
                ))}
              </View>
            ))}
            <Checkbox.Item
              label={t('I checked with the restaurant. The guest may leave.')}
              status={unchecked ? 'unchecked' : 'checked'}
              onPress={() => setCheckedFor(unchecked ? restaurantState : '')}
              position="leading"
              labelStyle={styles.checkLabel}
              style={styles.check}
            />
          </Card.Content>
        </Card>
      )}

      {(!blocked || allowing) && (
        <Card style={styles.card}>
          <Card.Content>
            <TextInput
              label={t('Key cards returned')}
              value={keys}
              onChangeText={(v) => setKeys(v.replace(/[^0-9]/g, ''))}
              keyboardType="number-pad"
              mode="outlined"
            />
            {blocked && (
              <>
                <TextInput
                  label={t('Reason for leaving without paying *')}
                  value={reason}
                  onChangeText={setReason}
                  maxLength={255}
                  multiline
                  mode="outlined"
                  style={styles.reason}
                />
                <HelperText type="info" visible>
                  {t('The debt stays open on the folio. Your name and the reason are recorded.')}
                </HelperText>
              </>
            )}
          </Card.Content>
        </Card>
      )}

      <View style={styles.actions}>
        {owes && !allowing && canTakePayment && (
          <Button mode="contained" icon="credit-card" onPress={() => takePayment.mutate()} loading={takePayment.isPending} disabled={busy}>
            {t('Take Payment')}
          </Button>
        )}
        {blocked && bill.can_allow_unpaid && !allowing && (
          <Button mode="outlined" onPress={() => setAllowing(true)} disabled={busy}>
            {t('Check Out Unpaid')}
          </Button>
        )}
        {(!blocked || allowing) && (
          <Button mode="contained" onPress={confirm} loading={checkOut.isPending} disabled={busy || unchecked || (blocked && !reason.trim())}>
            {blocked ? t('Allow and Check Out') : t('Check Out')}
          </Button>
        )}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.page },
  card: { margin: 16, marginBottom: 0 },
  link: { color: C.brand, textDecorationLine: 'underline' },
  muted: { color: C.muted, marginBottom: 4 },
  total: { marginTop: 8, fontWeight: '600' },
  row: { flexDirection: 'row', justifyContent: 'space-between', marginTop: 4 },
  heading: { marginTop: 12, fontWeight: '600' },
  due: { color: C.err, fontWeight: '600' },
  paid: { color: C.ok, fontWeight: '600' },
  reason: { marginTop: 12 },
  warning: { backgroundColor: C.warn100 },
  amount: { textAlign: 'right', marginTop: 4 },
  check: { paddingHorizontal: 0, marginTop: 8 },
  checkLabel: { textAlign: 'left' },
  actions: { margin: 16, gap: 8 },
});
