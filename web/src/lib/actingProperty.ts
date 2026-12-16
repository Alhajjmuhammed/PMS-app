/**
 * The property a system admin (superuser) works on, sent as the X-Property-Id header
 * on every request (lib/api.ts); the server ignores the header for everybody else.
 * Every tab has its own (sessionStorage): another tab that changes to hotel B must not make
 * this one, which still shows hotel A, write into B. A new tab starts with the last choice.
 */
export interface ActingProperty {
  id: number;
  name: string;
}

const KEY = 'acting_property';
const NONE = 'none';
export const ACTING_PROPERTY_EVENT = 'pms:acting-property';

export function getActingProperty(): ActingProperty | null {
  if (typeof window === 'undefined') return null;
  try {
    let raw = sessionStorage.getItem(KEY);
    if (raw === null) sessionStorage.setItem(KEY, raw = localStorage.getItem(KEY) ?? NONE);
    if (raw === NONE) return null;
    const p = JSON.parse(raw);
    return p && typeof p.id === 'number' ? { id: p.id, name: String(p.name ?? '') } : null;
  } catch {
    return null;
  }
}

export function setActingProperty(p: ActingProperty | null): void {
  if (typeof window === 'undefined') return;
  const raw = p && JSON.stringify({ id: p.id, name: p.name });
  sessionStorage.setItem(KEY, raw ?? NONE);
  if (raw) localStorage.setItem(KEY, raw);
  else localStorage.removeItem(KEY);
  window.dispatchEvent(new CustomEvent(ACTING_PROPERTY_EVENT, { detail: p }));
}
