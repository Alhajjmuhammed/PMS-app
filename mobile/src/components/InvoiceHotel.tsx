import React from 'react';
import { StyleSheet } from 'react-native';
import { Card, Text } from 'react-native-paper';
import { t } from '../i18n';
import { C } from '../theme';

/** Hotel details, who is billed and the TRA receipt, from the server's invoice document; empty details are left out. */
export function InvoiceHotel({ doc }: { doc: any }) {
  const hotel = doc?.hotel;
  if (!hotel?.name) return null;
  const to = doc.bill_to ?? {};
  const facts: [string, string | undefined][] = [
    [t('Phone'), hotel.phone], [t('Email'), hotel.email], ['TIN', hotel.tin], ['VRN', hotel.vrn],
  ];
  const billed = [...(to.address ?? []), to.tin && `TIN: ${to.tin}`, to.guest && `${t('Guest:')} ${to.guest}`].filter(Boolean);
  return (
    <Card style={styles.card}>
      <Card.Content>
        <Text variant="titleMedium" style={styles.bold}>{hotel.name}</Text>
        {(hotel.address ?? []).map((line: string) => <Text key={line} variant="bodySmall">{line}</Text>)}
        {facts.filter(([, value]) => value).map(([label, value]) => (
          <Text key={label} variant="bodySmall">{label}: {value}</Text>
        ))}
        {billed.length > 0 && (
          <>
            <Text variant="bodySmall" style={styles.billTo}>{t('Bill to')}</Text>
            <Text variant="bodyMedium" style={styles.bold}>{to.name}</Text>
            {billed.map((line: string) => <Text key={line} variant="bodySmall">{line}</Text>)}
          </>
        )}
        {/* Issued on the hotel's EFD / VFD and recorded on the web; this app never issues one */}
        {(doc.fiscal_receipts ?? []).map((r: any) => (
          <Text key={`${r.number}/${r.code}`} variant="bodySmall" style={styles.fiscal}>
            {t('TRA receipt no.: {number} · Verification code: {code} · {date}', { number: r.number, code: r.code, date: r.date })}
          </Text>
        ))}
        {!!doc.not_fiscal && <Text variant="bodySmall" style={styles.fiscal}>{t(doc.not_fiscal)}</Text>}
      </Card.Content>
    </Card>
  );
}

const styles = StyleSheet.create({
  card: { margin: 16, marginBottom: 0 },
  bold: { fontWeight: '600' },
  fiscal: { marginTop: 12 },
  billTo: { color: C.muted, marginTop: 12 },
});
