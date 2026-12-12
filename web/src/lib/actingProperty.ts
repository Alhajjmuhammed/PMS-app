/**
 * The property a system admin (superuser) works on. Stored in this browser and
 * sent as the X-Property-Id header on every request (lib/api.ts); the server
 * ignores the header for everybody else.
 */
export interface ActingProperty {
  id: number;
  name: string;
}

const KEY = 'acting_property';
export const ACTING_PROPERTY_EVENT = 'pms:acting-property';

export function getActingProperty(): ActingProperty | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const p = JSON.parse(raw);
    return p && typeof p.id === 'number' ? { id: p.id, name: String(p.name ?? '') } : null;
  } catch {
    return null;
  }
}

export function setActingProperty(p: ActingProperty | null): void {
  if (typeof window === 'undefined') return;
  if (p) localStorage.setItem(KEY, JSON.stringify({ id: p.id, name: p.name }));
  else localStorage.removeItem(KEY);
  window.dispatchEvent(new CustomEvent(ACTING_PROPERTY_EVENT, { detail: p }));
}
