import React, { useState } from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Card, Text, Button, Divider, DataTable } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { billingApi } from '../../services/apiServices';
import { useNavigation, useRoute } from '@react-navigation/native';
import { ErrorMessage } from '../../components';
import { InvoiceHotel } from '../../components/InvoiceHotel';
import { RestaurantOrderModal } from '../../components/RestaurantOrder';
import { money, toNumber } from '../../utils/format';
import { inSecondCurrency, paymentLine } from '../../utils/payments';
import { usePermissions } from '../../hooks/usePermissions';
import { StatusBadge } from '../../components/StatusBadge';
import { t, tCode, tServer } from '../../i18n';
import { displayDate } from '../../utils/dates';
import { C } from '../../theme';

/** The text of a line of the bill; the number of a restaurant order in it looks like a link (the row opens it). */
function LineText({ text, number }: { text: string; number?: string }) {
  if (!number) return <>{text}</>;
  const at = text.lastIndexOf(number);
  return (
    <>
      {at < 0 ? `${text} ` : text.slice(0, at)}
      <Text style={styles.orderLink}>{number}</Text>
      {at < 0 ? '' : text.slice(at + number.length)}
    </>
  );
}

export default function InvoiceDetailScreen() {
  const navigation = useNavigation();
  const route = useRoute<any>();
  const invoiceId = route.params?.invoiceId;
  const { canDo, canAccessScreen } = usePermissions();
  const queryClient = useQueryClient();
  const [orderOf, setOrderOf] = useState<number | null>(null);   // the restaurant charge whose order is open

  const { data: invoice, isLoading, error, refetch } = useQuery({
    queryKey: ['invoice', invoiceId],
    queryFn: async () => (await billingApi.getInvoiceDetail(invoiceId)).data,
    enabled: !!invoiceId,
  });

  // Line items and payments live on the invoice's folio
  const folioId = invoice?.folio;
  const { data: folio } = useQuery({
    queryKey: ['folio', folioId],
    queryFn: async () => (await billingApi.folios.get(folioId)).data,
    enabled: !!folioId,
  });

  // Hotel details (name, address, TIN, VRN) and the tax split, as on the printed invoice
  const { data: doc } = useQuery({
    queryKey: ['invoice', invoiceId, 'document'],
    queryFn: async () => (await billingApi.invoices.document(invoiceId)).data,
    enabled: !!invoiceId,
  });

  // Closing (settling) the folio of the invoice: billing.close
  const closeFolio = useMutation({
    mutationFn: () => billingApi.folios.close(folioId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['folio', folioId] });
      queryClient.invalidateQueries({ queryKey: ['invoice', invoiceId] });
      queryClient.invalidateQueries({ queryKey: ['invoices'] });
      Alert.alert(t('Folio closed'));
    },
    onError: (e: any) => Alert.alert(t('Could not close folio'), e?.message || t('Please try again.')),
  });

  if (!invoiceId) {
    return <ErrorMessage message={t('No invoice selected')} />;
  }
  if (isLoading) {
    return (
      <View style={styles.loading}>
        <Text>{t('Loading...')}</Text>
      </View>
    );
  }
  if (error || !invoice) {
    return <ErrorMessage error={error} message={(error as any)?.message || t('Failed to load invoice')} onRetry={refetch} />;
  }

  const total = toNumber(invoice.total);
  const paid = toNumber(folio?.total_payments);   // after refunds
  const refunded = toNumber(doc?.refunded);
  // the folio knows everything that was charged and paid, the invoice only its own total
  const balance = folio ? toNumber(folio.amount_due ?? folio.balance) : total - paid;
  const charges: any[] = Array.isArray(folio?.charges) ? folio.charges : [];
  // Lines, discounts and the second currency as on the printed invoice, once it is loaded
  const lines: any[] = doc?.lines ?? charges.map((c) => ({ ...c, description: c.description || c.charge_code_name, amount: c.total ?? c.amount }));
  const payments: any[] = Array.isArray(folio?.payments) ? folio.payments : [];


  return (
    <ScrollView style={styles.container}>
      <RestaurantOrderModal chargeId={orderOf} onClose={() => setOrderOf(null)} />
      <InvoiceHotel doc={doc} />

      {/* Invoice Header */}
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <View style={styles.headerText}>
              <Text variant="headlineSmall">{invoice.invoice_number}</Text>
              <Text variant="bodySmall" style={styles.subtitle}>
                {invoice.bill_to_name || folio?.guest_name || ''}
              </Text>
            </View>
            <StatusBadge code={invoice.status}>{tCode(invoice.status)}</StatusBadge>
          </View>

          <Divider style={styles.divider} />

          <View style={styles.detailRow}>
            <Text variant="bodyMedium" style={styles.label}>{t('Invoice Date:')}</Text>
            <Text variant="bodyMedium">{displayDate(invoice.invoice_date)}</Text>
          </View>

          <View style={styles.detailRow}>
            <Text variant="bodyMedium" style={styles.label}>{t('Due Date:')}</Text>
            <Text variant="bodyMedium">{displayDate(invoice.due_date)}</Text>
          </View>

          {!!folio?.folio_number && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Folio:')}</Text>
              <Text variant="bodyMedium">{folio.folio_number}</Text>
            </View>
          )}

          {!!folio?.room_number && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Room:')}</Text>
              <Text variant="bodyMedium">{String(folio.room_number)}</Text>
            </View>
          )}
        </Card.Content>
      </Card>

      {/* Line Items */}
      <Card style={styles.card}>
        <Card.Content>
          <Text variant="titleMedium" style={styles.sectionTitle}>
            {t('Line Items')}
          </Text>
          <DataTable>
            <DataTable.Header style={styles.row}>
              <DataTable.Title style={styles.wide}>{t('Description')}</DataTable.Title>
              <DataTable.Title numeric style={styles.narrow}>{t('Qty')}</DataTable.Title>
              <DataTable.Title numeric style={styles.amount}>{t('Amount')}</DataTable.Title>
            </DataTable.Header>

            {lines.map((item: any, index: number) => (
              <DataTable.Row key={item.id ?? index} style={styles.row} accessibilityRole={item.restaurant_charge ? 'button' : undefined}
                accessibilityHint={item.restaurant_charge ? t('Show order {number}', { number: item.order_number }) : undefined}
                onPress={item.restaurant_charge ? () => setOrderOf(item.restaurant_charge) : undefined}>
                {/* Not a DataTable.Cell: that is a switched-off button of its own */}
                <View style={[styles.cell, styles.wide]}>
                  {/* Own Text: a plain string is cut after one line, which hid the order number on a phone */}
                  <Text variant="bodyMedium" style={styles.lineText}>
                    <LineText text={tServer(item.description || '-')} number={item.restaurant_charge ? item.order_number : ''} />
                  </Text>
                </View>
                <DataTable.Cell numeric style={styles.narrow}>{String(item.quantity ?? 1)}</DataTable.Cell>
                <DataTable.Cell numeric style={styles.amount}>
                  {/* Own Text: a large amount goes to a second line, never "TZS 210,..." */}
                  <Text variant="bodyMedium" style={styles.amountText}>{money(item.amount)}</Text>
                </DataTable.Cell>
              </DataTable.Row>
            ))}
          </DataTable>
          {[...new Set(lines.map((l: any) => l.note).filter(Boolean))].map((note: any) => (
            <Text key={note} variant="bodySmall" style={styles.label}>{t(note)}</Text>
          ))}
          {!!doc?.restaurant_receipt && <Text variant="bodySmall" style={styles.label}>{t(doc.restaurant_receipt)}</Text>}

          <Divider style={styles.divider} />

          {!!doc?.discount_total && (
            <View style={styles.totalRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Discount (included):')}</Text>
              <Text variant="bodyMedium">{money(doc.discount_total)}</Text>
            </View>
          )}

          <View style={styles.totalRow}>
            <Text variant="bodyMedium" style={styles.label}>{t('Subtotal:')}</Text>
            <Text variant="bodyMedium">{money(invoice.subtotal)}</Text>
          </View>

          {toNumber(invoice.tax_amount) > 0 && (
            <View style={styles.totalRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Tax:')}</Text>
              <Text variant="bodyMedium">{money(invoice.tax_amount)}</Text>
            </View>
          )}

          {/* the split is of the folio's current charges: only when the invoice still matches them */}
          {!doc?.invoiced_total && (doc?.taxes ?? []).map((tax: any) => (
            <View key={tax.name} style={styles.totalRow}>
              <Text variant="bodySmall" style={styles.label}>
                {'   '}{tax.detail ? `${t(tax.name)}: ${t(tax.detail.text, tax.detail.values)}`
                  : t('{tax} on {amount}', { tax: `${t(tax.name)}${tax.rate ? ` ${tax.rate}%` : ''}`, amount: money(tax.taxable, doc.currency) })}
              </Text>
              <Text variant="bodySmall" style={styles.label}>{money(tax.amount, doc.currency)}</Text>
            </View>
          ))}

          <View style={styles.totalRow}>
            <Text variant="titleLarge" style={styles.totalLabel}>{t('Total:')}</Text>
            <Text variant="titleLarge" style={styles.totalAmount}>
              {money(total)}
            </Text>
          </View>

          {!!doc?.second && !doc.invoiced_total && (
            <View style={styles.totalRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Total in {currency} ({rate}):', { currency: doc.second.currency, rate: doc.second.rate_text })}</Text>
              <Text variant="bodyMedium">{money(doc.second.total, doc.second.currency)}</Text>
            </View>
          )}

          {(paid !== 0 || refunded !== 0 || balance < 0) && (
            <>
              <View style={styles.totalRow}>
                <Text variant="bodyMedium" style={styles.label}>{t('Paid:')}</Text>
                <Text variant="bodyMedium" style={styles.paidAmount}>
                  {money(paid + refunded)}
                </Text>
              </View>
              {refunded !== 0 && (
                <View style={styles.totalRow}>
                  <Text variant="bodyMedium" style={styles.label}>{t('Refunded:')}</Text>
                  <Text variant="bodyMedium">{money(-refunded)}</Text>
                </View>
              )}
              <View style={styles.totalRow}>
                <Text variant="titleMedium" style={styles.label}>
                  {balance < 0 ? t('Hotel owes the guest:') : t('Balance Due:')}
                </Text>
                <Text variant="titleMedium" style={styles.balanceAmount}>
                  {money(Math.abs(balance))}
                </Text>
              </View>
            </>
          )}
          {balance > 0 && !!inSecondCurrency(folio?.second_currency) && (
            <View style={styles.totalRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Balance in {currency}:', { currency: folio.second_currency.currency })}</Text>
              <Text variant="bodyMedium">{inSecondCurrency(folio.second_currency)}</Text>
            </View>
          )}
        </Card.Content>
      </Card>

      {/* Payment History */}
      {payments.length > 0 && (
        <Card style={styles.card}>
          <Card.Content>
            <Text variant="titleMedium" style={styles.sectionTitle}>
              {t('Payment History')}
            </Text>
            {payments.map((payment: any, index: number) => {
              const line = paymentLine(payment);
              const voided = line.kind === 'voided' && styles.voided;
              return (
                <View key={payment.id ?? index} style={styles.paymentItem}>
                  <View style={styles.paymentHeader}>
                    <Text variant="bodyMedium" style={[styles.paymentTitle, voided]}>{line.title}</Text>
                    <Text
                      variant="bodyMedium"
                      style={[styles.paymentAmount, line.kind === 'back' && styles.refundAmount, voided]}
                    >
                      {money(payment.amount)}
                    </Text>
                  </View>
                  <Text variant="bodySmall" style={styles.paymentDate}>
                    {displayDate(payment.payment_date, true)}
                  </Text>
                  {!!line.received && <Text variant="bodySmall" style={styles.paymentDate}>{line.received}</Text>}
                  {!!payment.reference && (
                    <Text variant="bodySmall" style={styles.paymentRef}>
                      {t('Ref: {reference}', { reference: payment.reference })}
                    </Text>
                  )}
                  {!!line.note && (
                    <Text variant="bodySmall" style={line.kind === 'voided' ? styles.voidNote : styles.paymentDate}>
                      {line.note}
                    </Text>
                  )}
                </View>
              );
            })}
          </Card.Content>
        </Card>
      )}

      {/* Actions */}
      <View style={styles.actions}>
        {/* The server takes a payment only while the invoice's folio is open */}
        {invoice.status !== 'PAID' && invoice.status !== 'CANCELLED' && folio?.status === 'OPEN'
          && canAccessScreen('PaymentScreen') && (
          <Button
            mode="contained"
            onPress={() =>
              (navigation as any).navigate('PaymentScreen', {
                invoiceId,
                folioId,
                balance,
              })
            }
            icon="credit-card"
            style={styles.button}
          >
            {t('Record Payment')}
          </Button>
        )}
        {folio?.status === 'OPEN' && canDo('folio.close') && (
          <Button
            mode="outlined"
            onPress={() =>
              Alert.alert(t('Close folio?'), t('The folio must have a zero balance.'), [
                { text: t('Keep open'), style: 'cancel' },
                { text: t('Close folio'), onPress: () => closeFolio.mutate() },
              ])
            }
            loading={closeFolio.isPending}
            disabled={closeFolio.isPending}
            icon="lock"
            style={styles.button}
          >
            {t('Close Folio')}
          </Button>
        )}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  wide: { flex: 2.4 },
  narrow: { flex: 0.7 },
  amount: { flex: 1.9, paddingLeft: 8 },
  amountText: { flexShrink: 1, textAlign: 'right' },
  row: { paddingHorizontal: 0 },
  lineText: { flexShrink: 1, paddingVertical: 6 },
  container: {
    flex: 1,
    backgroundColor: C.page,
  },
  loading: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
  },
  card: {
    margin: 16,
    marginBottom: 8,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
    flexWrap: 'wrap',
    gap: 8,
  },
  headerText: { flexShrink: 1 },
  subtitle: {
    color: C.muted,
    marginTop: 4,
  },
  divider: {
    marginVertical: 16,
  },
  detailRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 12,
  },
  label: {
    color: C.muted,
  },
  sectionTitle: {
    marginBottom: 12,
    fontWeight: '600',
  },
  totalRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: 8,
  },
  totalLabel: {
    fontWeight: 'bold',
  },
  totalAmount: {
    fontWeight: 'bold',
    color: C.sky,
  },
  paidAmount: {
    color: C.ok,
  },
  balanceAmount: {
    color: C.err,
    fontWeight: '600',
  },
  paymentItem: {
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: C.line,
  },
  paymentHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 4,
  },
  paymentAmount: {
    color: C.ok,
    fontWeight: '600',
  },
  cell: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  orderLink: {
    color: C.brand,
    textDecorationLine: 'underline',
  },
  paymentTitle: {
    flexShrink: 1,
    marginRight: 8,
  },
  refundAmount: {
    color: C.err,
  },
  voided: {
    color: C.muted,
    textDecorationLine: 'line-through',
  },
  voidNote: {
    color: C.err,
  },
  paymentDate: {
    color: C.muted,
  },
  paymentRef: {
    color: C.muted,
    fontSize: 12,
  },
  actions: {
    padding: 16,
    gap: 8,
  },
  button: {
    marginBottom: 8,
  },
});
