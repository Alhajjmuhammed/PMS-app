import clsx from 'clsx';
import { tCode } from '@/lib/i18n';

const STATUS_COLORS: Record<string, string> = {
  PENDING:     'bg-yellow-100 text-yellow-800',
  CONFIRMED:   'bg-blue-100   text-blue-800',
  CHECKED_IN:  'bg-green-100  text-green-800',
  CHECKED_OUT: 'bg-gray-100   text-gray-800',
  CANCELLED:   'bg-red-100    text-red-800',
  NO_SHOW:     'bg-orange-100 text-orange-800',
  WAITLIST:    'bg-purple-100 text-purple-800',
  TENTATIVE:   'bg-yellow-100 text-yellow-800',   // a group
};

/** Status of a reservation or a group. */
export default function StatusBadge({ status }: { status: string }) {
  return (
    <span className={clsx('whitespace-nowrap px-2 py-0.5 rounded-full text-xs font-semibold', STATUS_COLORS[status] ?? 'bg-gray-100 text-gray-700')}>
      {tCode(status)}
    </span>
  );
}
