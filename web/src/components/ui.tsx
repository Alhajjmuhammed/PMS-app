'use client';

/**
 * Shared page building blocks. The Rooms page is the reference design:
 * breadcrumb + icon title header, stat cards, POS-style tabs, white table
 * card, and a full-height slide-over panel for add/edit/view forms.
 * Use these instead of hand-written copies so every page stays consistent.
 */

import { ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import clsx from 'clsx';
import {
  HomeIcon, ChevronRightIcon, XMarkIcon, TrashIcon, CheckCircleIcon, ExclamationCircleIcon,
} from '@heroicons/react/24/outline';
import { t } from '@/lib/i18n';
import { mayLeave } from '@/lib/unsaved';
import { useLoadFailed } from '@/lib/loadFailures';

type Icon = React.ComponentType<React.SVGProps<SVGSVGElement>>;

/* ── Breadcrumb + title header ─────────────────────────────────────────── */

export function PageHeader({
  icon: IconCmp,
  title,
  subtitle,
  actions,
  crumbs,
}: {
  icon: Icon;
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  /** Parent pages between Home and the current page, e.g. [{ label: 'Rooms', href: '/rooms' }] */
  crumbs?: { label: string; href?: string }[];
}) {
  return (
    <>
      <nav className="flex flex-wrap items-center gap-1.5 text-sm text-slate-400">
        <HomeIcon className="w-4 h-4" />
        <Link href="/dashboard" className="hover:text-slate-600">{t('Home')}</Link>
        {crumbs?.map((c) => (
          <span key={c.label} className="flex items-center gap-1.5">
            <ChevronRightIcon className="w-3.5 h-3.5" />
            {c.href ? <Link href={c.href} className="hover:text-slate-600">{c.label}</Link> : <span>{c.label}</span>}
          </span>
        ))}
        <ChevronRightIcon className="w-3.5 h-3.5" />
        <span className="text-slate-700 font-medium">{title}</span>
      </nav>

      <div className="flex items-start justify-between flex-wrap gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-10 h-10 rounded-xl bg-brand-100 flex items-center justify-center flex-shrink-0">
            <IconCmp className="w-5 h-5 text-brand-600" />
          </div>
          <div className="min-w-0">
            <h1 className="break-words text-2xl font-bold text-slate-900 sm:truncate">{title}</h1>
            {subtitle && <p className="text-slate-500 text-sm mt-0.5">{subtitle}</p>}
          </div>
        </div>
        {actions && <div className="flex items-center gap-2 flex-wrap">{actions}</div>}
      </div>
    </>
  );
}

/** Page body wrapper: same padding and vertical rhythm as the Rooms page. */
export function PageBody({ children }: { children: ReactNode }) {
  return <div className="p-5 lg:p-6 space-y-5">{children}</div>;
}

/* ── Buttons used in headers and panels ────────────────────────────────── */

export const btnPrimary =
  'inline-flex items-center justify-center gap-2 bg-brand-600 hover:bg-brand-700 text-white text-sm font-semibold px-4 py-2.5 rounded-xl transition-colors shadow-sm disabled:opacity-60 disabled:cursor-not-allowed';
export const btnSecondary =
  'inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold text-slate-600 border border-slate-200 bg-white hover:bg-slate-50 transition-colors disabled:opacity-60';

/* ── Stat cards ─────────────────────────────────────────────────────────── */

export function StatGrid({ children, cols = 4 }: { children: ReactNode; cols?: 2 | 3 | 4 | 5 }) {
  const colClass = {
    2: 'sm:grid-cols-2',
    3: 'sm:grid-cols-3',
    4: 'sm:grid-cols-4',
    5: 'sm:grid-cols-3 lg:grid-cols-5',
  }[cols];
  return <div className={clsx('grid grid-cols-2 gap-4', colClass)}>{children}</div>;
}

export function StatCard({
  label,
  value,
  tone = 'default',
  hint,
}: {
  label: string;
  value: ReactNode;
  tone?: 'default' | 'brand' | 'green' | 'amber' | 'red' | 'violet';
  hint?: ReactNode;
}) {
  const toneClass = {
    default: 'text-slate-800',
    brand: 'text-brand-600',
    green: 'text-emerald-600',
    amber: 'text-amber-700',
    red: 'text-red-600',
    violet: 'text-violet-600',
  }[tone];
  // A nought on a page whose data did not arrive is no figure of the hotel.
  const unknown = useLoadFailed() && ['string', 'number'].includes(typeof value) && !/[1-9]/.test(String(value));
  return (
    <div className="bg-white rounded-2xl border border-slate-100 shadow-sm px-4 py-4 sm:px-5">
      <p className="break-words text-xs font-semibold text-slate-400 uppercase sm:tracking-wider">{label}</p>
      {/* an amount ("TZS 1,250,000"): smaller on a phone, and a very long one goes under its currency */}
      <p className={clsx('font-bold mt-1 sm:text-2xl', String(value).length > 8 ? 'text-base' : 'text-2xl', toneClass)}>
        {unknown ? '—' : typeof value === 'string' ? value.replace(/\u00a0/g, ' ') : value}
      </p>
      {hint && !unknown && <p className="text-xs text-slate-400 mt-0.5">{hint}</p>}
    </div>
  );
}

/* ── Tabs (POS design: icon + label, underline) ─────────────────────────── */

export function Tabs<K extends string>({
  tabs,
  active,
  onChange,
}: {
  tabs: { key: K; label: ReactNode; icon?: Icon; count?: number }[];
  active: K;
  onChange: (key: K) => void;
}) {
  return (
    <div className="border-b border-gray-200 overflow-x-auto">
      <nav className="-mb-px flex gap-x-4 lg:flex-wrap">
        {tabs.map(({ key, label, icon: TabIcon, count }) => (
          <button
            key={key}
            type="button"
            aria-current={active === key ? 'true' : undefined}
            onClick={() => onChange(key)}
            className={clsx(
              'flex items-center gap-2 py-3 px-1 border-b-2 text-sm font-medium whitespace-nowrap transition-colors',
              active === key
                ? 'border-brand-600 text-brand-600'
                : 'border-transparent text-slate-500 hover:text-slate-700 hover:border-slate-300',
            )}
          >
            {TabIcon && <TabIcon className="h-4 w-4" />}
            {label}
            {count !== undefined && count > 0 && (
              <span className={clsx(
                'ml-0.5 rounded-full px-1.5 py-0.5 text-[11px] font-semibold leading-none',
                active === key ? 'bg-brand-100 text-brand-700' : 'bg-slate-100 text-slate-500',
              )}>
                {count}
              </span>
            )}
          </button>
        ))}
      </nav>
    </div>
  );
}

/* ── White card for tables / content ───────────────────────────────────── */

export function TableCard({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={clsx('bg-white rounded-2xl border border-slate-100 shadow-sm overflow-hidden', className)}>
      <div className="overflow-x-auto">{children}</div>
    </div>
  );
}

export const thClass = 'text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wider';
export const theadRowClass = 'border-b border-slate-100 bg-slate-50/60';
export const tbodyClass = 'divide-y divide-slate-50';
export const trClass = 'hover:bg-slate-50/50 transition-colors';
export const tdClass = 'px-4 py-3';
/* A table whose rows are stacked on phones, so nothing is pushed out of sight to the right. */
export const stackHead = 'max-sm:hidden';
export const stackRow = 'max-sm:block max-sm:py-2';
export const stackCell = 'max-sm:block max-sm:!py-1 max-sm:!text-left';

export function LoadingState() {
  return (
    <div className="flex items-center justify-center py-20">
      <div className="w-10 h-10 border-4 border-brand-500 border-t-transparent rounded-full animate-spin" />
    </div>
  );
}

export function EmptyState({ icon: IconCmp, title, text, action }: { icon: Icon; title: string; text?: string; action?: ReactNode }) {
  // Not loaded is not the same as empty.
  const failed = useLoadFailed();
  return (
    <div className="text-center py-20 text-slate-400">
      <IconCmp className="w-14 h-14 mx-auto mb-3 opacity-30" />
      <p className="font-medium">{failed ? t('Could not be loaded') : title}</p>
      {!failed && text && <p className="text-sm mt-1">{text}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** Keyboard: an opened dialog gets the focus, Tab stays inside it, and the focus goes back afterwards. */
function useDialogFocus(box: React.RefObject<HTMLElement>, open: boolean) {
  useEffect(() => {
    const dialog = box.current;
    if (!open || !dialog) return;
    const before = document.activeElement as HTMLElement | null;
    if (!dialog.contains(before)) dialog.focus();
    const onTab = (e: KeyboardEvent) => {
      if (e.key !== 'Tab') return;
      const stops = Array.from(dialog.querySelectorAll<HTMLElement>('a[href], button, input, select, textarea, [tabindex="0"]'))
        .filter((x) => !x.hasAttribute('disabled') && x.offsetParent !== null);
      if (!stops.length) return;
      const [first, last] = [stops[0], stops[stops.length - 1]];
      const at = document.activeElement;
      const outside = !dialog.contains(at) || at === dialog;
      if (e.shiftKey ? at === first || outside : at === last || !dialog.contains(at)) {
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
      }
    };
    dialog.addEventListener('keydown', onTab);
    return () => {
      dialog.removeEventListener('keydown', onTab);
      before?.focus?.();
    };
  }, [box, open]);
}

/* ── Slide-over panel (Rooms add/edit design) ──────────────────────────── */

export function SlideOver({
  open,
  onClose,
  icon: IconCmp,
  iconContent,
  title,
  subtitle,
  children,
  footer,
  onSubmit,
  wide = false,
}: {
  open: boolean;
  onClose: () => void;
  icon?: Icon;
  /** Shown in the round header badge instead of an icon (e.g. a room number). */
  iconContent?: ReactNode;
  title: ReactNode;
  subtitle?: ReactNode;
  children: ReactNode;
  /** Buttons for the fixed bottom bar. */
  footer?: ReactNode;
  /** When set, the body is a <form> and Enter submits it. */
  onSubmit?: (e: React.FormEvent) => void;
  wide?: boolean;
}) {
  const panel = useRef<HTMLElement>(null);
  // Beside the panel, Escape and the cross: easily hit by accident. ("Cancel" is meant.)
  const leave = useCallback(() => { if (mayLeave(panel.current)) onClose(); }, [onClose]);
  useDialogFocus(panel, open);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape' && !e.defaultPrevented) leave(); };
    document.addEventListener('keydown', onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = prev;
    };
  }, [open, leave]);

  if (!open) return null;

  const bodyClass = 'flex-1 min-h-0 overflow-y-auto p-6 space-y-5';

  // !m-0: a page's own spacing between blocks would push the panel down and cut off its buttons
  return (
    <div className="fixed inset-0 !m-0 z-50 flex">
      <div className="flex-1 bg-black/40 backdrop-blur-sm" onClick={leave} />
      <aside ref={panel} role="dialog" aria-modal="true" tabIndex={-1} data-unsaved aria-label={typeof title === 'string' ? title : undefined} className={clsx(
        'outline-none w-full bg-white shadow-2xl flex flex-col overflow-hidden h-[100dvh]',
        wide ? 'max-w-2xl' : 'max-w-lg',
      )}>
        <div className="flex items-center justify-between gap-3 px-6 py-4 border-b border-gray-200 bg-gray-50 flex-shrink-0">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-10 h-10 rounded-full bg-gradient-to-br from-brand-500 to-brand-600 flex items-center justify-center text-white font-bold text-sm flex-shrink-0">
              {iconContent ?? (IconCmp && <IconCmp className="w-5 h-5 text-white" />)}
            </div>
            <div className="min-w-0">
              <h2 className="break-words font-semibold text-gray-900 sm:truncate">{title}</h2>
              {subtitle && <p className="text-xs text-gray-500 truncate">{subtitle}</p>}
            </div>
          </div>
          <button type="button" onClick={leave} className="p-2 rounded-full hover:bg-gray-200 transition-colors flex-shrink-0" aria-label={t('Close')}>
            <XMarkIcon className="w-5 h-5 text-gray-500" />
          </button>
        </div>

        {onSubmit ? (
          <form id="slideover-form" onSubmit={onSubmit} className={bodyClass}>{children}</form>
        ) : (
          <div className={bodyClass}>{children}</div>
        )}

        {footer && (
          <div className="px-4 sm:px-6 py-4 border-t border-gray-200 bg-gray-50 flex flex-wrap items-center justify-end gap-2 sm:gap-3 flex-shrink-0">
            {footer}
          </div>
        )}
      </aside>
    </div>
  );
}

/** Standard Cancel / Save buttons for a SlideOver footer. */
export function SlideOverActions({
  onCancel,
  saving,
  saveLabel = t('Save Changes'),
  savingLabel = t('Saving…'),
  onSave,
  disabled,
}: {
  onCancel: () => void;
  saving?: boolean;
  saveLabel?: string;
  savingLabel?: string;
  /** Omit when the SlideOver has onSubmit: the button then submits the form. */
  onSave?: () => void;
  disabled?: boolean;
}) {
  return (
    <>
      <button type="button" onClick={onCancel} className="px-4 py-2 rounded-lg text-sm font-semibold text-gray-600 hover:bg-gray-100 transition-colors">
        {t('Cancel')}
      </button>
      <button
        type={onSave ? 'button' : 'submit'}
        form={onSave ? undefined : 'slideover-form'}
        onClick={onSave}
        disabled={saving || disabled}
        className="px-5 py-2 rounded-lg bg-brand-600 hover:bg-brand-700 text-white text-sm font-semibold transition-colors shadow-sm disabled:opacity-60"
      >
        {saving ? savingLabel : saveLabel}
      </button>
    </>
  );
}

/** Grey uppercase section heading inside a SlideOver, like "ROOM DETAILS". */
export function FormSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-3">{title}</p>
      <div className="space-y-3">{children}</div>
    </section>
  );
}

