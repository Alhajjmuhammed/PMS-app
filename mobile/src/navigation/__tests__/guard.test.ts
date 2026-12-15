/**
 * The screen guard decides from the signed-in user what a screen renders: the screen,
 * "No access", or (system admin without a property) "Choose a property". Every route
 * is wrapped, so a navigate() / back stack / tab to a screen the user may not open
 * never renders it (and never loads its data). Called directly with a mocked useAuth
 * (no renderer needed: the guard returns the element to render).
 */
import React from 'react';

let mockUser: any = null;
jest.mock('../../contexts/AuthContext', () => ({ useAuth: () => ({ user: mockUser }) }));
jest.mock('@expo/vector-icons', () => ({ Ionicons: () => null }));
jest.mock('react-native-paper', () => ({ Button: () => null, Text: () => null, MD3LightTheme: { colors: {} } }));

// eslint-disable-next-line import/first
import { guarded, NoAccess, PickPropertyPrompt } from '../guard';
// eslint-disable-next-line import/first
import { SCREEN_PERMS, ALL_PERMISSIONS, ROLE_DEFAULTS, canAccessScreen, expandPermissions } from '../../utils/permissions';

function Screen() {
  return null;
}

const render = (route: string, user: any, props: any = {}) => {
  mockUser = user;
  const Guarded = guarded(route, Screen) as (p: any) => React.ReactElement<any>;
  return Guarded(props) as React.ReactElement<any>;
};

const staff = (codes: readonly string[]) => ({ id: 1, role: 'FRONT_DESK', permissions: Array.from(expandPermissions(codes)) });

describe('screen guard', () => {
  it('renders the screen only with its permission', () => {
    expect(render('CheckIn', staff(ROLE_DEFAULTS.FRONT_DESK)).type).toBe(Screen);
    expect(render('CheckIn', staff(['frontdesk.checkin'])).type).toBe(NoAccess);
    expect(render('CheckIn', staff(['frontdesk.checkin', 'reservations.view', 'rooms.view'])).type).toBe(Screen);
    expect(render('CheckOut', staff(['frontdesk.checkout'])).type).toBe(NoAccess);
    expect(render('CheckOut', staff(['frontdesk.checkout', 'reservations.view'])).type).toBe(Screen);
    expect(render('PaymentScreen', staff(ROLE_DEFAULTS.FRONT_DESK)).type).toBe(NoAccess);
    expect(render('PaymentScreen', staff(ROLE_DEFAULTS.ACCOUNTANT)).type).toBe(Screen);
    expect(render('MyTasks', staff(ROLE_DEFAULTS.MAINTENANCE)).type).toBe(NoAccess);
  });

  it('unknown routes and signed-out users get "No access"', () => {
    expect(render('SomethingNew', staff(ALL_PERMISSIONS)).type).toBe(NoAccess);
    expect(render('Dashboard', null).type).toBe(NoAccess);
  });

  it('every route, for every built-in role: screen iff canAccessScreen', () => {
    for (const [role, codes] of Object.entries({ ...ROLE_DEFAULTS, ADMIN: ALL_PERMISSIONS, GUEST: [] })) {
      for (const route of Object.keys(SCREEN_PERMS)) {
        const el = render(route, staff(codes));
        expect([role, route, el.type === Screen]).toEqual([role, route, canAccessScreen(staff(codes), route)]);
      }
    }
  });

  it('a permission taken away while the screen is open: the next render shows "No access"', () => {
    const before = staff(['reservations.view', 'reservations.edit']);
    expect(render('ReservationEdit', before).type).toBe(Screen);
    const after = staff(['reservations.view']); // /auth/me re-read after a 403 / on foreground
    expect(render('ReservationEdit', after).type).toBe(NoAccess);
  });

  it('system admin: hotel screens ask for a property first; property / profile screens do not', () => {
    const root = { id: 9, role: 'ADMIN', is_superuser: true, is_system_admin: true, permissions: [...ALL_PERMISSIONS],
      acting_property: null };
    const navigate = jest.fn();
    const prompt = render('ReservationList', root, { navigation: { navigate } });
    expect(prompt.type).toBe(PickPropertyPrompt);
    prompt.props.onPick();
    expect(navigate).toHaveBeenCalledWith('Properties', { screen: 'PropertyList' });
    expect(render('PropertyList', root).type).toBe(Screen);
    expect(render('Profile', root).type).toBe(Screen);
    expect(render('Dashboard', root).type).toBe(Screen);
    const working = { ...root, acting_property: { id: 3, name: 'Home' } };
    expect(render('ReservationList', working).type).toBe(Screen);
  });
});
