import { guardedFetch } from '../utils/apiGuard';

const CA_API = '/api/v1/current-affairs';

function authHeaders(): Record<string, string> {
  const token = localStorage.getItem('access_token');
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  return headers;
}

/** news = hand-written daily article; the other three are extracted from uploaded PDFs. */
export type CurrentAffairKind = 'news' | 'prelims' | 'mains' | 'one_liner';

/** A section, or every section together (the "Current Affairs" tab). */
export type FeedKind = CurrentAffairKind | 'all';

export const KIND_LABELS: Record<Exclude<CurrentAffairKind, 'news'>, string> = {
  prelims: 'Prelims Facts',
  mains: 'Mains Analysis',
  one_liner: 'Mains One-liners',
};

/** Which section an item belongs to, as students see it. */
export const SECTION_LABELS: Record<CurrentAffairKind, string> = {
  news: 'Current Affairs',
  ...KIND_LABELS,
};
export const sectionLabel = (kind?: string | null) => SECTION_LABELS[(kind || 'news') as CurrentAffairKind] || 'Current Affairs';

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
/** "16 Dec 2026, 8:12 PM" in the reader's time zone; '' when there is no time. */
export function formatStamp(iso?: string | null): string {
  if (!iso) return '';
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return '';
  const h = t.getHours() % 12 || 12;
  return `${t.getDate()} ${MONTHS[t.getMonth()]} ${t.getFullYear()}, ${h}:${String(t.getMinutes()).padStart(2, '0')} ${t.getHours() < 12 ? 'AM' : 'PM'}`;
}

export interface PrelimsData {
  why_in_news: string;
  background: string[];
  key_facts: string[];
}
export interface MainsPoint {
  text: string;
  sub: string[];
}
export interface MainsData {
  introduction: string[];
  sections: { heading: string; points: MainsPoint[] }[];
  conclusion: string[];
  practice_questions: { number: number; text: string; marks: number | null; words: number | null }[];
}
export interface OneLinerData {
  number: number | null;
  question: string;
  answer: string;
}

export interface CurrentAffairItem {
  id: number;
  title: string;
  /** Markdown */
  content: string;
  /** PDF items: Subject */
  topic: string | null;
  /** PDF items: Microtheme */
  subtopic: string | null;
  /** YYYY-MM-DD */
  date: string;
  created_at: string;
  updated_at: string;
  is_published: boolean;
  kind?: CurrentAffairKind;
  gs_paper?: string | null;
  nano_theme?: string | null;
  source?: string | null;
  data?: PrelimsData | MainsData | OneLinerData | Record<string, unknown> | null;
  position?: number | null;
  /** The PDF upload it was extracted from */
  upload_id?: number | null;
  /** When students could first see it */
  published_at?: string | null;
}

/** An item without its text, for the date picker and the archive. */
export interface CurrentAffairIndexItem {
  id: number;
  kind: CurrentAffairKind;
  date: string;
  title: string;
  topic: string | null;
  subtopic: string | null;
  nano_theme: string | null;
}

export interface SavedCurrentAffair extends CurrentAffairItem {
  bookmarked_at: string;
}

async function call<T>(path: string, init: RequestInit, failMessage: string): Promise<T> {
  const res = await guardedFetch(`${CA_API}${path}`, { ...init, headers: { ...authHeaders(), ...(init.headers || {}) } });
  if (!res.ok) throw new Error(failMessage);
  return res.json() as Promise<T>;
}

export const fetchCurrentAffairs = () => call<CurrentAffairItem[]>('/', { method: 'GET' }, 'Could not load current affairs');

/** Published items of one section on one day (YYYY-MM-DD), in the order of their PDF. */
export const fetchCurrentAffairsOn = (kind: FeedKind, date: string) =>
  call<CurrentAffairItem[]>(`/?kind=${kind}&date=${encodeURIComponent(date)}`, { method: 'GET' }, 'Could not load this day');

/** Every published item of one section, without its text. */
export const fetchCurrentAffairsIndex = (kind: FeedKind) =>
  call<CurrentAffairIndexItem[]>(`/index?kind=${kind}`, { method: 'GET' }, 'Could not load the archive');

export interface TaggedPyqs<Q = unknown> {
  /** exact: same Subject › Microtheme › Nano-Theme; microtheme: same Subject › Microtheme only */
  match: 'exact' | 'microtheme' | 'none';
  subject: string | null;
  microtheme: string | null;
  nano_theme: string | null;
  items: Q[];
  total: number;
}

export const fetchTaggedPyqs = <Q,>(id: number) =>
  call<TaggedPyqs<Q>>(`/${id}/pyqs`, { method: 'GET' }, 'Could not load PYQs');

