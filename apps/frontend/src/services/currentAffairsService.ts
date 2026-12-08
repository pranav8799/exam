import { guardedFetch } from '../utils/apiGuard';

const CA_API = '/api/v1/current-affairs';

function authHeaders(): Record<string, string> {
  const token = localStorage.getItem('access_token');
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  return headers;
}

export interface CurrentAffairItem {
  id: number;
  title: string;
  /** Markdown */
  content: string;
  topic: string | null;
  subtopic: string | null;
  /** YYYY-MM-DD */
  date: string;
  created_at: string;
  updated_at: string;
  is_published: boolean;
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
