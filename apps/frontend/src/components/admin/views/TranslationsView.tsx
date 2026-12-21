import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Languages, RefreshCw, AlertCircle, CheckCircle2, Loader2, Square, Play, ChevronRight, IndianRupee, History,
} from 'lucide-react';
import { useBreakpoint } from '../../../hooks/useBreakpoint';
import {
  CostEstimate,
  CoverageCounts,
  CoverageKind,
  ExamCoverage,
  Parts,
  TranslationRunInfo,
  TranslationTracker,
  estimateTranslation,
  fetchTranslationTracker,
  startTranslationRun,
  stopTranslationRun,
} from '../../../services/translationCoverageService';

const card: React.CSSProperties = {
  backgroundColor: 'var(--bg-card)',
  border: '1px solid var(--border-color)',
  borderRadius: 'var(--radius)',
};
const button: React.CSSProperties = {
  display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 14px', borderRadius: 'var(--radius)',
  border: '1px solid var(--border-default)', backgroundColor: 'var(--bg-card)', color: 'var(--text-primary)',
  fontWeight: 700, fontSize: 13.5, cursor: 'pointer', whiteSpace: 'nowrap',
};
const primary: React.CSSProperties = { ...button, border: 'none', backgroundColor: 'var(--primary-red)', color: '#fff' };
const muted: React.CSSProperties = { color: 'var(--text-muted)', fontSize: 12.5 };

const KINDS: { kind: CoverageKind; label: string; short: string }[] = [
  { kind: 'questions', label: 'Questions', short: 'Q' },
  { kind: 'options', label: 'Options', short: 'Opt' },
  { kind: 'explanations', label: 'Explanations', short: 'Expl' },
  { kind: 'analyses', label: 'Option analyses', short: 'Anl' },
];
const PARTS: { value: Parts; label: string; hint: string }[] = [
  { value: 'all', label: 'Everything', hint: 'Question, option and passage text, then explanations and option analyses' },
  { value: 'questions', label: 'Question & option text only', hint: 'What students see while answering' },
  { value: 'explanations', label: 'Explanations & analyses only', hint: 'Solutions, shown after answering' },
];
const RUN_STATUS: Record<TranslationRunInfo['status'], { label: string; color: string }> = {
  queued: { label: 'Queued', color: '#2563EB' },
  running: { label: 'Running', color: '#2563EB' },
  succeeded: { label: 'Finished', color: '#059669' },
  warning: { label: 'Finished with warnings', color: '#D97706' },
  stopped: { label: 'Stopped', color: '#D97706' },
  failed: { label: 'Failed', color: '#DC2626' },
};

