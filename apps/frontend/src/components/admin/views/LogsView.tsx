import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ScrollText, RefreshCw, AlertCircle, ChevronDown, ChevronRight, Search, X } from 'lucide-react';
import { useBreakpoint } from '../../../hooks/useBreakpoint';
import { LogEntry, LogFilters, LogSource, LogSummary, fetchLogSummary, fetchLogs } from '../../../services/logsService';

const card: React.CSSProperties = {
  backgroundColor: 'var(--bg-card)',
  border: '1px solid var(--border-color)',
  borderRadius: 'var(--radius)',
};
const control: React.CSSProperties = {
  padding: '7px 10px', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)',
  backgroundColor: 'var(--bg-card)', color: 'var(--text-primary)', fontSize: 13.5,
};
const muted: React.CSSProperties = { color: 'var(--text-muted)', fontSize: 12.5 };

const LEVEL_STYLE: Record<string, { bg: string; fg: string }> = {
  CRITICAL: { bg: '#7F1D1D', fg: '#fff' },
  ERROR: { bg: '#FEE2E2', fg: '#B91C1C' },
  WARNING: { bg: '#FEF3C7', fg: '#92400E' },
  INFO: { bg: '#DBEAFE', fg: '#1D4ED8' },
};
const SOURCES: { value: LogSource; label: string; hint: string }[] = [
  { value: 'system', label: 'System', hint: 'Warnings, errors and key events from the API and the workers' },
  { value: 'paper', label: 'Papers', hint: 'Paper activity: upload, extraction, Hindi and Marathi, review, publish, vectors, deletion' },
  { value: 'ai', label: 'AI requests', hint: 'Past AI calls (translation, tagging, report summaries), all now removed: failures by default' },
];
const PRESETS: { value: string; label: string; hours: number | null }[] = [
  { value: '1h', label: 'Last hour', hours: 1 },
  { value: '24h', label: 'Last 24 hours', hours: 24 },
  { value: '7d', label: 'Last 7 days', hours: 24 * 7 },
  { value: '30d', label: 'Last 30 days', hours: 24 * 30 },
  { value: 'custom', label: 'Custom range', hours: null },
];
const CATEGORY_LABEL: Record<string, string> = {
  translation: 'Hindi and Marathi', extraction: 'Upload & extraction', review: 'Review & publish', vectors: 'Vectors & similar',
  papers: 'Paper deletion', payments: 'Payments', auth: 'Login & security', notifications: 'Emails & notifications',
  database: 'Database', ai: 'AI (other)', api: 'API', app: 'Other',
};

const when = (iso: string) => new Date(iso).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' });

function LevelBadge({ level }: { level: string }) {
  const s = LEVEL_STYLE[level] || LEVEL_STYLE.INFO;
  return (
    <span style={{ display: 'inline-block', minWidth: 62, textAlign: 'center', padding: '2px 6px', borderRadius: 999, fontSize: 11, fontWeight: 800, backgroundColor: s.bg, color: s.fg }}>
      {level}
    </span>
  );
}

function Chip({ active, onClick, children, title }: { active: boolean; onClick: () => void; children: React.ReactNode; title?: string }) {
  return (
    <button type="button" onClick={onClick} title={title} aria-pressed={active}
      style={{ ...control, padding: '6px 11px', fontWeight: 700, cursor: 'pointer', backgroundColor: active ? 'var(--deep-navy, #1E293B)' : 'var(--bg-card)', color: active ? '#fff' : 'var(--text-primary)' }}>
      {children}
    </button>
  );
}

