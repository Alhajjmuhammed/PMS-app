/**
 * Session generations: every sign-in, sign-out, 401 and property switch starts a new
 * generation. A slow /auth/me answer (5-minute refresh, back to the foreground, after a
 * 403) that was asked for in an older generation is thrown away, so it never shows the
 * previous user's app after logout or overwrites a newer sign-in.
 */
export interface SessionGuard {
  /** Start a new generation (logout, sign-in, 401, property switch). */
  bump(): number;
  /** The current generation. */
  current(): number;
  /** Remember the generation now; the returned check says whether it is still current. */
  capture(): () => boolean;
}

export function createSessionGuard(): SessionGuard {
  let generation = 0;
  return {
    bump: () => {
      generation += 1;
      return generation;
    },
    current: () => generation,
    capture: () => {
      const at = generation;
      return () => at === generation;
    },
  };
}

export interface RefreshSnapshot {
  generation: number;
  actingPropertyId: number | null;
}

/**
 * May a profile asked for at `asked` be applied now? Only in the same session
 * generation, for the same chosen property, and while a token is still stored.
 */
export function mayApplyProfile(asked: RefreshSnapshot, now: RefreshSnapshot, hasToken: boolean): boolean {
  return hasToken && asked.generation === now.generation && asked.actingPropertyId === now.actingPropertyId;
}
