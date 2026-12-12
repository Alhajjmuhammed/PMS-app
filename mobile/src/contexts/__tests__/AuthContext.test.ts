import { pickProfile } from '../AuthContext';
import { can, visibleTabs } from '../../utils/permissions';

describe('stored profile', () => {
  const me = {
    id: 3,
    email: 'fd@example.com',
    first_name: 'F',
    last_name: 'D',
    role: 'FRONT_DESK',
    assigned_property: { id: 2, name: 'Hotel' },
    is_active: true,
    is_superuser: false,
    phone: '123',
    permissions: ['reservations.view', 'guests.view'],
    modules: ['reservations', 'guests'],
    custom_role: { id: 9, name: 'Night clerk', base_role: 'FRONT_DESK' },
    is_property_admin: false,
    is_system_admin: false,
    acting_property: null,
  };

  it('keeps permissions, modules, custom role and admin flags from login / MFA / me', () => {
    const p = pickProfile(me)!;
    expect(p.permissions).toEqual(['reservations.view', 'guests.view']);
    expect(p.modules).toEqual(['reservations', 'guests']);
    expect(p.custom_role).toEqual({ id: 9, name: 'Night clerk', base_role: 'FRONT_DESK' });
    expect(p.is_property_admin).toBe(false);
    expect(p.is_system_admin).toBe(false);
    expect(p.acting_property).toBeNull();
    expect((p as any).phone).toBeUndefined();
    // decisions follow the stored list, not the role
    expect(can(p, 'frontdesk.checkin')).toBe(false);
    expect(visibleTabs(p)).toEqual(['Dashboard', 'Reservations', 'Guests', 'Notifications', 'Profile']);
  });

  it('an old server without permissions falls back to role defaults', () => {
    // (an old server sends neither permissions nor modules)
    const { permissions, modules, ...old } = me;
    const p = pickProfile(old)!;
    expect(p.permissions).toBeUndefined();
    expect(can(p, 'frontdesk.checkin')).toBe(true);
    // with a module list the fallback drops the switched-off modules (like the web app)
    expect(can({ ...p, modules: ['reservations', 'guests'] }, 'frontdesk.checkin')).toBe(false);
  });

  it('no payload, no user', () => {
    expect(pickProfile(undefined)).toBeNull();
  });
});
