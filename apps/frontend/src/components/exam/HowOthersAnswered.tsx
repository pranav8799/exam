import React, { useEffect, useState } from 'react';
import { PieChart, Pie, Cell, ResponsiveContainer } from 'recharts';
import { Users } from 'lucide-react';
import { fetchQuestionAnswerDistribution, type QuestionAnswerDistribution } from '../../services/analyticsService';

/**
 * "How others answered" for one question, shown in a test once the student submits their answer:
 * the share of students picking each option (correct one green, the student's pick outlined blue)
 * and the share who got it right. Hidden when the data can't be loaded (e.g. a guest without a login).
 */

const GREEN = '#5ccf6e';
const RED = '#f2696a';
const GREY = '#d1d8e0';
const BLUE = '#1e88e5';
const BAR_AREA = 96;

const caps: React.CSSProperties = { fontSize: 12, fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', color: 'var(--text-muted)', margin: '0 0 4px' };
const note: React.CSSProperties = { fontSize: 12.5, color: 'var(--text-muted)', margin: '0 0 12px', lineHeight: 1.45 };

interface Props {
  questionId: string | number;
  /** The student's own pick, e.g. "B" */
  yourLabel?: string | null;
}

export function HowOthersAnswered({ questionId, yourLabel }: Props) {
  const [data, setData] = useState<QuestionAnswerDistribution | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const ctrl = new AbortController();
    setData(null);
    setFailed(false);
    fetchQuestionAnswerDistribution(questionId, ctrl.signal)
      .then(setData)
      .catch((e) => { if (e?.name !== 'AbortError') setFailed(true); });
    return () => ctrl.abort();
  }, [questionId]);

  if (failed) return null;

  const shell = (children: React.ReactNode) => (
    <section
      aria-label="How others answered this question"
      style={{ marginTop: 16, padding: '16px 18px', borderRadius: 'var(--radius)', border: '1px solid var(--border-color)', backgroundColor: 'var(--bg-card)' }}
    >
      {children}
    </section>
  );

  if (!data) {
    return shell(
      <div aria-busy style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--text-muted)' }}>
        <Users size={15} /> Loading how others answered…
      </div>,
    );
  }

  const label = (l: string) => l.replace(/[()\s.]/g, '').toUpperCase();
  const mine = yourLabel ? label(yourLabel) : null;
  const correctPct = data.correct_pct ?? 0;
  const maxPct = Math.max(...data.options.map((o) => o.pct), 1);
  const onlyYou = data.answered_count <= 1;

  return shell(
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '18px 36px', alignItems: 'flex-start' }}>
      <div style={{ flex: '1 1 260px', minWidth: 0 }}>
        <p style={caps}>How others answered</p>
        <p style={note}>Each bar shows the % of students who chose that option. Green bar = correct answer, blue outline = your choice.</p>
        <div
          role="img"
          aria-label={data.options.map((o) => `${o.label}: ${o.pct}%${o.is_correct ? ' (correct)' : ''}${label(o.label) === mine ? ' (your choice)' : ''}`).join(', ')}
          style={{ display: 'flex', alignItems: 'flex-end', gap: 16, height: BAR_AREA + 26 }}
        >
          {data.options.map((o) => (
            <div key={o.label} style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, flex: '0 1 60px' }}>
              <span style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{o.pct}%</span>
              <div
                title={`${o.count} student${o.count === 1 ? '' : 's'}`}
                style={{
                  width: '100%',
                  height: Math.max(6, (o.pct / maxPct) * BAR_AREA),
                  background: o.is_correct ? GREEN : GREY,
                  borderRadius: '8px 8px 0 0',
                  boxShadow: label(o.label) === mine ? `inset 0 0 0 3px ${BLUE}` : undefined,
                }}
              />
            </div>
          ))}
        </div>
        <div aria-hidden style={{ display: 'flex', gap: 16, marginTop: 8 }}>
          {data.options.map((o) => (
            <span key={o.label} style={{ flex: '0 1 60px', textAlign: 'center', fontSize: 13, color: 'var(--text-secondary)' }}>{o.label}</span>
          ))}
        </div>
        {onlyYou && (
          <p style={{ ...note, marginTop: 10, marginBottom: 0 }}>You&rsquo;re the first to answer this one; the split fills in as more students answer it.</p>
        )}
      </div>

      <div style={{ flex: '0 1 220px', minWidth: 0 }}>
        <p style={caps}>Community performance</p>
        <p style={note}>Out of everyone who attempted this question ({data.answered_count.toLocaleString()}).</p>
        <div style={{ position: 'relative', width: 124, height: 124, margin: '0 auto' }}>
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={[{ name: 'Right', value: correctPct }, { name: 'Wrong', value: 100 - correctPct }]}
                dataKey="value"
                innerRadius="68%"
                outerRadius="100%"
                startAngle={90}
                endAngle={-270}
                stroke="none"
                isAnimationActive={false}
              >
                <Cell fill={GREEN} />
                <Cell fill={RED} />
              </Pie>
            </PieChart>
          </ResponsiveContainer>
          <div style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', pointerEvents: 'none' }}>
            <span style={{ fontSize: 18, fontWeight: 800, color: 'var(--text-primary)', lineHeight: 1.1 }}>{correctPct}%</span>
            <span style={{ fontSize: 11.5, color: 'var(--text-muted)', textAlign: 'center', lineHeight: 1.3 }}>got it<br />right</span>
          </div>
        </div>
      </div>
    </div>,
  );
}
