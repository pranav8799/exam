import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';

/**
 * Extra exam-report modules computed from the per-question rows (part_1_per_question_analysis):
 * where the marks went, a subject scorecard, what to revise first, "what if" scenarios, answer changes,
 * wrong-answer types and a filterable mistake pattern. Every number comes from the student's own answers;
 * a card hides itself when the data it needs is not in the report.
 */

type AnyRecord = Record<string, any>;

export type Result = 'R' | 'W' | 'S';

export interface QRow {
  n: number;
  subject: string;
  topic: string;
  difficulty: 'Easy' | 'Medium' | 'Hard';
  nature: string;
  approach: string;
  status: Result;
  /** Marks for a correct answer. */
  pos: number;
  /** Marks lost for a wrong answer, as a positive number. */
  neg: number;
  /** Marks this question added to the score. */
  net: number;
  confidence: 'SURE' | 'FIFTY_FIFTY' | 'GUESS' | '';
  round: number;
  switched: boolean;
  switchImpact: number;
  closeness: number | null;
  chosen: string;
  correctOption: string;
}

export interface ExamStats {
  rows: QRow[];
  total: number;
  attempted: number;
  correct: number;
  wrong: number;
  skipped: number;
  gained: number;
  lost: number;
  score: number;
  max: number;
  accuracy: number;
}

const num = (v: unknown, fallback = 0): number => {
  const n = Number(v);
  return Number.isFinite(n) ? n : fallback;
};
const r1 = (x: number) => Math.round(x * 10) / 10;
const pct = (a: number, b: number) => (b ? Math.round((a / b) * 100) : 0);
const signed = (x: number) => {
  const v = r1(x);
  return v > 0 ? `+${v}` : v < 0 ? `−${Math.abs(v)}` : '0';
};
const minus = (x: number) => `−${r1(Math.abs(x))}`;
const tone = (x: number) => (x > 0 ? GREEN : x < 0 ? RED : 'var(--text-primary)');

const GREEN = '#059669';
const RED = '#DC2626';
const AMBER = '#D97706';
const BLUE = '#2563EB';
const PURPLE = '#7C3AED';
const GREY = '#CBD5E1';

const card: React.CSSProperties = {
  backgroundColor: 'var(--bg-card)',
  border: '1px solid var(--border-color)',
  borderRadius: 'var(--radius)',
  padding: 20,
};

const sectionTitle: React.CSSProperties = {
  fontSize: 13,
  fontWeight: 700,
  color: 'var(--text-muted)',
  textTransform: 'uppercase',
  letterSpacing: 0.4,
  margin: '0 0 12px 0',
};

const muted: React.CSSProperties = { fontSize: 12.5, color: 'var(--text-muted)' };

const insight: React.CSSProperties = {
  backgroundColor: 'var(--bg-hover)',
  borderRadius: 10,
  padding: '10px 12px',
  fontSize: 13.5,
  lineHeight: 1.5,
  color: 'var(--text-primary)',
  marginTop: 14,
};

const th: React.CSSProperties = {
  fontSize: 11.5,
  color: 'var(--text-muted)',
  fontWeight: 700,
  textAlign: 'right',
  padding: '8px 6px',
  borderBottom: '1px solid var(--border-color)',
  backgroundColor: 'var(--bg-hover)',
  whiteSpace: 'nowrap',
};
const td: React.CSSProperties = { padding: '9px 6px', textAlign: 'right', borderBottom: '1px solid var(--border-color)', fontSize: 13 };
const first: React.CSSProperties = { textAlign: 'left', paddingLeft: 10 };

const btn: React.CSSProperties = {
  font: 'inherit',
  fontSize: 14,
  fontWeight: 700,
  padding: '10px 14px',
  borderRadius: 10,
  border: '1px solid var(--border-color)',
  backgroundColor: 'var(--bg-card)',
  color: 'var(--text-primary)',
  cursor: 'pointer',
  textDecoration: 'none',
  display: 'inline-block',
};
const btnPrimary: React.CSSProperties = { ...btn, backgroundColor: 'var(--primary-red, #E5322D)', borderColor: 'var(--primary-red, #E5322D)', color: '#fff' };

// ─── Data ────────────────────────────────────────────────────────────────

const NATURES = ['Static – Basic', 'Static – Advanced', 'Static + Current', 'Current – Event', 'Current – Govt/Report'];
const APPROACHES = ['Factual', 'Conceptual', 'Application', 'Elimination'];

// Paper tags may be written with a plain hyphen; match them to the canonical label
const canon = (raw: unknown, known: string[]): string => {
  const s = String(raw ?? '').trim();
  if (!s) return '';
  const norm = (x: string) => x.toLowerCase().replace(/[\s–—-]+/g, ' ').trim();
  return known.find((k) => norm(k) === norm(s)) || s;
};

const toDifficulty = (raw: unknown): QRow['difficulty'] => {
  const s = String(raw ?? '').trim().toUpperCase();
  if (s === 'EASY') return 'Easy';
  if (s === 'HARD' || s === 'TOUGH' || s === 'DIFFICULT') return 'Hard';
  return 'Medium';
};

const isAttempted = (q: AnyRecord): boolean => {
  if (typeof q.is_attempted === 'boolean') return q.is_attempted;
  const sel = q.user_selected_option ?? q.user_selected_label;
  return q.selected_option_id != null || (!!sel && String(sel).toUpperCase() !== 'UNATTEMPTED');
};

