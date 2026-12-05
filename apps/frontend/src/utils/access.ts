/**
 * Who gets the Pro features (study planner, challenges, mistake notebook, full analysis):
 * Premium students, students in their free trial (the days an admin sets), and staff.
 * The backend decides (`has_full_access` on /auth/me); older sessions without it fall back to the tier.
 */
type AccessUser = {
  role?: string;
  subscription_tier?: string | null;
  has_full_access?: boolean | null;
  trial_active?: boolean | null;
  trial_days_remaining?: number | null;
} | null | undefined;

export function storedUser(): AccessUser {
  try {
    return JSON.parse(localStorage.getItem('user') || 'null');
  } catch {
    return null;
  }
}

export function hasFullAccess(user: AccessUser = storedUser()): boolean {
  if (!user) return false;
  if (user.role && user.role !== 'STUDENT') return true;
  if (typeof user.has_full_access === 'boolean') return user.has_full_access;
  return user.subscription_tier === 'PREMIUM';
}

/** Days left in the free trial, or null when the student is not in one (or is Premium). */
export function trialDaysLeft(user: AccessUser = storedUser()): number | null {
  if (!user || user.subscription_tier === 'PREMIUM' || !user.trial_active) return null;
  return user.trial_days_remaining ?? null;
}
