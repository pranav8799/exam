import React, { useEffect, useState } from 'react';
import { BarChart, Bar, XAxis, Tooltip, ResponsiveContainer, Cell, LabelList } from 'recharts';
import { useBreakpoint } from '../../hooks/useBreakpoint';
import { guardedFetch } from '../../utils/apiGuard';

interface TrendTest {
  attempt_id: number;
  exam: string;
  date: string;
  answered: number;
  seconds_per_question: number | null;
  negative_marks: number;
  wrong: number;
  accuracy: number | null;
}

interface TrendData {
  tests: TrendTest[];
  summary: null | {
    tests: number;
    average_seconds_per_question: number;
    average_negative_marks: number;
    total_negative_marks: number;
    speed_change?: number;
    negative_marks_change?: number;
  };
}

// Older tests are drawn light, the newest one solid, so the eye lands on "where am I now".
const BAR_OLD = 'rgba(25, 158, 174, 0.35)';
const BAR_LATEST = 'var(--info-primary, #199eae)';
const GOOD = '#3A8B53';
const WARN = '#C2410C';
const longDate = (iso: string) => new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });

/** 42 → "42 sec", 1301 → "21 min 41 sec": raw seconds are hard to read once they pass a minute. */
export function formatDuration(totalSeconds: number): string {
  const s = Math.round(Math.abs(Number(totalSeconds) || 0));
  if (s < 60) return `${s} sec`;
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (h > 0) return `${h} hr ${m} min`;
  return sec ? `${m} min ${sec} sec` : `${m} min`;
}

/** Compact version for the label on top of a bar: "45s", "2m 10s", "1h 5m". */
function shortDuration(totalSeconds: number): string {
  const s = Math.round(Math.abs(Number(totalSeconds) || 0));
  if (s < 60) return `${s}s`;
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  return s % 60 ? `${m}m ${s % 60}s` : `${m}m`;
}

const round2 = (v: number) => Math.round((Number(v) || 0) * 100) / 100;

/** One plain sentence telling the student whether things are going the right way. */
function verdict(change: number | undefined, better: string, worse: string, same: string) {
  if (change === undefined) return { text: 'Take a few more tests to see whether this is improving.', color: 'var(--text-muted)' };
  if (change === 0) return { text: same, color: 'var(--text-muted)' };
  return change < 0 ? { text: `✅ ${better}`, color: GOOD } : { text: `⚠️ ${worse}`, color: WARN };
}

