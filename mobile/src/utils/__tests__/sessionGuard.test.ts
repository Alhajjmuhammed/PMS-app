/**
 * A slow /auth/me answer must never bring back a session that is over
 * (contexts/AuthContext.tsx refreshUser / selectProperty / loadStoredAuth).
 */
import * as fs from 'fs';
import * as path from 'path';
import { createSessionGuard, mayApplyProfile } from '../sessionGuard';

describe('session guard', () => {
  it('a capture stays current until the next bump', () => {
    const g = createSessionGuard();
    const check = g.capture();
    expect(check()).toBe(true);
    g.bump();
    expect(check()).toBe(false);
    expect(g.capture()()).toBe(true);
  });

  it('refresh answer after logout is discarded', () => {
    const g = createSessionGuard();
    const asked = { generation: g.current(), actingPropertyId: null };
    g.bump(); // logout
    expect(mayApplyProfile(asked, { generation: g.current(), actingPropertyId: null }, false)).toBe(false);
    // even if the token check alone would pass (a new sign-in stored a token)
    g.bump(); // new sign-in
    expect(mayApplyProfile(asked, { generation: g.current(), actingPropertyId: null }, true)).toBe(false);
  });

  it('refresh answer with the token gone is discarded', () => {
    const g = createSessionGuard();
    const snap = { generation: g.current(), actingPropertyId: null };
    expect(mayApplyProfile(snap, snap, false)).toBe(false);
  });

  it('refresh answer for another property is discarded', () => {
    expect(mayApplyProfile({ generation: 1, actingPropertyId: 3 }, { generation: 1, actingPropertyId: 4 }, true))
      .toBe(false);
  });

  it('a current answer is applied', () => {
    expect(mayApplyProfile({ generation: 2, actingPropertyId: 5 }, { generation: 2, actingPropertyId: 5 }, true))
      .toBe(true);
  });

  it('AuthContext starts a new generation on logout, sign-in, 401 and property switch', () => {
    const src = fs.readFileSync(path.join(__dirname, '../../contexts/AuthContext.tsx'), 'utf8');
    const body = (name: string) => {
      const start = src.indexOf(name);
      expect(start).toBeGreaterThan(-1);
      return src.slice(start, start + 400);
    };
    expect(body('const logout = async')).toContain('session.bump()');
    expect(body('const startSession = async')).toContain('session.bump()');
    expect(body('authEvents.onUnauthorized(')).toContain('session.bump()');
    expect(body('const selectProperty = async')).toContain('session.bump()');
    expect(src).toContain('mayApplyProfile(asked, now, hasToken)');
  });
});
