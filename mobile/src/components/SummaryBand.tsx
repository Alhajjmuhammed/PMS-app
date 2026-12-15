import React from 'react';
import { StyleSheet, View } from 'react-native';
import { Text } from 'react-native-paper';
import { C } from '../theme';

/** Dark green band at the top of a list: what it is, how many. `children`: buttons below. */
export function SummaryBand({ title, count, note, children }: { title: string; count: number; note: string; children?: React.ReactNode }) {
  return (
    <View style={styles.band}>
      <View style={styles.row}>
        <View style={styles.words}>
          <Text variant="titleLarge" style={styles.white}>{title}</Text>
          <Text variant="bodyMedium" style={styles.note}>{note}</Text>
        </View>
        <Text variant="displaySmall" style={styles.white}>{count}</Text>
      </View>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  band: { margin: 16, padding: 16, borderRadius: 16, backgroundColor: C.brand800 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  words: { flex: 1 },
  white: { color: C.white, fontWeight: 'bold' },
  note: { color: C.brand200 },
});
