/** The lines of an invoice or a guest's bill; the number of a restaurant order in one looks like a link (the row opens it). */
import React from 'react';
import { StyleSheet, View } from 'react-native';
import { DataTable, Text } from 'react-native-paper';
import { money } from '../utils/format';
import { t, tServer } from '../i18n';
import { C } from '../theme';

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

interface Props { lines: any[]; currency?: string; onOrder: (chargeId: number) => void }

export function BillLines({ lines, currency, onOrder }: Props) {
  return (
    <>
      <DataTable>
        <DataTable.Header style={styles.row}>
          <DataTable.Title style={styles.wide}>{t('Description')}</DataTable.Title>
          <DataTable.Title numeric style={styles.narrow}>{t('Qty')}</DataTable.Title>
          <DataTable.Title numeric style={styles.amount}>{t('Amount')}</DataTable.Title>
        </DataTable.Header>

        {lines.map((item: any, index: number) => (
          <DataTable.Row key={item.id ?? index} style={styles.row} accessibilityRole={item.restaurant_charge ? 'button' : undefined}
            accessibilityHint={item.restaurant_charge ? t('Show order {number}', { number: item.order_number }) : undefined}
            onPress={item.restaurant_charge ? () => onOrder(item.restaurant_charge) : undefined}>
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
              <Text variant="bodyMedium" style={styles.amountText}>{money(item.amount, currency)}</Text>
            </DataTable.Cell>
          </DataTable.Row>
        ))}
      </DataTable>
      {[...new Set(lines.map((l: any) => l.note).filter(Boolean))].map((note: any) => (
        <Text key={note} variant="bodySmall" style={styles.note}>{t(note)}</Text>
      ))}
    </>
  );
}

const styles = StyleSheet.create({
  wide: { flex: 2.4 },
  narrow: { flex: 0.7 },
  amount: { flex: 1.9, paddingLeft: 8 },
  amountText: { flexShrink: 1, textAlign: 'right' },
  row: { paddingHorizontal: 0 },
  lineText: { flexShrink: 1, paddingVertical: 6 },
  note: { color: C.muted },
  cell: { flexDirection: 'row', alignItems: 'center' },
  orderLink: { color: C.brand, textDecorationLine: 'underline' },
});