const cleanName = (v: unknown, fallback: string) => {
  const s = String(v ?? '').trim();
  return !s || /^(none|null|undefined|unassigned|general)$/i.test(s) ? fallback : s;
};

/** Normalised per-question rows plus totals, with the marking scheme read from the rows themselves. */
export function buildExamStats(questions: AnyRecord[] | undefined, scoreSummary: AnyRecord = {}, bench: AnyRecord = {}): ExamStats | null {
  const list = (questions || []).filter((q) => q && typeof q === 'object');
  if (!list.length) return null;

  const maxScore = num(scoreSummary.max_score);
  const defaultPos = list.some((q) => num(q.marks) > 0) ? 0 : maxScore && list.length ? maxScore / list.length : 2;

  // Negative marking as a share of the positive marks, from wrong answers that carry it
  const ratios = list
    .filter((q) => isAttempted(q) && !(q.is_correct ?? q.is_answer_correct) && num(q.marks_awarded) < 0 && num(q.marks) > 0)
    .map((q) => -num(q.marks_awarded) / num(q.marks));
  const wrongCount = num(scoreSummary.incorrect_count);
  const negRatio = ratios.length
    ? ratios.reduce((a, b) => a + b, 0) / ratios.length
    : wrongCount && num(bench.negative_marks_lost) && (defaultPos || 2)
    ? num(bench.negative_marks_lost) / wrongCount / (defaultPos || 2)
    : 1 / 3;

  const rows: QRow[] = list.map((q, i) => {
    const att = isAttempted(q);
    const corr = att && Boolean(q.is_correct ?? q.is_answer_correct);
    const status: Result = !att ? 'S' : corr ? 'R' : 'W';
    const pos = num(q.marks) > 0 ? num(q.marks) : defaultPos || 2;
    const awarded = q.marks_awarded ?? q.final_points_awarded;
    const neg = status === 'W' && num(awarded) < 0 ? -num(awarded) : pos * negRatio;
    const net = awarded != null && Number.isFinite(Number(awarded)) ? num(awarded) : status === 'R' ? pos : status === 'W' ? -neg : 0;
    const conf = String(q.confidence_level || '').toUpperCase();
    const close = q.closeness_score ?? q.option_closeness_score;
    return {
      n: num(q.question_number, i + 1) || i + 1,
      subject: cleanName(q.subject ?? q.subject_name, 'Unassigned'),
      topic: cleanName(q.core_concept_tag || q.topic || q.topic_name, ''),
      difficulty: toDifficulty(q.difficulty),
      nature: canon(q.question_nature, NATURES),
      approach: canon(q.question_approach, APPROACHES),
      status,
      pos,
      neg,
      net,
      confidence: conf === 'SURE' || conf === 'FIFTY_FIFTY' || conf === 'GUESS' ? conf : '',
      round: num(q.answer_round),
      switched: Boolean(q.is_option_switched),
      switchImpact: num(q.osri_impact),
      closeness: close == null || !Number.isFinite(Number(close)) ? null : Number(close),
      chosen: att ? String(q.user_selected_option ?? q.user_selected_label ?? '') : '',
      correctOption: String(q.correct_option ?? ''),
    };
  });

  const correct = rows.filter((r) => r.status === 'R').length;
  const wrong = rows.filter((r) => r.status === 'W').length;
  const gained = rows.filter((r) => r.status === 'R').reduce((s, r) => s + r.net, 0);
  const lost = rows.filter((r) => r.status === 'W').reduce((s, r) => s - r.net, 0);
  return {
    rows,
    total: rows.length,
    attempted: correct + wrong,
    correct,
    wrong,
    skipped: rows.length - correct - wrong,
    gained,
    lost,
    score: gained - lost,
    max: maxScore || rows.reduce((s, r) => s + r.pos, 0),
    accuracy: pct(correct, correct + wrong),
  };
}

interface Group {
  key: string;
  n: number;
  attempted: number;
  correct: number;
  wrong: number;
  skipped: number;
  marks: number;
  lost: number;
  accuracy: number;
}

function group(rows: QRow[], keyOf: (r: QRow) => string): Group[] {
  const map = new Map<string, QRow[]>();
  rows.forEach((r) => {
    const k = keyOf(r);
    if (!k) return;
    if (!map.has(k)) map.set(k, []);
    map.get(k)!.push(r);
  });
  return [...map.entries()].map(([key, rs]) => {
    const correct = rs.filter((r) => r.status === 'R').length;
    const wrong = rs.filter((r) => r.status === 'W').length;
    return {
      key,
      n: rs.length,
      attempted: correct + wrong,
      correct,
      wrong,
      skipped: rs.length - correct - wrong,
      marks: rs.reduce((s, r) => s + r.net, 0),
      lost: rs.filter((r) => r.status === 'W').reduce((s, r) => s - r.net, 0),
      accuracy: pct(correct, correct + wrong),
    };
  });
}

// ─── Summary cards ───────────────────────────────────────────────────────

