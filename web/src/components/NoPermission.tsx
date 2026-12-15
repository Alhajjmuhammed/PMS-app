'use client';

import Link from 'next/link';
import { LockClosedIcon } from '@heroicons/react/24/outline';
import { t } from '@/lib/i18n';

/** Shown instead of a page (or a part of one) the user may not open. */
export default function NoPermission({
  title = t('No permission'),
  text = t('Your account is not allowed to open this page. If you need it for your work, ask your manager or the hotel owner to give your role the permission.'),
  showHome = true,
}: {
  title?: string;
  text?: string;
  showHome?: boolean;
}) {
  return (
    <div className="flex h-full min-h-[60vh] flex-col items-center justify-center gap-4 p-8 text-center">
      <div className="flex h-20 w-20 items-center justify-center rounded-3xl bg-amber-50">
        <LockClosedIcon className="h-10 w-10 text-amber-500" />
      </div>
      <div className="max-w-md">
        <h2 className="text-xl font-bold text-slate-800">{title}</h2>
        <p className="mt-1 text-sm text-slate-500">{text}</p>
      </div>
      {showHome && (
        <Link href="/dashboard" className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-semibold text-slate-600 hover:bg-slate-50">
          {t('Back to dashboard')}
        </Link>
      )}
    </div>
  );
}
