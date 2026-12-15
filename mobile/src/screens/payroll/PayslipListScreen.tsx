import React from 'react';
import { View, StyleSheet, FlatList } from 'react-native';
import { Card, Text } from 'react-native-paper';
import { useQuery } from '@tanstack/react-query';
import { payrollApi } from '../../services/apiServices';
import { ErrorMessage, Loading } from '../../components';
import { displayDate, monthLabel } from '../../utils/dates';
import { money } from '../../utils/format';
import { t } from '../../i18n';
import { C } from '../../theme';

/** The signed-in person's own payslips, once they are paid. */
export default function PayslipListScreen({ navigation }: any) {
  const { data, isLoading, isRefetching, error, refetch } = useQuery({
    queryKey: ['my-payslips'],
    queryFn: async (): Promise<any[]> => (await payrollApi.mySlips()).data || [],
  });

  if (isLoading) return <Loading message={t('Loading your payslips...')} />;
  if (error) return <ErrorMessage error={error} message={t('Your payslips could not be loaded.')} onRetry={refetch} />;

  return (
    <FlatList
      style={styles.container}
      contentContainerStyle={styles.list}
      data={data}
      keyExtractor={(item) => String(item.id)}
      refreshing={isRefetching}
      onRefresh={refetch}
      renderItem={({ item }) => (
        <Card style={styles.card} onPress={() => navigation.navigate('PayslipDetail', { id: item.id })}>
          <Card.Content style={styles.row}>
            <View style={styles.words}>
              <Text variant="titleMedium">{monthLabel(item.month)}</Text>
              {!!item.paid_on && <Text variant="bodySmall" style={styles.muted}>{t('Paid on {date}', { date: displayDate(item.paid_on) })}</Text>}
            </View>
            <View>
              <Text variant="bodySmall" style={[styles.muted, styles.right]}>{t('Net pay')}</Text>
              <Text variant="titleMedium" style={styles.right}>{money(item.net, item.currency)}</Text>
            </View>
          </Card.Content>
        </Card>
      )}
      ListEmptyComponent={
        <View style={styles.empty}>
          <Text variant="titleMedium">{t('No payslips yet.')}</Text>
          <Text variant="bodyMedium" style={styles.muted}>{t('A payslip appears here when the month is paid.')}</Text>
        </View>
      }
    />
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.page },
  list: { padding: 16, flexGrow: 1 },
  card: { marginBottom: 12 },
  row: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8 },
  words: { flexShrink: 1 },
  right: { textAlign: 'right' },
  muted: { color: C.muted },
  empty: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 4, paddingVertical: 48 },
});
