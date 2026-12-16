import { msg, t, tServer } from './i18n';

/** Codes inside the sentences of the audit log, in words. */
const ROLES: Record<string, string> = {
  ADMIN: msg('Owner (Admin)'), MANAGER: msg('Manager'), FRONT_DESK: msg('Front Desk'), HOUSEKEEPING: msg('Housekeeping'),
  MAINTENANCE: msg('Maintenance'), ACCOUNTANT: msg('Accountant'), POS_STAFF: msg('POS Staff'),
};
const SETTINGS: Record<string, string> = {
  hotel_only: msg('Hotel only'), all_in_one: msg('All in one (hotel and restaurant)'), enabled: msg('on or off'),
  stay_limit: msg('limit for one stay'), limit: msg('limit for one stay'), receipt_by: msg('who gives the receipt'),
  no_charges: msg('allowed or not'),
};

/** What an entry of the audit log says, in the user's language and without codes. */
export function describeLog(text: string): string {
  let shown = tServer(text);
  if (/^Plan of |^Charges to rooms changed: |: charges to the room changed: /.test(text)) {
    shown = shown.replace(/\b[a-z_]+\b/g, (word) => (Object.hasOwn(SETTINGS, word) ? t(SETTINGS[word]) : word));
  }
  return shown.replace(/\b[A-Z_]{5,}\b/g, (word) => (Object.hasOwn(ROLES, word) ? t(ROLES[word]) : word));
}
