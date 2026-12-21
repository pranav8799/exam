import { guardedFetch } from '../utils/apiGuard';

export type LogSource = 'system' | 'paper' | 'ai';
export type LogLevel = 'INFO' | 'WARNING' | 'ERROR' | 'CRITICAL';

export interface LogEntry {
  id: string;
  source: LogSource;
  time: string;
  last_seen: string | null;
  level: LogLevel;
  category: string;
  service: string | null;
  title: string | null;
  logger: string | null;
  event: string | null;
  message: string;
  exam_id: number | null;
  exam_label: string | null;
  actor: string | null;
  task_id: string | null;
  details: Record<string, any> | null;
  traceback: string | null;
  repeat_count: number;
  stage?: string;
  status?: string;
}

export interface LogFilters {
  sources: LogSource[];
  level: 'all' | 'warning' | 'error';
  category?: string;
  service?: string;
  q?: string;
  exam_id?: number | null;
  since?: string | null;
  until?: string | null;
  ai_success?: boolean;
}

export interface LogSummary {
  hours: number;
  system: { by_level: Record<string, number>; by_category: Record<string, number>; by_service: Record<string, number> };
  paper_failures: number;
  ai_errors: number;
  ai_cost_inr: number;
  latest_error: LogEntry | null;
  services: string[];
  categories: string[];
  sources: LogSource[];
  retention_days: number;
}

const BASE = '/api/v1/admin/logs';

function headers(): Record<string, string> {
  const token = localStorage.getItem('access_token');
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function errorMessage(res: Response, fallback: string): Promise<string> {
  const body = await res.json().catch(() => null);
  return typeof body?.detail === 'string' ? body.detail : fallback;
}

export async function fetchLogs(filters: LogFilters, before?: string | null, limit = 100): Promise<{ entries: LogEntry[]; next_cursor: string | null }> {
  const params = new URLSearchParams();
  params.set('sources', filters.sources.join(','));
  params.set('level', filters.level);
  params.set('limit', String(limit));
  if (filters.category) params.set('category', filters.category);
  if (filters.service) params.set('service', filters.service);
  if (filters.q) params.set('q', filters.q);
  if (filters.exam_id) params.set('exam_id', String(filters.exam_id));
  if (filters.since) params.set('since', filters.since);
  if (filters.until) params.set('until', filters.until);
  if (filters.ai_success) params.set('ai_success', 'true');
  if (before) params.set('before', before);
  const res = await guardedFetch(`${BASE}?${params.toString()}`, { headers: headers() });
  if (!res.ok) throw new Error(await errorMessage(res, 'Could not load the logs'));
  return res.json();
}

export async function fetchLogSummary(hours = 24): Promise<LogSummary> {
  const res = await guardedFetch(`${BASE}/summary?hours=${hours}`, { headers: headers() });
  if (!res.ok) throw new Error(await errorMessage(res, 'Could not load the log summary'));
  return res.json();
}