/** Admin -> Logs: one timeline of system logs, paper activity and AI requests, with filters. */
export function LogsView() {
  const { isMobile } = useBreakpoint();
  const [summary, setSummary] = useState<LogSummary | null>(null);
  const [entries, setEntries] = useState<LogEntry[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [autoRefresh, setAutoRefresh] = useState(false);

  const [preset, setPreset] = useState('24h');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [sources, setSources] = useState<LogSource[]>(['system', 'paper', 'ai']);
  const [level, setLevel] = useState<LogFilters['level']>('all');
  const [category, setCategory] = useState('');
  const [service, setService] = useState('');
  const [examId, setExamId] = useState('');
  const [search, setSearch] = useState('');
  const [q, setQ] = useState('');
  const [aiSuccess, setAiSuccess] = useState(false);

  // Search waits for a pause in typing
  useEffect(() => {
    const t = setTimeout(() => setQ(search.trim()), 400);
    return () => clearTimeout(t);
  }, [search]);

  const filters = useMemo<LogFilters>(() => {
    const p = PRESETS.find((x) => x.value === preset);
    const since = p?.hours ? new Date(Date.now() - p.hours * 3600 * 1000).toISOString() : from ? new Date(from).toISOString() : null;
    const until = p?.hours ? null : to ? new Date(to).toISOString() : null;
    return {
      sources, level, category: category || undefined, service: service || undefined, q: q || undefined,
      exam_id: examId ? Number(examId) : null, since, until, ai_success: aiSuccess,
    };
    // A preset's window is computed when the filters change or the list reloads
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preset, from, to, sources, level, category, service, q, examId, aiSuccess]);

  const load = useCallback(async (quiet = false) => {
    if (!sources.length) {
      setEntries([]);
      setCursor(null);
      setLoading(false);
      return;
    }
    if (!quiet) setLoading(true);
    try {
      const p = PRESETS.find((x) => x.value === preset);
      const fresh = p?.hours ? { ...filters, since: new Date(Date.now() - p.hours * 3600 * 1000).toISOString() } : filters;
      const [page, sum] = await Promise.all([fetchLogs(fresh), fetchLogSummary(24)]);
      setEntries(page.entries);
      setCursor(page.next_cursor);
      setSummary(sum);
      setError(null);
    } catch (err: any) {
      setError(err.message);
    } finally {
      if (!quiet) setLoading(false);
    }
  }, [filters, preset, sources.length]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!autoRefresh) return;
    const t = setInterval(() => load(true), 15000);
    return () => clearInterval(t);
  }, [autoRefresh, load]);

  const more = async () => {
    if (!cursor) return;
    setLoadingMore(true);
    try {
      const page = await fetchLogs(filters, cursor);
      setEntries((prev) => [...prev, ...page.entries.filter((e) => !prev.some((x) => x.id === e.id))]);
      setCursor(page.next_cursor);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoadingMore(false);
    }
  };

  const toggleSource = (s: LogSource) => setSources((prev) => (prev.includes(s) ? prev.filter((x) => x !== s) : [...prev, s]));
  const toggleOpen = (id: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const reset = () => {
    setPreset('24h'); setFrom(''); setTo(''); setSources(['system', 'paper', 'ai']); setLevel('all');
    setCategory(''); setService(''); setExamId(''); setSearch(''); setAiSuccess(false);
  };

  const lv = summary?.system.by_level || {};
  const errors24 = (lv.ERROR || 0) + (lv.CRITICAL || 0);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={{ ...card, padding: 20, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div style={{ minWidth: 0, flex: '1 1 320px' }}>
          <h2 style={{ fontSize: 20, fontWeight: 800, margin: '0 0 4px', display: 'flex', alignItems: 'center', gap: 8 }}>
            <ScrollText size={20} color="#2563EB" /> Logs
          </h2>
          <p style={{ margin: 0, fontSize: 13.5, color: 'var(--text-muted)' }}>
            Everything in one place: warnings, errors and key events from the API and the workers, what happened to each paper,
            and failed AI requests. Kept {summary?.retention_days ?? 30} days. The same message repeated within a minute is one row (×N).
          </p>
        </div>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <label style={{ display: 'inline-flex', gap: 6, alignItems: 'center', fontSize: 13.5, cursor: 'pointer' }}>
            <input type="checkbox" checked={autoRefresh} onChange={(e) => setAutoRefresh(e.target.checked)} /> Auto-refresh
          </label>
          <button type="button" onClick={() => load()} style={{ ...control, display: 'inline-flex', gap: 6, alignItems: 'center', fontWeight: 700, cursor: 'pointer' }}>
            <RefreshCw size={15} /> Refresh
          </button>
        </div>
      </div>

      {summary && (
        <section aria-label="Last 24 hours" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {[
            { label: 'Errors (24 h)', value: errors24, tone: errors24 ? '#B91C1C' : undefined, onClick: () => { setLevel('error'); setPreset('24h'); } },
            { label: 'Warnings (24 h)', value: lv.WARNING || 0, tone: lv.WARNING ? '#92400E' : undefined, onClick: () => { setLevel('warning'); setPreset('24h'); } },
            { label: 'Paper failures (24 h)', value: summary.paper_failures, tone: summary.paper_failures ? '#B91C1C' : undefined, onClick: () => { setSources(['paper']); setLevel('error'); setPreset('24h'); } },
            { label: 'Failed AI requests (24 h)', value: summary.ai_errors, tone: summary.ai_errors ? '#B91C1C' : undefined, onClick: () => { setSources(['ai']); setLevel('all'); setPreset('24h'); } },
          ].map((s) => (
            <button key={s.label} type="button" onClick={s.onClick} style={{ all: 'unset', boxSizing: 'border-box', ...card, cursor: 'pointer', padding: '10px 14px', flex: '1 1 150px', minWidth: 0 }}>
              <div style={{ ...muted, fontWeight: 600 }}>{s.label}</div>
              <div style={{ fontSize: 22, fontWeight: 800, color: s.tone || 'var(--text-primary)' }}>{s.value.toLocaleString('en-IN')}</div>
            </button>
          ))}
          <div style={{ ...card, padding: '10px 14px', flex: '1 1 150px', minWidth: 0 }}>
            <div style={{ ...muted, fontWeight: 600 }}>AI spend (24 h)</div>
            <div style={{ fontSize: 22, fontWeight: 800 }}>₹{summary.ai_cost_inr.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</div>
          </div>
        </section>
      )}

      <section aria-label="Filters" style={{ ...card, padding: 14, display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <select aria-label="Time range" value={preset} onChange={(e) => setPreset(e.target.value)} style={control}>
            {PRESETS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
          </select>
          {preset === 'custom' && (
            <>
              <input aria-label="From" type="datetime-local" value={from} onChange={(e) => setFrom(e.target.value)} style={control} />
              <span style={muted}>to</span>
              <input aria-label="To" type="datetime-local" value={to} onChange={(e) => setTo(e.target.value)} style={control} />
            </>
          )}
          <span style={{ width: 1, height: 24, backgroundColor: 'var(--border-color)' }} />
          <Chip active={level === 'all'} onClick={() => setLevel('all')}>All levels</Chip>
          <Chip active={level === 'warning'} onClick={() => setLevel('warning')}>Warnings + errors</Chip>
          <Chip active={level === 'error'} onClick={() => setLevel('error')}>Errors</Chip>
          <span style={{ width: 1, height: 24, backgroundColor: 'var(--border-color)' }} />
          {SOURCES.map((s) => (
            <Chip key={s.value} active={sources.includes(s.value)} onClick={() => toggleSource(s.value)} title={s.hint}>{s.label}</Chip>
          ))}
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <select aria-label="Section" value={category} onChange={(e) => setCategory(e.target.value)} style={control}>
            <option value="">All sections</option>
            {(summary?.categories || Object.keys(CATEGORY_LABEL)).map((c) => (
              <option key={c} value={c}>{CATEGORY_LABEL[c] || c}{summary?.system.by_category[c] ? ` (${summary.system.by_category[c]} in 24 h)` : ''}</option>
            ))}
          </select>
          <select aria-label="Service" value={service} onChange={(e) => setService(e.target.value)} style={control} title="Only system logs have a service">
            <option value="">All services</option>
            {(summary?.services || []).map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <input aria-label="Paper id" type="number" min={1} placeholder="Paper id" value={examId} onChange={(e) => setExamId(e.target.value)} style={{ ...control, width: 110 }} />
          <span style={{ position: 'relative', flex: '1 1 220px', display: 'flex' }}>
            <Search size={15} style={{ position: 'absolute', left: 10, top: 9, color: 'var(--text-muted)' }} />
            <input aria-label="Search messages" placeholder="Search messages, loggers, events…" value={search} onChange={(e) => setSearch(e.target.value)} style={{ ...control, paddingLeft: 32, width: '100%' }} />
          </span>
          <label style={{ display: 'inline-flex', gap: 6, alignItems: 'center', fontSize: 13, cursor: 'pointer' }} title="An old translation run made thousands of these">
            <input type="checkbox" checked={aiSuccess} onChange={(e) => setAiSuccess(e.target.checked)} /> Include successful AI requests
          </label>
          <button type="button" onClick={reset} style={{ ...control, display: 'inline-flex', gap: 4, alignItems: 'center', cursor: 'pointer' }}>
            <X size={14} /> Reset
          </button>
        </div>
        {service && sources.some((s) => s !== 'system') && (
          <div style={muted}>Papers and AI requests have no service, so only system logs are shown while a service is picked.</div>
        )}
      </section>

      {error && (
        <div role="alert" style={{ ...card, padding: '10px 14px', borderColor: '#FECACA', backgroundColor: '#FEF2F2', color: '#B91C1C', fontSize: 13.5, display: 'flex', gap: 8, alignItems: 'center' }}>
          <AlertCircle size={16} /> {error}
        </div>
      )}

      <section aria-label="Log entries" style={{ ...card, padding: 0, overflow: 'hidden' }}>
        {loading ? (
          <div style={{ padding: 20, ...muted, fontSize: 14 }}>Loading logs…</div>
        ) : entries.length === 0 ? (
          <div style={{ padding: 20, ...muted, fontSize: 14 }}>Nothing matches these filters.</div>
        ) : (
          entries.map((e) => {
            const isOpen = open.has(e.id);
            return (
              <div key={e.id} data-log={e.id} style={{ borderTop: '1px solid var(--border-color)' }}>
                <button type="button" onClick={() => toggleOpen(e.id)} aria-expanded={isOpen}
                  style={{ all: 'unset', boxSizing: 'border-box', cursor: 'pointer', width: '100%', padding: '9px 14px', display: 'grid', gap: isMobile ? 4 : 10, alignItems: 'start',
                    gridTemplateColumns: isMobile ? '1fr' : '16px 128px 72px 170px minmax(0, 1fr)' }}>
                  {!isMobile && (isOpen ? <ChevronDown size={15} style={{ marginTop: 2 }} /> : <ChevronRight size={15} style={{ marginTop: 2 }} />)}
                  <span style={{ fontSize: 12.5, fontVariantNumeric: 'tabular-nums', color: 'var(--text-secondary)' }}>{when(e.time)}</span>
                  <span><LevelBadge level={e.level} /></span>
                  <span style={{ fontSize: 12, color: 'var(--text-secondary)', overflowWrap: 'anywhere' }}>
                    <b>{SOURCES.find((s) => s.value === e.source)?.label}</b> · {CATEGORY_LABEL[e.category] || e.category}
                    {e.service ? <><br />{e.service}</> : null}
                  </span>
                  <span style={{ minWidth: 0 }}>
                    <span style={{ fontSize: 12.5, fontWeight: 700, color: 'var(--text-secondary)' }}>
                      {e.title}{e.repeat_count > 1 && <span style={{ marginLeft: 6, color: '#B45309' }}>×{e.repeat_count.toLocaleString('en-IN')}</span>}
                      {(e.exam_label || e.exam_id) && <span style={{ marginLeft: 6, fontWeight: 600, color: 'var(--text-muted)' }}>· {e.exam_label || `Paper #${e.exam_id}`}</span>}
                    </span>
                    <span style={{ display: 'block', fontSize: 13.5, color: 'var(--text-primary)', overflowWrap: 'anywhere', whiteSpace: isOpen ? 'pre-wrap' : 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {e.message}
                    </span>
                  </span>
                </button>
                {isOpen && (
                  <div style={{ padding: '0 14px 12px', marginLeft: isMobile ? 0 : 26, display: 'flex', flexDirection: 'column', gap: 8, fontSize: 13 }}>
                    <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', ...muted }}>
                      <span>{new Date(e.time).toLocaleString('en-IN')}</span>
                      {e.last_seen && e.repeat_count > 1 && <span>last seen {new Date(e.last_seen).toLocaleString('en-IN')}</span>}
                      {e.logger && <span>logger {e.logger}</span>}
                      {e.event && <span>event {e.event}</span>}
                      {e.task_id && <span>task {e.task_id}</span>}
                      {e.actor && <span>by {e.actor}</span>}
                      {e.exam_id && (
                        <button type="button" onClick={() => setExamId(String(e.exam_id))} style={{ all: 'unset', cursor: 'pointer', color: '#2563EB', fontWeight: 700 }}>
                          Show everything for paper #{e.exam_id}
                        </button>
                      )}
                    </div>
                    {e.details && Object.keys(e.details).length > 0 && (
                      <pre style={{ margin: 0, padding: 10, borderRadius: 'var(--radius)', backgroundColor: 'var(--bg-subtle)', fontSize: 12, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 260, overflow: 'auto' }}>
                        {JSON.stringify(e.details, null, 2)}
                      </pre>
                    )}
                    {e.traceback && (
                      <pre style={{ margin: 0, padding: 10, borderRadius: 'var(--radius)', backgroundColor: '#1E1E1E', color: '#F87171', fontSize: 12, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 320, overflow: 'auto' }}>
                        {e.traceback}
                      </pre>
                    )}
                  </div>
                )}
              </div>
            );
          })
        )}
        {cursor && !loading && (
          <div style={{ borderTop: '1px solid var(--border-color)', padding: 12, textAlign: 'center' }}>
            <button type="button" onClick={more} disabled={loadingMore} style={{ ...control, fontWeight: 700, cursor: 'pointer' }}>
              {loadingMore ? 'Loading…' : 'Load older entries'}
            </button>
          </div>
        )}
      </section>
    </div>
  );
}
