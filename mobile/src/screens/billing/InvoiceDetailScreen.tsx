import React from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Card, Text, Button, Chip, Divider, DataTable } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { billingApi } from '../../services/apiServices';
import { useNavigation, useRoute } from '@react-navigation/native';
import { format } from 'date-fns';
import { ErrorMessage } from '../../components';
import { InvoiceHotel } from '../../components/InvoiceHotel';
import { parseLocalDate } from '../../utils/dates';
import { money, toNumber } from '../../utils/format';
import { inSecondCurrency, paymentLine } from '../../utils/payments';
import { usePermissions } from '../../hooks/usePermissions';

const safeDate = (value: any, pattern: string) => {
  if (!value) return '-';
  // date-only values (invoice/due dates) are local calendar days
  const d = typeof value === 'string' ? parseLocalDate(value) : new Date(value);
  return isNaN(d.getTime()) ? '-' : format(d, pattern);
};

export default function InvoiceDetailScreen() {
  const navigation = useNavigation();
  const route = useRoute<any>();
  const invoiceId = route.params?.invoiceId;
  const { canDo, canAccessScreen } = usePermissions();
  const queryClient = useQueryClient();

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
      Alert.alert('Folio closed');
    },
    onError: (e: any) => Alert.alert('Could not close folio', e?.message || 'Please try again.'),
  });

  if (!invoiceId) {
    return <ErrorMessage message="No invoice selected" />;
  }
  if (isLoading) {
    return (
      <View style={styles.loading}>
        <Text>Loading...</Text>
      </View>
    );
  }
  if (error || !invoice) {
    return <ErrorMessage error={error} message={(error as any)?.message || 'Failed to load invoice'} onRetry={refetch} />;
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

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'PAID':
        return '#4caf50';
      case 'ISSUED':
        return '#2196f3';
      case 'DRAFT':
        return '#ff9800';
      case 'CANCELLED':
        return '#9e9e9e';
      default:
        return '#757575';
    }
  };

  return (
    <ScrollView style={styles.container}>
      <InvoiceHotel doc={doc} />

      {/* Invoice Header */}
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <View>
              <Text variant="headlineSmall">{invoice.invoice_number}</Text>
              <Text variant="bodySmall" style={styles.subtitle}>
                {invoice.bill_to_name || folio?.guest_name || ''}
              </Text>
            </View>
            <Chip
              style={{ backgroundColor: getStatusColor(invoice.status) }}
              textStyle={{ color: '#fff' }}
            >
              {invoice.status}
            </Chip>
          </View>

          <Divider style={styles.divider} />

          <View style={styles.detailRow}>
            <Text variant="bodyMedium" style={styles.label}>Invoice Date:</Text>
            <Text variant="bodyMedium">{safeDate(invoice.invoice_date, 'MMM dd, yyyy')}</Text>
          </View>

          <View style={styles.detailRow}>
            <Text variant="bodyMedium" style={styles.label}>Due Date:</Text>
            <Text variant="bodyMedium">{safeDate(invoice.due_date, 'MMM dd, yyyy')}</Text>
          </View>

          {!!folio?.folio_number && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>Folio:</Text>
              <Text variant="bodyMedium">{folio.folio_number}</Text>
            </View>
          )}

          {!!folio?.room_number && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>Room:</Text>
              <Text variant="bodyMedium">{String(folio.room_number)}</Text>
            </View>
          )}
        </Card.Content>
      </Card>

      {/* Line Items */}
      <Card style={styles.card}>
        <Card.Content>
          <Text variant="titleMedium" style={styles.sectionTitle}>
            Line Items
          </Text>
          <DataTable>
            <DataTable.Header>
              <DataTable.Title>Description</DataTable.Title>
              <DataTable.Title numeric>Qty</DataTable.Title>
              <DataTable.Title numeric>Amount</DataTable.Title>
            </DataTable.Header>

            {lines.map((item: any, index: number) => (
              <DataTable.Row key={item.id ?? index}>
                <DataTable.Cell>{item.description || '-'}</DataTable.Cell>
                <DataTable.Cell numeric>{String(item.quantity ?? 1)}</DataTable.Cell>
                <DataTable.Cell numeric>{money(item.amount)}</DataTable.Cell>
              </DataTable.Row>
            ))}
          </DataTable>
          {[...new Set(lines.map((l: any) => l.note).filter(Boolean))].map((note: any) => (
            <Text key={note} variant="bodySmall" style={styles.label}>{note}</Text>
          ))}
          {!!doc?.restaurant_receipt && <Text variant="bodySmall" style={styles.label}>{doc.restaurant_receipt}</Text>}

          <Divider style={styles.divider} />

          {!!doc?.discount_total && (
            <View style={styles.totalRow}>
              <Text variant="bodyMedium" style={styles.label}>Discount (included):</Text>
              <Text variant="bodyMedium">{money(doc.discount_total)}</Text>
            </View>
          )}

          <View style={styles.totalRow}>
            <Text variant="bodyMedium" style={styles.label}>Subtotal:</Text>
            <Text variant="bodyMedium">{money(invoice.subtotal)}</Text>
          </View>

          {toNumber(invoice.tax_amount) > 0 && (
            <View style={styles.totalRow}>
              <Text variant="bodyMedium" style={styles.label}>Tax:</Text>
              <Text variant="bodyMedium">{money(invoice.tax_amount)}</Text>
            </View>
          )}

          {/* the split is of the folio's current charges: only when the invoice still matches them */}
          {!doc?.invoiced_total && (doc?.taxes ?? []).map((t: any) => (
            <View key={t.name} style={styles.totalRow}>
              <Text variant="bodySmall" style={styles.label}>
                {`   ${t.name}${t.rate ? ` ${t.rate}%` : ''} on ${money(t.taxable, doc.currency)}`}
              </Text>
              <Text variant="bodySmall" style={styles.label}>{money(t.amount, doc.currency)}</Text>
            </View>
          ))}

          <View style={styles.totalRow}>
            <Text variant="titleLarge" style={styles.totalLabel}>Total:</Text>
            <Text variant="titleLarge" style={styles.totalAmount}>
              {money(total)}
            </Text>
          </View>

          {!!doc?.second && !doc.invoiced_total && (
            <View style={styles.totalRow}>
              <Text variant="bodyMedium" style={styles.label}>Total in {doc.second.currency} ({doc.second.rate_text}):</Text>
              <Text variant="bodyMedium">{money(doc.second.total, doc.second.currency)}</Text>
            </View>
          )}

          {(paid !== 0 || refunded !== 0 || balance < 0) && (
            <>
              <View style={styles.totalRow}>
                <Text variant="bodyMedium" style={styles.label}>Paid:</Text>
                <Text variant="bodyMedium" style={styles.paidAmount}>
                  {money(paid + refunded)}
                </Text>
              </View>
              {refunded !== 0 && (
                <View style={styles.totalRow}>
                  <Text variant="bodyMedium" style={styles.label}>Refunded:</Text>
                  <Text variant="bodyMedium">{money(-refunded)}</Text>
                </View>
              )}
              <View style={styles.totalRow}>
                <Text variant="titleMedium" style={styles.label}>
                  {balance < 0 ? 'Hotel owes the guest:' : 'Balance Due:'}
                </Text>
                <Text variant="titleMedium" style={styles.balanceAmount}>
                  {money(Math.abs(balance))}
                </Text>
              </View>
            </>
          )}
          {balance > 0 && !!inSecondCurrency(folio?.second_currency) && (
            <View style={styles.totalRow}>
              <Text variant="bodyMedium" style={styles.label}>Balance in {folio.second_currency.currency}:</Text>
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
              Payment History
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
                    {safeDate(payment.payment_date, 'MMM dd, yyyy HH:mm')}
                  </Text>
                  {!!line.received && <Text variant="bodySmall" style={styles.paymentDate}>{line.received}</Text>}
                  {!!payment.reference && (
                    <Text variant="bodySmall" style={styles.paymentRef}>
                      Ref: {payment.reference}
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
            Record Payment
          </Button>
        )}
        {folio?.status === 'OPEN' && canDo('folio.close') && (
          <Button
            mode="outlined"
            onPress={() =>
              Alert.alert('Close folio?', 'The folio must have a zero balance.', [
                { text: 'Keep open', style: 'cancel' },
                { text: 'Close folio', onPress: () => closeFolio.mutate() },
              ])
            }
            loading={closeFolio.isPending}
            disabled={closeFolio.isPending}
            icon="lock"
            style={styles.button}
          >
            Close Folio
          </Button>
        )}
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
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
  },
  subtitle: {
    color: '#666',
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
    color: '#666',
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
    color: '#2196f3',
  },
  paidAmount: {
    color: '#4caf50',
  },
  balanceAmount: {
    color: '#f44336',
    fontWeight: '600',
  },
  paymentItem: {
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: '#eee',
  },
  paymentHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    marginBottom: 4,
  },
  paymentAmount: {
    color: '#4caf50',
    fontWeight: '600',
  },
  paymentTitle: {
    flexShrink: 1,
    marginRight: 8,
  },
  refundAmount: {
    color: '#f44336',
  },
  voided: {
    color: '#999',
    textDecorationLine: 'line-through',
  },
  voidNote: {
    color: '#f44336',
  },
  paymentDate: {
    color: '#666',
  },
  paymentRef: {
    color: '#999',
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
