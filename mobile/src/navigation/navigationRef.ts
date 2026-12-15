/** Navigation from outside the screens (a tapped notification). */
import { createNavigationContainerRef } from '@react-navigation/native';

export const navigationRef = createNavigationContainerRef<any>();

const TRY_MS = 150;
const TRIES = 60;

/** Open a screen of a tab once the signed-in part of the app is there (cold start). */
export function openScreen(tab: string, screen: string, params?: object, tries = TRIES): void {
  const names: string[] = navigationRef.isReady() ? navigationRef.getRootState()?.routeNames ?? [] : [];
  if (names.includes('Main')) {
    // initial: false - "back" goes to the list of that tab
    navigationRef.navigate('Main', { screen: tab, params: { screen, params, initial: false } });
  } else if (tries > 0) {
    setTimeout(() => openScreen(tab, screen, params, tries - 1), TRY_MS);
  }
}
