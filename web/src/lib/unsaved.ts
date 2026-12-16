/**
 * Typed work is not thrown away in silence. A field counts when it is in a <form>, in a panel
 * (SlideOver) or in a [data-unsaved] block, was changed by the person and still is on the
 * page. Closing the panel, a link, Back, a reload and closing the tab then ask first. Once the
 * server has accepted something (lib/api.ts), what was typed before counts as saved.
 * Filters and searches are not work: [data-filter].
 */
import { useEffect } from 'react';
import { t } from './i18n';

type Field = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

const touched = new Map<Field, string>();   // field -> what it was before the person changed it
const focused = new WeakMap<Field, string>();
const others = new Set<() => boolean>();

const isBox = (f: Field): f is HTMLInputElement => f instanceof HTMLInputElement && (f.type === 'checkbox' || f.type === 'radio');
const valueOf = (f: Field) => (isBox(f) ? String(f.checked) : f.value);
const fieldOf = (e: Event): Field | null => {
  const f = e.target;
  return f instanceof HTMLInputElement || f instanceof HTMLSelectElement || f instanceof HTMLTextAreaElement ? f : null;
};

export function hasUnsaved(inside?: Element | null): boolean {
  for (const field of Array.from(touched.keys())) if (!field.isConnected) touched.delete(field);
  for (const [field, before] of Array.from(touched)) {
    if ((!inside || inside.contains(field)) && valueOf(field) !== before) return true;
  }
  return !inside && Array.from(others).some((dirty) => dirty());
}

export function forgetUnsaved(): void {
  for (const field of Array.from(touched.keys())) focused.set(field, valueOf(field));
  touched.clear();
}

/** True when nothing was typed, or the person is fine with losing it. */
export function mayLeave(inside?: Element | null): boolean {
  if (!hasUnsaved(inside)) return true;
  if (!window.confirm(t('What you typed is not saved yet. Leave without saving?'))) return false;
  if (!inside) touched.clear();
  return true;
}

/** Work that is not in a field, e.g. the dishes of an order. */
export function useUnsaved(dirty: boolean): void {
  useEffect(() => {
    if (!dirty) return undefined;
    const source = () => true;
    others.add(source);
    return () => { others.delete(source); };
  }, [dirty]);
}

let watching = false;

/** Called once by components/UnsavedGuard.tsx. */
export function watchUnsaved(): void {
  if (watching || typeof window === 'undefined') return;
  watching = true;
  document.addEventListener('focusin', (e) => {
    const f = fieldOf(e);
    if (f && !touched.has(f)) focused.set(f, valueOf(f));
  }, true);
  document.addEventListener('input', (e) => {
    const f = fieldOf(e);
    if (!f || touched.has(f) || f.closest('[data-filter]') || !f.closest('form, [data-unsaved]')) return;
    touched.set(f, focused.get(f) ?? (isBox(f) ? String(!f.checked) : ''));
  }, true);
  window.addEventListener('beforeunload', (e) => {
    if (!hasUnsaved()) return;
    e.preventDefault();
    e.returnValue = '';
  });
  // Both run before React and the Next router see the event.
  window.addEventListener('click', (e) => {
    const link = e.target instanceof Element ? e.target.closest('a[href]') : null;
    if (!link || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || link.hasAttribute('download')
      || (link.getAttribute('target') ?? '_self') !== '_self') return;
    if (!mayLeave()) { e.preventDefault(); e.stopPropagation(); }
  }, true);
  let goingBack = false;
  window.addEventListener('popstate', (e) => {
    if (goingBack) { goingBack = false; e.stopImmediatePropagation(); return; }
    if (mayLeave()) return;
    e.stopImmediatePropagation();
    goingBack = true;
    window.history.forward();
  }, true);
}
