/** The restaurant order behind a line on a guest's bill (to look at, and to print as a copy). */
import React from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { ActivityIndicator, Button, Divider, Modal, Portal, Text } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { billingApi } from '../services/apiServices';
import { displayDate } from '../utils/dates';
import { money, toNumber } from '../utils/format';
import { PrintDocument } from './PrintDocument';
import { t, tServer } from '../i18n';
import { C } from '../theme';

function Row({ label, value, strong }: { label: string; value?: string | null; strong?: boolean }) {
  if (!value) return null;
  return (
    <View style={styles.row}>
      <Text variant={strong ? 'titleMedium' : 'bodyMedium'} style={[styles.label, strong && styles.strong]}>{label}</Text>
      <Text variant={strong ? 'titleMedium' : 'bodyMedium'} style={styles.value}>{value}</Text>
    </View>
  );
}

const partText = (part: any): string => ({
  whole: t('The whole order was charged to this room.'),
  items: t('The bill was split by items. Only the items of this room are shown.'),
  equal_rest: t('What was left to pay of this order was shared equally: this room has share {person} of {people}. The items are those of the whole order.', part),
  equal: t('The bill was shared equally: this room has share {person} of {people}. The items are those of the whole order.', part),
  amount: t('Only a part of this order was charged to this room. The items are those of the whole order.'),
} as Record<string, string>)[part.kind] ?? '';

export function OrderDetails({ order }: { order: any }) {
  const { copy } = order;
  // Everything of the restaurant is in its own currency; only the line of the hotel bill is in the hotel's
  const price = (value: any) => money(value, order.currency);
  const when = (time?: string | null) => (time ? displayDate(time, true) : '');
  const place = copy?.table || { delivery: t('Delivery'), pickup: t('Pick up') }[copy?.type as string] || '';
  const items: any[] = copy ? copy.items : order.lines;
  const byItems = copy?.part.kind === 'items';
  const figures = copy && (
    <>
      <Row label={t('Subtotal')} value={price(copy.subtotal)} />
      {toNumber(copy.discount) > 0 && <Row label={t('Discount')} value={price(-toNumber(copy.discount))} />}
      {toNumber(copy.service_charge) > 0 && <Row label={t('Service charge')} value={price(copy.service_charge)} />}
      {toNumber(copy.delivery_fee) > 0 && <Row label={t('Delivery fee')} value={price(copy.delivery_fee)} />}
      {toNumber(copy.tax) > 0 && <Row label={t('Tax')} value={price(copy.tax)} />}
      <Row label={t('Order total')} value={price(copy.total)} />
    </>
  );
  return (
    <>
      {!!order.taken_back && (
        <View style={styles.back}>
          <Text variant="titleSmall">{t('This charge was taken back on {date}. The guest does not pay it.', { date: when(order.taken_back.at) })}</Text>
          {!!(order.taken_back.reason || order.taken_back.by) && (
            <Text variant="bodySmall">{[order.taken_back.reason, order.taken_back.by].filter(Boolean).join(', ')}</Text>
          )}
        </View>
      )}
      <Row label={t('Restaurant')} value={order.restaurant} />
      <Row label={t('Order')} value={order.order_number} />
      <Row label={t('Ordered')} value={when(copy?.placed_at)} />
      <Row label={t('Table')} value={place} />
      <Row label={t('Charged to the room')} value={when(order.charged_at)} />
      <Row label={t('Room and guest')} value={[t('Room {number}', { number: order.room }), order.guest].filter(Boolean).join(', ')} />
      <Row label={t('Cashier')} value={order.cashier} />
      <Divider style={styles.divider} />
      {copy ? <Text variant="bodySmall" style={styles.label}>{partText(copy.part)}</Text> : (
        <Text variant="bodySmall" style={styles.warning}>
          {tServer(order.missing)}{items.length ? ` ${t('Only the items that came with the charge are known.')}` : ''}
        </Text>
      )}
      {items.map((item, index) => (
        <View key={index} style={styles.item}>
          <View style={styles.name}>
            <Text variant="bodyMedium">{item.name}</Text>
            <Text variant="bodySmall" style={styles.label}>{copy ? `${item.qty} × ${price(item.price)}` : `× ${item.qty}`}</Text>
          </View>
          <Text variant="bodyMedium">{item.amount === null ? '' : price(item.amount)}</Text>
        </View>
      ))}
      {!!copy?.more && <Text variant="bodySmall">{t('{count} more items are not shown.', { count: copy.more })}</Text>}
      <Divider style={styles.divider} />
      {!byItems && figures}
      {byItems && copy.rest !== null && toNumber(copy.rest) !== 0 && (
        <Row label={t('Tax, fees, discounts and earlier payments')} value={price(copy.rest)} />
      )}
      <Row strong label={t('Charged to room {number}', { number: order.room })} value={price(order.amount)} />
      {toNumber(order.tax) > 0 && <Row label={t('Tax in this amount')} value={price(order.tax)} />}
      {order.currency !== order.currency_posted && (
        <>
          <Row label={t('Rate used for this charge')} value={order.rate_text} />
          <Row strong label={t('On the hotel bill')} value={money(order.amount_posted, order.currency_posted)} />
        </>
      )}
      {byItems && (
        <>
          <Text variant="titleSmall" style={styles.heading}>{t('The whole order')}</Text>
          {figures}
        </>
      )}
      {!!copy?.later && (
        <Text variant="bodySmall" style={copy.changed ? styles.warning : styles.label}>
          {t('The restaurant sent this order on {date}, after the charge. It is the order as it was then.', { date: when(copy.taken_at) })}
          {copy.changed ? ` ${t('The restaurant has changed it since the charge.')}` : ''}
        </Text>
      )}
      <Text variant="bodySmall" style={[styles.label, styles.heading]}>{t(order.not_fiscal ?? 'This is not a fiscal receipt.')}</Text>
    </>
  );
}

