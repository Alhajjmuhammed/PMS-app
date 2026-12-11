/**
 * The property a system admin (superuser) works on. The server reads it from the
 * X-Property-Id header; without it property-filtered lists are empty for him.
 * Kept in memory for the api.ts request interceptor and in SecureStore across
 * restarts. Only set for system admins.
 */
import * as SecureStore from 'expo-secure-store';

export const ACTING_PROPERTY_KEY = 'pms_acting_property';
export const PROPERTY_HEADER = 'X-Property-Id';

let actingPropertyId: number | null = null;

export function getActingPropertyId(): number | null {
  return actingPropertyId;
}

export async function setActingPropertyId(id: number | null): Promise<void> {
  actingPropertyId = id;
  try {
    if (id === null) {
      await SecureStore.deleteItemAsync(ACTING_PROPERTY_KEY);
    } else {
      await SecureStore.setItemAsync(ACTING_PROPERTY_KEY, String(id));
    }
  } catch {
    // kept in memory for this run
  }
}

export async function loadActingPropertyId(): Promise<number | null> {
  try {
    const raw = await SecureStore.getItemAsync(ACTING_PROPERTY_KEY);
    const id = raw ? Number(raw) : NaN;
    actingPropertyId = Number.isInteger(id) && id > 0 ? id : null;
  } catch {
    actingPropertyId = null;
  }
  return actingPropertyId;
}

/** Headers to add to a request (none unless a property is chosen). */
export function actingPropertyHeaders(): Record<string, string> {
  return actingPropertyId ? { [PROPERTY_HEADER]: String(actingPropertyId) } : {};
}
