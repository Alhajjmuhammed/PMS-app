import React from 'react';
import { ScrollView, StyleSheet } from 'react-native';
import { List } from 'react-native-paper';
import { Ionicons } from '@expo/vector-icons';
import type { TabName } from '../utils/permissions';
import { C } from '../theme';

interface MoreItem {
  name: TabName;
  title: string;
  icon: keyof typeof Ionicons.glyphMap;
}

/** The sections without a button of their own in the tab bar (small screens). */
export default function MoreScreen({ items, onOpen }: { items: MoreItem[]; onOpen: (name: TabName) => void }) {
  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.list}>
      {items.map(({ name, title, icon }) => (
        <List.Item
          key={name}
          title={title}
          style={styles.item}
          left={(props) => <Ionicons name={icon} size={24} color={C.brand} style={props.style} />}
          right={(props) => <List.Icon {...props} icon="chevron-right" />}
          onPress={() => onOpen(name)}
        />
      ))}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: C.page },
  list: { padding: 16, gap: 8 },
  item: { backgroundColor: C.white, borderRadius: 12, borderWidth: 1, borderColor: C.line },
});
