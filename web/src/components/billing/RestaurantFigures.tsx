/**
 * What connected restaurants charged to rooms, beside the revenue of the hotel: a line of its
 * own in the reports, and a word at the money received, which includes payments of such bills.
 * A report without it has neither field, and nothing is shown.
 */
import { StatCard } from '@/components/ui';
import { moneyOrDash } from '@/lib/format';
import { t } from '@/lib/i18n';

export interface RestaurantFigures {
  restaurant_charged?: number | string | null;
  received_with_restaurant?: boolean | null;
}

export function RestaurantCard({ figures }: { figures: RestaurantFigures }) {
  if (figures.restaurant_charged == null) return null;
  return (
    <StatCard label={t('Restaurant, charged to room')} value={moneyOrDash(figures.restaurant_charged)}
      hint={t('Not part of the hotel revenue')} />
  );
}

export function RestaurantLine({ figures }: { figures: RestaurantFigures }) {
  if (figures.restaurant_charged == null) return null;
  return (
    <div className="flex items-center justify-between gap-3 py-1">
      <span className="text-sm text-slate-500">{t('Restaurant, charged to room')}
        <span className="block text-xs text-slate-400">{t('Not part of the hotel revenue')}</span>
      </span>
      <span className="text-sm font-semibold text-slate-800">{moneyOrDash(figures.restaurant_charged)}</span>
    </div>
  );
}

/** Below an amount of money received. */
export function receivedNote(figures?: RestaurantFigures | null): string | undefined {
  return figures?.received_with_restaurant ? t('Includes payments of bills with restaurant charges') : undefined;
}

/** "Money received: X" as the hint of a revenue card. */
export function receivedHint(amount: string, figures?: RestaurantFigures | null): string {
  return [t('Money received: {amount}', { amount }), receivedNote(figures)].filter(Boolean).join('. ');
}
