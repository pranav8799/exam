import React, { useEffect, useMemo, useState } from 'react';
import './PaperAnalysisSection.css';

/**
 * Paper analysis shown under "Show detailed analysis" on an attempt report: Nature & Approach split,
 * subject-wise picture, difficulty, and a sortable table of every question.
 *
 * Nature / Approach / Core Concept come from the paper's question tags (question_nature,
 * question_approach, core_concept_tag on each per-question item). Questions from papers without those
 * tags fall under "Not tagged".
 */

const NATURES = ['Static – Basic', 'Static – Advanced', 'Static + Current', 'Current – Event', 'Current – Govt/Report'];
const APPROACHES = ['Factual', 'Conceptual', 'Application', 'Elimination'];
const DIFFICULTIES = ['Easy', 'Moderate', 'Tough'];
const RESULTS = ['Correct', 'Wrong', 'Skipped'];
const UNTAGGED = 'Not tagged';

const NATURE_COLORS = ['var(--pa-c1)', 'var(--pa-c3)', 'var(--pa-c4)', 'var(--pa-c2)', 'var(--pa-c5)'];
const APPROACH_COLORS = ['var(--pa-c1)', 'var(--pa-c4)', 'var(--pa-c3)', 'var(--pa-c5)'];
const DIFF_COLORS = ['var(--pa-ok)', 'var(--pa-mid)', 'var(--pa-bad)'];
const RESULT_COLORS = ['var(--pa-ok)', 'var(--pa-bad)', 'var(--pa-mid)'];
const UNTAGGED_COLOR = 'var(--pa-muted)';

type Key = 'q' | 'subject' | 'concept' | 'nature' | 'approach' | 'diff' | 'micro' | 'status';

interface Row {
  q: number;
  subject: string;
  concept: string;
  nature: string;
  approach: string;
  diff: string;
  micro: string;
  status: string;
}

interface QuestionState {
  isAtt: boolean;
  isCorr: boolean;
}

interface Props {
  questions: any[];
  getQuestionState: (q: any) => QuestionState;
}

// Tag text as written in the paper may use a plain hyphen; match it to the canonical label
const canon = (raw: unknown, known: string[]): string => {
  const s = String(raw ?? '').trim();
  if (!s) return UNTAGGED;
  const norm = (x: string) => x.toLowerCase().replace(/[\s–—-]+/g, ' ').trim();
  return known.find((k) => norm(k) === norm(s)) || s;
};

const toDifficulty = (raw: unknown): string => {
  const s = String(raw ?? '').trim().toUpperCase();
  if (s === 'EASY') return 'Easy';
  if (s === 'MEDIUM' || s === 'MODERATE') return 'Moderate';
  if (s === 'HARD' || s === 'TOUGH' || s === 'DIFFICULT') return 'Tough';
  return 'Moderate';
};

const withUntagged = (order: string[], rows: Row[], key: 'nature' | 'approach') => {
  const extra = [...new Set(rows.map((r) => r[key]))].filter((v) => !order.includes(v) && v !== UNTAGGED);
  const hasUntagged = rows.some((r) => r[key] === UNTAGGED);
  return [...order, ...extra, ...(hasUntagged ? [UNTAGGED] : [])];
};

const colorFor = (order: string[], palette: string[], value: string) => {
  if (value === UNTAGGED) return UNTAGGED_COLOR;
  const i = order.indexOf(value);
  return i >= 0 ? palette[i % palette.length] : UNTAGGED_COLOR;
};

const COLUMNS: Array<{ key: Key; label: string; hideNarrow?: boolean }> = [
  { key: 'q', label: 'Q' },
  { key: 'subject', label: 'Subject' },
  { key: 'concept', label: 'Core concept' },
  { key: 'nature', label: 'Nature' },
  { key: 'approach', label: 'Approach' },
  { key: 'diff', label: 'Difficulty' },
  { key: 'micro', label: 'Microtheme', hideNarrow: true },
  { key: 'status', label: 'Result' },
];

