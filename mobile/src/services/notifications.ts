/**
 * Notifications on the phone. The server (apps/notifications/push.py) sends them through
 * Expo; this file gets the phone's address (push token), tells the server whose phone it
 * is, and forgets it at sign-out.
 *
 * It works only in an installed build with the hotel owner's Expo project id in the app
 * config (PUSH_NOTIFICATIONS.md). Without that everything here quietly does nothing; the
 * notifications are still in the app's list.
 */
import { Platform } from 'react-native';
import axios from 'axios';
import Constants from 'expo-constants';
import * as SecureStore from 'expo-secure-store';
import api from './api';
import { API_URL } from '../config/env';

const TOKEN_STORE = 'pms_push_token';
const ASKED_STORE = 'pms_push_asked';
const UNREGISTER_TIMEOUT = 8000;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

// Expo Go cannot receive push notifications (and the module complains when loaded there)
let Notifications: any = null;
if ((Constants as any)?.appOwnership !== 'expo') {
  try {
    Notifications = require('expo-notifications');
    // While the app is open it shows its own message at the bottom (NotificationProvider)
    Notifications.setNotificationHandler({
      handleNotification: async () => ({
        shouldShowAlert: false,
        shouldShowBanner: false,
        shouldShowList: true,
        shouldPlaySound: false,
        shouldSetBadge: false,
      }),
    });
  } catch {
    Notifications = null;
  }
}

/** The Expo project id of this build, or null when the owner has not set one (or left an example). */
export function pushProjectId(): string | null {
  const c: any = Constants;
  const id = c?.expoConfig?.extra?.eas?.projectId ?? c?.easConfig?.projectId;
  return typeof id === 'string' && UUID.test(id.trim()) ? id.trim() : null;
}

/** Can this build get notifications at all? */
export const pushAvailable = (): boolean => !!Notifications && pushProjectId() !== null && Platform.OS !== 'web';

export type PushPermission = 'granted' | 'ask' | 'blocked' | 'unavailable';

/** 'ask': the phone will show its question; 'blocked': only the phone's settings can change it. */
export async function pushPermission(): Promise<PushPermission> {
  if (!pushAvailable()) return 'unavailable';
  try {
    const { status, canAskAgain } = await Notifications.getPermissionsAsync();
    if (status === 'granted') return 'granted';
    return canAskAgain === false ? 'blocked' : 'ask';
  } catch {
    return 'unavailable';
  }
}

/** Did we already explain notifications and ask once on this phone? */
export const wasAsked = async () => (await SecureStore.getItemAsync(ASKED_STORE).catch(() => '1')) === '1';
export const rememberAsked = () => SecureStore.setItemAsync(ASKED_STORE, '1').catch(() => undefined);

// One after the other: forgetting the last user's phone never overtakes the next sign-in.
let queue: Promise<unknown> = Promise.resolve();
function inOrder<T>(work: () => Promise<T>): Promise<T> {
  const run = queue.then(work, work);
  queue = run.catch(() => undefined);
  return run;
}

/**
 * Tell the server that the signed-in person uses this phone. Never shows the phone's
 * permission question unless `ask`. `stillSignedIn` is checked before the server is told.
 * Returns whether the phone is registered; never throws.
 */
export function registerForPushNotifications(
  { ask = false, stillSignedIn = () => true }: { ask?: boolean; stillSignedIn?: () => boolean } = {},
): Promise<boolean> {
  return inOrder(async () => {
    try {
      const projectId = pushProjectId();
      if (!pushAvailable() || !projectId) return false;
      if (Platform.OS === 'android') {
        // Android 13+ shows its question only when a channel exists
        await Notifications.setNotificationChannelAsync('default', {
          name: 'Hotel messages',
          importance: Notifications.AndroidImportance?.HIGH ?? 4,
          vibrationPattern: [0, 250, 250, 250],
        });
      }
      let { status } = await Notifications.getPermissionsAsync();
      if (status !== 'granted' && ask) ({ status } = await Notifications.requestPermissionsAsync());
      if (status !== 'granted') return false;

      const { data: token } = await Notifications.getExpoPushTokenAsync({ projectId });
      if (!token || !stillSignedIn()) return false;
      await SecureStore.setItemAsync(TOKEN_STORE, token);
      await api.post('/notifications/register-device/', {
        token,
        platform: Platform.OS === 'ios' ? 'IOS' : 'ANDROID',
      });
      return true;
    } catch (error: any) {
      // No connection, no Google services, credentials missing: tried again at the next start
      console.log('Phone notifications are not active:', error?.message || 'unknown reason');
      return false;
    }
  });
}

/**
 * At sign-out: this phone must not get the person's notifications any more. `authToken` is
 * the token of the session that ends (null: it is over already). When the server cannot be
 * told, the phone throws its own address away, so nothing arrives either way. Never throws.
 */
export function unregisterFromPushNotifications(authToken: string | null): Promise<void> {
  return inOrder(async () => {
    const token = await SecureStore.getItemAsync(TOKEN_STORE).catch(() => null);
    if (!token) return;
    await SecureStore.deleteItemAsync(TOKEN_STORE).catch(() => undefined);
    let told = false;
    if (authToken) {
      try {
        // (not through `api`: a 401 here must not end the session of the next person)
        await axios.delete(`${API_URL}/notifications/register-device/`, {
          data: { token }, headers: { Authorization: `Token ${authToken}` }, timeout: UNREGISTER_TIMEOUT,
        });
        told = true;
      } catch (error: any) {
        told = error?.response?.status === 404;   // not registered (any more)
      }
    }
    if (!told) await Notifications?.unregisterForNotificationsAsync?.().catch(() => undefined);
    await Notifications?.dismissAllNotificationsAsync?.().catch(() => undefined);
  });
}

type Subscription = { remove: () => void };
const NONE: Subscription = { remove: () => undefined };
const listen = (name: string, callback: (value: any) => void): Subscription => {
  try {
    return Notifications?.[name]?.(callback) ?? NONE;
  } catch {
    return NONE;
  }
};

/** A notification arrives while the app is open. */
export const addNotificationReceivedListener = (cb: (notification: any) => void) =>
  listen('addNotificationReceivedListener', cb);
/** The person taps a notification. */
export const addNotificationResponseListener = (cb: (response: any) => void) =>
  listen('addNotificationResponseReceivedListener', cb);
/** The phone got another address: it must be registered again. */
export const addPushTokenListener = (cb: () => void) => listen('addPushTokenListener', cb);

/** The tapped notification that started the app (once), or null. */
export async function takeLaunchNotification(): Promise<any> {
  try {
    const response = await Notifications?.getLastNotificationResponseAsync?.();
    if (response) await Notifications.clearLastNotificationResponseAsync?.();
    return response ?? null;
  } catch {
    return null;
  }
}

export interface PushData {
  id: number | null;
  link: string | null;
}

/** What the server put into a notification (it comes from outside: take only what fits). */
export function pushData(notification: any): PushData {
  const data = notification?.request?.content?.data;
  const id = Number(data?.notification_id);
  return {
    id: Number.isSafeInteger(id) && id > 0 ? id : null,
    link: typeof data?.link === 'string' ? data.link : null,
  };
}