export const fetchCurrentAffairBookmarks = () =>
  call<SavedCurrentAffair[]>('/bookmarks', { method: 'GET' }, 'Could not load your saved articles');

export const addCurrentAffairBookmark = (id: number) =>
  call<{ bookmarked: boolean }>(`/${id}/bookmark`, { method: 'POST' }, 'Could not save this article');

export const removeCurrentAffairBookmark = (id: number) =>
  call<{ bookmarked: boolean }>(`/${id}/bookmark`, { method: 'DELETE' }, 'Could not remove this article');

/** Plain-text summary of an article's markdown: drops headings, links, emphasis and the "Source:" line. */
export function articleSummary(markdown: string, max = 240): string {
  const text = (markdown || '')
    .replace(/^\s*source\s*:.*$/gim, '')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/[*_`>]+/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  if (text.length <= max) return text;
  const cut = text.slice(0, max);
  return `${cut.slice(0, Math.max(cut.lastIndexOf(' '), max - 20))}…`;
}

/** The "Source: X" line at the top of an article, if it has one. */
export function articleSource(markdown: string): string | null {
  const m = /^\s*source\s*:\s*(.+)$/im.exec(markdown || '');
  return m ? m[1].trim() : null;
}

/* ── Admin: PDF uploads ── */

export interface CaUploadItem {
  id: number;
  position: number | null;
  date: string;
  title: string;
  gs_paper: string | null;
  subject: string | null;
  microtheme: string | null;
  nano_theme: string | null;
  source: string | null;
  is_published: boolean;
  content: string;
  data: Record<string, unknown> | null;
  /** extracted from the PDF */
  created_at: string;
  /** last change (date moved, published, …) */
  updated_at: string;
  published_at: string | null;
}

export interface CaUploadSummary {
  id: number;
  kind: Exclude<CurrentAffairKind, 'news'>;
  kind_label: string;
  filename: string;
  default_date: string;
  pdf_month: string | null;
  status: 'draft' | 'published';
  item_count: number;
  warnings: string[];
  /** uploaded */
  created_at: string;
  extracted_at: string | null;
  published_at: string | null;
  uploaded_by: string | null;
  /** YYYY-MM-DD -> number of items */
  dates: Record<string, number>;
}

export interface CaUploadDetail extends CaUploadSummary {
  items: CaUploadItem[];
}

export class CaUploadError extends Error {
  constructor(message: string, public status: number, public duplicateOf?: number) {
    super(message);
  }
}

async function adminCall<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem('access_token');
  const headers: Record<string, string> = { ...(init.headers as Record<string, string>) };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  if (init.body && !(init.body instanceof FormData)) headers['Content-Type'] = 'application/json';
  const res = await guardedFetch(`${CA_API}/uploads${path}`, { ...init, headers });
  if (!res.ok) {
    let detail: unknown = null;
    try {
      detail = (await res.json()).detail;
    } catch {
      /* not JSON */
    }
    if (detail && typeof detail === 'object' && 'message' in (detail as Record<string, unknown>)) {
      const d = detail as { message: string; upload_id?: number };
      throw new CaUploadError(d.message, res.status, d.upload_id);
    }
    const text = typeof detail === 'string' ? detail : `Request failed (${res.status})`;
    throw new CaUploadError(text, res.status);
  }
  return res.json() as Promise<T>;
}

export function uploadCurrentAffairsPdf(kind: string, defaultDate: string, file: File, allowDuplicate = false) {
  const form = new FormData();
  form.append('kind', kind);
  form.append('default_date', defaultDate);
  form.append('allow_duplicate', String(allowDuplicate));
  form.append('file', file);
  return adminCall<CaUploadDetail>('', { method: 'POST', body: form });
}

export const listCurrentAffairsUploads = () => adminCall<CaUploadSummary[]>('');
export const getCurrentAffairsUpload = (id: number) => adminCall<CaUploadDetail>(`/${id}`);
export const updateCurrentAffairsUploadItems = (id: number, dates: { id: number; date: string }[], removeIds: number[] = []) =>
  adminCall<CaUploadDetail>(`/${id}/items`, { method: 'PATCH', body: JSON.stringify({ dates, remove_ids: removeIds }) });
export const publishCurrentAffairsUpload = (id: number) => adminCall<CaUploadDetail>(`/${id}/publish`, { method: 'POST' });
export const unpublishCurrentAffairsUpload = (id: number) => adminCall<CaUploadDetail>(`/${id}/unpublish`, { method: 'POST' });
export const deleteCurrentAffairsUpload = (id: number) =>
  adminCall<{ status: string; items_deleted: number }>(`/${id}`, { method: 'DELETE' });