interface Tip {
  x: number;
  y: number;
  title: string;
  lines: Array<[string | null, string]>;
}

export function PaperAnalysisSection({ questions, getQuestionState }: Props) {
  const rows: Row[] = useMemo(
    () =>
      questions.map((q, idx) => {
        const st = getQuestionState(q);
        return {
          q: Number(q.question_number) || idx + 1,
          subject: String(q.subject || q.subject_name || '').trim() || 'Unassigned',
          concept: String(q.core_concept_tag || q.subtopic || q.topic || q.topic_name || '').trim() || '—',
          nature: canon(q.question_nature, NATURES),
          approach: canon(q.question_approach, APPROACHES),
          diff: toDifficulty(q.difficulty),
          micro: String(q.topic || q.topic_name || '').trim() || '—',
          status: st.isAtt ? (st.isCorr ? 'Correct' : 'Wrong') : 'Skipped',
        };
      }),
    [questions, getQuestionState],
  );

  const N = rows.length;
  const natureOrder = useMemo(() => withUntagged(NATURES, rows, 'nature'), [rows]);
  const approachOrder = useMemo(() => withUntagged(APPROACHES, rows, 'approach'), [rows]);
  const natureColors = natureOrder.map((v) => colorFor(natureOrder, NATURE_COLORS, v));
  const approachColors = approachOrder.map((v) => colorFor(approachOrder, APPROACH_COLORS, v));
  const hasTags = rows.some((r) => r.nature !== UNTAGGED || r.approach !== UNTAGGED);

  const [tip, setTip] = useState<Tip | null>(null);
  const showTip = (e: React.MouseEvent, title: string, lines: Tip['lines']) => {
    const x = e.clientX + 14 + 260 > window.innerWidth ? e.clientX - 274 : e.clientX + 14;
    const y = e.clientY + 14 + 120 > window.innerHeight ? e.clientY - 120 : e.clientY + 14;
    setTip({ x, y, title, lines });
  };
  const hideTip = () => setTip(null);
  // The tooltip is fixed-position; drop it when the page scrolls under the pointer
  useEffect(() => {
    if (!tip) return;
    window.addEventListener('scroll', hideTip, true);
    return () => window.removeEventListener('scroll', hideTip, true);
  }, [tip]);

  const pct = (n: number) => (N ? Math.round((n * 100) / N) : 0) + '%';
  const count = (key: Key, v: string) => rows.filter((r) => r[key] === v).length;

  const legend = (parts: string[], colors: string[]) => (
    <div className="pa-legend">
      {parts.map((p, i) => (
        <span key={p}>
          <i style={{ background: colors[i] }} />
          {p}
        </span>
      ))}
    </div>
  );

  const bars = (order: string[], keyName: 'nature' | 'approach', color: string) => {
    const counts = order.map((k) => [k, count(keyName, k)] as const);
    const max = Math.max(...counts.map((c) => c[1]), 1);
    return (
      <>
        {counts.map(([k, n]) => (
          <div className="pa-row" key={k}>
            <div className="pa-lab">{k}</div>
            <div className="pa-bar">
              <div className="pa-track" style={{ width: `${(n / max) * 85}%` }}>
                {n > 0 && (
                  <span
                    style={{ width: '100%', background: k === UNTAGGED ? UNTAGGED_COLOR : color }}
                    onMouseMove={(e) => showTip(e, k, [[null, `${n} questions (${pct(n)})`]])}
                    onMouseLeave={hideTip}
                  />
                )}
              </div>
              <span className="pa-num">{n}</span>
            </div>
          </div>
        ))}
      </>
    );
  };

  const stacked = (groupKey: Key, partKey: Key, parts: string[], colors: string[], groupOrder?: string[]) => {
    const groups = (groupOrder || [...new Set(rows.map((r) => String(r[groupKey])))].sort(
      (a, b) => count(groupKey, b) - count(groupKey, a),
    )).filter((g) => count(groupKey, g) > 0);
    const max = Math.max(...groups.map((g) => count(groupKey, g)), 1);
    return (
      <>
        {legend(
          parts.filter((p) => count(partKey, p) > 0),
          colors.filter((_, i) => count(partKey, parts[i]) > 0),
        )}
        {groups.map((g) => {
          const gRows = rows.filter((r) => r[groupKey] === g);
          const lines: Tip['lines'] = parts
            .map((p, i) => [colors[i], `${p}: ${gRows.filter((r) => r[partKey] === p).length}`] as [string, string])
            .filter((l) => !l[1].endsWith(': 0'));
          return (
            <div className="pa-row" key={g}>
              <div className="pa-lab">{g}</div>
              <div className="pa-bar">
                <div className="pa-track" style={{ width: `${(gRows.length / max) * 85}%` }}>
                  {parts.map((p, i) => {
                    const n = gRows.filter((r) => r[partKey] === p).length;
                    if (!n) return null;
                    return (
                      <span
                        key={p}
                        style={{ width: `${(n / gRows.length) * 100}%`, background: colors[i] }}
                        onMouseMove={(e) => showTip(e, g, lines)}
                        onMouseLeave={hideTip}
                      />
                    );
                  })}
                </div>
                <span className="pa-num">{gRows.length}</span>
              </div>
            </div>
          );
        })}
      </>
    );
  };

  // ── All-questions table state ──
  const [sortKey, setSortKey] = useState<Key>('q');
  const [sortDir, setSortDir] = useState<1 | -1>(1);
  const [search, setSearch] = useState('');
  const [filters, setFilters] = useState<Partial<Record<Key, string>>>({});


  const filterDefs: Array<{ key: Key; label: string; order: string[] | null }> = [
    { key: 'subject', label: 'Subject', order: null },
    { key: 'nature', label: 'Nature', order: natureOrder },
    { key: 'approach', label: 'Approach', order: approachOrder },
    { key: 'diff', label: 'Difficulty', order: DIFFICULTIES },
    { key: 'status', label: 'Result', order: RESULTS },
  ];

  const tableRows = useMemo(() => {
    let out = rows.slice();
    const s = search.trim().toLowerCase();
    if (s) out = out.filter((r) => COLUMNS.some((c) => String(r[c.key]).toLowerCase().includes(s)));
    (Object.keys(filters) as Key[]).forEach((k) => {
      const v = filters[k];
      if (v) out = out.filter((r) => r[k] === v);
    });
    out.sort((a, b) => (a[sortKey] > b[sortKey] ? 1 : a[sortKey] < b[sortKey] ? -1 : 0) * sortDir);
    return out;
  }, [rows, search, filters, sortKey, sortDir]);

  const onSort = (k: Key) => {
    setSortDir(sortKey === k ? (sortDir === 1 ? -1 : 1) : 1);
    setSortKey(k);
  };

  const pillColor = (k: Key, v: string): string | null => {
    if (k === 'nature') return colorFor(natureOrder, natureColors, v);
    if (k === 'approach') return colorFor(approachOrder, approachColors, v);
    if (k === 'diff') return DIFF_COLORS[DIFFICULTIES.indexOf(v)] || null;
    if (k === 'status') return RESULT_COLORS[RESULTS.indexOf(v)] || null;
    return null;
  };

  if (!N) return null;

  return (
    <div className="pa-root">
      {!hasTags && (
        <p className="pa-note" style={{ marginTop: 4 }}>
          Nature and Approach tags aren&rsquo;t available for this paper yet, so those questions show as
          &ldquo;Not tagged&rdquo;. Subject and difficulty come from the question.
        </p>
      )}

      <h3 className="pa-h">Nature &amp; Approach</h3>
      <div className="pa-grid">
        <div className="pa-card">
          <h2>Nature split</h2>
          <p className="pa-note">Source of the topic: books, news, or government documents.</p>
          {bars(natureOrder, 'nature', NATURE_COLORS[0])}
        </div>
        <div className="pa-card">
          <h2>Approach split</h2>
          <p className="pa-note">Skill a well-prepared student needs to reach the answer.</p>
          {bars(approachOrder, 'approach', APPROACH_COLORS[1])}
        </div>
      </div>

      <h3 className="pa-h">Subject-wise picture</h3>
      <div className="pa-grid">
        <div className="pa-card">
          <h2>Subject &times; Nature</h2>
          <p className="pa-note">Which subjects are book-based and which follow the news.</p>
          {stacked('subject', 'nature', natureOrder, natureColors)}
        </div>
        <div className="pa-card">
          <h2>Subject &times; Approach</h2>
          <p className="pa-note">Which subjects test recall and which test understanding.</p>
          {stacked('subject', 'approach', approachOrder, approachColors)}
        </div>
      </div>

      <h3 className="pa-h">Difficulty</h3>
      <div className="pa-grid">
        <div className="pa-card">
          <h2>Difficulty by Nature</h2>
          <p className="pa-note">How hard each source type was.</p>
          {stacked('nature', 'diff', DIFFICULTIES, DIFF_COLORS, natureOrder)}
        </div>
        <div className="pa-card">
          <h2>Difficulty by Subject</h2>
          <p className="pa-note">Where the paper was hardest.</p>
          {stacked('subject', 'diff', DIFFICULTIES, DIFF_COLORS)}
        </div>
      </div>

      <h3 className="pa-h">All {N} questions</h3>
      <div className="pa-card">
        <p className="pa-note">Click a column to sort; type to filter by any tag or concept.</p>
        <input
          className="pa-search"
          type="search"
          placeholder="Search tags or concepts"
          aria-label="Search tags or concepts"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <div className="pa-flt">
          {filterDefs.map(({ key, label, order }) => {
            const vals = order || [...new Set(rows.map((r) => String(r[key])))].sort((a, b) => count(key, b) - count(key, a));
            return (
              <select
                key={key}
                className="pa-fsel"
                aria-label={label}
                value={filters[key] || ''}
                onChange={(e) => setFilters((f) => ({ ...f, [key]: e.target.value }))}
              >
                <option value="">{label}: all</option>
                {vals
                  .filter((v) => count(key, v) > 0)
                  .map((v) => (
                    <option key={v} value={v}>
                      {v} ({count(key, v)})
                    </option>
                  ))}
              </select>
            );
          })}
          <button
            type="button"
            className="pa-fclr"
            onClick={() => {
              setFilters({});
              setSearch('');
            }}
          >
            Clear filters
          </button>
        </div>
        <p className="pa-note" style={{ margin: '0 0 8px' }}>
          Showing {tableRows.length} of {N} questions
        </p>
        <div className="pa-tbox">
          <table>
            <thead>
              <tr>
                {COLUMNS.map((c) => (
                  <th
                    key={c.key}
                    className={c.hideNarrow ? 'pa-hn' : undefined}
                    aria-sort={sortKey === c.key ? (sortDir === 1 ? 'ascending' : 'descending') : 'none'}
                  >
                    <button type="button" onClick={() => onSort(c.key)}>
                      {c.label}
                      {sortKey === c.key ? (sortDir === 1 ? ' ▲' : ' ▼') : ''}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {tableRows.map((r) => (
                <tr key={r.q}>
                  {COLUMNS.map((c) => {
                    const v = String(r[c.key]);
                    const pc = pillColor(c.key, v);
                    return (
                      <td key={c.key} className={c.hideNarrow ? 'pa-hn' : undefined}>
                        {pc ? (
                          <span className="pa-pill" style={{ background: pc }}>
                            {v}
                          </span>
                        ) : c.key === 'q' ? (
                          `Q${v}`
                        ) : (
                          v
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {tip && (
        <div className="pa-tip" style={{ left: tip.x, top: tip.y }} role="tooltip">
          <div className="pa-tip-k">{tip.title}</div>
          {tip.lines.map(([c, t]) => (
            <div key={t}>
              {c && <i style={{ background: c }} />}
              {t}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