/** Speed (time per answered question) and marks lost to wrong answers, one bar per test. Pro only. */
export function SpeedNegativeTrends() {
  const { isMobile } = useBreakpoint();
  const [data, setData] = useState<TrendData | null>(null);

  useEffect(() => {
    const token = localStorage.getItem('access_token');
    guardedFetch('/api/v1/analytics/trends/speed-negative?limit=20', { headers: token ? { Authorization: `Bearer ${token}` } : {} })
      // A free-plan student gets 403; the page already shows the upgrade card, so this section stays hidden
      .then((r) => (r.ok ? r.json() : null))
      .then(setData)
      .catch(() => setData(null));
  }, []);

  if (!data || !data.summary || data.tests.length < 2) return null;
  // "Test 1, Test 2…" instead of dates: several tests on one day would otherwise share a label
  const points = data.tests.map((t, i) => ({
    ...t,
    label: `Test ${i + 1}`,
    negative_marks: round2(t.negative_marks),
  }));
  const lastIdx = points.length - 1;
  const showValues = points.length <= 10; // with more bars the numbers would overlap
  const s = data.summary;

  const speed = verdict(
    s.speed_change,
    `You are getting faster: ${formatDuration(s.speed_change ?? 0)} quicker per question than before.`,
    `You are getting slower: ${formatDuration(s.speed_change ?? 0)} more per question than before.`,
    'Your speed is the same as before.',
  );
  const negative = verdict(
    s.negative_marks_change,
    `You are losing fewer marks: ${Math.abs(round2(s.negative_marks_change ?? 0))} less per test than before.`,
    `You are losing more marks: ${Math.abs(round2(s.negative_marks_change ?? 0))} more per test than before. Skip questions you are unsure of.`,
    'You are losing about the same marks as before.',
  );

  const card: React.CSSProperties = {
    background: 'var(--bg-card)',
    border: '1px solid var(--border-default)',
    borderRadius: 'var(--radius)',
    padding: isMobile ? 14 : 18,
    minWidth: 0,
    display: 'flex',
    flexDirection: 'column',
  };

  const chart = (key: 'seconds_per_question' | 'negative_marks') => {
    const isTime = key === 'seconds_per_question';
    const fmt = (v: number) => (isTime ? shortDuration(v) : `${v}`);
    return (
      <div style={{ width: '100%', height: 190, marginTop: 'auto' }}>
        <ResponsiveContainer>
          <BarChart data={points} margin={{ top: 22, right: 4, left: 4, bottom: 0 }}>
            <XAxis dataKey="label" tick={{ fontSize: 11, fill: 'var(--text-muted)' }} axisLine={false} tickLine={false} interval={0} minTickGap={0} />
            <Tooltip
              cursor={{ fill: 'rgba(0,0,0,0.04)' }}
              contentStyle={{ borderRadius: 6, border: '1px solid var(--border-color)', fontSize: 12 }}
              labelFormatter={(_: any, payload: any) => {
                const p = payload?.[0]?.payload;
                return p ? `${p.label}: ${p.exam} (${longDate(p.date)})` : '';
              }}
              formatter={(v: any, _n: any, item: any) =>
                isTime
                  ? [formatDuration(v), 'Time per question']
                  : [`${v} marks (${item?.payload?.wrong ?? 0} wrong answers)`, 'Marks lost']
              }
            />
            <Bar dataKey={key} radius={[4, 4, 0, 0]} maxBarSize={44}>
              {points.map((_, i) => (
                <Cell key={i} fill={i === lastIdx ? BAR_LATEST : BAR_OLD} />
              ))}
              {showValues && (
                <LabelList dataKey={key} position="top" formatter={(v: any) => fmt(v)} style={{ fontSize: 11, fontWeight: 700, fill: 'var(--text-primary)' }} />
              )}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    );
  };

  const headline: React.CSSProperties = { fontWeight: 800, fontSize: 15, color: 'var(--text-primary)' };
  const message = (v: { text: string; color: string }): React.CSSProperties => ({ fontSize: 13, fontWeight: 700, color: v.color, margin: '6px 0 2px', lineHeight: 1.4 });
  const sub: React.CSSProperties = { fontSize: 12.5, color: 'var(--text-muted)', marginBottom: 6 };

  return (
    <section aria-label="Your speed and negative marks over time" style={{ margin: isMobile ? '16px 0' : '24px 0' }}>
      <h3 style={{ fontSize: isMobile ? 16 : 18, fontWeight: 800, margin: '0 0 4px', color: 'var(--text-primary)' }}>
        Your speed and negative marks
      </h3>
      <p style={{ margin: '0 0 12px', fontSize: 13, color: 'var(--text-muted)' }}>
        Each bar is one test. Oldest on the left, your latest test (darker bar) on the right. Shorter bars are better.
      </p>
      <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr', gap: 12 }}>
        <div style={card} data-testid="speed-trend">
          <div style={headline}>⏱️ How long you take per question</div>
          <div style={message(speed)}>{speed.text}</div>
          <div style={sub}>Your average: {formatDuration(s.average_seconds_per_question)} per question</div>
          {chart('seconds_per_question')}
        </div>
        <div style={card} data-testid="negative-trend">
          <div style={headline}>❌ Marks you lost to wrong answers</div>
          <div style={message(negative)}>{negative.text}</div>
          <div style={sub}>
            Your average: {round2(s.average_negative_marks)} marks lost per test ({round2(s.total_negative_marks)} in total)
          </div>
          {chart('negative_marks')}
        </div>
      </div>
    </section>
  );
}
