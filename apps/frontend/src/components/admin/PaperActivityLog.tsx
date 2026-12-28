import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  CircleDashed,
  History,
  Loader2,
  MinusCircle,
  RefreshCw,
  Search,
  X,
  XCircle,
} from 'lucide-react';
import { fetchActivityLog, fetchPaperActivity } from '../../services/examActivityService';
import type {
  ActivityEntry,
  ActivityStage,
  ActivityStatus,
  JourneyState,
  PaperActivity,
} from '../../services/examActivityService';

/**
 * Upload & Exam Pipeline → activity log of papers.
 *  - PaperJourneyPanel: inside a paper's drawer, where the paper stands on its way to students (step by step,
 *    with what is left to do) and every event recorded for it.
 *  - ActivityLogModal: every paper's events, filterable, newest first.
 * Times are exact (date and time to the second) in the admin's own time zone.
 */

export const STAGE_LABEL: Record<ActivityStage, string> = {
  upload: 'Upload',
  extraction: 'Extraction',
  translation: 'Hindi and Marathi',
  review: 'Review',
  publish: 'Publish',
  vectors: 'Vectors',
  similar: 'Similar questions',
  delete: 'Deletion',
};

const STATUS_STYLE: Record<ActivityStatus, { color: string; bg: string; label: string }> = {
  success: { color: '#15803D', bg: 'rgba(21,128,61,0.10)', label: 'Done' },
  started: { color: '#2563EB', bg: 'rgba(37,99,235,0.10)', label: 'Started' },
  info: { color: '#475569', bg: 'rgba(71,85,105,0.10)', label: 'Info' },
  warning: { color: '#B45309', bg: 'rgba(245,158,11,0.14)', label: 'Attention' },
  failed: { color: '#DC2626', bg: 'rgba(220,38,38,0.10)', label: 'Failed' },
};

/** "20 Dec 2026, 1:04:35 pm" in the browser's time zone. */
export function exactTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { day: '2-digit', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', second: '2-digit' });
}

function who(e: ActivityEntry): string {
  if (e.actor_name || e.actor_email) return e.actor_name || e.actor_email || '';
  if (e.source === 'script') return 'Command-line script';
  return 'System (automatic)';
}

function StatusChip({ status }: { status: ActivityStatus }) {
  const s = STATUS_STYLE[status] ?? STATUS_STYLE.info;
  return (
    <span style={{ padding: '2px 8px', borderRadius: 999, fontSize: 11, fontWeight: 700, color: s.color, background: s.bg, whiteSpace: 'nowrap' }}>
      {s.label}
    </span>
  );
}

function StageChip({ stage }: { stage: ActivityStage }) {
  return (
    <span style={{ padding: '2px 8px', borderRadius: 999, fontSize: 11, fontWeight: 600, color: 'var(--text-secondary)', background: 'var(--bg-subtle)', border: '1px solid var(--border-color)', whiteSpace: 'nowrap' }}>
      {STAGE_LABEL[stage] ?? stage}
    </span>
  );
}

const sectionTitle: React.CSSProperties = {
  fontSize: 11.5,
  fontWeight: 700,
  color: 'var(--text-muted)',
  textTransform: 'uppercase',
  letterSpacing: '0.05em',
  margin: 0,
};

// ── Journey (one paper) ─────────────────────────────────────────────────────

const STATE_LOOK: Record<JourneyState, { icon: React.ReactNode; color: string; word: string }> = {
  done: { icon: <CheckCircle2 size={16} />, color: '#15803D', word: 'Done' },
  running: { icon: <Loader2 size={16} className="animate-spin" />, color: '#2563EB', word: 'Running' },
  in_progress: { icon: <CircleDashed size={16} />, color: '#B45309', word: 'Part done' },
  pending: { icon: <Circle size={16} />, color: '#94A3B8', word: 'To do' },
  failed: { icon: <XCircle size={16} />, color: '#DC2626', word: 'Failed' },
  stopped: { icon: <MinusCircle size={16} />, color: '#B45309', word: 'Stopped' },
  disabled: { icon: <MinusCircle size={16} />, color: '#94A3B8', word: 'Switched off' },
  unknown: { icon: <AlertTriangle size={16} />, color: '#94A3B8', word: 'Unknown' },
};

