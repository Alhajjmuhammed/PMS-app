import React from 'react';
import { StyleProp, StyleSheet, View, ViewStyle } from 'react-native';
import { Icon, Text } from 'react-native-paper';
import { TONES, Tone, toneOf } from '../theme';

interface StatusBadgeProps {
  /** Server code of a status or priority: gives the colour. */
  code?: string | null;
  /** The colour, where there is no code. */
  tone?: Tone;
  icon?: string;
  style?: StyleProp<ViewStyle>;
  children: React.ReactNode;
}

/** A status as a small coloured label. It is not a button (Paper's Chip is drawn like one). */
export function StatusBadge({ code, tone = toneOf(code), icon, style, children }: StatusBadgeProps) {
  const { fg, bg } = TONES[tone];
  return (
    <View style={[styles.badge, { backgroundColor: bg }, style]}>
      {!!icon && <Icon source={icon} size={14} color={fg} />}
      <Text variant="labelMedium" style={[styles.text, { color: fg }]}>{children}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    flexDirection: 'row', alignItems: 'center', alignSelf: 'flex-start', gap: 4,
    paddingHorizontal: 10, paddingVertical: 4, borderRadius: 14, flexShrink: 1,
  },
  text: { fontWeight: '600', flexShrink: 1 },
});
