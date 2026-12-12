import React, { useState } from 'react';
import { View, StyleSheet, FlatList } from 'react-native';
import { Card, Text, Chip } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { useNavigation } from '@react-navigation/native';
import { format } from 'date-fns';
import { billingApi } from '../../services/apiServices';
import { ErrorMessage } from '../../components';
import { parseLocalDate } from '../../utils/dates';
import { money } from '../../utils/format';

const STATUS_FILTERS = [
  { value: 'all', label: 'All' },
  { value: 'ISSUED', label: 'Issued' },
  { value: 'DRAFT', label: 'Draft' },
  { value: 'PAID', label: 'Paid' },
];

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

const safeDate = (value: any) => {
  if (!value) return '-';
  // date-only values (invoice/due dates) are local calendar days
  const d = typeof value === 'string' ? parseLocalDate(value) : new Date(value);
  return isNaN(d.getTime()) ? '-' : format(d, 'MMM dd, yyyy');
};

export default function InvoiceListScreen() {
  const navigation = useNavigation();
  const [statusFilter, setStatusFilter] = useState('all');

  const { data, isLoading, isRefetching, error, refetch } = useQuery({
    queryKey: ['invoices', statusFilter],
    queryFn: async () => {
      const params = statusFilter !== 'all' ? { status: statusFilter } : undefined;
      const response = await billingApi.invoices.list(params);
      const body = response.data;
      return Array.isArray(body) ? body : body?.results || [];
    },
  });

  const invoices: any[] = data || [];

  const renderInvoice = ({ item }: { item: any }) => (
    <Card
      style={styles.card}
      onPress={() => (navigation as any).navigate('InvoiceDetail', { invoiceId: item.id })}
    >
      <Card.Content>
        <View style={styles.header}>
          <View style={styles.info}>
            <Text variant="titleMedium">{item.invoice_number}</Text>
            <Text variant="bodySmall" style={styles.subtitle}>
              {item.bill_to_name || item.customer_name || '-'}
            </Text>
          </View>
          <Chip
            style={{ backgroundColor: getStatusColor(item.status) }}
            textStyle={{ color: '#fff' }}
          >
            {item.status}
          </Chip>
        </View>
        <View style={styles.details}>
          <Text variant="bodySmall" style={styles.subtitle}>
            {safeDate(item.invoice_date)}
            {item.due_date ? `  ·  Due ${safeDate(item.due_date)}` : ''}
          </Text>
          <Text variant="titleMedium" style={styles.totalAmount}>
            ${money(item.total)}
          </Text>
        </View>
      </Card.Content>
    </Card>
  );

  if (isLoading) {
    return (
      <View style={styles.loading}>
        <Text>Loading invoices...</Text>
      </View>
    );
  }

  if (error) {
    return (
      <ErrorMessage
        error={error}
        message={(error as any)?.message || 'Failed to load invoices'}
        onRetry={refetch}
      />
    );
  }

  return (
    <View style={styles.container}>
      <View style={styles.filters}>
        {STATUS_FILTERS.map((f) => (
          <Chip
            key={f.value}
            selected={statusFilter === f.value}
            onPress={() => setStatusFilter(f.value)}
            style={styles.filterChip}
          >
            {f.label}
          </Chip>
        ))}
      </View>

      <FlatList
        data={invoices}
        renderItem={renderInvoice}
        keyExtractor={(item, index) => String(item.id ?? index)}
        contentContainerStyle={styles.listContent}
        refreshing={isRefetching}
        onRefresh={refetch}
        ListEmptyComponent={
          <View style={styles.emptyContainer}>
            <Text variant="bodyLarge" style={styles.emptyText}>
              No invoices found
            </Text>
          </View>
        }
      />
    </View>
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
  filters: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    paddingHorizontal: 16,
    paddingTop: 16,
    paddingBottom: 8,
    gap: 8,
  },
  filterChip: {
    marginRight: 4,
  },
  listContent: {
    padding: 16,
    paddingTop: 8,
    flexGrow: 1,
  },
  card: {
    marginBottom: 12,
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
  },
  info: {
    flex: 1,
    marginRight: 8,
  },
  subtitle: {
    color: '#666',
    marginTop: 4,
  },
  details: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginTop: 12,
  },
  totalAmount: {
    fontWeight: 'bold',
    color: '#2196f3',
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    paddingVertical: 48,
  },
  emptyText: {
    color: '#999',
  },
});
