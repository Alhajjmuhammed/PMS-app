import {
  Catalogue, EditorContext, assignableRoles, dependentsOf, diff, lockReason, moduleLevel, sameSet, setModule,
  togglePermission, viewCodes, withImplied, withinDelegate,
} from '../roleGrid';

const catalogue: Catalogue = {
  modules: [
    { code: 'rooms', label: 'Rooms', description: '', switchable: true, permissions: ['rooms.view', 'rooms.edit', 'rooms.delete', 'rooms.status'] },
    { code: 'users', label: 'Users', description: '', switchable: false, permissions: ['users.view', 'users.manage'] },
    { code: 'roles', label: 'Roles', description: '', switchable: false, permissions: ['roles.manage'] },
    { code: 'pos', label: 'POS', description: '', switchable: true, permissions: ['pos.view', 'pos.order'] },
  ],
  permissions: [
    'rooms.view', 'rooms.edit', 'rooms.delete', 'rooms.status', 'users.view', 'users.manage', 'roles.manage',
    'pos.view', 'pos.order',
  ].map((code) => ({ code, label: code, description: '', module: code.split('.')[0] })),
  implies: {
    'rooms.edit': ['rooms.view'],
    'rooms.delete': ['rooms.edit'],
    'rooms.status': ['rooms.view'],
    'users.manage': ['users.view'],
    'roles.manage': ['users.view'],
    'pos.order': ['pos.view'],
  },
  roles: [{ code: 'MANAGER', label: 'Manager' }, { code: 'FRONT_DESK', label: 'Front Desk' }],
  owner_role: 'ADMIN',
};

const owner: EditorContext = { fullEditor: true, editorPermissions: new Set(), disabledModules: new Set() };
const delegate: EditorContext = {
  fullEditor: false,
  editorPermissions: new Set(['rooms.view', 'rooms.edit', 'users.view', 'users.manage', 'roles.manage', 'pos.view']),
  disabledModules: new Set(),
};

describe('implications', () => {
  it('withImplied / dependentsOf', () => {
    expect(Array.from(withImplied(['rooms.delete'], catalogue.implies)).sort()).toEqual(['rooms.delete', 'rooms.edit', 'rooms.view']);
    expect(Array.from(dependentsOf('rooms.view', catalogue.implies, catalogue.permissions.map((p) => p.code))).sort())
      .toEqual(['rooms.delete', 'rooms.edit', 'rooms.status']);
  });
});

describe('togglePermission', () => {
  it('ticking adds what it implies', () => {
    const r = togglePermission(new Set(), 'rooms.delete', true, catalogue, owner);
    expect(r.ok && Array.from(r.selected).sort()).toEqual(['rooms.delete', 'rooms.edit', 'rooms.view']);
  });

  it('unticking removes what depends on it', () => {
    const r = togglePermission(new Set(['rooms.view', 'rooms.edit', 'rooms.status', 'pos.view']), 'rooms.view', false, catalogue, owner);
    expect(r.ok && Array.from(r.selected)).toEqual(['pos.view']);
  });

  it('switched-off modules are locked for everybody', () => {
    const ctx = { ...owner, disabledModules: new Set(['pos']) };
    expect(lockReason('pos.view', ctx)).toMatch(/switched off/);
    expect(togglePermission(new Set(), 'pos.view', true, catalogue, ctx).ok).toBe(false);
    expect(lockReason('rooms.view', ctx)).toBeNull();
  });

  it('a delegate cannot give what he does not have', () => {
    expect(lockReason('rooms.delete', delegate)).toMatch(/yourself/);
    expect(togglePermission(new Set(), 'rooms.delete', true, catalogue, delegate).ok).toBe(false);
    expect(togglePermission(new Set(), 'rooms.edit', true, catalogue, delegate).ok).toBe(true);
    expect(togglePermission(new Set(), 'pos.order', true, catalogue, delegate).ok).toBe(false);
  });

  it('a delegate never gives or takes staff management', () => {
    expect(lockReason('users.manage', delegate)).toMatch(/owner/);
    expect(lockReason('roles.manage', delegate)).toMatch(/owner/);
    expect(lockReason('users.manage', owner)).toBeNull();
  });

  it('a delegate cannot take away (via a dependency) what he does not have', () => {
    const r = togglePermission(new Set(['rooms.view', 'rooms.edit', 'rooms.delete']), 'rooms.view', false, catalogue, delegate);
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.reason).toMatch(/rooms.delete/);
  });
});

describe('module helpers', () => {
  const rooms = catalogue.modules[0];

  it('setModule all / none respects locks', () => {
    expect(Array.from(setModule(new Set(), rooms, true, catalogue, owner)).sort())
      .toEqual(['rooms.delete', 'rooms.edit', 'rooms.status', 'rooms.view']);
    expect(Array.from(setModule(new Set(), rooms, true, catalogue, delegate)).sort()).toEqual(['rooms.edit', 'rooms.view']);
    expect(setModule(new Set(['rooms.view', 'rooms.edit', 'pos.view']), rooms, false, catalogue, owner)).toEqual(new Set(['pos.view']));
  });

  it('moduleLevel and viewCodes', () => {
    expect(viewCodes(rooms)).toEqual(['rooms.view']);
    expect(moduleLevel(new Set(), rooms)).toBe('none');
    expect(moduleLevel(new Set(['rooms.view']), rooms)).toBe('view');
    expect(moduleLevel(new Set(['rooms.view', 'rooms.edit']), rooms)).toBe('some');
    expect(moduleLevel(new Set(rooms.permissions), rooms)).toBe('all');
  });

  it('diff / sameSet', () => {
    expect(diff(['a', 'b'], ['b', 'c'])).toEqual({ added: ['c'], removed: ['a'] });
    expect(sameSet(['a', 'b'], ['b', 'a'])).toBe(true);
    expect(sameSet(['a'], ['a', 'b'])).toBe(false);
  });
});

describe('roles an editor may give', () => {
  const roles = [
    { code: 'MANAGER', permissions: ['rooms.view', 'users.manage', 'users.view'] },
    { code: 'FRONT_DESK', permissions: ['rooms.view'] },
    { code: 'POS_STAFF', permissions: ['pos.view', 'pos.order'] },
  ];

  it('owner accounts only for the system admin', () => {
    expect(assignableRoles(roles, { systemAdmin: true, fullEditor: true, permissions: new Set() }))
      .toEqual(['ADMIN', 'MANAGER', 'FRONT_DESK', 'POS_STAFF']);
    expect(assignableRoles(roles, { systemAdmin: false, fullEditor: true, permissions: new Set() }))
      .toEqual(['MANAGER', 'FRONT_DESK', 'POS_STAFF']);
  });

  it('a delegate gives only roles within his own permissions and without staff management', () => {
    const mine = new Set(['rooms.view', 'users.view', 'users.manage', 'pos.view']);
    expect(assignableRoles(roles, { systemAdmin: false, fullEditor: false, permissions: mine })).toEqual(['FRONT_DESK']);
    expect(withinDelegate(['rooms.view'], mine)).toBe(true);
    expect(withinDelegate(['users.manage'], mine)).toBe(false);
  });
});
