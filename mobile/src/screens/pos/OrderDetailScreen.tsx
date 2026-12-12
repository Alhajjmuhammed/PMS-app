import React from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Card, Text, Chip, Divider, DataTable, Button } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { posApi } from '../../services/apiServices';
import { useRoute } from '@react-navigation/native';
import { format } from 'date-fns';
import { ErrorMessage } from '../../components';
import { money, toNumber } from '../../utils/format';
import { usePermissions } from '../../hooks/usePermissions';

const safeDate = (value: any, pattern: string) => {
  if (!value) return '-';
  const d = new Date(value);
  return isNaN(d.getTime()) ? '-' : format(d, pattern);
};

export default function OrderDetailScreen() {
  const { canDo } = usePermissions();
  const route = useRoute<any>();
  const orderId = route.params?.orderId;

  const { data: order, isLoading, error, refetch } = useQuery({
    queryKey: ['posOrder', orderId],
    queryFn: async () => (await posApi.getOrderDetail(orderId)).data,
    enabled: !!orderId,
  });

  const queryClient = useQueryClient();
  const closeOrder = useMutation({
    mutationFn: () => posApi.orders.close(orderId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['posOrder', orderId] });
      queryClient.invalidateQueries({ queryKey: ['posOrders'] });
    },
    onError: (e: any) => Alert.alert('Could not close order', e?.message || 'Please try again.'),
  });

  const askClose = () =>
    Alert.alert('Close order?', 'Closed orders can no longer be changed.', [
      { text: 'Keep Open', style: 'cancel' },
      { text: 'Close Order', onPress: () => closeOrder.mutate() },
    ]);

  if (!orderId) {
    return <ErrorMessage message="No order selected" />;
  }
  if (isLoading) {
    return (
      <View style={styles.loading}>
        <Text>Loading...</Text>
      </View>
    );
  }
  if (error || !order) {
    return <ErrorMessage error={error} message={(error as any)?.message || 'Failed to load order'} onRetry={refetch} />;
  }

  const items: any[] = (Array.isArray(order.items) ? order.items : []).filter((i: any) => !i.is_voided);

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'OPEN':
        return '#ff9800';
      case 'CLOSED':
        return '#4caf50';
      case 'VOIDED':
        return '#f44336';
      default:
        return '#9e9e9e';
    }
  };

  return (
    <ScrollView style={styles.container}>
      {/* Order Header */}
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <View>
              <Text variant="headlineSmall">{order.order_number}</Text>
              <Text variant="bodySmall" style={styles.subtitle}>
                {safeDate(order.created_at, 'MMM dd, yyyy HH:mm')}
              </Text>
            </View>
            <Chip
              style={{ backgroundColor: getStatusColor(order.status) }}
              textStyle={{ color: '#fff' }}
            >
              {order.status}
            </Chip>
          </View>

          <Divider style={styles.divider} />

          {!!order.guest_name && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>Guest:</Text>
              <Text variant="bodyMedium">{order.guest_name}</Text>
            </View>
          )}

          {!!order.room_number && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>Room:</Text>
              <Text variant="bodyMedium">{order.room_number}</Text>
            </View>
          )}

          {!!order.outlet_name && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>Outlet:</Text>
              <Text variant="bodyMedium">{order.outlet_name}</Text>
            </View>
          )}

          {!!order.table_number && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>Table:</Text>
              <Text variant="bodyMedium">{order.table_number}</Text>
            </View>
          )}

          {!!order.server_name && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>Served By:</Text>
              <Text variant="bodyMedium">{order.server_name}</Text>
            </View>
          )}
        </Card.Content>
      </Card>

      {/* Order Items */}
      <Card style={styles.card}>
        <Card.Content>
          <Text variant="titleMedium" style={styles.sectionTitle}>
            Order Items
          </Text>
          <DataTable>
            <DataTable.Header>
              <DataTable.Title>Item</DataTable.Title>
              <DataTable.Title numeric>Qty</DataTable.Title>
              <DataTable.Title numeric>Price</DataTable.Title>
            </DataTable.Header>

            {items.map((item: any, index: number) => (
              <DataTable.Row key={item.id ?? index}>
                <DataTable.Cell>
                  <View>
                    <Text>{item.menu_item_name || item.item_name || '-'}</Text>
                    {!!item.notes && (
                      <Text variant="bodySmall" style={styles.itemNotes}>
                        {item.notes}
                      </Text>
                    )}
                  </View>
                </DataTable.Cell>
                <DataTable.Cell numeric>{String(item.quantity ?? 0)}</DataTable.Cell>
                <DataTable.Cell numeric>${money(item.amount ?? toNumber(item.unit_price) * toNumber(item.quantity))}</DataTable.Cell>
              </DataTable.Row>
            ))}
          </DataTable>

          <Divider style={styles.divider} />

          <View style={styles.totalRow}>
            <Text variant="bodyMedium" style={styles.label}>Subtotal:</Text>
            <Text variant="bodyMedium">${money(order.subtotal)}</Text>
          </View>

          {toNumber(order.tax_amount) > 0 && (
            <View style={styles.totalRow}>
              <Text variant="bodyMedium" style={styles.label}>Tax:</Text>
              <Text variant="bodyMedium">${money(order.tax_amount)}</Text>
            </View>
          )}

          {toNumber(order.discount) > 0 && (
            <View style={styles.totalRow}>
              <Text variant="bodyMedium" style={styles.label}>Discount:</Text>
              <Text variant="bodyMedium" style={styles.discountAmount}>
                -${money(order.discount)}
              </Text>
            </View>
          )}

          <View style={styles.totalRow}>
            <Text variant="titleLarge" style={styles.totalLabel}>Total:</Text>
            <Text variant="titleLarge" style={styles.totalAmount}>
              ${money(order.total)}
            </Text>
          </View>
        </Card.Content>
      </Card>

      {/* Special Instructions */}
      {!!order.notes && (
        <Card style={styles.card}>
          <Card.Content>
            <Text variant="titleMedium" style={styles.sectionTitle}>
              Notes
            </Text>
            <Text variant="bodyMedium">{order.notes}</Text>
          </Card.Content>
        </Card>
      )}

      {/* Actions */}
      {order.status === 'OPEN' && canDo('posOrder.close') && (
        <View style={styles.actions}>
          <Button
            mode="contained"
            onPress={askClose}
            icon="check"
            loading={closeOrder.isPending}
            disabled={closeOrder.isPending}
            style={styles.button}
          >
            Close Order
          </Button>
        </View>
      )}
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
  itemNotes: {
    color: '#666',
    fontStyle: 'italic',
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
    color: '#4caf50',
  },
  discountAmount: {
    color: '#f44336',
  },
  actions: {
    padding: 16,
  },
  button: {
    marginBottom: 8,
  },
});
