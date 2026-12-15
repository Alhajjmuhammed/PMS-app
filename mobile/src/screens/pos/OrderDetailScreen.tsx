import React from 'react';
import { View, StyleSheet, ScrollView, Alert } from 'react-native';
import { Card, Text, Divider, DataTable, Button } from 'react-native-paper';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { posApi } from '../../services/apiServices';
import { useRoute } from '@react-navigation/native';
import { ErrorMessage } from '../../components';
import { money, toNumber } from '../../utils/format';
import { usePermissions } from '../../hooks/usePermissions';
import { StatusBadge } from '../../components/StatusBadge';
import { t, tCode } from '../../i18n';
import { displayDate } from '../../utils/dates';
import { C } from '../../theme';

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
    onError: (e: any) => Alert.alert(t('Could not close order'), e?.message || t('Please try again.')),
  });

  const askClose = () =>
    Alert.alert(t('Close order?'), t('Closed orders can no longer be changed.'), [
      { text: t('Keep Open'), style: 'cancel' },
      { text: t('Close Order'), onPress: () => closeOrder.mutate() },
    ]);

  if (!orderId) {
    return <ErrorMessage message={t('No order selected')} />;
  }
  if (isLoading) {
    return (
      <View style={styles.loading}>
        <Text>{t('Loading...')}</Text>
      </View>
    );
  }
  if (error || !order) {
    return <ErrorMessage error={error} message={(error as any)?.message || t('Failed to load order')} onRetry={refetch} />;
  }

  const items: any[] = (Array.isArray(order.items) ? order.items : []).filter((i: any) => !i.is_voided);


  return (
    <ScrollView style={styles.container}>
      {/* Order Header */}
      <Card style={styles.card}>
        <Card.Content>
          <View style={styles.header}>
            <View>
              <Text variant="headlineSmall">{order.order_number}</Text>
              <Text variant="bodySmall" style={styles.subtitle}>
                {displayDate(order.created_at, true)}
              </Text>
            </View>
            <StatusBadge code={order.status}>{tCode(order.status)}</StatusBadge>
          </View>

          <Divider style={styles.divider} />

          {!!order.guest_name && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Guest:')}</Text>
              <Text variant="bodyMedium">{order.guest_name}</Text>
            </View>
          )}

          {!!order.room_number && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Room:')}</Text>
              <Text variant="bodyMedium">{order.room_number}</Text>
            </View>
          )}

          {!!order.outlet_name && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Outlet:')}</Text>
              <Text variant="bodyMedium">{order.outlet_name}</Text>
            </View>
          )}

          {!!order.table_number && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Table:')}</Text>
              <Text variant="bodyMedium">{order.table_number}</Text>
            </View>
          )}

          {!!order.server_name && (
            <View style={styles.detailRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Served By:')}</Text>
              <Text variant="bodyMedium">{order.server_name}</Text>
            </View>
          )}
        </Card.Content>
      </Card>

      {/* Order Items */}
      <Card style={styles.card}>
        <Card.Content>
          <Text variant="titleMedium" style={styles.sectionTitle}>
            {t('Order Items')}
          </Text>
          <DataTable>
            <DataTable.Header>
              <DataTable.Title>{t('Item')}</DataTable.Title>
              <DataTable.Title numeric>{t('Qty')}</DataTable.Title>
              <DataTable.Title numeric>{t('Price')}</DataTable.Title>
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
                <DataTable.Cell numeric>{money(item.amount ?? toNumber(item.unit_price) * toNumber(item.quantity))}</DataTable.Cell>
              </DataTable.Row>
            ))}
          </DataTable>

          <Divider style={styles.divider} />

          <View style={styles.totalRow}>
            <Text variant="bodyMedium" style={styles.label}>{t('Subtotal:')}</Text>
            <Text variant="bodyMedium">{money(order.subtotal)}</Text>
          </View>

          {toNumber(order.tax_amount) > 0 && (
            <View style={styles.totalRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Tax:')}</Text>
              <Text variant="bodyMedium">{money(order.tax_amount)}</Text>
            </View>
          )}

          {toNumber(order.discount) > 0 && (
            <View style={styles.totalRow}>
              <Text variant="bodyMedium" style={styles.label}>{t('Discount:')}</Text>
              <Text variant="bodyMedium" style={styles.discountAmount}>
                -{money(order.discount)}
              </Text>
            </View>
          )}

          <View style={styles.totalRow}>
            <Text variant="titleLarge" style={styles.totalLabel}>{t('Total:')}</Text>
            <Text variant="titleLarge" style={styles.totalAmount}>
              {money(order.total)}
            </Text>
          </View>
        </Card.Content>
      </Card>

      {/* Special Instructions */}
      {!!order.notes && (
        <Card style={styles.card}>
          <Card.Content>
            <Text variant="titleMedium" style={styles.sectionTitle}>
              {t('Notes')}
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
            {t('Close Order')}
          </Button>
        </View>
      )}
    </ScrollView>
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
  itemNotes: {
    color: C.muted,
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
    color: C.ok,
  },
  discountAmount: {
    color: C.err,
  },
  actions: {
    padding: 16,
  },
  button: {
    marginBottom: 8,
  },
});
