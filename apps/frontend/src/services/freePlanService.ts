import { guardedFetch } from '../utils/apiGuard';

/**
 * Free questions for students without a paid plan. They are one-time and never reset:
 * 100 in tests (PYQ Simulation) and 25 on the practice page (Analyse & Practice PYQs).
 * Plan 1, Plan 2 and staff are unlimited.
 */
export type FreeBucket = 'tests' | 'practice';

/** One set of free questions. */
export interface FreeUsage {
  limited: boolean;
  limit: number | null;
  used: number | null;
  remaining: number | null;
}

/** The whole picture, as /users/me/free-usage returns it. */
export interface FreeUsageSummary {
  limited: boolean;
  plan_level: number;
  /** Analytics open: a paid plan, or free questions still left. */
  analytics: boolean;
  tests: { limit: number; used: number; remaining: number } | null;
  practice: { limit: number; used: number; remaining: number } | null;
}

export const QUOTA_CODE = 'FREE_QUOTA_REACHED';
export const ANALYSIS_LOCKED_CODE = 'FREE_PLAN_ANALYSIS_LOCKED';

/** Thrown when the server refuses a new answer because the free questions are used up. */
export class FreeQuotaReachedError extends Error {
  constructor(message = 'Free questions used up') {
    super(message);
    this.name = 'FreeQuotaReachedError';
  }
}

function authHeaders(): Record<string, string> {
  const token = localStorage.getItem('access_token');
  return token ? { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' } : { 'Content-Type': 'application/json' };
}

function pick(summary: FreeUsageSummary | null | undefined, bucket: FreeBucket): FreeUsage | null {
  if (!summary) return null;
  const b = summary[bucket];
  if (!summary.limited || !b) return { limited: false, limit: null, used: null, remaining: null };
  return { limited: true, limit: b.limit, used: b.used, remaining: b.remaining };
}

export async function fetchFreeUsageSummary(): Promise<FreeUsageSummary | null> {
  try {
    const res = await guardedFetch('/api/v1/users/me/free-usage', { headers: authHeaders() });
    return res.ok ? await res.json() : null;
  } catch {
    return null;
  }
}

/** One set of free questions, or null when it can't be loaded (callers then don't block anything client-side). */
export async function fetchFreeUsage(bucket: FreeBucket): Promise<FreeUsage | null> {
  return pick(await fetchFreeUsageSummary(), bucket);
}

/**
 * Records a practice-page answer for a signed-in student and returns the practice questions left.
 * Throws FreeQuotaReachedError when the free practice questions are used up.
 */
export async function recordPracticeAnswer(questionId: number | string, selectedOptionId?: number | string | null): Promise<FreeUsage | null> {
  const res = await guardedFetch('/api/v1/practice/answers', {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify({
      question_id: Number(questionId),
      selected_option_id: selectedOptionId != null && selectedOptionId !== '' ? Number(selectedOptionId) : null,
    }),
  });
  if (res.status === 403) {
    const body = await res.json().catch(() => null);
    if (body?.detail?.code === QUOTA_CODE) throw new FreeQuotaReachedError(body.detail.message);
  }
  if (!res.ok) return null; // not limit-related: don't stop the student from practising
  const body = await res.json();
  return pick(body?.usage, 'practice');
}
