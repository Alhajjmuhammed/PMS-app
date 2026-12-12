import React from 'react';
import { View, StyleSheet } from 'react-native';
import { Text } from 'react-native-paper';
import { Ionicons } from '@expo/vector-icons';
import { useAuth } from '../contexts/AuthContext';
import { canAccessScreen } from '../utils/permissions';

export function NoAccess({ message }: { message?: string }) {
  return (
    <View style={styles.container} accessibilityRole="alert">
      <Ionicons name="lock-closed-outline" size={48} color="#9e9e9e" />
      <Text variant="titleMedium" style={styles.title}>No access</Text>
      <Text variant="bodyMedium" style={styles.text}>
        {message || 'You do not have permission to open this screen.'}
      </Text>
    </View>
  );
}

/**
 * Wrap a screen so it only renders (and loads data) when the user may open it
 * (utils/permissions.ts SCREEN_PERMS; unknown screens are denied). Screens are
 * reachable by navigate() from anywhere, so every registered screen is guarded,
 * not only the tabs. Create the wrapped component once (module level).
 */
export function guarded<P extends object>(screenName: string, Component: React.ComponentType<P>): React.ComponentType<P> {
  function GuardedScreen(props: P) {
    const { user } = useAuth();
    if (!canAccessScreen(user, screenName)) return <NoAccess />;
    return <Component {...props} />;
  }
  GuardedScreen.displayName = `Guarded(${screenName})`;
  return GuardedScreen;
}

const styles = StyleSheet.create({
  container: { flex: 1, justifyContent: 'center', alignItems: 'center', padding: 24, backgroundColor: '#fff' },
  title: { marginTop: 12 },
  text: { marginTop: 8, color: '#666', textAlign: 'center' },
});
