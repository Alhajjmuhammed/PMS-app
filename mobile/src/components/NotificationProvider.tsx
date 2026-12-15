import React, { useCallback, useEffect, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { Button, Dialog, Portal, Snackbar, Text } from 'react-native-paper';
import { useQueryClient } from '@tanstack/react-query';
import {
  addNotificationReceivedListener,
  addNotificationResponseListener,
  addPushTokenListener,
  pushAvailable,
  pushData,
  pushPermission,
  registerForPushNotifications,
  rememberAsked,
  takeLaunchNotification,
  wasAsked,
  type PushData,
} from '../services/notifications';
import { notificationsApi } from '../services/apiServices';
import { useAuth } from '../contexts/AuthContext';
import { canAccessScreen, isSystemAdmin } from '../utils/permissions';
import { tapTarget } from '../utils/notificationLinks';
import { openScreen } from '../navigation/navigationRef';
import { t, tServer } from '../i18n';

/** Lists that may show something new when a notification arrives. */
const LISTS = [
  'notifications', 'reservations', 'arrivals', 'housekeepingTasks', 'myHousekeepingTasks', 'maintenanceRequests',
  'myMaintenanceRequests',
];
/** The question comes when the person has seen the app, not on top of the sign-in. */
const ASK_AFTER_MS = 4000;

/**
 * Notifications on the phone for the signed-in person: registers the phone, explains and
 * asks once, shows what arrives while the app is open and opens the right screen on a tap.
 */
export const NotificationProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [arrived, setArrived] = useState<{ title: string; data: PushData } | null>(null);
  const [explain, setExplain] = useState(false);
  const userRef = useRef(user);
  userRef.current = user;
  const waiting = useRef<PushData | null>(null);   // tapped while nobody was signed in

  const open = useCallback(async (data: PushData) => {
    const person = userRef.current;
    if (!person) {
      waiting.current = data;
      return;
    }
    let own: any;
    if (data.id) {
      try {
        own = (await notificationsApi.get(data.id)).data ?? null;
        if (own && !own.is_read) {
          notificationsApi.markRead(data.id)
            .then(() => queryClient.invalidateQueries({ queryKey: ['notifications'] }))
            .catch(() => undefined);
        }
      } catch (error: any) {
        own = error?.statusCode === 404 ? null : undefined;
      }
    }
    if (userRef.current?.id !== person.id) return;   // signed out meanwhile
    const target = tapTarget(data, own, (screen) => canAccessScreen(userRef.current, screen));
    openScreen(target.tab, target.screen, target.params);
  }, [queryClient]);

  // A tap, also the one that started the app
  useEffect(() => {
    const tapped = addNotificationResponseListener((response) => {
      takeLaunchNotification();   // (the phone keeps the last tap: do not open it again)
      open(pushData(response?.notification));
    });
    takeLaunchNotification().then((response) => { if (response) open(pushData(response.notification)); });
    return () => tapped.remove();
  }, [open]);

  // (the system administrator belongs to no hotel and gets no notifications)
  const userId = user && !isSystemAdmin(user) ? user.id : null;
  useEffect(() => {
    if (!user) {
      setArrived(null);
      setExplain(false);
      return undefined;
    }
    if (waiting.current) {
      const data = waiting.current;
      waiting.current = null;
      open(data);
    }
    if (userId === null || !pushAvailable()) return undefined;

    let current = true;
    const stillSignedIn = () => current;
    const register = () => registerForPushNotifications({ stillSignedIn });
    register();
    const renewed = addPushTokenListener(register);
    const received = addNotificationReceivedListener((notification) => {
      LISTS.forEach((key) => queryClient.invalidateQueries({ queryKey: [key] }));
      setArrived({
        title: tServer(String(notification?.request?.content?.title || 'New notification')),
        data: pushData(notification),
      });
    });
    const timer = setTimeout(async () => {
      if ((await pushPermission()) === 'ask' && !(await wasAsked()) && current) setExplain(true);
    }, ASK_AFTER_MS);
    return () => {
      current = false;
      clearTimeout(timer);
      renewed.remove();
      received.remove();
    };
  }, [!!user, userId, open, queryClient]);

  const answer = (yes: boolean) => {
    setExplain(false);
    rememberAsked();
    if (yes) {
      const person = userRef.current?.id;
      registerForPushNotifications({ ask: true, stillSignedIn: () => userRef.current?.id === person });
    }
  };

  return (
    <View style={styles.container}>
      {children}
      <Portal>
        <Dialog visible={explain} onDismiss={() => answer(false)}>
          <Dialog.Title>{t('Get notifications on this phone?')}</Dialog.Title>
          <Dialog.Content>
            <Text variant="bodyMedium">
              {t('The phone can tell you about new work, for example a room to clean, a repair or a new booking. Names of guests are never shown on the locked screen.')}
            </Text>
          </Dialog.Content>
          <Dialog.Actions>
            <Button onPress={() => answer(false)}>{t('Not now')}</Button>
            <Button onPress={() => answer(true)}>{t('Yes')}</Button>
          </Dialog.Actions>
        </Dialog>
      </Portal>
      <Snackbar
        visible={!!arrived}
        onDismiss={() => setArrived(null)}
        duration={5000}
        action={{ label: t('Open'), onPress: () => { if (arrived) open(arrived.data); } }}
      >
        {arrived?.title ?? ''}
      </Snackbar>
    </View>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
  },
});

export default NotificationProvider;
