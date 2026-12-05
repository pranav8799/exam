import React, { useEffect, useMemo, useState } from 'react';
import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip } from 'recharts';
import { fetchQuestionBankSubjects, type QuestionBankSubjects } from '../../services/analyticsService';

/* Dashboard card: question bank by subject (donut). */

const cardStyle: React.CSSProperties = {
  backgroundColor: 'var(--bg-card)',
  padding: '22px 24px',
  borderRadius: 'var(--radius)',
  border: '1px solid var(--border-color)',
  boxShadow: '0 1px 3px rgba(15, 23, 42, 0.04), 0 1px 2px rgba(15, 23, 42, 0.02)',
  minWidth: 0,
};
const titleStyle: React.CSSProperties = { fontSize: 16.5, fontWeight: 700, color: 'var(--text-primary)', margin: '0 0 4px 0' };
const subStyle: React.CSSProperties = { fontSize: 13, color: 'var(--text-muted)', margin: 0 };
const muted: React.CSSProperties = { fontSize: 13, color: 'var(--text-muted)', margin: 0 };

// Slice colours in the order of the design: blue, green, orange, purple, red, teal, brown, indigo
const SLICE_COLORS = ['#1976d2', '#388e3c', '#f57c00', '#7b1fa2', '#d32f2f', '#00838f', '#4e342e', '#283593'];
const MAX_SLICES = 8;

const pct1 = (n: number, total: number) => {
  if (!total) return '0';
  const v = Math.round((n * 1000) / total) / 10;
  return Number.isInteger(v) ? String(v) : v.toFixed(1);
};

function Skeleton({ height }: { height: number }) {
  return <div aria-hidden style={{ height, borderRadius: 'var(--radius)', background: 'var(--bg-subtle)', animation: 'pulse 1.5s infinite ease-in-out' }} />;
}

/* ─────────────── Question bank by subject ─────────────── */

export function QuestionBankDonutCard() {
  const [data, setData] = useState<QuestionBankSubjects | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    const ctrl = new AbortController();
    fetchQuestionBankSubjects(ctrl.signal)
      .then(setData)
      .catch((e) => { if (e?.name !== 'AbortError') setError(true); });
    return () => ctrl.abort();
  }, []);

  // Largest subjects get their own slice; the rest are grouped so the chart stays readable
  const slices = useMemo(() => {
    const subs = data?.subjects || [];
    const slice = (s: (typeof subs)[number]) => ({
      name: s.subject,
      value: s.count,
      detail: (s.members || []).map((m) => `${m.subject}: ${m.count.toLocaleString()}`).join('\n'),
    });
    if (subs.length <= MAX_SLICES) return subs.map(slice);
    const rest = subs.slice(MAX_SLICES - 1);
    return [
      ...subs.slice(0, MAX_SLICES - 1).map(slice),
      { name: `Other subjects (${rest.length})`, value: rest.reduce((a, s) => a + s.count, 0), detail: rest.map((s) => `${s.subject}: ${s.count}`).join('\n') },
    ];
  }, [data]);
  const total = data?.total || 0;

  return (
    <section style={cardStyle} aria-labelledby="qbank-h">
      <div style={{ marginBottom: 14 }}>
        <h3 id="qbank-h" style={titleStyle}>Question bank by subject</h3>
        <p style={subStyle}>Every published question you can practise, by subject.</p>
      </div>
      {error ? (
        <p style={muted}>Couldn&rsquo;t load the question counts. Refresh to try again.</p>
      ) : !data ? (
        <Skeleton height={220} />
      ) : total === 0 ? (
        <p style={muted}>No published questions yet.</p>
      ) : (
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '16px 28px' }}>
          <div style={{ position: 'relative', width: 200, height: 200, flex: '0 0 auto', margin: '0 auto' }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={slices} dataKey="value" nameKey="name" innerRadius="66%" outerRadius="100%" startAngle={90} endAngle={-270} stroke="none" isAnimationActive={false}>
                  {slices.map((s, i) => <Cell key={s.name} fill={SLICE_COLORS[i % SLICE_COLORS.length]} />)}
                </Pie>
                <Tooltip
                  formatter={(v: any, n: any) => [`${Number(v).toLocaleString()} (${pct1(Number(v), total)}%)`, n]}
                  contentStyle={{ backgroundColor: 'var(--bg-card)', borderColor: 'var(--border-color)', borderRadius: 6, fontSize: 12.5 }}
                />
              </PieChart>
            </ResponsiveContainer>
            <div style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', pointerEvents: 'none' }}>
              <span style={{ fontSize: 24, fontWeight: 800, color: 'var(--text-primary)', lineHeight: 1.1 }}>{total.toLocaleString()}</span>
              <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>Questions</span>
            </div>
          </div>
          <ul style={{ listStyle: 'none', margin: 0, padding: 0, flex: '1 1 220px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 9 }}>
            {slices.map((s, i) => (
              <li key={s.name} title={s.detail || undefined} style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 13.5, color: 'var(--text-secondary)' }}>
                <span aria-hidden style={{ width: 14, height: 14, borderRadius: 3, flexShrink: 0, background: SLICE_COLORS[i % SLICE_COLORS.length] }} />
                <span style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
                  {s.name} — {s.value.toLocaleString()} ({pct1(s.value, total)}%)
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
