import { can, type PermUser } from './permissions';

/**
 * Where the dashboard figures come from: the reports dashboard (reports.view),
 * else the front desk summary (frontdesk.view), else none (no call at all).
 */
export function dashboardSource(user: PermUser | null | undefined): 'reports' | 'frontdesk' | null {
  if (can(user, 'reports.view')) return 'reports';
  if (can(user, 'frontdesk.view')) return 'frontdesk';
  return null;
}
