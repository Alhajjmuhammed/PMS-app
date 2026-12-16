import React from 'react';
import { StyleSheet } from 'react-native';
import { SegmentedButtons } from 'react-native-paper';

type Button = { value: string; label?: string; icon?: string; disabled?: boolean };

/** SegmentedButtons with room for the longer Swahili words on a narrow phone. */
export function Segments({ buttons, ...props }: {
  value: string; onValueChange: (value: string) => void; buttons: Button[]; style?: any;
}) {
  return <SegmentedButtons {...props} buttons={buttons.map((b) => ({ ...b, labelStyle: styles.label }))} />;
}

const styles = StyleSheet.create({ label: { fontSize: 12, letterSpacing: 0, marginHorizontal: -16, maxWidth: '160%' } });