const inr = (v: number | null | undefined, digits = 0) =>
  `₹${(v ?? 0).toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
const num = (v: number | null | undefined) => (v ?? 0).toLocaleString('en-IN');
const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '—');

function denominator(kind: CoverageKind, questions: number, options: number, english: CoverageCounts): number {
  if (kind === 'questions') return questions;
  if (kind === 'options') return options;
  return english[kind];
}

function pct(done: number, total: number): number | null {
  if (!total) return null;
  return Math.min(100, Math.round((done * 100) / total));
}

function barColor(p: number | null): string {
  if (p === null) return 'var(--border-default)';
  if (p >= 100) return '#059669';
  if (p >= 50) return '#D97706';
  return '#DC2626';
}

function Bar({ label, done, total }: { label: string; done: number; total: number }) {
  const p = pct(done, total);
  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 4 }}>
        <span style={{ color: 'var(--text-secondary)', fontWeight: 600 }}>{label}</span>
        <span style={{ color: 'var(--text-primary)', fontWeight: 700 }}>
          {total ? `${done.toLocaleString()} / ${total.toLocaleString()}` : 'Nothing to translate'}
        </span>
      </div>
      <div style={{ height: 8, borderRadius: 999, backgroundColor: 'var(--bg-subtle)', overflow: 'hidden' }}>
        <div style={{ width: `${p ?? 0}%`, height: '100%', backgroundColor: barColor(p) }} />
      </div>
    </div>
  );
}

function Stat({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: string }) {
  return (
    <div style={{ ...card, padding: '12px 14px', minWidth: 0, flex: '1 1 130px' }}>
      <div style={{ ...muted, fontWeight: 600 }}>{label}</div>
      <div style={{ fontSize: 22, fontWeight: 800, color: tone || 'var(--text-primary)', lineHeight: 1.25 }}>{value}</div>
      {sub && <div style={{ ...muted, marginTop: 2 }}>{sub}</div>}
    </div>
  );
}

function StatusPill({ status }: { status: TranslationRunInfo['status'] }) {
  const s = RUN_STATUS[status] || { label: status, color: 'var(--text-muted)' };
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontWeight: 700, fontSize: 12.5, color: s.color }}>
      {(status === 'running' || status === 'queued') && <Loader2 size={13} className="animate-spin" />}
      {s.label}
    </span>
  );
}

function EstimateBox({ estimate, loading }: { estimate: CostEstimate | null; loading: boolean }) {
  if (!estimate) return <div style={muted}>{loading ? 'Estimating…' : 'No estimate yet.'}</div>;
  if (!estimate.items) return <div style={{ color: '#059669', fontWeight: 700, fontSize: 14 }}>Nothing left to translate in this selection.</div>;
  const d = estimate.inr_high < 10 ? 2 : 0;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }} aria-live="polite">
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, flexWrap: 'wrap' }}>
        <span style={{ fontSize: 26, fontWeight: 800 }}>{inr(estimate.inr, d)}</span>
        <span style={{ fontSize: 13.5, color: 'var(--text-secondary)', fontWeight: 600 }}>
          likely between {inr(estimate.inr_low, d)} and {inr(estimate.inr_high, d)}
        </span>
        {loading && <Loader2 size={14} className="animate-spin" />}
      </div>
      <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
        {num(estimate.items)} texts{estimate.papers !== undefined ? ` in ${num(estimate.papers)} paper(s)` : ''} ·{' '}
        {num(estimate.chars)} characters · about {num(estimate.requests)} requests ·{' '}
        {num(estimate.input_tokens)} input + {num(estimate.output_tokens)} output tokens
      </div>
      <div style={muted}>
        {estimate.model} at ${estimate.price_usd_per_million.input}/${estimate.price_usd_per_million.output} per million
        input/output tokens, ₹{estimate.usd_to_inr}/$. Output-to-input ratio {estimate.output_ratio} ({estimate.ratio_source}).
      </div>
    </div>
  );
}

function RunProgress({ run, onStop, stopping }: { run: TranslationRunInfo; onStop: () => void; stopping: boolean }) {
  const p = run.progress || {};
  const total = p.exams_total || 0;
  const done = (p.exams_done || 0) + (p.exams_failed || 0);
  const cap = run.options?.budget_inr;
  const spent = p.spent_inr || 0;
  return (
    <section aria-label="Translation run in progress" style={{ ...card, padding: 18, borderColor: '#BFDBFE', display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <h3 style={{ margin: 0, fontSize: 16, fontWeight: 800, display: 'flex', alignItems: 'center', gap: 8 }}>
          Run #{run.id} <StatusPill status={run.status} />
        </h3>
        <button type="button" onClick={onStop} disabled={stopping || run.stop_requested} style={{ ...button, color: '#B91C1C', borderColor: '#FECACA', opacity: stopping || run.stop_requested ? 0.6 : 1 }}>
          <Square size={14} /> {run.stop_requested ? 'Stopping…' : 'Stop run'}
        </button>
      </div>
      <Bar label={`Papers ${p.current_exam?.name ? `· now: ${p.current_exam.name}` : ''}`} done={done} total={total} />
      <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap', fontSize: 13.5 }}>
        <span><b>{num(p.texts_added)}</b> question/option texts</span>
        <span><b>{num((p.explanations_added || 0) + (p.analyses_added || 0))}</b> explanation texts</span>
        <span><b>{inr(spent, 2)}</b> spent{cap ? ` of ${inr(cap)} cap` : ' (no cap)'} · estimate {inr(run.estimate?.inr)}</span>
        <span>{num(p.requests_ok)} requests{p.requests_failed ? `, ${num(p.requests_failed)} failed` : ''}</span>
        {!!p.exams_failed && <span style={{ color: '#DC2626' }}>{p.exams_failed} paper(s) failed</span>}
      </div>
      <div style={muted}>
        Started {when(run.started_at || run.created_at)} by {run.triggered_by_email || 'an admin'} · runs on the{' '}
        {run.executes_on === 'api' ? 'API service' : 'translation worker (or the API when no worker is online)'} · last sign of life {when(run.heartbeat_at)}.
        Stop keeps everything translated so far; the next run continues with the rest.
      </div>
    </section>
  );
}

function scopeLabel(run: TranslationRunInfo): string {
  const ids = run.options?.exam_ids;
  const parts = PARTS.find((x) => x.value === run.options?.parts)?.label || 'Everything';
  const langs = (run.options?.languages || []).join(', ');
  return `${ids && ids.length ? `${ids.length} selected paper(s)` : 'All papers with work left'} · ${parts} · ${langs}`;
}

/** Admin: translation tracker, cost estimate and manual translation runs (nothing translates automatically). */
export function TranslationsView() {
  const { isMobile } = useBreakpoint();
  const [data, setData] = useState<TranslationTracker | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [onlyIncomplete, setOnlyIncomplete] = useState(true);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [scopeMode, setScopeMode] = useState<'all' | 'selected'>('all');
  const [langs, setLangs] = useState<string[] | null>(null);
  const [parts, setParts] = useState<Parts>('all');
  const [budget, setBudget] = useState<string>('');
  const budgetTouched = useRef(false);
  const [estimate, setEstimate] = useState<CostEstimate | null>(null);
  const [estimating, setEstimating] = useState(false);
  const [starting, setStarting] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [openRun, setOpenRun] = useState<number | null>(null);

  const load = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      const next = await fetchTranslationTracker();
      setData(next);
      setLangs((prev) => prev ?? next.languages.filter((l) => l.code !== 'en').map((l) => l.code));
      setError(null);
    } catch (err: any) {
      setError(err.message);
    } finally {
      if (!quiet) setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const active = data?.active_run || null;
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => load(true), 4000);
    return () => clearInterval(t);
  }, [active, load]);

  // A run just ended: say how it went
  const lastActive = useRef<number | null>(null);
  useEffect(() => {
    if (active) {
      lastActive.current = active.id;
      return;
    }
    if (lastActive.current && data) {
      const ended = data.recent_runs.find((r) => r.id === lastActive.current);
      if (ended) setNotice(`Run #${ended.id}: ${RUN_STATUS[ended.status]?.label || ended.status}. ${ended.error_message || ''}`.trim());
      lastActive.current = null;
    }
  }, [active, data]);

  const scope = useMemo(
    () => ({
      exam_ids: scopeMode === 'selected' ? Array.from(selected) : null,
      languages: langs || undefined,
      parts,
    }),
    [scopeMode, selected, langs, parts],
  );

  // Re-estimate whenever the selection changes (or the numbers move after a run)
  const dataVersion = data?.recent_runs[0]?.id ?? 0;
  useEffect(() => {
    if (!data || !langs) return;
    if (scope.exam_ids && scope.exam_ids.length === 0) {
      setEstimate(null);
      return;
    }
    let cancelled = false;
    setEstimating(true);
    const t = setTimeout(async () => {
      try {
        const e = await estimateTranslation(scope);
        if (cancelled) return;
        setEstimate(e);
        if (!budgetTouched.current) setBudget(e.items ? String(Math.max(1, Math.ceil(e.inr_high))) : '');
      } catch (err: any) {
        if (!cancelled) setError(err.message);
      } finally {
        if (!cancelled) setEstimating(false);
      }
    }, 300);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope, dataVersion, !!data]);

  const start = async (override?: { exam_ids: number[]; name: string; inr: number }) => {
    const runScope = override ? { exam_ids: override.exam_ids, languages: langs || undefined, parts } : scope;
    const cap = override ? Math.max(1, Math.ceil(override.inr * 1.5)) : Number(budget) || null;
    const what = override
      ? `Translate "${override.name}" (estimated ${inr(override.inr)}, cap ${inr(cap)})?`
      : `Translate ${num(estimate?.items)} texts in ${num(estimate?.papers)} paper(s)?\n\nEstimated ${inr(estimate?.inr)} ` +
        `(likely ${inr(estimate?.inr_low)}–${inr(estimate?.inr_high)}). ` +
        (cap ? `The run stops when it has spent ${inr(cap)}.` : 'No spending cap: it runs until everything selected is done or Gemini runs out of credit.');
    if (!window.confirm(what)) return;
    setStarting(true);
    setError(null);
    setNotice(null);
    try {
      const run = await startTranslationRun({ ...runScope, budget_inr: cap });
      setNotice(`Run #${run.id} started. Progress and spend update below every few seconds.`);
      await load(true);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setStarting(false);
    }
  };

  const stop = async () => {
    if (!active || !window.confirm(`Stop run #${active.id}? Everything translated so far is kept.`)) return;
    setStopping(true);
    try {
      await stopTranslationRun(active.id);
      await load(true);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setStopping(false);
    }
  };

  const toggle = (id: number) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      if (next.size) setScopeMode('selected');
      return next;
    });

  const others = (data?.languages || []).filter((l) => l.code !== 'en');
  const exams = (data?.exams || []).filter((e) => !onlyIncomplete || e.remaining_items > 0);
  const english = data?.totals.by_language.en;
  const blocked = !data?.settings.enabled
    ? 'Translation is switched off on the API service (ENABLE_TRANSLATION_PIPELINE=false). Nothing can be started.'
    : !data?.settings.has_api_key
      ? 'GEMINI_API_KEY is not set on the API service, so nothing can be translated.'
      : null;
  const canStart = !blocked && !active && !starting && !!estimate?.items && !!langs?.length;

  const cell = (exam: ExamCoverage, code: string) => {
    const counts = exam.by_language[code];
    const en = exam.by_language.en;
    return (
      <div style={{ display: 'flex', flexWrap: 'wrap', columnGap: 14, rowGap: 2, fontSize: 12.5 }}>
        {KINDS.map(({ kind, short, label }) => {
          const p = pct(counts[kind], denominator(kind, exam.questions, exam.options, en));
          return (
            <span key={kind} title={label} style={{ whiteSpace: 'nowrap' }}>
              <span style={{ color: 'var(--text-muted)' }}>{short} </span>
              <span style={{ fontWeight: 700, color: p === null ? 'var(--text-muted)' : barColor(p) }}>{p === null ? '—' : `${p}%`}</span>
            </span>
          );
        })}
      </div>
    );
  };

  const paperStatus = (exam: ExamCoverage) => {
    const run = exam.translation_run;
    if (run && ['RUNNING', 'PENDING'].includes(run.status)) {
      return (
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, color: '#2563EB', fontWeight: 700, fontSize: 13 }}>
          <Loader2 size={14} className="animate-spin" /> Translating {Math.round(run.progress_percent)}%
        </span>
      );
    }
    if (exam.remaining_items === 0) {
      return (
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, color: '#059669', fontWeight: 700, fontSize: 13 }}>
          <CheckCircle2 size={14} /> Complete
        </span>
      );
    }
    return (
      <span style={{ display: 'inline-flex', flexDirection: 'column', gap: 2 }}>
        <span style={{ color: '#B45309', fontWeight: 700, fontSize: 13 }}>
          {num(exam.remaining_items)} left · {exam.estimate_inr > 0 && exam.estimate_inr < 1 ? 'under ₹1' : `~${inr(exam.estimate_inr)}`}
        </span>
        {run?.status === 'FAILED' && <span title={run.error || ''} style={{ color: '#DC2626', fontSize: 12 }}>Last attempt failed</span>}
        {run?.status === 'CANCELLED' && <span title={run.error || ''} style={{ color: '#D97706', fontSize: 12 }}>Last attempt stopped</span>}
      </span>
    );
  };

  const paperButton = (exam: ExamCoverage) => (
    <button
      type="button"
      disabled={!!blocked || !!active || starting || exam.remaining_items === 0}
      onClick={() => start({ exam_ids: [exam.exam_id], name: exam.name, inr: exam.estimate_inr })}
      aria-label={`Translate ${exam.name}`}
      style={{ ...button, padding: '7px 12px', fontSize: 13, opacity: blocked || active || exam.remaining_items === 0 ? 0.5 : 1, cursor: blocked || active || exam.remaining_items === 0 ? 'not-allowed' : 'pointer' }}
    >
      {exam.remaining_items === 0 ? 'Nothing left' : 'Translate'}
    </button>
  );

  const f = data?.funnel;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={{ ...card, padding: 20, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div style={{ minWidth: 0, flex: '1 1 320px' }}>
          <h2 style={{ fontSize: 20, fontWeight: 800, margin: '0 0 4px', display: 'flex', alignItems: 'center', gap: 8 }}>
            <Languages size={20} color="#2563EB" /> Translations
          </h2>
          <p style={{ margin: 0, fontSize: 13.5, color: 'var(--text-muted)' }}>
            Translation is manual. Nothing is translated on upload, on a schedule or when a student opens a paper.
            Check what is left and what it will cost, then start a run. Untranslated text shows in English meanwhile.
          </p>
        </div>
        <button type="button" onClick={() => load()} aria-label="Refresh" style={button}>
          <RefreshCw size={15} /> Refresh
        </button>
      </div>

      {blocked && (
        <div role="alert" style={{ ...card, padding: '10px 14px', borderColor: '#FDE68A', backgroundColor: '#FFFBEB', color: '#92400E', fontSize: 13.5, display: 'flex', gap: 8, alignItems: 'center' }}>
          <AlertCircle size={16} /> {blocked}
        </div>
      )}
      {notice && (
        <div role="status" style={{ ...card, padding: '10px 14px', borderColor: '#A7F3D0', backgroundColor: '#ECFDF5', color: '#047857', fontSize: 13.5 }}>
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" style={{ ...card, padding: '10px 14px', borderColor: '#FECACA', backgroundColor: '#FEF2F2', color: '#B91C1C', fontSize: 13.5, display: 'flex', gap: 8, alignItems: 'center' }}>
          <AlertCircle size={16} /> {error}
        </div>
      )}

      {loading && !data ? (
        <div style={{ ...card, padding: 24, color: 'var(--text-muted)' }}>Loading the tracker…</div>
      ) : data && english && f ? (
        <>
          {/* Funnel: uploaded -> extracted -> questions -> translated */}
          <section aria-label="Pipeline funnel" style={{ display: 'flex', alignItems: 'stretch', gap: 8, flexWrap: isMobile ? 'wrap' : 'nowrap' }}>
            <Stat label="Papers uploaded" value={num(f.papers)} sub={`${num(f.papers_with_pdf)} with a PDF`} />
            {!isMobile && <ChevronRight size={18} style={{ alignSelf: 'center', flexShrink: 0, color: 'var(--text-muted)' }} />}
            <Stat label="Papers with questions" value={num(f.papers_with_questions)} sub={`${num(f.papers_published)} published`} />
            {!isMobile && <ChevronRight size={18} style={{ alignSelf: 'center', flexShrink: 0, color: 'var(--text-muted)' }} />}
            <Stat label="Questions" value={num(f.questions)} sub={`${num(f.options)} options · ${num(f.explanations)} explanations`} />
            {!isMobile && <ChevronRight size={18} style={{ alignSelf: 'center', flexShrink: 0, color: 'var(--text-muted)' }} />}
            <Stat label="Fully translated papers" value={num(f.papers_fully_translated)} tone="#059669"
              sub={`${num(f.papers_partly_translated)} partly · ${num(f.papers_not_translated)} not started`} />
            {!isMobile && <ChevronRight size={18} style={{ alignSelf: 'center', flexShrink: 0, color: 'var(--text-muted)' }} />}
            <Stat label="Texts left to translate" value={num(data.estimate.all.items)} tone={data.estimate.all.items ? '#B45309' : '#059669'}
              sub={`~${inr(data.estimate.all.inr)} (${inr(data.estimate.all.inr_low)}–${inr(data.estimate.all.inr_high)})`} />
          </section>

          <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : `repeat(${Math.max(1, others.length)}, 1fr)`, gap: 16 }}>
            {others.map((lang) => {
              const counts = data.totals.by_language[lang.code];
              return (
                <section key={lang.code} aria-label={`${lang.name} coverage`} data-lang={lang.code} style={{ ...card, padding: 18, display: 'flex', flexDirection: 'column', gap: 12 }}>
                  <h3 style={{ margin: 0, fontSize: 16, fontWeight: 800 }}>
                    {lang.native_name} <span style={{ color: 'var(--text-muted)', fontWeight: 600, fontSize: 13 }}>{lang.name}</span>
                  </h3>
                  {KINDS.map(({ kind, label }) => (
                    <Bar key={kind} label={label} done={counts[kind]} total={denominator(kind, data.totals.questions, data.totals.options, english)} />
                  ))}
                </section>
              );
            })}
          </div>

          {active && <RunProgress run={active} onStop={stop} stopping={stopping} />}

          {/* Backfill: scope, estimate, cap, start */}
          <section aria-label="Start a translation run" style={{ ...card, padding: 18, display: 'grid', gridTemplateColumns: isMobile ? '1fr' : 'minmax(260px, 1fr) minmax(300px, 1.4fr)', gap: 20 }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <h3 style={{ margin: 0, fontSize: 16, fontWeight: 800 }}>Translate the backlog</h3>
              <fieldset style={{ border: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 6 }}>
                <legend style={{ ...muted, fontWeight: 700, marginBottom: 4 }}>Papers</legend>
                <label style={{ display: 'flex', gap: 8, fontSize: 14, cursor: 'pointer' }}>
                  <input type="radio" name="scope" checked={scopeMode === 'all'} onChange={() => setScopeMode('all')} />
                  Every paper with something left
                </label>
                <label style={{ display: 'flex', gap: 8, fontSize: 14, cursor: 'pointer' }}>
                  <input type="radio" name="scope" checked={scopeMode === 'selected'} onChange={() => setScopeMode('selected')} />
                  Papers ticked in the table below ({selected.size})
                </label>
              </fieldset>
              <fieldset style={{ border: 'none', margin: 0, padding: 0, display: 'flex', gap: 14, flexWrap: 'wrap' }}>
                <legend style={{ ...muted, fontWeight: 700, marginBottom: 4 }}>Languages</legend>
                {others.map((l) => (
                  <label key={l.code} style={{ display: 'flex', gap: 6, fontSize: 14, cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={!!langs?.includes(l.code)}
                      onChange={(e) => setLangs((prev) => (e.target.checked ? [...(prev || []), l.code] : (prev || []).filter((c) => c !== l.code)))}
                    />
                    {l.native_name} ({l.name})
                  </label>
                ))}
              </fieldset>
              <label style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 14 }}>
                <span style={{ ...muted, fontWeight: 700 }}>What to translate</span>
                <select value={parts} onChange={(e) => setParts(e.target.value as Parts)} style={{ padding: '8px 10px', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)', backgroundColor: 'var(--bg-card)', color: 'var(--text-primary)', fontSize: 14 }}>
                  {PARTS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
                </select>
                <span style={muted}>{PARTS.find((p) => p.value === parts)?.hint}</span>
              </label>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div>
                <div style={{ ...muted, fontWeight: 700, marginBottom: 6 }}>Estimated cost</div>
                <EstimateBox estimate={scope.exam_ids && !scope.exam_ids.length ? null : estimate} loading={estimating} />
                {scope.exam_ids && !scope.exam_ids.length && <div style={muted}>Tick papers in the table below.</div>}
              </div>
              <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <span style={{ ...muted, fontWeight: 700 }}>Spending cap (₹) — the run stops once it has spent this much</span>
                <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <IndianRupee size={15} color="var(--text-muted)" />
                  <input
                    type="number"
                    min={1}
                    inputMode="decimal"
                    value={budget}
                    placeholder="No cap"
                    onChange={(e) => { budgetTouched.current = true; setBudget(e.target.value); }}
                    aria-label="Spending cap in rupees"
                    style={{ width: 140, padding: '8px 10px', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)', backgroundColor: 'var(--bg-card)', color: 'var(--text-primary)', fontSize: 14 }}
                  />
                  <span style={muted}>Prefilled with the high estimate. Empty = no cap.</span>
                </span>
              </label>
              <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
                <button type="button" onClick={() => start()} disabled={!canStart} style={{ ...primary, opacity: canStart ? 1 : 0.5, cursor: canStart ? 'pointer' : 'not-allowed' }}>
                  {starting ? <Loader2 size={15} className="animate-spin" /> : <Play size={15} />} Start translation run
                </button>
                <span style={muted}>
                  {active ? `Run #${active.id} is in progress; one run at a time.` : 'Stops on its own if Gemini reports no credit or a bad key; no retries are spent.'}
                </span>
              </div>
            </div>
          </section>

          {/* Spend so far */}
          <section aria-label="Translation spend" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <Stat label="Spent today" value={inr(data.spend.today.inr, 2)} sub={`${num(data.spend.today.requests)} requests`} />
            <Stat label="Last 7 days" value={inr(data.spend.last_7_days.inr, 2)} sub={`${num(data.spend.last_7_days.requests)} requests`} />
            <Stat label="Last 30 days" value={inr(data.spend.last_30_days.inr, 2)} sub={`${num(data.spend.last_30_days.requests)} requests`} />
            <Stat label="All time" value={inr(data.spend.all_time.inr, 2)} sub="translation only, at list price" />
            <Stat label="Failed requests (24 h)" value={num(data.spend.errors_last_24h)} tone={data.spend.errors_last_24h ? '#DC2626' : undefined} sub="see Logs for details" />
          </section>

          {/* Run history */}
          <section aria-label="Translation runs" style={{ ...card, padding: isMobile ? 12 : 16 }}>
            <h3 style={{ margin: '0 0 10px', fontSize: 16, fontWeight: 800, display: 'flex', alignItems: 'center', gap: 8 }}>
              <History size={17} /> Runs
            </h3>
            {data.recent_runs.length === 0 ? (
              <p style={{ margin: 0, ...muted, fontSize: 14 }}>No translation run yet.</p>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column' }}>
                {data.recent_runs.map((run) => {
                  const s = run.summary || {};
                  const p = run.progress || {};
                  const open = openRun === run.id;
                  return (
                    <div key={run.id} style={{ borderTop: '1px solid var(--border-color)', padding: '10px 0' }}>
                      <button type="button" onClick={() => setOpenRun(open ? null : run.id)} aria-expanded={open}
                        style={{ all: 'unset', cursor: 'pointer', display: 'grid', width: '100%', gap: 4, gridTemplateColumns: isMobile ? '1fr' : '70px 150px 1fr 170px 170px', alignItems: 'center', fontSize: 13.5 }}>
                        <b>#{run.id}</b>
                        <StatusPill status={run.status} />
                        <span style={{ minWidth: 0, overflowWrap: 'anywhere' }}>{scopeLabel(run)}</span>
                        <span>{num(s.texts_added ?? p.texts_added)} texts · {num((s.explanations_added ?? p.explanations_added ?? 0) + (s.analyses_added ?? p.analyses_added ?? 0))} expl.</span>
                        <span>{inr(s.spent_inr ?? p.spent_inr, 2)} <span style={muted}>/ est. {inr(run.estimate?.inr)}</span></span>
                      </button>
                      <div style={{ ...muted, marginTop: 2 }}>
                        {when(run.created_at)} · {run.triggered_by_email || 'admin'}
                        {run.options?.budget_inr ? ` · cap ${inr(run.options.budget_inr)}` : ''}
                        {run.finished_at ? ` · ended ${when(run.finished_at)}` : ''}
                      </div>
                      {run.error_message && (
                        <div style={{ marginTop: 4, fontSize: 13, color: run.status === 'failed' ? '#B91C1C' : '#92400E' }}>{run.error_message}</div>
                      )}
                      {open && (
                        <div style={{ marginTop: 8, padding: 10, borderRadius: 'var(--radius)', backgroundColor: 'var(--bg-subtle)', fontSize: 13 }}>
                          <div>
                            Papers: {num(s.papers_done ?? p.exams_done)} done, {num(s.papers_failed ?? p.exams_failed)} failed of {num(s.papers_total ?? p.exams_total)} ·
                            requests {num(s.requests_ok ?? p.requests_ok)} ok, {num(s.requests_failed ?? p.requests_failed)} failed
                            {s.input_tokens ? ` · ${num(s.input_tokens)} in / ${num(s.output_tokens)} out tokens` : ''}
                          </div>
                          {(p.papers || []).length > 0 && (
                            <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                              {(p.papers || []).map((paper) => (
                                <li key={paper.exam_id} style={{ color: paper.status === 'failed' ? '#B91C1C' : undefined }}>
                                  {paper.name || `Paper #${paper.exam_id}`}: {paper.status === 'failed'
                                    ? `failed (${paper.error})`
                                    : `${num(paper.texts_added)} texts, ${num((paper.explanations_added || 0) + (paper.analyses_added || 0))} explanation texts`}
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Per paper */}
          <div style={{ ...card, padding: isMobile ? 12 : 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 12 }}>
              <h3 style={{ margin: 0, fontSize: 16, fontWeight: 800 }}>By paper ({exams.length})</h3>
              <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
                {selected.size > 0 && (
                  <button type="button" onClick={() => { setSelected(new Set()); setScopeMode('all'); }} style={{ ...button, padding: '5px 10px', fontSize: 12.5 }}>
                    Clear selection ({selected.size})
                  </button>
                )}
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13.5, cursor: 'pointer' }}>
                  <input type="checkbox" checked={onlyIncomplete} onChange={(e) => setOnlyIncomplete(e.target.checked)} />
                  Only papers with something left
                </label>
              </div>
            </div>
            {exams.length === 0 ? (
              <p style={{ margin: 0, color: 'var(--text-muted)', fontSize: 14 }}>Every paper is fully translated.</p>
            ) : isMobile ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {exams.map((exam) => (
                  <div key={exam.exam_id} data-exam={exam.exam_id} style={{ border: '1px solid var(--border-color)', borderRadius: 'var(--radius)', padding: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <label style={{ display: 'flex', gap: 8, fontWeight: 700, fontSize: 14, overflowWrap: 'anywhere' }}>
                      <input type="checkbox" checked={selected.has(exam.exam_id)} disabled={exam.remaining_items === 0} onChange={() => toggle(exam.exam_id)} aria-label={`Select ${exam.name}`} />
                      {exam.name}
                    </label>
                    <div style={muted}>{exam.questions} questions · {exam.options} options</div>
                    {others.map((lang) => (
                      <div key={lang.code}>
                        <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 2 }}>{lang.native_name}</div>
                        {cell(exam, lang.code)}
                      </div>
                    ))}
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                      {paperStatus(exam)}
                      {paperButton(exam)}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', minWidth: 0, borderCollapse: 'collapse', fontSize: 14 }}>
                  <thead>
                    <tr style={{ textAlign: 'left', color: 'var(--text-muted)', fontSize: 12.5 }}>
                      <th style={{ padding: '8px 6px', width: 28 }}><span className="sr-only">Select</span></th>
                      <th style={{ padding: '8px 10px' }}>Paper</th>
                      <th style={{ padding: '8px 10px' }}>Questions</th>
                      {others.map((lang) => (
                        <th key={lang.code} style={{ padding: '8px 10px' }}>{lang.native_name} ({lang.name})</th>
                      ))}
                      <th style={{ padding: '8px 10px' }}>Left · est.</th>
                      <th style={{ padding: '8px 10px' }} />
                    </tr>
                  </thead>
                  <tbody>
                    {exams.map((exam) => (
                      <tr key={exam.exam_id} data-exam={exam.exam_id} style={{ borderTop: '1px solid var(--border-color)' }}>
                        <td style={{ padding: '10px 6px' }}>
                          <input type="checkbox" checked={selected.has(exam.exam_id)} disabled={exam.remaining_items === 0} onChange={() => toggle(exam.exam_id)} aria-label={`Select ${exam.name}`} />
                        </td>
                        <td style={{ padding: '10px', fontWeight: 600, maxWidth: 260 }}>
                          <div style={{ overflowWrap: 'anywhere' }}>{exam.name}</div>
                          <div style={{ fontSize: 12, color: 'var(--text-muted)', fontWeight: 400 }}>{exam.code}</div>
                        </td>
                        <td style={{ padding: '10px' }}>{exam.questions}</td>
                        {others.map((lang) => (
                          <td key={lang.code} style={{ padding: '10px' }}>{cell(exam, lang.code)}</td>
                        ))}
                        <td style={{ padding: '10px' }}>{paperStatus(exam)}</td>
                        <td style={{ padding: '10px', textAlign: 'right' }}>{paperButton(exam)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <p style={{ margin: '10px 0 0', fontSize: 12, color: 'var(--text-muted)' }}>
              Q = questions, Opt = options, Expl = explanations, Anl = option analyses (— = nothing in English to translate).
              A Hindi or Marathi text that is still the English wording counts as not translated and is redone by a run.
              "Translate" on one paper starts a run for that paper only, capped at 1.5× its estimate.
            </p>
          </div>
        </>
      ) : null}
    </div>
  );
}
