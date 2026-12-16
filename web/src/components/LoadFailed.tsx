'use client';

import { ExclamationTriangleIcon } from '@heroicons/react/24/outline';
import { t } from '@/lib/i18n';
import { loadAgain, useLoadFailed } from '@/lib/loadFailures';
import { mayLeave } from '@/lib/unsaved';

/** Above the page, as long as data of this page is missing because the server was not reached. */
export default function LoadFailed() {
  if (!useLoadFailed()) return null;
  return (
    <div role="alert" className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800 sm:px-6 lg:px-8">
      <ExclamationTriangleIcon className="h-5 w-5 flex-shrink-0" />
      <p className="min-w-0 flex-1 basis-52">{t('Not everything on this page could be loaded. Lists and numbers may be missing.')}</p>
      <button type="button" onClick={() => mayLeave() && loadAgain()}
        className="rounded-lg border border-red-300 bg-white px-3 py-1.5 font-medium text-red-700 hover:bg-red-100">
        {t('Try again')}
      </button>
    </div>
  );
}
