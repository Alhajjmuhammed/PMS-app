import React, { useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { Card, Divider, Text } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { useRoute } from '@react-navigation/native';
import { billingApi } from '../../services/apiServices';
import { ErrorMessage, Loading } from '../../components';
import { BillLines } from '../../components/BillLines';
import { InvoiceHotel } from '../../components/InvoiceHotel';
import { PrintDocument } from '../../components/PrintDocument';
import { RestaurantOrderModal } from '../../components/RestaurantOrder';
import { displayDate } from '../../utils/dates';
import { money, toNumber } from '../../utils/format';
import { t } from '../../i18n';
import { C } from '../../theme';

/** The guest's bill of a folio: the same document as the web page and the PDF, also before there is an invoice. */
export default function FolioDetailScreen() {
  const { folioId } = useRoute<any>().params ?? {};
  const [orderOf, setOrderOf] = useState<number | null>(null);   // the restaurant charge whose order is open
  const { data: doc, isLoading, error, refetch } = useQuery({
    queryKey: ['folio', folioId, 'document'],
    queryFn: async () => (await billingApi.folios.document(folioId)).data,
    enabled: !!folioId,
  });

  if (!folioId) return <ErrorMessage message={t('No folio selected')} />;
  if (isLoading) return <Loading message={t('Loading the bill...')} />;
  if (error || !doc) return <ErrorMessage error={error} message={t('Failed to load the bill')} onRetry={refetch} />;

  const amount = (value: any) => money(value, doc.currency);
  const row = (label: string, value: string, strong = false) => (
    <View key={label} style={styles.row}>
      <Text variant={strong ? 'titleMedium' : 'bodyMedium'} style={[styles.label, strong && styles.strong]}>{label}</Text>
      <Text variant={strong ? 'titleMedium' : 'bodyMedium'} style={styles.value}>{value}</Text>
    </View>
  );
  const { stay, second } = doc;
  const balance = toNumber(doc.balance);
  const refunded = toNumber(doc.refunded);

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      <RestaurantOrderModal chargeId={orderOf} onClose={() => setOrderOf(null)} />
      <InvoiceHotel doc={doc} />

      <Card style={styles.card}>
        <Card.Content>
          <Text variant="headlineSmall">{doc.folio_number}</Text>
          <Text variant="bodyMedium" style={styles.label}>{doc.bill_to?.guest || doc.bill_to?.name}</Text>
          <Divider style={styles.divider} />
          {!!doc.number && row(t('Invoice'), doc.number)}
          {!!stay?.rooms?.length && row(t('Room:'), stay.rooms.join(', '))}
          {!!stay && row(t('Check-in:'), displayDate(stay.check_in))}
          {!!stay && row(t('Check-out:'), displayDate(stay.check_out))}
        </Card.Content>
      </Card>

      <Card style={styles.card}>
        <Card.Content>
          {doc.lines.length ? <BillLines lines={doc.lines} currency={doc.currency} onOrder={setOrderOf} />
            : <Text variant="bodyMedium" style={styles.label}>{t('No charges')}</Text>}
          {!!doc.restaurant_receipt && <Text variant="bodySmall" style={styles.label}>{t(doc.restaurant_receipt)}</Text>}
          <Divider style={styles.divider} />
          {!!doc.discount_total && row(t('Discount (included):'), amount(doc.discount_total))}
          {row(t('Subtotal:'), amount(doc.subtotal))}
          {doc.taxes.map((tax: any) => row(
            tax.detail ? `${t(tax.name)}: ${t(tax.detail.text, tax.detail.values)}`
              : t('{tax} on {amount}', { tax: `${t(tax.name)}${tax.rate ? ` ${tax.rate}%` : ''}`, amount: amount(tax.taxable) }),
            amount(tax.amount)))}
          {row(t('Total:'), amount(doc.total), true)}
          {!!second && row(t('Total in {currency} ({rate}):', { currency: second.currency, rate: second.rate_text }), money(second.total, second.currency))}
          {row(t('Paid:'), amount(toNumber(doc.paid) + refunded))}
          {refunded !== 0 && row(t('Refunded:'), amount(-refunded))}
          {row(balance < 0 ? t('Hotel owes the guest:') : t('Balance Due:'), amount(Math.abs(balance)), true)}
          {!!second && balance !== 0 && row(t('Balance in {currency}:', { currency: second.currency }), money(Math.abs(toNumber(second.balance)), second.currency))}
        </Card.Content>
      </Card>

      {doc.payments.length > 0 && (
        <Card style={styles.card}>
          <Card.Content>
            <Text variant="titleMedium" style={styles.heading}>{t('Payment History')}</Text>
            {doc.payments.map((p: any, i: number) => (
              <View key={i} style={styles.row}>
                <View style={styles.payment}>
                  <Text variant="bodyMedium">
                    {[p.refund && t('Refund'), ...p.method.split(' · ').map((x: string) => t(x))].filter(Boolean).join(' · ')}{p.status ? ` (${t(p.status)})` : ''}
                  </Text>
                  <Text variant="bodySmall" style={styles.label}>{[displayDate(p.date.replace(' ', 'T'), true), p.reference].filter(Boolean).join(' · ')}</Text>
                  {!!p.received && (
                    <Text variant="bodySmall" style={styles.label}>
                      {`${p.refund ? t('Given back') : t('Received')} ${money(Math.abs(toNumber(p.received.amount)), p.received.currency)} (${p.received.rate_text})`}
                    </Text>
                  )}
                </View>
                <Text variant="bodyMedium" style={[styles.value, !p.counts && styles.off]}>{amount(p.amount)}</Text>
              </View>
            ))}
          </Card.Content>
        </Card>
      )}

      <Card style={styles.card}>
        <Card.Content>
          <PrintDocument load={(lang) => billingApi.folioPdf(folioId, lang)} />
        </Card.Content>
      </Card>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.page },
  content: { paddingBottom: 24 },
  card: { margin: 16, marginBottom: 0 },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: 12, paddingVertical: 4 },
  label: { color: C.muted, flexShrink: 1 },
  strong: { color: C.ink, fontWeight: 'bold' },
  value: { textAlign: 'right', flexShrink: 1 },
  heading: { marginBottom: 8, fontWeight: '600' },
  divider: { marginVertical: 12 },
  payment: { flexShrink: 1 },
  off: { color: C.muted, textDecorationLine: 'line-through' },
});
