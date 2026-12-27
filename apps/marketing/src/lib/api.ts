// Server-side client for the FastAPI backend. In Docker this is the internal service URL.
const API_URL = (process.env.API_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '');

/** A public headline: the article itself is part of Plan 2, so the API sends no article text. */
export interface CurrentAffair {
  id: number;
  title: string;
  topic: string | null;
  subtopic: string | null;
  date: string;
  updated_at: string;
}

export interface CurrentAffairPage {
  items: CurrentAffair[];
  total: number;
  page: number;
  size: number;
}

export interface Plan {
  id: number;
  plan_code: string;
  name: string;
  description: string | null;
  price_cents: number;
  currency: string;
  billing_interval: string;
  metadata_json: { features?: string[]; [k: string]: unknown } | null;
}

export interface ExamCoverage {
  exam_type: string;
  /** exam_types.type, e.g. "upsccse"; matches examCode in the exam pages */
  code: string;
  papers: number;
  years: number[];
  first_year: number | null;
  last_year: number | null;
  questions: number;
}

/** GET /public/exams/{code}/pyq-analysis: one exam's PYQs by year, by subject and by topic frequency. */
export interface PyqAnalysis {
  exam: { name: string; code: string };
  papers: number;
  total_questions: number;
  /** Newest first */
  years: { year: number; questions: number }[];
  /** Most questions first; by_year keys are years as strings */
  subjects: { name: string; questions: number; by_year: Record<string, number> }[];
  /** Topics asked in the most years first */
  topics: { subject: string; topic: string; questions: number; years: number[]; years_count: number }[];
}

/** A PYQ that has its own public page. `title` is the whole question as one line of plain text. */
export interface PublicQuestionSummary {
  id: number;
  number: number;
  year: number | null;
  subject: string | null;
  topic: string | null;
  title: string;
  updated_at: string;
}

export interface PublicQuestion extends PublicQuestionSummary {
  question_md: string;
  options: { label: string; text: string; is_correct: boolean }[];
  solution_md: string;
  previous: PublicQuestionSummary | null;
  next: PublicQuestionSummary | null;
  related: PublicQuestionSummary[];
}

export class NotFoundError extends Error {}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${API_URL}/api/v1${path}`, { signal: AbortSignal.timeout(8000) });
  if (res.status === 404) throw new NotFoundError(path);
  if (!res.ok) throw new Error(`GET ${path} failed: ${res.status}`);
  return res.json() as Promise<T>;
}

// Small in-process TTL cache so crawler bursts don't hammer the API.
const cache = new Map<string, { at: number; value: unknown }>();
async function cached<T>(key: string, ttlMs: number, load: () => Promise<T>): Promise<T> {
  const hit = cache.get(key);
  if (hit && Date.now() - hit.at < ttlMs) return hit.value as T;
  const value = await load();
  cache.set(key, { at: Date.now(), value });
  return value;
}

const FIVE_MIN = 5 * 60 * 1000;

export const api = {
  currentAffairs: (page = 1, size = 20) =>
    cached(`ca:${page}:${size}`, FIVE_MIN, () =>
      get<CurrentAffairPage>(`/public/current-affairs?page=${page}&size=${size}`),
    ),
  currentAffair: (id: number) =>
    cached(`ca:${id}`, FIVE_MIN, () => get<CurrentAffair>(`/public/current-affairs/${id}`)),
  plans: () => cached('plans', FIVE_MIN, () => get<{ plans: Plan[] }>('/plans').then((r) => r.plans)),
  examCoverage: () =>
    cached('exam-coverage', FIVE_MIN, () =>
      get<{ exams: ExamCoverage[]; total_questions: number }>('/public/exams/coverage'),
    ),
  pyqAnalysis: (code: string) =>
    cached(`pyq-analysis:${code}`, FIVE_MIN, () =>
      get<PyqAnalysis>(`/public/exams/${encodeURIComponent(code)}/pyq-analysis`),
    ),
  /** Every question of the exam that has a public page, newest paper first */
  publicQuestions: (code: string) =>
    cached(`public-questions:${code}`, FIVE_MIN, () =>
      get<{ items: PublicQuestionSummary[] }>(`/public/exams/${encodeURIComponent(code)}/questions`).then((r) => r.items),
    ),
  publicQuestion: (code: string, id: number) =>
    cached(`public-question:${code}:${id}`, FIVE_MIN, () =>
      get<PublicQuestion>(`/public/exams/${encodeURIComponent(code)}/questions/${id}`),
    ),
};
