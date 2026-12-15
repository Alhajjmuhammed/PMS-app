import React from 'react';
import { StyleSheet, View } from 'react-native';
import { Chip } from 'react-native-paper';

interface Props<T extends string> {
  value: T;
  onChange: (value: T) => void;
  /** Labels already in the user's language. */
  options: { value: T; label: string }[];
}

/** One choice of a few; long names go to the next line instead of being cut off. */
export function FilterChips<T extends string>({ value, onChange, options }: Props<T>) {
  return (
    <View style={styles.row}>
      {options.map((o) => (
        <Chip key={o.value} selected={value === o.value} mode={value === o.value ? 'flat' : 'outlined'} onPress={() => onChange(o.value)}>
          {o.label}
        </Chip>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginHorizontal: 16, marginBottom: 12 },
});
