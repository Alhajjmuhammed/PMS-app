/**
 * Static checks of the navigator source: every registered screen has a
 * permission rule and is guarded, and every navigate() target in the screens
 * is a registered screen (no more navigating to screens that do not exist).
 */
import * as fs from 'fs';
import * as path from 'path';
import { SCREEN_PERMS, TAB_ORDER } from '../../utils/permissions';

const SRC = path.join(__dirname, '..', '..');
const navigator = fs.readFileSync(path.join(SRC, 'navigation', 'MainNavigator.tsx'), 'utf8');

const stackScreens = Array.from(navigator.matchAll(/<\w+Stack\.Screen\s+name="(\w+)"\s+component=\{([\w.]+)\}/g));
const registered = new Set<string>([...stackScreens.map((m) => m[1]), ...TAB_ORDER]);

function screenFiles(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) return e.name === '__tests__' ? [] : screenFiles(p);
    return p.endsWith('.tsx') ? [p] : [];
  });
}

describe('screen map', () => {
  it('finds the stack screens', () => {
    expect(stackScreens.length).toBeGreaterThan(30);
  });

  it('every registered screen and tab has a permission rule', () => {
    const missing = Array.from(registered).filter((name) => SCREEN_PERMS[name] === undefined);
    expect(missing).toEqual([]);
  });

  it('every stack screen is wrapped by the guard', () => {
    const unguarded = stackScreens.filter((m) => m[2] !== `G.${m[1]}`).map((m) => m[1]);
    expect(unguarded).toEqual([]);
    for (const m of stackScreens) {
      expect(navigator).toMatch(new RegExp(`\\b${m[1]}: guarded\\('${m[1]}', \\w+\\)`));
    }
  });

  it('screens only navigate to registered screens', () => {
    const bad: string[] = [];
    for (const file of screenFiles(path.join(SRC, 'screens'))) {
      const text = fs.readFileSync(file, 'utf8');
      for (const m of text.matchAll(/navigate\(\s*'(\w+)'(?:\s+as never)?(?:\s*,\s*\{\s*screen:\s*'(\w+)')?/g)) {
        if (!registered.has(m[1])) bad.push(`${path.basename(file)} -> ${m[1]}`);
        if (m[2] && !registered.has(m[2])) bad.push(`${path.basename(file)} -> ${m[1]}/${m[2]}`);
      }
    }
    expect(bad).toEqual([]);
  });

  it('the Billing tab opens on the invoice list, not an invoice without params', () => {
    const billing = navigator.slice(navigator.indexOf('function BillingNavigator'));
    const first = billing.match(/<BillingStack\.Screen\s+name="(\w+)"/);
    expect(first?.[1]).toBe('InvoiceList');
  });

  it('check-in / check-out are registered wherever a reservation can be opened', () => {
    for (const stack of ['ReservationsNavigator', 'FrontDeskNavigator']) {
      const body = navigator.slice(navigator.indexOf(`function ${stack}`));
      const end = body.indexOf('\n}\n');
      const part = body.slice(0, end);
      expect(part).toContain('name="ReservationDetail"');
      expect(part).toContain('name="CheckIn"');
      expect(part).toContain('name="CheckOut"');
    }
  });

  it('no screen decides by role name', () => {
    const offenders = screenFiles(path.join(SRC, 'screens'))
      .filter((f) => /role\s*===|\.role\)|includes\(user\??\.role/.test(fs.readFileSync(f, 'utf8')))
      .map((f) => path.basename(f));
    expect(offenders).toEqual([]);
  });
});

describe('fixed flows (source checks)', () => {
  const read = (p: string) => fs.readFileSync(path.join(SRC, p), 'utf8');

  it('ReservationEdit never sends a status (status changes use the dedicated actions)', () => {
    const text = read('screens/reservations/ReservationEditScreen.tsx');
    expect(text).not.toMatch(/\bstatus\s*:/);
    expect(text).not.toMatch(/data\.status\s*=/);
  });

  it('housekeeping uses the real endpoints', () => {
    const api = read('services/api.ts') + read('services/apiServices.ts');
    expect(api).not.toMatch(/'\/housekeeping\/rooms\/'/);
    expect(api).not.toMatch(/'\/housekeeping\/my-tasks\/'/);
    expect(api).toContain("'/housekeeping/tasks/my-tasks/'");
  });

  it('room screens use the model status codes (VC/VD/OC/OD/OOO/OOS)', () => {
    for (const f of ['screens/rooms/RoomDetailScreen.tsx', 'screens/rooms/RoomListScreen.tsx',
      'screens/housekeeping/RoomStatusScreen.tsx']) {
      expect(read(f)).not.toMatch(/VACANT_CLEAN|VACANT_DIRTY|OCCUPIED_CLEAN|OUT_OF_ORDER/);
    }
  });

  it('maintenance completion sends the server field names', () => {
    // /maintenance/requests/<id>/complete/ (CompleteMaintenanceView) reads
    // resolution_notes (required), parts_cost and labor_hours
    const text = read('screens/maintenance/MaintenanceRequestScreen.tsx');
    expect(text).toMatch(/resolution_notes: notes\.trim\(\)/);
    expect(text).toMatch(/parts_cost: cost/);
    expect(text).toMatch(/labor_hours: hours/);
    expect(text).not.toMatch(/actual_cost/);
  });

  it('assign pickers use the assignable-staff endpoints, not the staff list', () => {
    const api = read('services/api.ts') + read('services/apiServices.ts');
    expect(api).toContain("'/maintenance/assignable-staff/'");
    expect(api).toContain("'/housekeeping/assignable-staff/'");
    expect(api).not.toContain("'/auth/users/'");
    const text = read('screens/maintenance/MaintenanceRequestScreen.tsx');
    expect(text).toMatch(/getAssignableStaff\(\)/);
    expect(text).not.toMatch(/users\.view/);
  });

  it('push registration sends the server field names', () => {
    const text = read('services/notifications.ts');
    expect(text).toMatch(/platform:/);
    expect(text).not.toMatch(/device_type:/);
  });
});
