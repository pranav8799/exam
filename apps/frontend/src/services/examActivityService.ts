import { guardedFetch } from '../utils/apiGuard';

/** Paper activity log and journey (backend: app/routers/exam_activity.py). */
const API_BASE_URL = '/api/v1/admin/exam-activity';

function getAuthHeader() {
  let token = localStorage.getItem('access_token');
  if (!token) {
    const storedUser = localStorage.getItem('user');
    if (storedUser) {
      try {
        const parsed = JSON.parse(storedUser);
        token = parsed.access_token || parsed.token || null;
      } catch (e) {}
    }
  }
  return {
    Authorization: `Bearer ${token || ''}`,
    'Content-Type': 'application/json',
  };
}

export type ActivityStage = 'upload' | 'extraction' | 'translation' | 'review' | 'publish' | 'vectors' | 'similar' | 'delete';
export type ActivityStatus = 'started' | 'success' | 'warning' | 'failed' | 'info';

export interface ActivityEntry {
  id: number;
  exam_id: number | null;
  exam_label: string | null;
  stage: ActivityStage;
  action: string;
  status: ActivityStatus;
  message: string;
  details: Record<string, any>;
  actor_id: number | null;
  actor_email: string | null;
  actor_name: string | null;
  /** admin = a person, system = automatic (worker, nightly job), script = command line */
  source: 'admin' | 'system' | 'script' | string;
  created_at: string | null;
}

export interface ActivityPage {
  total: number;
  items: ActivityEntry[];
}

export type JourneyState = 'done' | 'running' | 'in_progress' | 'pending' | 'failed' | 'stopped' | 'disabled' | 'unknown';

export interface JourneyStep {
  key: 'upload' | 'extraction' | 'review' | 'publish' | 'translation' | 'vectors' | 'similar';
  label: string;
  state: JourneyState;
  at: string | null;
  detail: string | null;
  /** What to do next for this step, when it isn't done */
  todo?: string | null;
}

export interface PaperJourney {
  exam: { id: number; name: string; code: string; label: string; status: string; is_active: boolean; questions: number };
  steps: JourneyStep[];
  /** Uploaded, extracted, approved, published, vectors and similar lists all done */
  ready: boolean;
}

export interface PaperActivity extends ActivityPage {
  journey: PaperJourney | null;
}

export interface ActivityFilters {
  examId?: number;
  stage?: ActivityStage | '';
  status?: ActivityStatus | '';
  q?: string;
  hideQuestionEvents?: boolean;
  limit?: number;
  offset?: number;
}

async function errorText(res: Response, fallback: string): Promise<string> {
  const data = await res.json().catch(() => ({}));
  const detail = (data as any).detail;
  return typeof detail === 'string' ? detail : fallback;
}

export async function fetchActivityLog(filters: ActivityFilters = {}): Promise<ActivityPage> {
  const params = new URLSearchParams();
  if (filters.examId != null) params.set('exam_id', String(filters.examId));
  if (filters.stage) params.set('stage', filters.stage);
  if (filters.status) params.set('status', filters.status);
  if (filters.q && filters.q.trim()) params.set('q', filters.q.trim());
  if (filters.hideQuestionEvents) params.set('hide_question_events', 'true');
  params.set('limit', String(filters.limit ?? 50));
  params.set('offset', String(filters.offset ?? 0));
  const res = await guardedFetch(`${API_BASE_URL}?${params.toString()}`, { headers: getAuthHeader() });
  if (!res.ok) throw new Error(await errorText(res, 'Could not load the activity log.'));
  return res.json();
}

export async function fetchPaperActivity(examId: number | string): Promise<PaperActivity> {
  const res = await guardedFetch(`${API_BASE_URL}/exams/${examId}`, { headers: getAuthHeader() });
  if (!res.ok) throw new Error(await errorText(res, 'Could not load this paper’s activity.'));
  return res.json();
}