function Timeline({ items }: { items: ActivityEntry[] }) {
  if (items.length === 0) {
    return <p style={{ margin: 0, fontSize: 12.5, color: 'var(--text-muted)' }}>Nothing recorded yet for this paper.</p>;
  }
  return (
    <ol style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column' }}>
      {items.map((e, i) => {
        const s = STATUS_STYLE[e.status] ?? STATUS_STYLE.info;
        return (
          <li key={e.id} style={{ display: 'flex', gap: 10, position: 'relative', paddingBottom: i === items.length - 1 ? 0 : 12 }}>
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', flexShrink: 0 }}>
              <span style={{ width: 9, height: 9, borderRadius: 999, background: s.color, marginTop: 5 }} />
              {i !== items.length - 1 && <span style={{ flex: 1, width: 2, background: 'var(--border-color)', marginTop: 3 }} />}
            </div>
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                <time dateTime={e.created_at ?? undefined} style={{ fontSize: 12, fontWeight: 700, color: 'var(--deep-navy)', fontVariantNumeric: 'tabular-nums' }}>
                  {exactTime(e.created_at)}
                </time>
                <StageChip stage={e.stage} />
                <StatusChip status={e.status} />
              </div>
              <div style={{ fontSize: 12.5, color: 'var(--text-main, var(--deep-navy))', marginTop: 3, overflowWrap: 'anywhere' }}>{e.message}</div>
              <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 2 }}>by {who(e)}</div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export function PaperJourneyPanel({ examId }: { examId: number | string }) {
  const [data, setData] = useState<PaperActivity | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [hideQuestionEvents, setHideQuestionEvents] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await fetchPaperActivity(examId));
      setError(null);
    } catch (err: any) {
      setError(err.message || 'Could not load this paper’s activity.');
    } finally {
      setLoading(false);
    }
  }, [examId]);

  useEffect(() => {
    setData(null);
    load();
  }, [load]);

  const journey = data?.journey;
  const items = (data?.items ?? []).filter(
    (e) => !hideQuestionEvents || !['QUESTION_APPROVED', 'QUESTION_REJECTED', 'QUESTION_EDITED', 'QUESTION_STATUS_CHANGED'].includes(e.action),
  );
  const questionEvents = (data?.items ?? []).length - items.length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <p style={sectionTitle}>Journey to students</p>
        <button
          type="button"
          onClick={load}
          disabled={loading}
          aria-label="Refresh this paper's journey and activity"
          style={{ display: 'inline-flex', alignItems: 'center', gap: 5, background: 'none', border: 'none', color: 'var(--text-muted)', fontSize: 12, fontWeight: 600, cursor: loading ? 'default' : 'pointer', padding: 2 }}
        >
          <RefreshCw size={12} className={loading ? 'animate-spin' : ''} /> Refresh
        </button>
      </div>

      {error && (
        <div role="alert" style={{ fontSize: 12.5, color: '#DC2626' }}>
          {error}
        </div>
      )}
      {!data && !error && (
        <div style={{ display: 'flex', gap: 6, alignItems: 'center', fontSize: 12.5, color: 'var(--text-muted)' }}>
          <Loader2 size={13} className="animate-spin" /> Loading…
        </div>
      )}

      {journey && (
        <>
          <div
            style={{
              padding: '8px 12px',
              borderRadius: 'var(--radius)',
              fontSize: 12.5,
              fontWeight: 600,
              background: journey.ready ? '#F0FDF4' : 'rgba(245,158,11,0.10)',
              border: `1px solid ${journey.ready ? '#BBF7D0' : 'rgba(245,158,11,0.35)'}`,
              color: journey.ready ? '#15803D' : '#92400E',
            }}
          >
            {journey.ready
              ? 'Ready: students can take this paper and see similar questions.'
              : 'Not finished yet: the steps marked “To do” below are still open.'}
          </div>
          <ol style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 8 }}>
            {journey.steps.map((step, i) => {
              const look = STATE_LOOK[step.state] ?? STATE_LOOK.unknown;
              return (
                <li key={step.key} style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
                  <span style={{ color: look.color, marginTop: 1, flexShrink: 0 }} aria-hidden="true">{look.icon}</span>
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                      <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--deep-navy)' }}>
                        {i + 1}. {step.label}
                        {step.key === 'translation' && <span style={{ fontWeight: 400, color: 'var(--text-muted)' }}> (runs alongside)</span>}
                      </span>
                      <span style={{ fontSize: 11.5, fontWeight: 700, color: look.color }}>
                        {look.word}
                        {step.at ? <span style={{ fontWeight: 500, color: 'var(--text-muted)' }}> · {exactTime(step.at)}</span> : null}
                      </span>
                    </div>
                    {step.detail && <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 1 }}>{step.detail}</div>}
                    {step.todo && step.state !== 'done' && (
                      <div style={{ fontSize: 12, color: '#92400E', marginTop: 1 }}>Next: {step.todo}</div>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
        </>
      )}

      {data && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
            <p style={sectionTitle}>Activity log ({data.total})</p>
            {(questionEvents > 0 || hideQuestionEvents) && (
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 12, color: 'var(--text-muted)', cursor: 'pointer' }}>
                <input type="checkbox" checked={hideQuestionEvents} onChange={(e) => setHideQuestionEvents(e.target.checked)} />
                Hide per-question reviews
              </label>
            )}
          </div>
          <Timeline items={items} />
          {data.total > data.items.length && (
            <p style={{ margin: 0, fontSize: 11.5, color: 'var(--text-muted)' }}>
              Showing the latest {data.items.length} of {data.total}. Use “Activity log” at the top of the page to see all.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

// ── Every paper ─────────────────────────────────────────────────────────────

const PAGE = 50;

export function ActivityLogModal({ onClose, isMobile = false }: { onClose: () => void; isMobile?: boolean }) {
  const [items, setItems] = useState<ActivityEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stage, setStage] = useState<ActivityStage | ''>('');
  const [status, setStatus] = useState<ActivityStatus | ''>('');
  const [query, setQuery] = useState('');
  const [debounced, setDebounced] = useState('');
  const [hideQuestionEvents, setHideQuestionEvents] = useState(true);
  const requestId = useRef(0);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(query), 350);
    return () => clearTimeout(t);
  }, [query]);

  const load = useCallback(
    async (offset: number) => {
      const id = ++requestId.current;
      setLoading(true);
      try {
        const page = await fetchActivityLog({ stage, status, q: debounced, hideQuestionEvents, limit: PAGE, offset });
        if (id !== requestId.current) return;
        setItems((prev) => (offset === 0 ? page.items : [...prev, ...page.items]));
        setTotal(page.total);
        setError(null);
      } catch (err: any) {
        if (id === requestId.current) setError(err.message || 'Could not load the activity log.');
      } finally {
        if (id === requestId.current) setLoading(false);
      }
    },
    [stage, status, debounced, hideQuestionEvents],
  );

  useEffect(() => {
    load(0);
  }, [load]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const select: React.CSSProperties = {
    padding: '7px 10px',
    fontSize: 13,
    borderRadius: 'var(--radius)',
    border: '1px solid var(--border-color)',
    background: 'var(--bg-card)',
    color: 'var(--deep-navy)',
  };
  const th: React.CSSProperties = { padding: '9px 12px', fontSize: 11.5, fontWeight: 700, color: 'var(--text-muted)', textAlign: 'left', borderBottom: '1px solid var(--border-color)', whiteSpace: 'nowrap', position: 'sticky', top: 0, background: 'var(--bg-card)' };
  const td: React.CSSProperties = { padding: '9px 12px', fontSize: 12.5, verticalAlign: 'top', borderBottom: '1px solid var(--border-color)', color: 'var(--deep-navy)' };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="paper-activity-title"
      onClick={(e) => e.target === e.currentTarget && onClose()}
      style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,0.55)', backdropFilter: 'blur(2px)', zIndex: 9998, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: isMobile ? 0 : 20 }}
    >
      <div
        style={{
          width: '100%',
          maxWidth: 1180,
          height: isMobile ? '100%' : 'min(88vh, 900px)',
          background: 'var(--bg-card)',
          borderRadius: isMobile ? 0 : 'var(--radius)',
          boxShadow: '0 20px 40px rgba(15,23,42,0.25)',
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
        }}
      >
        <div style={{ padding: isMobile ? '14px 16px' : '18px 22px', borderBottom: '1px solid var(--border-color)', display: 'flex', justifyContent: 'space-between', gap: 12 }}>
          <div>
            <h2 id="paper-activity-title" style={{ display: 'flex', alignItems: 'center', gap: 8, margin: 0, fontSize: 17, fontWeight: 700, color: 'var(--deep-navy)' }}>
              <History size={18} /> Paper activity log
            </h2>
            <p style={{ margin: '3px 0 0', fontSize: 12.5, color: 'var(--text-muted)' }}>
              Everything done to every paper (upload, extraction, Hindi and Marathi, review, publish, vectors, similar questions, deletion), newest first.
            </p>
          </div>
          <button type="button" aria-label="Close" onClick={onClose} style={{ background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', padding: 4, alignSelf: 'flex-start' }}>
            <X size={18} />
          </button>
        </div>

        <div style={{ padding: isMobile ? '10px 16px' : '12px 22px', display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', borderBottom: '1px solid var(--border-color)' }}>
          <div style={{ position: 'relative', flex: '1 1 220px' }}>
            <Search size={14} style={{ position: 'absolute', left: 9, top: 9, color: 'var(--text-muted)' }} aria-hidden="true" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search paper, message or person"
              aria-label="Search the activity log"
              style={{ ...select, width: '100%', paddingLeft: 28, boxSizing: 'border-box' }}
            />
          </div>
          <select aria-label="Step" value={stage} onChange={(e) => setStage(e.target.value as ActivityStage | '')} style={select}>
            <option value="">All steps</option>
            {(Object.keys(STAGE_LABEL) as ActivityStage[]).map((s) => (
              <option key={s} value={s}>{STAGE_LABEL[s]}</option>
            ))}
          </select>
          <select aria-label="Outcome" value={status} onChange={(e) => setStatus(e.target.value as ActivityStatus | '')} style={select}>
            <option value="">All outcomes</option>
            {(Object.keys(STATUS_STYLE) as ActivityStatus[]).map((s) => (
              <option key={s} value={s}>{STATUS_STYLE[s].label}</option>
            ))}
          </select>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12.5, color: 'var(--text-muted)', cursor: 'pointer' }}>
            <input type="checkbox" checked={hideQuestionEvents} onChange={(e) => setHideQuestionEvents(e.target.checked)} />
            Hide per-question reviews
          </label>
          <button
            type="button"
            onClick={() => load(0)}
            disabled={loading}
            style={{ ...select, display: 'inline-flex', alignItems: 'center', gap: 6, cursor: loading ? 'default' : 'pointer', fontWeight: 600 }}
          >
            <RefreshCw size={13} className={loading ? 'animate-spin' : ''} /> Refresh
          </button>
        </div>

        <div style={{ flex: 1, overflow: 'auto' }}>
          {error && (
            <div role="alert" style={{ margin: 16, fontSize: 13, color: '#DC2626' }}>
              {error}
            </div>
          )}
          {!error && items.length === 0 && !loading && (
            <p style={{ margin: 22, fontSize: 13, color: 'var(--text-muted)' }}>No activity matches these filters.</p>
          )}
          {items.length > 0 && (
            <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: isMobile ? 760 : undefined }}>
              <thead>
                <tr>
                  <th style={th} scope="col">Date &amp; time</th>
                  <th style={th} scope="col">Paper</th>
                  <th style={th} scope="col">Step</th>
                  <th style={th} scope="col">What happened</th>
                  <th style={th} scope="col">By</th>
                </tr>
              </thead>
              <tbody>
                {items.map((e) => (
                  <tr key={e.id}>
                    <td style={{ ...td, whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums', fontWeight: 600 }}>
                      <time dateTime={e.created_at ?? undefined}>{exactTime(e.created_at)}</time>
                    </td>
                    <td style={{ ...td, maxWidth: 260, overflowWrap: 'anywhere' }}>
                      {e.exam_label || (e.exam_id ? `Paper #${e.exam_id}` : '—')}
                      {e.exam_id ? <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>#{e.exam_id}</div> : null}
                    </td>
                    <td style={td}>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 4, alignItems: 'flex-start' }}>
                        <StageChip stage={e.stage} />
                        <StatusChip status={e.status} />
                      </div>
                    </td>
                    <td style={{ ...td, minWidth: 280, overflowWrap: 'anywhere' }}>{e.message}</td>
                    <td style={{ ...td, whiteSpace: 'nowrap' }}>
                      {who(e)}
                      {e.actor_email && e.actor_name ? <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{e.actor_email}</div> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div style={{ padding: '10px 22px', borderTop: '1px solid var(--border-color)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, fontSize: 12.5, color: 'var(--text-muted)' }}>
          <span>
            {loading && <Loader2 size={12} className="animate-spin" style={{ marginRight: 6, verticalAlign: -1 }} />}
            Showing {items.length} of {total}
          </span>
          {items.length < total && (
            <button
              type="button"
              onClick={() => load(items.length)}
              disabled={loading}
              style={{ ...select, cursor: loading ? 'default' : 'pointer', fontWeight: 600 }}
            >
              Load more
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
