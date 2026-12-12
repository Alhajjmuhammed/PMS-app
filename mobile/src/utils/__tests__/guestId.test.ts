/**
 * Guest ID type / number are shown and sent only with 'guests.documents'
 * (owner decision, Dec 2026; backend/api/guest_id.py).
 */
import * as fs from 'fs';
import * as path from 'path';
import { ROLE_DEFAULTS } from '../permissions';
import { canSeeGuestId, guestEditPayload, withoutGuestIdUnlessAllowed } from '../guestId';

const user = (codes: readonly string[]) => ({ role: 'FRONT_DESK', is_active: true, permissions: [...codes] });

describe('who may see a guest ID', () => {
  it('front desk, manager, owner: yes; accountant and the rest: no', () => {
    expect(canSeeGuestId(user(ROLE_DEFAULTS.FRONT_DESK))).toBe(true);
    expect(canSeeGuestId(user(ROLE_DEFAULTS.MANAGER))).toBe(true);
    expect(canSeeGuestId({ role: 'ADMIN', is_active: true, is_property_admin: true, permissions: ['guests.documents'] })).toBe(true);
    for (const r of ['ACCOUNTANT', 'HOUSEKEEPING', 'MAINTENANCE', 'POS_STAFF']) {
      expect(canSeeGuestId(user(ROLE_DEFAULTS[r]))).toBe(false);
    }
    expect(canSeeGuestId(user(['guests.view', 'guests.edit']))).toBe(false);
    expect(canSeeGuestId(null)).toBe(false);
  });
});

describe('payloads', () => {
  const form = {
    first_name: 'Ann', last_name: 'Lee', phone: '0712', id_type: '', id_number: '', vip_status: true,
  };

  it('edit without guests.documents sends no ID fields (no blank values that would wipe it)', () => {
    const p = guestEditPayload(form, 0, false);
    expect(p).toEqual({ first_name: 'Ann', last_name: 'Lee', phone: '0712', vip_level: 1 });
    expect('id_type' in p).toBe(false);
    expect('id_number' in p).toBe(false);
  });

  it('edit with guests.documents sends them as before', () => {
    const p = guestEditPayload({ ...form, id_type: 'Passport', id_number: 'PX1', vip_status: false }, 3, true);
    expect(p).toMatchObject({ id_type: 'Passport', id_number: 'PX1', vip_level: 0 });
  });

  it('keeps an existing VIP level', () => {
    expect(guestEditPayload(form, '2', false).vip_level).toBe(2);
  });

  it('create without guests.documents drops the ID fields', () => {
    expect(withoutGuestIdUnlessAllowed({ first_name: 'A', id_type: 'x', id_number: 'y' }, false)).toEqual({ first_name: 'A' });
    expect(withoutGuestIdUnlessAllowed({ first_name: 'A', id_type: 'x' }, true)).toEqual({ first_name: 'A', id_type: 'x' });
  });
});

describe('guest screens gate the ID on guests.documents', () => {
  const read = (f: string) => fs.readFileSync(path.join(__dirname, '..', '..', 'screens', 'guests', f), 'utf8');

  it.each(['GuestDetailScreen.tsx', 'GuestEditScreen.tsx', 'CreateGuestScreen.tsx'])('%s', (f) => {
    const src = read(f);
    expect(src).toMatch(/const canSeeId = can\(GUEST_ID_PERMISSION\)/);
    // every ID input / value is rendered only under canSeeId
    const lines = src.split('\n');
    lines.forEach((line, i) => {
      if (/formData\.id_(type|number)}|g\.id_(type|number)}/.test(line)) {
        const before = lines.slice(Math.max(0, i - 25), i + 1).join('\n');
        expect(before).toMatch(/canSeeId &&/);
      }
    });
  });

  it('edit and create screens never send ID fields without the permission', () => {
    expect(read('GuestEditScreen.tsx')).toMatch(/guestEditPayload\(formData, [^)]*, canSeeId\)/);
    expect(read('CreateGuestScreen.tsx')).toMatch(/withoutGuestIdUnlessAllowed\(data, canSeeId\)/);
  });
});
