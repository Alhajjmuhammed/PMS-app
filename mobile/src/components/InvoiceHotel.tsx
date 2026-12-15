import React from 'react';
import { StyleSheet } from 'react-native';
import { Card, Text } from 'react-native-paper';

/** Hotel details and who is billed, from the server's invoice document; empty details are left out. */
export function InvoiceHotel({ doc }: { doc: any }) {
  const hotel = doc?.hotel;
  if (!hotel?.name) return null;
  const to = doc.bill_to ?? {};
  const facts: [string, string | undefined][] = [
    ['Phone', hotel.phone], ['Email', hotel.email], ['TIN', hotel.tin], ['VRN', hotel.vrn],
  ];
  const billed = [...(to.address ?? []), to.tin && `TIN: ${to.tin}`, to.guest && `Guest: ${to.guest}`].filter(Boolean);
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
            <Text variant="bodySmall" style={styles.billTo}>Bill to</Text>
            <Text variant="bodyMedium" style={styles.bold}>{to.name}</Text>
            {billed.map((line: string) => <Text key={line} variant="bodySmall">{line}</Text>)}
          </>
        )}
      </Card.Content>
    </Card>
  );
}

const styles = StyleSheet.create({
  card: { margin: 16, marginBottom: 0 },
  bold: { fontWeight: '600' },
  billTo: { color: '#666', marginTop: 12 },
});