/** Opens over the bill; `chargeId` null: closed. */
export function RestaurantOrderModal({ chargeId, onClose }: { chargeId: number | null; onClose: () => void }) {
  const { data: order, error, isFetching, refetch } = useQuery({
    queryKey: ['restaurant-order', chargeId],
    queryFn: async () => (await billingApi.restaurantOrder(chargeId!)).data,
    enabled: !!chargeId,
    retry: false,
  });
  return (
    <Portal>
      <Modal visible={!!chargeId} onDismiss={onClose} contentContainerStyle={styles.sheet}>
        <Text variant="titleLarge" style={styles.title}>{t('Restaurant order')}</Text>
        <ScrollView>
          {isFetching && !order && <ActivityIndicator accessibilityLabel={t('Loading the order...')} />}
          {!!error && !order && <Text style={styles.warning}>{(error as any)?.message || t('The order could not be loaded.')}</Text>}
          {!!order && <OrderDetails order={order} />}
          {!!order && (
            <View style={styles.print}>
              <PrintDocument papers load={(lang, paper) => billingApi.orderPdf(chargeId!, lang, paper)}
                note={t('The paper says COPY. Each time it is written down who made the copy.')} />
            </View>
          )}
        </ScrollView>
        <View style={styles.actions}>
          {(!!error || !!order?.again) && <Button onPress={() => refetch()} loading={isFetching} disabled={isFetching}>{t('Try again')}</Button>}
          <Button mode="contained" onPress={onClose}>{t('Close')}</Button>
        </View>
      </Modal>
    </Portal>
  );
}

const styles = StyleSheet.create({
  sheet: { backgroundColor: C.white, margin: 12, padding: 16, borderRadius: 16, maxHeight: '90%', flexShrink: 1 },
  title: { marginBottom: 8 },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: 12, paddingVertical: 2 },
  label: { color: C.muted, flexShrink: 1 },
  strong: { color: C.ink },
  value: { textAlign: 'right', flexShrink: 1 },
  item: { flexDirection: 'row', justifyContent: 'space-between', gap: 12, paddingVertical: 4 },
  name: { flex: 1 },
  divider: { marginVertical: 8 },
  heading: { marginTop: 10 },
  warning: { color: C.err },
  back: { borderWidth: 1, borderColor: C.err, borderRadius: 8, padding: 8, marginBottom: 8 },
  print: { marginTop: 12 },
  actions: { flexDirection: 'row', justifyContent: 'flex-end', gap: 8, marginTop: 12 },
});
