import React from 'react';
import { Pressable, StyleSheet } from 'react-native';
import { Text } from 'react-native-paper';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useQueryClient } from '@tanstack/react-query';
import { useReachable } from '../utils/reachable';
import { t } from '../i18n';
import { C } from '../theme';

/** Lists stay on the screen when the connection is lost: say that they may be old. */
export function ConnectionBar() {
  const queryClient = useQueryClient();
  const { bottom } = useSafeAreaInsets();
  if (useReachable()) return null;
  return (
    <Pressable
      accessibilityRole="button"
      style={[styles.bar, { paddingBottom: 10 + bottom }]}
      onPress={() => { queryClient.refetchQueries({ type: 'active' }); }}
    >
      <Text variant="bodySmall" style={styles.text}>
        {t('The server cannot be reached. What you see may be old. Tap to try again.')}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  bar: { backgroundColor: C.err, paddingTop: 10, paddingHorizontal: 16 },
  text: { color: C.white, textAlign: 'center' },
});
