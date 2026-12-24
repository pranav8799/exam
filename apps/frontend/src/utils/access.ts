/**
 * Who gets which features. The backend decides and reports it on /auth/me:
 * - plan_level: 0 = free, 1 = Plan 1 (study planner, challenges, unlimited questions, analytics),
 *   2 = Plan 2 (everything in Plan 1, plus current affairs). Staff count as Plan 2.
 * - analytics_unlocked: a paid plan, or a free student who still has free questions left.
 * Older stored sessions without these fields fall back to the subscription tier.
 */
type AccessUser = {
  role?: string;
  subscription_tier?: string | null;
  has_full_access?: boolean | null;
  plan_level?: number | null;
  analytics_unlocked?: boolean | null;
} | null | undefined;

export function storedUser(): AccessUser {
  try {
    return JSON.parse(localStorage.getItem('user') || 'null');
  } catch {
    return null;
  }
}

/** 0 = free, 1 = Plan 1, 2 = Plan 2 (staff: 2). */
export function planLevel(user: AccessUser = storedUser()): number {
  if (!user) return 0;
  if (user.role && user.role !== 'STUDENT') return 2;
  if (typeof user.plan_level === 'number') return user.plan_level;
  if (typeof user.has_full_access === 'boolean') return user.has_full_access ? 2 : 0;
  return user.subscription_tier === 'PREMIUM' ? 2 : 0;
}

/** On a paid plan (Plan 1 or Plan 2): study planner, challenges, unlimited questions. */
export function hasFullAccess(user: AccessUser = storedUser()): boolean {
  return planLevel(user) >= 1;
}

/** Current affairs in the app: Plan 2. */
export function hasCurrentAffairs(user: AccessUser = storedUser()): boolean {
  return planLevel(user) >= 2;
}

/** Analytics: a paid plan, or free questions still left. */
export function analyticsUnlocked(user: AccessUser = storedUser()): boolean {
  if (planLevel(user) >= 1) return true;
  return user?.analytics_unlocked !== false;
}
