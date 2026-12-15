import React, { useState } from 'react';
import { View, StyleSheet, FlatList } from 'react-native';
import { Card, Text, Chip } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { useNavigation } from '@react-navigation/native';
import { billingApi } from '../../services/apiServices';
import { ErrorMessage } from '../../components';
import { money } from '../../utils/format';
import { StatusBadge } from '../../components/StatusBadge';
import { msg, t, tCode } from '../../i18n';
import { displayDate } from '../../utils/dates';
import { C } from '../../theme';

const STATUS_FILTERS = [
  { value: 'all', label: msg('All') },
  { value: 'ISSUED', label: msg('Issued') },
  { value: 'DRAFT', label: msg('Draft') },
  { value: 'PAID', label: msg('Paid') },
];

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
          <StatusBadge code={item.status}>{tCode(item.status)}</StatusBadge>
        </View>
        <View style={styles.details}>
          <Text variant="bodySmall" style={styles.subtitle}>
            {displayDate(item.invoice_date)}
            {item.due_date ? `  ·  ${t('Due {date}', { date: displayDate(item.due_date) })}` : ''}
          </Text>
          <Text variant="titleMedium" style={styles.totalAmount}>
            {money(item.total)}
          </Text>
        </View>
      </Card.Content>
    </Card>
  );

  if (isLoading) {
    return (
      <View style={styles.loading}>
        <Text>{t('Loading invoices...')}</Text>
      </View>
    );
  }

  if (error) {
    return (
      <ErrorMessage
        error={error}
        message={(error as any)?.message || t('Failed to load invoices')}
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
            mode={statusFilter === f.value ? 'flat' : 'outlined'}
            onPress={() => setStatusFilter(f.value)}
            style={styles.filterChip}
          >
            {t(f.label)}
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
              {t('No invoices found')}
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
    backgroundColor: C.page,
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
    color: C.muted,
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
    color: C.sky,
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    paddingVertical: 48,
  },
  emptyText: {
    color: C.muted,
  },
});
