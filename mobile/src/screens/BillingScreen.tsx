import React, { useState } from 'react';
import { View, StyleSheet, ScrollView, RefreshControl } from 'react-native';
import { Text, Card, Button, Chip, DataTable, Portal, Modal } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { billingApi } from '../services/apiServices';
import { Loading, ErrorMessage } from '../components';
import { money, toNumber } from '../utils/format';
import { useNavigation } from '@react-navigation/native';

export default function BillingScreen() {
  const navigation = useNavigation();
  const [refreshing, setRefreshing] = useState(false);
  const [selectedInvoice, setSelectedInvoice] = useState<any>(null);
  
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['invoices'],
    queryFn: async () => {
      const body = (await billingApi.invoices.list()).data;
      return Array.isArray(body) ? body : body?.results || [];
    },
  });
  const invoices: any[] = data || [];
  // Invoices that are not paid/cancelled are still due
  const totalDue = invoices
    .filter((inv) => inv.status !== 'PAID' && inv.status !== 'CANCELLED')
    .reduce((sum, inv) => sum + toNumber(inv.total), 0);

  const onRefresh = async () => {
    setRefreshing(true);
    await refetch();
    setRefreshing(false);
  };

  const getStatusColor = (status: string) => {
    const colors: any = {
      PAID: '#4caf50',
      ISSUED: '#2196f3',
      OVERDUE: '#f44336',
      DRAFT: '#9e9e9e',
      CANCELLED: '#757575',
    };
    return colors[status] || '#9e9e9e';
  };

  if (isLoading) return <Loading message="Loading invoices..." />;
  if (error) return <ErrorMessage error={error} message="Failed to load invoices" onRetry={refetch} />;

  return (
    <View style={styles.container}>
      <ScrollView
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
      >
        {/* Summary Cards */}
        <View style={styles.summaryContainer}>
          <Card style={styles.summaryCard}>
            <Card.Content>
              <Text variant="titleSmall">Total Due</Text>
              <Text variant="headlineMedium" style={styles.amount}>
                ${money(totalDue)}
              </Text>
            </Card.Content>
          </Card>
          
          <Card style={styles.summaryCard}>
            <Card.Content>
              <Text variant="titleSmall">Paid Today</Text>
              <Text variant="headlineMedium" style={[styles.amount, styles.successText]}>
                $0.00
              </Text>
            </Card.Content>
          </Card>
        </View>

        {/* Invoices List */}
        <Card style={styles.card}>
          <Card.Title title="Recent Invoices" />
          <Card.Content>
            <DataTable>
              <DataTable.Header>
                <DataTable.Title>Invoice #</DataTable.Title>
                <DataTable.Title>Guest</DataTable.Title>
                <DataTable.Title numeric>Amount</DataTable.Title>
                <DataTable.Title>Status</DataTable.Title>
              </DataTable.Header>

              {invoices.slice(0, 10).map((invoice: any) => (
                <DataTable.Row 
                  key={invoice.id}
                  onPress={() => setSelectedInvoice(invoice)}
                >
                  <DataTable.Cell>{invoice.invoice_number}</DataTable.Cell>
                  <DataTable.Cell>{invoice.bill_to_name || '-'}</DataTable.Cell>
                  <DataTable.Cell numeric>${money(invoice.total)}</DataTable.Cell>
                  <DataTable.Cell>
                    <Chip 
                      style={{ backgroundColor: getStatusColor(invoice.status) }}
                      textStyle={{ color: 'white', fontSize: 10 }}
                    >
                      {invoice.status}
                    </Chip>
                  </DataTable.Cell>
                </DataTable.Row>
              ))}
            </DataTable>
          </Card.Content>
        </Card>
      </ScrollView>

      {/* Invoice Detail Modal */}
      <Portal>
        <Modal
          visible={!!selectedInvoice}
          onDismiss={() => setSelectedInvoice(null)}
          contentContainerStyle={styles.modal}
        >
          {selectedInvoice && (
            <Card>
              <Card.Title title={`Invoice ${selectedInvoice.invoice_number}`} />
              <Card.Content>
                <Text variant="bodyLarge">Bill To: {selectedInvoice.bill_to_name || '-'}</Text>
                <Text>Invoice Date: {selectedInvoice.invoice_date || '-'}</Text>
                <Text>Due Date: {selectedInvoice.due_date || '-'}</Text>
                <View style={styles.divider} />
                <Text variant="titleMedium">Subtotal: ${money(selectedInvoice.subtotal)}</Text>
                <Text>Tax: ${money(selectedInvoice.tax_amount)}</Text>
                <Text style={styles.balanceText}>
                  Total: ${money(selectedInvoice.total)}
                </Text>
              </Card.Content>
              <Card.Actions>
                <Button onPress={() => setSelectedInvoice(null)}>Close</Button>
                <Button
                  mode="contained"
                  disabled={selectedInvoice.status === 'PAID' || selectedInvoice.status === 'CANCELLED'}
                  onPress={() => {
                    const invoiceId = selectedInvoice.id;
                    setSelectedInvoice(null);
                    (navigation as any).navigate('PaymentScreen', {
                      invoiceId,
                      balance: toNumber(selectedInvoice.total),
                    });
                  }}
                >
                  Process Payment
                </Button>
              </Card.Actions>
            </Card>
          )}
        </Modal>
      </Portal>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  summaryContainer: {
    flexDirection: 'row',
    padding: 16,
    gap: 12,
  },
  summaryCard: {
    flex: 1,
  },
  amount: {
    marginTop: 8,
    fontWeight: 'bold',
  },
  successText: {
    color: '#4caf50',
  },
  card: {
    margin: 16,
    marginTop: 0,
  },
  modal: {
    backgroundColor: 'white',
    padding: 20,
    margin: 20,
  },
  divider: {
    height: 1,
    backgroundColor: '#e0e0e0',
    marginVertical: 12,
  },
  balanceText: {
    color: '#f44336',
    fontWeight: 'bold',
    marginTop: 4,
  },
});
