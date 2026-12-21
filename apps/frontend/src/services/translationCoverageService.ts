import { guardedFetch } from '../utils/apiGuard';

export type CoverageKind = 'questions' | 'options' | 'explanations' | 'analyses';
export type CoverageCounts = Record<CoverageKind, number>;
export type RemainingKind = CoverageKind | 'passages';
export type Parts = 'all' | 'questions' | 'explanations';

/** Per-paper pipeline status of the last translation of that paper */
export interface PaperTranslationStatus {
  status: 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED' | 'CANCELLED' | string;
  step: string;
  progress_percent: number;
  error: string | null;
  completed_at: string | null;
}

export interface Sized {
  items: number;
  chars: number;
}

export interface ExamCoverage {
  exam_id: number;
  name: string;
  code: string;
  questions: number;
  options: number;
  /** Keyed by language code: en, hi, mr */
  by_language: Record<string, CoverageCounts>;
  missing: number;
  /** What a run would translate, per language and kind */
  remaining: Record<string, Partial<Record<RemainingKind, Sized>>>;
  remaining_items: number;
  remaining_chars: number;
  estimate_inr: number;
  translation_run: PaperTranslationStatus | null;
}

export interface CostEstimate {
  model: string;
  items: number;
  chars: number;
  requests: number;
  input_tokens: number;
  output_tokens: number;
  usd: number;
  inr: number;
  inr_low: number;
  inr_high: number;
  usd_to_inr: number;
  price_usd_per_million: { input: number | null; output: number | null };
  output_ratio: number;
  ratio_source: string;
  by_language: Record<string, Partial<Record<RemainingKind, Sized>>>;
  papers?: number;
  exam_ids?: number[];
}

export interface RunPaper {
  exam_id: number;
  name: string | null;
  status: 'done' | 'failed';
  texts_added?: number;
  explanations_added?: number;
  analyses_added?: number;
  error?: string;
}

export interface TranslationRunInfo {
  id: number;
  status: 'queued' | 'running' | 'succeeded' | 'warning' | 'stopped' | 'failed';
  trigger: string;
  triggered_by_id: number | null;
  triggered_by_email: string | null;
  options: { exam_ids: number[] | null; languages: string[]; parts: Parts; budget_inr: number | null };
  estimate: Partial<CostEstimate>;
  progress: {
    exam_ids?: number[];
    exams_total?: number;
    exams_done?: number;
    exams_failed?: number;
    current_exam?: { id: number; name: string | null } | null;
    texts_added?: number;
    explanations_added?: number;
    analyses_added?: number;
    spent_inr?: number;
    requests_ok?: number;
    requests_failed?: number;
    papers?: RunPaper[];
  };
  summary: Record<string, any>;
  error_code: string | null;
  error_message: string | null;
  stop_requested: boolean;
  created_at: string | null;
  started_at: string | null;
  heartbeat_at: string | null;
  finished_at: string | null;
  executes_on?: 'worker' | 'api';
}

export interface SpendWindow {
  inr: number;
  requests: number;
}

export interface TranslationTracker {
  languages: { code: string; name: string; native_name: string }[];
  totals: { questions: number; options: number; missing: number; by_language: Record<string, CoverageCounts> };
  exams: ExamCoverage[];
  funnel: {
    papers: number;
    papers_with_pdf: number;
    papers_with_questions: number;
    papers_published: number;
    questions: number;
    questions_published: number;
    options: number;
    passages: number;
    explanations: number;
    analyses: number;
    papers_fully_translated: number;
    papers_partly_translated: number;
    papers_not_translated: number;
  };
  estimate: Record<Parts, CostEstimate>;
  spend: { today: SpendWindow; last_7_days: SpendWindow; last_30_days: SpendWindow; all_time: SpendWindow; errors_last_24h: number };
  settings: { enabled: boolean; has_api_key: boolean; model: string; usd_to_inr: number };
  active_run: TranslationRunInfo | null;
  recent_runs: TranslationRunInfo[];
}

export interface RunScope {
  exam_ids?: number[] | null;
  languages?: string[];
  parts?: Parts;
}

const BASE = '/api/v1/admin/translations';

function headers(): Record<string, string> {
  const token = localStorage.getItem('access_token');
  return { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) };
}

async function errorMessage(res: Response, fallback: string): Promise<string> {
  const body = await res.json().catch(() => null);
  const detail = body?.detail;
  if (typeof detail === 'string') return detail;
  if (detail && typeof detail.message === 'string') return detail.message;
  return fallback;
}

export async function fetchTranslationTracker(): Promise<TranslationTracker> {
  const res = await guardedFetch(BASE, { headers: headers() });
  if (!res.ok) throw new Error(await errorMessage(res, 'Could not load the translation tracker'));
  return res.json();
}

export async function estimateTranslation(scope: RunScope): Promise<CostEstimate> {
  const res = await guardedFetch(`${BASE}/estimate`, { method: 'POST', headers: headers(), body: JSON.stringify(scope) });
  if (!res.ok) throw new Error(await errorMessage(res, 'Could not estimate the cost'));
  return res.json();
}

export async function startTranslationRun(scope: RunScope & { budget_inr?: number | null }): Promise<TranslationRunInfo> {
  const res = await guardedFetch(`${BASE}/runs`, { method: 'POST', headers: headers(), body: JSON.stringify(scope) });
  if (!res.ok) throw new Error(await errorMessage(res, 'Could not start the translation run'));
  return res.json();
}

export async function stopTranslationRun(runId: number): Promise<TranslationRunInfo> {
  const res = await guardedFetch(`${BASE}/runs/${runId}/stop`, { method: 'POST', headers: headers() });
  if (!res.ok) throw new Error(await errorMessage(res, 'Could not stop the run'));
  return res.json();
}