/** Attempt distribution donut and the gained / lost / net marks split. */
export function MarksBreakdownCard({ stats }: { stats: ExamStats }) {
  const { total, correct, wrong, skipped, gained, lost, score } = stats;
  const c = (correct / total) * 100;
  const w = c + (wrong / total) * 100;
  const negPer = wrong ? lost / wrong : 0;
  const posPer = correct ? gained / correct : 0;
  const legend: Array<[string, string, number]> = [
    ['Correct', GREEN, correct],
    ['Wrong', RED, wrong],
    ['Unattempted', GREY, skipped],
  ];
  const note =
    lost > gained
      ? 'Negative marking wiped out most of your gains. '
      : lost > 0
      ? `You lost ${r1(lost)} marks to negatives. `
      : '';
  const advice = pct(skipped, total) > 30
    ? `${pct(skipped, total)}% of the paper was left untouched: attempt questions you can narrow down to two options.`
    : wrong
    ? 'Cut wrong answers: skip pure guesses.'
    : 'No marks lost to negatives. Keep this discipline.';

  return (
    <section style={card} aria-label="Where your marks went">
      <h3 style={sectionTitle}>Where your marks went</h3>
      <div style={{ display: 'flex', gap: 24, alignItems: 'center', flexWrap: 'wrap' }}>
        <div
          role="img"
          aria-label={`${correct} correct, ${wrong} wrong, ${skipped} unattempted out of ${total}`}
          style={{
            flex: 'none',
            width: 124,
            height: 124,
            borderRadius: '50%',
            position: 'relative',
            background: `conic-gradient(${GREEN} 0 ${c}%, ${RED} ${c}% ${w}%, ${GREY} ${w}% 100%)`,
          }}
        >
          <div
            style={{
              position: 'absolute',
              inset: 22,
              borderRadius: '50%',
              backgroundColor: 'var(--bg-card)',
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <span style={{ fontSize: 22, fontWeight: 800, color: 'var(--text-primary)' }}>{total}</span>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>Questions</span>
          </div>
        </div>
        <div style={{ flex: '1 1 200px', minWidth: 0 }}>
          {legend.map(([label, color, n]) => (
            <div key={label} style={{ display: 'flex', justifyContent: 'space-between', gap: 8, padding: '4px 0', fontSize: 14 }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, color: 'var(--text-primary)' }}>
                <span style={{ width: 10, height: 10, borderRadius: '50%', backgroundColor: color, display: 'inline-block' }} />
                {label}
              </span>
              <span style={{ fontWeight: 700, color: 'var(--text-primary)' }}>
                {n} <span style={{ color: 'var(--text-muted)', fontWeight: 500 }}>({pct(n, total)}%)</span>
              </span>
            </div>
          ))}
        </div>
        <div style={{ flex: '1 1 220px', minWidth: 0 }}>
          <div style={{ display: 'flex', gap: 12, alignItems: 'baseline', flexWrap: 'wrap', fontSize: 17, fontWeight: 700 }}>
            <span style={{ color: GREEN }}>+{r1(gained)} correct</span>
            <span style={{ color: RED }}>{minus(lost)} negatives</span>
            <span style={{ color: tone(score), fontWeight: 800 }}>= {signed(score)}</span>
          </div>
          <div style={{ ...muted, marginTop: 8, lineHeight: 1.5 }}>
            {skipped} {skipped === 1 ? 'question' : 'questions'} skipped (0 marks).
            {wrong ? ` Each wrong answer cost about ${r1(negPer)} marks;` : ''}
            {correct ? ` each correct answer earned ${r1(posPer)}.` : ''}
          </div>
        </div>
      </div>
      <div style={insight}>{note + advice}</div>
    </section>
  );
}

/** Per-subject attempts, accuracy, net marks and marks lost to negatives. */
export function SubjectScorecardCard({ stats }: { stats: ExamStats }) {
  const subs = group(stats.rows, (r) => r.subject).sort((a, b) => b.n - a.n);
  if (!subs.length) return null;
  const accColor = (a: Group) => (!a.attempted ? 'var(--text-muted)' : a.accuracy < 40 ? RED : a.accuracy >= 60 ? GREEN : 'var(--text-primary)');
  return (
    <section style={card} aria-label="Subject scorecard">
      <h3 style={sectionTitle}>Subject scorecard</h3>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 520 }}>
          <thead>
            <tr>
              {['Subject', 'In paper', 'Attempted', 'Correct', 'Accuracy', 'Marks', 'Lost to negatives'].map((h, i) => (
                <th key={h} style={i === 0 ? { ...th, ...first } : th}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {subs.map((s) => (
              <tr key={s.key}>
                <td style={{ ...td, ...first, fontWeight: 600, color: 'var(--text-primary)' }}>{s.key}</td>
                <td style={td}>{s.n}</td>
                <td style={td}>{s.attempted}</td>
                <td style={td}>{s.correct}</td>
                <td style={{ ...td, color: accColor(s), fontWeight: 700 }}>{s.attempted ? `${s.accuracy}%` : '—'}</td>
                <td style={{ ...td, color: tone(s.marks), fontWeight: 700 }}>{signed(s.marks)}</td>
                <td style={{ ...td, color: s.lost ? RED : 'var(--text-muted)' }}>{s.lost ? minus(s.lost) : '0'}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr style={{ fontWeight: 800 }}>
              <td style={{ ...td, ...first, borderBottom: 0 }}>Total</td>
              <td style={{ ...td, borderBottom: 0 }}>{stats.total}</td>
              <td style={{ ...td, borderBottom: 0 }}>{stats.attempted}</td>
              <td style={{ ...td, borderBottom: 0 }}>{stats.correct}</td>
              <td style={{ ...td, borderBottom: 0 }}>{stats.accuracy}%</td>
              <td style={{ ...td, borderBottom: 0, color: tone(stats.score) }}>{signed(stats.score)}</td>
              <td style={{ ...td, borderBottom: 0, color: RED }}>{stats.lost ? minus(stats.lost) : '0'}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </section>
  );
}

function LeakList({ items, totalLost }: { items: Group[]; totalLost: number }) {
  return (
    <div>
      {items.map((x) => (
        <div key={x.key} style={{ margin: '10px 0' }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr auto 56px', gap: 10, alignItems: 'center', fontSize: 14 }}>
            <span style={{ fontWeight: 600, color: 'var(--text-primary)', minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis' }}>{x.key}</span>
            <span style={muted}>
              {x.wrong} wrong of {x.attempted}
            </span>
            <b style={{ color: RED, textAlign: 'right' }}>{minus(x.lost)}</b>
          </div>
          <div style={{ height: 5, backgroundColor: 'var(--bg-hover)', borderRadius: 3, overflow: 'hidden', marginTop: 5 }}>
            <div style={{ height: '100%', width: `${Math.min(100, (x.lost / Math.max(totalLost, 0.01)) * 100)}%`, backgroundColor: RED, borderRadius: 3 }} />
          </div>
        </div>
      ))}
    </div>
  );
}

/** Subjects and topics that lost the most marks to wrong answers. */
export function ReviseFirstCard({ stats }: { stats: ExamStats }) {
  if (!stats.wrong) return null;
  const leaks = (keyOf: (r: QRow) => string) =>
    group(stats.rows, keyOf)
      .filter((g) => g.wrong)
      .sort((a, b) => b.lost - a.lost || b.wrong - a.wrong)
      .slice(0, 3);
  const subjects = leaks((r) => r.subject);
  const topics = leaks((r) => r.topic);
  const guesses = stats.rows.filter((r) => r.confidence === 'GUESS' && r.status !== 'S');
  const gNet = guesses.reduce((s, r) => s + r.net, 0);
  const gRight = guesses.filter((r) => r.status === 'R').length;
  const tip = guesses.length
    ? gNet >= 0
      ? `Your guesses earned ${r1(gNet)} marks (${gRight} of ${guesses.length} correct), so guessing is fine once you can rule out at least one option. Skip only blind guesses.`
      : `Guessing cost you ${r1(-gNet)} marks (${gRight} of ${guesses.length} correct). Attempt only when you can rule out at least one option.`
    : 'Attempt a question only when you can rule out at least one option.';

  return (
    <section style={card} aria-label="Revise first">
      <h3 style={sectionTitle}>Revise first</h3>
      <div style={muted}>Subjects losing the most marks (bar = share of all marks lost to negatives)</div>
      <LeakList items={subjects} totalLost={stats.lost} />
      {topics.length > 0 && (
        <>
          <div style={{ ...muted, marginTop: 16 }}>Topics losing the most marks</div>
          <LeakList items={topics} totalLost={stats.lost} />
        </>
      )}
      <div style={insight}>{tip}</div>
    </section>
  );
}

/** Score under small, realistic changes of habit, computed from this attempt's own answers. */
export function WhatIfCard({ stats }: { stats: ExamStats }) {
  const { rows, score, max } = stats;
  const swing = (rs: QRow[]) => rs.reduce((s, r) => s + r.pos + r.neg, 0);
  const wrong = rows.filter((r) => r.status === 'W');
  const scenarios: Array<[string, number]> = [];

  const guesses = rows.filter((r) => r.status !== 'S' && r.confidence === 'GUESS');
  if (guesses.length) scenarios.push([`Skip every “Guess” answer (${guesses.length})`, score - guesses.reduce((s, r) => s + r.net, 0)]);

  const easyWrong = wrong.filter((r) => r.difficulty === 'Easy');
  if (easyWrong.length) scenarios.push([`Get the ${easyWrong.length} Easy ${easyWrong.length === 1 ? 'question' : 'questions'} you got wrong right`, score + swing(easyWrong)]);

  const sureWrong = wrong.filter((r) => r.confidence === 'SURE');
  if (sureWrong.length) scenarios.push([`Fix the ${sureWrong.length} “Sure” ${sureWrong.length === 1 ? 'answer' : 'answers'} that were wrong`, score + swing(sureWrong)]);

  const costly = rows.filter((r) => r.switched && r.switchImpact < 0);
  if (costly.length) scenarios.push([`Keep your first answer on the ${costly.length} right ${costly.length === 1 ? 'answer' : 'answers'} you changed`, score - costly.reduce((s, r) => s + r.switchImpact, 0)]);

  const easy = rows.filter((r) => r.difficulty === 'Easy');
  const easyAtt = easy.filter((r) => r.status !== 'S');
  const easySkipped = easy.filter((r) => r.status === 'S');
  if (easySkipped.length) {
    const acc = easyAtt.length >= 3 ? easyAtt.filter((r) => r.status === 'R').length / easyAtt.length : 0.6;
    const gain = easySkipped.reduce((s, r) => s + acc * r.pos - (1 - acc) * r.neg, 0);
    scenarios.push([`Attempt the ${easySkipped.length} skipped Easy ${easySkipped.length === 1 ? 'question' : 'questions'} at ${Math.round(acc * 100)}% accuracy`, score + gain]);
  }

  if (!scenarios.length) return null;
  return (
    <section style={card} aria-label="What if">
      <h3 style={sectionTitle}>What if?</h3>
      {scenarios.map(([label, val]) => {
        const d = val - score;
        return (
          <div
            key={label}
            style={{ display: 'grid', gridTemplateColumns: '1fr auto 60px', gap: 10, alignItems: 'center', fontSize: 14, padding: '9px 0', borderBottom: '1px solid var(--border-color)' }}
          >
            <span style={{ color: 'var(--text-primary)' }}>{label}</span>
            <span style={muted}>
              {signed(val)} / {r1(max)}
            </span>
            <b style={{ textAlign: 'right', color: tone(d) }}>{signed(d)}</b>
          </div>
        );
      })}
      <div style={insight}>This shows where your marks actually went. Small habit changes move the score most.</div>
    </section>
  );
}

/** Follow-up actions and a short shareable result line. */
export function NextStepCard({
  stats,
  onReviewWrong,
  onOpenDeep,
}: {
  stats: ExamStats;
  onReviewWrong?: () => void;
  onOpenDeep?: () => void;
}) {
  const [msg, setMsg] = useState('');
  const text = `My mock test result: ${signed(stats.score)} / ${r1(stats.max)}, accuracy ${stats.accuracy}%. I'm finding where I lose marks and fixing it with ExamPlanner.`;
  const site = 'https://examplanner.in';
  const share = async () => {
    try {
      if (navigator.share) {
        await navigator.share({ title: 'Mock Test Report', text, url: site });
        return;
      }
    } catch {
      return;
    }
    try {
      await navigator.clipboard.writeText(`${text} ${site}`);
      setMsg('Copied. Paste it anywhere.');
    } catch {
      setMsg('Could not copy. Use WhatsApp or Telegram.');
    }
  };
  return (
    <section style={card} aria-label="Next step">
      <h3 style={sectionTitle}>Next step</h3>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        {stats.wrong > 0 && onReviewWrong && (
          <button type="button" style={btnPrimary} onClick={onReviewWrong}>
            Review {stats.wrong} wrong {stats.wrong === 1 ? 'answer' : 'answers'}
          </button>
        )}
        {onOpenDeep && (
          <button type="button" style={btn} onClick={onOpenDeep}>
            See mistake pattern
          </button>
        )}
        <Link to="/mistakes" style={btn}>
          Open mistake notebook
        </Link>
        <Link to="/pyq" style={btn}>
          Practise PYQs
        </Link>
      </div>
      <h3 style={{ ...sectionTitle, marginTop: 20 }}>Share your result</h3>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        <a
          style={{ ...btn, backgroundColor: '#1FA855', borderColor: '#1FA855', color: '#fff' }}
          href={`https://wa.me/?text=${encodeURIComponent(`${text} ${site}`)}`}
          target="_blank"
          rel="noopener noreferrer"
        >
          WhatsApp
        </a>
        <a
          style={{ ...btn, backgroundColor: '#229ED9', borderColor: '#229ED9', color: '#fff' }}
          href={`https://t.me/share/url?url=${encodeURIComponent(site)}&text=${encodeURIComponent(text)}`}
          target="_blank"
          rel="noopener noreferrer"
        >
          Telegram
        </a>
        <button type="button" style={btn} onClick={share}>
          Share / Copy
        </button>
      </div>
      {msg && <div style={{ ...muted, marginTop: 8 }}>{msg}</div>}
    </section>
  );
}

// ─── Deep analysis cards ─────────────────────────────────────────────────

/** Answers changed during the exam: wrong → right, right → wrong, wrong → wrong, and the net effect. */
export function AnswerChangesCard({ stats, onJump }: { stats: ExamStats; onJump?: (q: number) => void }) {
  const rows = stats.rows.filter((r) => r.switched && r.status !== 'S');
  if (!rows.length) {
    return (
      <section style={card} aria-label="Answer changes">
        <h3 style={sectionTitle}>Answer changes</h3>
        <div style={muted}>You did not change any answers in this attempt.</div>
      </section>
    );
  }
  const kind = (r: QRow) => (r.switchImpact > 0 ? 'wr' : r.switchImpact < 0 ? 'rw' : 'ww');
  const n = { wr: 0, rw: 0, ww: 0 };
  rows.forEach((r) => n[kind(r)]++);
  const gain = rows.filter((r) => r.switchImpact > 0).reduce((s, r) => s + r.switchImpact, 0);
  const loss = -rows.filter((r) => r.switchImpact < 0).reduce((s, r) => s + r.switchImpact, 0);
  const net = gain - loss;
  const lines: Array<[keyof typeof n, string, string, string]> = [
    ['wr', 'Wrong → Right', GREEN, `+${r1(gain)}`],
    ['rw', 'Right → Wrong', RED, loss ? minus(loss) : '0'],
    ['ww', 'Wrong → Wrong', 'var(--text-muted)', '0'],
  ];
  const tip =
    n.rw > n.wr
      ? `Your first answer was right more often than your change (${n.rw} right ${n.rw === 1 ? 'answer' : 'answers'} changed to wrong). Change an answer only when you find a clear reason, not a doubt.`
      : n.wr > n.rw
      ? `Your changes helped: ${n.wr} ${n.wr === 1 ? 'answer' : 'answers'} went from wrong to right. Keep rechecking, but only with a clear reason.`
      : 'Your changes evened out. Change an answer only when you find a clear reason.';
  const label = { wr: 'Gained', rw: 'Lost', ww: 'No effect' };

  return (
    <section style={card} aria-label="Answer changes">
      <h3 style={sectionTitle}>Answer changes</h3>
      <div style={{ ...muted, marginBottom: 8 }}>
        You changed {rows.length} {rows.length === 1 ? 'answer' : 'answers'}. Net effect:{' '}
        <b style={{ color: net >= 0 ? GREEN : RED }}>{signed(net)} marks</b>
      </div>
      {lines.map(([k, title, color, marks]) => (
        <div key={k} style={{ display: 'grid', gridTemplateColumns: '120px 1fr 28px 52px', gap: 8, alignItems: 'center', margin: '6px 0', fontSize: 14 }}>
          <span style={{ color: 'var(--text-primary)' }}>{title}</span>
          <span style={{ height: 10, borderRadius: 5, backgroundColor: 'var(--bg-hover)', overflow: 'hidden' }}>
            <span style={{ display: 'block', height: '100%', width: `${(n[k] / rows.length) * 100}%`, backgroundColor: color }} />
          </span>
          <b style={{ textAlign: 'right', color: 'var(--text-primary)' }}>{n[k]}</b>
          <span style={{ textAlign: 'right', color }}>{marks}</span>
        </div>
      ))}
      <div style={insight}>{tip}</div>
      <div style={{ overflowX: 'auto', marginTop: 12 }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 380 }}>
          <thead>
            <tr>
              {['Q', 'Subject', 'Final answer', 'Correct', 'Effect'].map((h, i) => (
                <th key={h} style={i <= 1 ? { ...th, ...first } : th}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <QuestionRow key={r.n} q={r.n} onJump={onJump}>
                <td style={{ ...td, textAlign: 'left' }}>{r.subject}</td>
                <td style={{ ...td, color: r.status === 'R' ? GREEN : RED, fontWeight: 700 }}>{r.chosen || '—'}</td>
                <td style={{ ...td, color: GREEN, fontWeight: 700 }}>{r.correctOption || '—'}</td>
                <td style={{ ...td, color: kind(r) === 'wr' ? GREEN : kind(r) === 'rw' ? RED : 'var(--text-muted)' }}>{label[kind(r)]}</td>
              </QuestionRow>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function QuestionRow({ q, onJump, children }: { q: number; onJump?: (q: number) => void; children: React.ReactNode }) {
  return (
    <tr
      onClick={onJump ? () => onJump(q) : undefined}
      style={{ cursor: onJump ? 'pointer' : 'default' }}
      title={onJump ? 'Open this question with its answer and explanation' : undefined}
    >
      <td style={{ ...td, ...first, fontWeight: 700, color: onJump ? BLUE : 'var(--text-primary)' }}>Q{q}</td>
      {children}
    </tr>
  );
}

const ROWS_SHOWN = 6;

/**
 * Wrong answers split by how close the chosen option was to the correct one: a close option means the
 * student fell for a trap between two good options; a far option means the concept itself is missing.
 */
export function WrongAnswerTypesCard({ stats, onJump }: { stats: ExamStats; onJump?: (q: number) => void }) {
  const [all, setAll] = useState(false);
  const wrong = stats.rows.filter((r) => r.status === 'W' && r.closeness != null);
  // Reports without option-closeness data store 0 for every wrong answer: nothing to show then
  if (!wrong.length || wrong.every((r) => r.closeness === 0)) return null;
  const close = (r: QRow) => (r.closeness as number) >= 0.33;
  const traps = wrong.filter(close).length;
  const sorted = [...wrong].sort((a, b) => (b.closeness as number) - (a.closeness as number));
  const shown = all ? sorted : sorted.slice(0, ROWS_SHOWN);
  return (
    <section style={card} aria-label="Wrong answer types">
      <h3 style={sectionTitle}>Option analysis</h3>
      <div style={{ ...insight, marginTop: 0 }}>
        {traps} of your {wrong.length} wrong answers picked an option close to the correct one (a trap between two good options).
        {wrong.length - traps > 0
          ? ` The other ${wrong.length - traps} were far from the answer: those concepts need revising first.`
          : ' Practise ruling out the last two options more carefully.'}
      </div>
      <div style={{ overflowX: 'auto', marginTop: 12 }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 380 }}>
          <thead>
            <tr>
              {['Q', 'Subject', 'You chose', 'Correct', 'Type'].map((h, i) => (
                <th key={h} style={i <= 1 ? { ...th, ...first } : th}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <QuestionRow key={r.n} q={r.n} onJump={onJump}>
                <td style={{ ...td, textAlign: 'left' }}>{r.subject}</td>
                <td style={{ ...td, color: RED, fontWeight: 700 }}>{r.chosen || '—'}</td>
                <td style={{ ...td, color: GREEN, fontWeight: 700 }}>{r.correctOption || '—'}</td>
                <td style={{ ...td, color: close(r) ? AMBER : RED }}>{close(r) ? 'Close option (trap)' : 'Concept gap'}</td>
              </QuestionRow>
            ))}
          </tbody>
        </table>
      </div>
      {sorted.length > ROWS_SHOWN && (
        <button type="button" onClick={() => setAll((v) => !v)} style={{ ...btn, border: 0, padding: '8px 0', color: 'var(--primary-red, #E5322D)', fontSize: 13 }}>
          {all ? 'Show fewer' : `Show all ${sorted.length}`}
        </button>
      )}
    </section>
  );
}

const NATURE_PLAIN: Record<string, string> = {
  'Static – Basic': 'basic textbook facts',
  'Static – Advanced': 'deeper textbook details',
  'Static + Current': 'textbook topics linked to recent news',
  'Current – Event': 'recent news events',
  'Current – Govt/Report': 'government schemes and reports',
  Factual: 'tests a fact you had to remember',
  Conceptual: 'tests your understanding of a concept',
  Application: 'asks you to apply a concept to a situation',
  Elimination: 'is solved by ruling out wrong options',
};
const APPROACH_TODO: Record<string, string> = {
  Factual: 'Make short fact notes or flashcards for these topics and revise them often.',
  Conceptual: 'Re-read these concepts from the basics before practising again.',
  Application: 'Practise more questions of this type after revising the concept.',
  Elimination: 'Practise ruling out options step by step instead of guessing.',
};
const DIFFS: QRow['difficulty'][] = ['Easy', 'Medium', 'Hard'];

function mostCommon(rows: QRow[], keyOf: (r: QRow) => string): [string, number] | null {
  const m = new Map<string, number>();
  rows.forEach((r) => {
    const k = keyOf(r);
    if (k) m.set(k, (m.get(k) || 0) + 1);
  });
  const best = [...m.entries()].sort((a, b) => b[1] - a[1])[0];
  return best || null;
}

const chip = (on: boolean): React.CSSProperties => ({
  border: `1px solid ${on ? PURPLE : 'var(--border-color)'}`,
  borderRadius: 999,
  padding: '5px 12px',
  margin: '3px 4px 3px 0',
  backgroundColor: on ? PURPLE : 'transparent',
  color: on ? '#fff' : 'var(--text-primary)',
  font: 'inherit',
  fontSize: 12.5,
  fontWeight: 600,
  cursor: 'pointer',
});

/** Filterable breakdown of where the wrong answers cluster, with a plain-language diagnosis. */
export function MistakePatternCard({ stats, onJump }: { stats: ExamStats; onJump?: (q: number) => void }) {
  const [subject, setSubject] = useState('');
  const [diff, setDiff] = useState<string>('');
  const [showAll, setShowAll] = useState(false);

  const subjects = useMemo(() => {
    const g = group(stats.rows, (r) => r.subject).filter((x) => x.wrong);
    return g.sort((a, b) => b.wrong - a.wrong).map((x) => x.key);
  }, [stats.rows]);

  if (!stats.attempted) return null;

  const pool = stats.rows.filter((r) => r.status !== 'S' && (!subject || r.subject === subject) && (!diff || r.difficulty === diff));
  const wrong = pool.filter((r) => r.status === 'W');
  const shown = showAll ? pool : wrong;
  const filters = [subject || 'All subjects', diff].filter(Boolean).join(' · ');
  const one = wrong.length === 1;

  const line = (keyOf: (r: QRow) => string, label: string) => {
    const b = mostCommon(wrong, keyOf);
    if (!b) return null;
    const tot = pool.filter((r) => keyOf(r) === b[0]).length;
    return (
      <li key={label} style={{ margin: '5px 0' }}>
        <b>{label}:</b> {one ? 'your wrong answer was' : `${b[1]} of your ${wrong.length} wrong answers were`} <b>{b[0]}</b>
        {NATURE_PLAIN[b[0]] ? ` (${NATURE_PLAIN[b[0]]})` : ''}. You got {b[1]} of the {tot} such questions you attempted wrong.
      </li>
    );
  };

  const bySubject = !subject
    ? group(wrong, (r) => r.subject)
        .sort((a, b) => b.n - a.n)
        .map((g) => `${g.key} ${g.n} of ${pool.filter((r) => r.subject === g.key).length}`)
    : [];
  const easyPool = pool.filter((r) => r.difficulty === 'Easy');
  const easyWrong = easyPool.filter((r) => r.status === 'W');
  const easyLost = easyWrong.reduce((s, r) => s + r.pos + r.neg, 0);
  const sureWrong = wrong.filter((r) => r.confidence === 'SURE').length;
  const topApproach = mostCommon(wrong, (r) => r.approach)?.[0] || '';
  const hasNature = stats.rows.some((r) => r.nature);
  const natureCols = NATURES.filter((n) => stats.rows.some((r) => r.nature === n)).concat(
    [...new Set(stats.rows.map((r) => r.nature))].filter((n) => n && !NATURES.includes(n)),
  );

  return (
    <section style={card} id="mistake-pattern" aria-label="Mistake pattern">
      <h3 style={sectionTitle}>Mistake pattern</h3>
      <div style={muted}>Filter by subject and difficulty{onJump ? ', then tap any question to see it with the correct answer and explanation' : ''}.</div>

      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8, margin: '12px 0 4px' }}>
        <select
          aria-label="Subject"
          value={subject}
          onChange={(e) => setSubject(e.target.value)}
          style={{ padding: '8px 10px', borderRadius: 8, border: '1px solid var(--border-color)', backgroundColor: 'var(--bg-card)', color: 'var(--text-primary)', font: 'inherit', fontSize: 13.5 }}
        >
          <option value="">All subjects</option>
          {subjects.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <span style={{ ...muted, fontWeight: 700, marginLeft: 6 }}>DIFFICULTY</span>
        {['', ...DIFFS].map((d) => (
          <button key={d || 'all'} type="button" style={chip(diff === d)} onClick={() => setDiff(d)}>
            {d || 'All'}
          </button>
        ))}
      </div>

      <div style={{ ...insight, marginTop: 10 }}>
        <b>
          {filters}: {pool.length} attempted · {pool.length - wrong.length} correct · {wrong.length} wrong
        </b>
        {!wrong.length ? (
          <div style={{ marginTop: 6 }}>No wrong answers here. Well done.</div>
        ) : (
          <>
            <div style={{ marginTop: 8 }}>
              <b>Where the mistakes were:</b>
            </div>
            <ul style={{ margin: '4px 0 0 18px', padding: 0 }}>
              {bySubject.length > 1 && (
                <li style={{ margin: '5px 0' }}>
                  <b>By subject:</b> {bySubject.join(' · ')} (wrong of attempted).
                </li>
              )}
              {(!diff || diff === 'Easy') && easyPool.length > 0 && (
                <li style={{ margin: '5px 0' }}>
                  <b>Easy questions:</b> you got <b>{easyWrong.length} of {easyPool.length}</b> Easy questions wrong
                  {easyWrong.length ? `, losing ${r1(easyLost)} marks (marks not earned plus the negative cut). These are the easiest marks to win back.` : '. Well done.'}
                </li>
              )}
              {line((r) => r.nature, 'Question type')}
              {line((r) => r.approach, 'Approach')}
              {!diff && line((r) => r.difficulty, 'Difficulty')}
              {sureWrong > 0 && (
                <li style={{ margin: '5px 0' }}>
                  <b>Overconfidence:</b> you marked {one ? 'this wrong answer' : `${sureWrong} of these wrong answers`} as “Sure”. What you remember about these topics may be wrong. Revise these first.
                </li>
              )}
            </ul>
            <div style={{ marginTop: 8 }}>
              <b>What to do:</b> {APPROACH_TODO[topApproach] || 'Revise these topics before your next mock.'}
            </div>
          </>
        )}
      </div>

      <button type="button" style={{ ...btn, margin: '10px 0 6px', fontSize: 13, padding: '8px 12px' }} onClick={() => setShowAll((v) => !v)}>
        {showAll ? 'Show wrong only' : 'Show all attempted'}
      </button>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 460 }}>
          <thead>
            <tr>
              {['Q', ...(subject ? [] : ['Subject']), 'Topic', ...(hasNature ? ['Nature'] : []), 'Difficulty', 'Result'].map((h, i) => (
                <th key={h} style={i <= (subject ? 1 : 2) ? { ...th, ...first } : th}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.length === 0 ? (
              <tr>
                <td style={{ ...td, ...first }} colSpan={6}>
                  No questions match these filters.
                </td>
              </tr>
            ) : (
              shown.map((r) => (
                <QuestionRow key={r.n} q={r.n} onJump={onJump}>
                  {!subject && <td style={{ ...td, textAlign: 'left' }}>{r.subject}</td>}
                  <td style={{ ...td, textAlign: 'left' }}>{r.topic || '—'}</td>
                  {hasNature && <td style={td}>{r.nature || '—'}</td>}
                  <td style={td}>{r.difficulty}</td>
                  <td style={{ ...td, color: r.status === 'W' ? RED : GREEN, fontWeight: 700 }}>{r.status === 'W' ? 'Wrong' : 'Correct'}</td>
                </QuestionRow>
              ))
            )}
          </tbody>
        </table>
      </div>

      {hasNature && wrong.length > 0 && (
        <>
          <div style={{ ...muted, marginTop: 16 }}>Wrong answers: Difficulty × Nature</div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 460, marginTop: 6 }}>
              <thead>
                <tr>
                  <th style={{ ...th, ...first }} />
                  {natureCols.map((n) => (
                    <th key={n} style={{ ...th, textAlign: 'center', whiteSpace: 'normal' }}>{n}</th>
                  ))}
                  <th style={{ ...th, textAlign: 'center' }}>Total</th>
                </tr>
              </thead>
              <tbody>
                {DIFFS.filter((d) => !diff || d === diff).map((d) => {
                  const row = wrong.filter((r) => r.difficulty === d);
                  return (
                    <tr key={d}>
                      <th style={{ ...td, ...first, fontWeight: 700 }}>{d}</th>
                      {natureCols.map((n) => {
                        const c = row.filter((r) => r.nature === n).length;
                        return (
                          <td key={n} style={{ ...td, textAlign: 'center', color: c ? RED : 'var(--text-muted)', fontWeight: c ? 700 : 400 }}>
                            {c || '·'}
                          </td>
                        );
                      })}
                      <td style={{ ...td, textAlign: 'center', fontWeight: 800 }}>{row.length}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