export const labelClass = 'block text-sm font-medium text-gray-700 mb-1';
export const inputClass =
  'w-full border border-gray-300 rounded-lg px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-brand-400';

/** Read-only label/value block for "view details" slide-overs (Rooms "Room Info" design). */
export function DetailSection({ title, rows }: { title: string; rows: [string, ReactNode][] }) {
  return (
    <section>
      <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">{title}</p>
      <div className="bg-slate-50 rounded-xl divide-y divide-slate-100">
        {rows.map(([k, v]) => (
          <div key={k} className="flex items-center justify-between gap-4 px-4 py-2.5">
            <span className="text-xs text-slate-500">{k}</span>
            <span className="text-xs font-semibold text-slate-700 text-right">{v === null || v === undefined || v === '' ? '—' : v}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

/* ── Small centred confirm dialog (delete etc.) ────────────────────────── */

export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel = t('Delete'),
  danger = true,
  busy,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  message: ReactNode;
  confirmLabel?: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  useDialogFocus(box, open);
  if (!open) return null;
  return (
    // !m-0: inside a space-y-* list the margin would leave a strip of the page uncovered
    <div className="fixed inset-0 !m-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={onCancel} />
      <div ref={box} role="alertdialog" aria-modal="true" aria-label={title} tabIndex={-1}
        onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); onCancel(); } }}
        className="relative outline-none bg-white rounded-2xl shadow-2xl w-full max-w-sm max-h-[calc(100dvh-2rem)] overflow-y-auto p-6">
        <div className={clsx(
          'flex items-center justify-center w-12 h-12 rounded-full mx-auto mb-4',
          danger ? 'bg-red-100' : 'bg-brand-100',
        )}>
          {danger
            ? <TrashIcon className="w-6 h-6 text-red-600" />
            : <CheckCircleIcon className="w-6 h-6 text-brand-600" />}
        </div>
        <h3 className="text-center font-bold text-slate-800 text-lg mb-1">{title}</h3>
        <div className="text-center text-sm text-slate-500 mb-6">{message}</div>
        <div className="flex gap-3">
          <button type="button" onClick={onCancel}
            className="flex-1 px-4 py-2.5 rounded-xl text-sm font-semibold text-slate-600 border border-slate-200 hover:bg-slate-50 transition-colors">
            {t('Cancel')}
          </button>
          <button type="button" onClick={onConfirm} disabled={busy}
            className={clsx(
              'flex-1 px-4 py-2.5 rounded-xl text-sm font-semibold text-white transition-colors shadow-sm disabled:opacity-60',
              danger ? 'bg-red-600 hover:bg-red-700' : 'bg-brand-600 hover:bg-brand-700',
            )}>
            {busy ? t('Working…') : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

/* ── Toast (top-right) ──────────────────────────────────────────────────── */

/** How long a message can be read at least, also when the page takes it away earlier (an older message's timer did). */
const TOAST_MS = { ok: 2500, error: 8000 };

export function Toast({ toast }: { toast: { msg: string; ok: boolean } | null }) {
  const [shown, setShown] = useState(toast);
  const since = useRef(0);
  useEffect(() => {
    if (toast) {
      since.current = Date.now();
      setShown(toast);
      return undefined;
    }
    const timer = setTimeout(() => setShown(null), Math.max(0, since.current + (shown?.ok ? TOAST_MS.ok : TOAST_MS.error) - Date.now()));
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [toast]);
  if (!shown) return null;
  return (
    <div role={shown.ok ? 'status' : 'alert'} className={clsx(
      'fixed top-5 right-5 z-[60] flex max-w-[min(32rem,calc(100vw-2.5rem))] items-center gap-3 px-4 py-3 rounded-xl shadow-lg text-sm font-medium',
      shown.ok ? 'bg-emerald-700 text-white' : 'bg-red-600 text-white',
    )}>
      {shown.ok
        ? <CheckCircleIcon className="w-5 h-5 flex-shrink-0" />
        : <ExclamationCircleIcon className="w-5 h-5 flex-shrink-0" />}
      <span className="min-w-0 break-words">{shown.msg}</span>
      <button type="button" aria-label={t('Close')} onClick={() => setShown(null)} className="-mr-1 rounded p-0.5 hover:bg-white/20">
        <XMarkIcon className="h-4 w-4" />
      </button>
    </div>
  );
}
