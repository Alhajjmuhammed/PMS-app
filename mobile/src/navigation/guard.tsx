import React from 'react';
import { View, StyleSheet } from 'react-native';
import { Button, Text } from 'react-native-paper';
import { Ionicons } from '@expo/vector-icons';
import { useAuth } from '../contexts/AuthContext';
import { canAccessScreen, needsPropertyChoice } from '../utils/permissions';
import { t } from '../i18n';
import { C } from '../theme';

export function NoAccess({ message }: { message?: string }) {
  return (
    <View style={styles.container} accessibilityRole="alert">
      <Ionicons name="lock-closed-outline" size={48} color={C.faint} />
      <Text variant="titleMedium" style={styles.title}>{t('No access')}</Text>
      <Text variant="bodyMedium" style={styles.text}>
        {message || t('You do not have permission to open this screen.')}
      </Text>
    </View>
  );
}

/** System admin without a chosen property: hotel screens ask him to pick one first. */
export function PickPropertyPrompt({ onPick }: { onPick?: () => void }) {
  return (
    <View style={styles.container} accessibilityRole="alert">
      <Ionicons name="business-outline" size={48} color={C.faint} />
      <Text variant="titleMedium" style={styles.title}>{t('Choose a property')}</Text>
      <Text variant="bodyMedium" style={styles.text}>
        {t('Hotel data belongs to one property. Choose the property you work on first.')}
      </Text>
      {onPick && (
        <Button mode="contained" style={styles.button} onPress={onPick}>{t('Choose property')}</Button>
      )}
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
    if (needsPropertyChoice(user, screenName)) {
      const navigation = (props as any)?.navigation;
      return (
        <PickPropertyPrompt
          onPick={navigation ? () => navigation.navigate('Properties', { screen: 'PropertyList' }) : undefined}
        />
      );
    }
    return <Component {...props} />;
  }
  GuardedScreen.displayName = `Guarded(${screenName})`;
  return GuardedScreen;
}

const styles = StyleSheet.create({
  container: { flex: 1, justifyContent: 'center', alignItems: 'center', padding: 24, backgroundColor: C.page },
  title: { marginTop: 12 },
  text: { marginTop: 8, color: C.muted, textAlign: 'center' },
  button: { marginTop: 16 },
});
