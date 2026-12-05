import React, { useMemo, useState } from 'react';
import { TrendingUp, Award, Target, BarChart2, ShieldCheck, ChevronLeft, ChevronRight } from 'lucide-react';
import StudentMetricCard from './StudentMetricCard';
import type { MonthlyBenchmarkResponse } from '../../services/analyticsService';
import { formatEnum } from '../../utils/formatEnum';
import { useBreakpoint } from '../../hooks/useBreakpoint';

/* Performance-rank parts of the Leaderboard & Performance Rank page (formerly the Monthly Report page). */

const ITEMS_PER_PAGE = 4;

const SKELETON_CARD_STYLE: React.CSSProperties = {
  backgroundColor: 'var(--bg-card)',
  padding: 24,
  borderRadius: 'var(--radius)',
  border: '1px solid var(--border-color)',
  height: 136,
  animation: 'pulse 1.5s infinite ease-in-out',
};

const CARD_BASE_STYLE: React.CSSProperties = {
  backgroundColor: 'var(--bg-card)',
  borderRadius: 'var(--radius)',
  border: '1px solid var(--border-color)',
  boxShadow: '0 1px 3px rgba(15, 23, 42, 0.04)',
  display: 'flex',
  flexDirection: 'column',
  justifyContent: 'space-between',
  boxSizing: 'border-box',
  minWidth: 0,
};

const CARD_HEADER_STYLE: React.CSSProperties = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16, flexWrap: 'wrap', gap: 8 };
const CARD_TITLE_STYLE: React.CSSProperties = { fontSize: 15.5, fontWeight: 700, color: 'var(--text-primary)', margin: 0, display: 'flex', alignItems: 'center', gap: 8 };
const BADGE_STYLE: React.CSSProperties = { fontSize: 11, fontWeight: 700, padding: '3px 8px', borderRadius: 'var(--radius)' };
const CARD_FOOTER_STYLE: React.CSSProperties = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingTop: 14, borderTop: '1px solid var(--border-light)', marginTop: 16 };
const EMPTY_STATE_STYLE: React.CSSProperties = { textAlign: 'center', color: 'var(--text-muted)', fontSize: 13, padding: 30 };

const pageBtn = (disabled: boolean): React.CSSProperties => ({
  borderRadius: 'var(--radius)',
  border: '1px solid var(--border-color)',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  minWidth: 40,
  minHeight: 40,
  padding: '6px 10px',
  backgroundColor: disabled ? 'var(--bg-subtle)' : 'var(--bg-card)',
  color: disabled ? 'var(--text-muted)' : 'var(--text-primary)',
  cursor: disabled ? 'not-allowed' : 'pointer',
});

/** Projected AIR, overall percentile and exam readiness: three metric cards. */
export function RankMetricCards({ data, loading }: { data: MonthlyBenchmarkResponse | null; loading: boolean }) {
  const { isMobile, isTabletOrBelow } = useBreakpoint();
  const grid: React.CSSProperties = {
    display: 'grid',
    gridTemplateColumns: isMobile ? '1fr' : isTabletOrBelow ? 'repeat(2, 1fr)' : 'repeat(3, 1fr)',
    gap: isMobile ? 12 : 20,
  };

  if (loading) {
    return <div style={grid}>{[1, 2, 3].map((i) => <div key={i} style={SKELETON_CARD_STYLE} />)}</div>;
  }

  return (
    <div style={grid}>
      <StudentMetricCard
        title="PROJECTED ALL INDIA RANK"
        value={data?.predicted_rank ? `#${data.predicted_rank.toLocaleString()}` : '—'}
        supportingText={
          data?.predicted_rank ? (
            <span style={{ color: 'var(--success-green)', fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
              <TrendingUp size={14} /> Top {data.top_percentage}% · projected from UPSC cut-off trends
            </span>
          ) : (
            'Take a test to see your projected rank'
          )
        }
        icon={<Award size={18} />}
        accentColor="var(--primary-red)"
      />
      <StudentMetricCard
        title="OVERALL PERCENTILE"
        value={data?.overall_percentile != null ? `${data.overall_percentile} %ile` : '—'}
        supportingText={
          data?.percentile_delta != null ? (
            <span style={{ color: data.percentile_delta >= 0 ? 'var(--success-green)' : 'var(--warning-yellow)' }}>
              {data.percentile_delta >= 0 ? '↑ Up' : '↓ Down'} {Math.abs(data.percentile_delta)} %ile from last month ({data.previous_month_percentile} %ile)
            </span>
          ) : data?.overall_percentile != null ? (
            'Needs tests in both this month and last month to compare'
          ) : (
            'Take a test to see your percentile'
          )
        }
        icon={<BarChart2 size={18} />}
        accentColor="#3A8B53"
      />
      <StudentMetricCard
        title="EXAM READINESS INDEX"
        value={data?.readiness_index != null ? `${data.readiness_index} / 100` : '—'}
        supportingText={data?.readiness_status ?? ''}
        icon={<ShieldCheck size={18} />}
        accentColor="#F2B623"
      />
    </div>
  );
}

function usePaged<T>(items: T[] | undefined) {
  const [page, setPage] = useState(0);
  const totalPages = Math.max(1, Math.ceil((items?.length || 0) / ITEMS_PER_PAGE));
  const visible = useMemo(() => items?.slice(page * ITEMS_PER_PAGE, (page + 1) * ITEMS_PER_PAGE) || [], [items, page]);
  return { page, setPage, totalPages, visible };
}

function PagerFooter({ page, totalPages, setPage, label }: { page: number; totalPages: number; setPage: (fn: (p: number) => number) => void; label: string }) {
  return (
    <div style={CARD_FOOTER_STYLE}>
      <span style={{ fontSize: 12, color: 'var(--text-muted)', fontWeight: 500 }}>Page {page + 1} of {totalPages}</span>
      <div style={{ display: 'flex', gap: 6 }}>
        <button type="button" onClick={() => setPage((p) => Math.max(0, p - 1))} disabled={page === 0} style={pageBtn(page === 0)} aria-label={`Previous ${label} page`}>
          <ChevronLeft size={16} />
        </button>
        <button type="button" onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))} disabled={page >= totalPages - 1} style={pageBtn(page >= totalPages - 1)} aria-label={`Next ${label} page`}>
          <ChevronRight size={16} />
        </button>
      </div>
    </div>
  );
}

/** Monthly percentile growth and subject accuracy against the platform average, side by side. */
export function MonthlyProgressCards({ data }: { data: MonthlyBenchmarkResponse | null }) {
  const { isMobile, isTabletOrBelow } = useBreakpoint();
  const growth = usePaged(data?.monthly_growth_curve);
  const subjects = usePaged(data?.subject_benchmark);

  const card: React.CSSProperties = { ...CARD_BASE_STYLE, padding: isMobile ? '18px 14px' : 24, minHeight: isMobile ? 'auto' : 420 };

  return (
    <div style={{ display: 'grid', gridTemplateColumns: isTabletOrBelow ? '1fr' : 'repeat(2, 1fr)', gap: isMobile ? 16 : 24 }}>
      <div style={card}>
        <div>
          <div style={CARD_HEADER_STYLE}>
            <h3 style={CARD_TITLE_STYLE}><TrendingUp size={18} color="var(--primary-red)" /> Monthly Percentile Growth</h3>
            <span style={{ ...BADGE_STYLE, backgroundColor: 'var(--bg-subtle)', color: 'var(--primary-red)' }}>
              {data?.monthly_growth_curve?.length || 0} Months Tracked
            </span>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16, marginTop: 12 }}>
            {growth.visible.map((pt, idx) => (
              <div key={`growth_${pt.month}_${idx}`} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, fontWeight: 600 }}>
                  <span style={{ color: 'var(--text-primary)' }}>{pt.month}</span>
                  <span style={{ color: pt.percentile != null ? 'var(--primary-red)' : 'var(--text-muted)' }}>
                    {pt.percentile != null ? `${pt.percentile} %ile · ${pt.tests} test${pt.tests === 1 ? '' : 's'}` : 'No tests'}
                  </span>
                </div>
                <div style={{ height: 10, width: '100%', backgroundColor: 'var(--bg-subtle)', borderRadius: 'var(--radius)', overflow: 'hidden' }}>
                  <div style={{ height: '100%', width: `${Math.min(pt.percentile ?? 0, 100)}%`, background: 'linear-gradient(90deg, var(--primary-red) 0%, #3A8B53 100%)', borderRadius: 'var(--radius)', transition: 'width 0.6s ease' }} />
                </div>
              </div>
            ))}
            {growth.visible.length === 0 && <div style={EMPTY_STATE_STYLE}>No growth records yet.</div>}
          </div>
        </div>
        <PagerFooter page={growth.page} totalPages={growth.totalPages} setPage={growth.setPage} label="growth" />
      </div>

      <div style={card}>
        <div>
          <div style={CARD_HEADER_STYLE}>
            <h3 style={CARD_TITLE_STYLE}><Target size={18} color="#3A8B53" /> Subject Accuracy vs ExamPlanner Average</h3>
            <span style={{ ...BADGE_STYLE, backgroundColor: 'rgba(58, 139, 83, 0.1)', color: 'var(--success-green)' }}>
              {data?.subject_benchmark?.length || 0} Subjects
            </span>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 12 }}>
            {subjects.visible.map((sb, idx) => {
              const ahead = sb.national_avg_accuracy == null || sb.user_accuracy >= sb.national_avg_accuracy;
              return (
                <div key={`subject_${sb.subject}_${idx}`} style={{ padding: '8px 12px', borderRadius: 'var(--radius)', backgroundColor: 'var(--bg-subtle)', border: '1px solid var(--border-light)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 12.5, fontWeight: 700, marginBottom: 4, gap: 8 }}>
                    <span style={{ color: 'var(--text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{formatEnum(sb.subject)}</span>
                    <span style={{ color: ahead ? 'var(--success-green)' : 'var(--warning-yellow)', flexShrink: 0 }}>
                      {sb.user_accuracy}%{' '}
                      <span style={{ fontSize: 10.5, color: 'var(--text-muted)', fontWeight: 400 }}>
                        {sb.national_avg_accuracy != null ? `(Avg: ${sb.national_avg_accuracy}%)` : '(Avg: not enough data yet)'}
                      </span>
                    </span>
                  </div>
                  <div style={{ height: 5, width: '100%', backgroundColor: 'var(--border-color)', borderRadius: 'var(--radius)', overflow: 'hidden' }}>
                    <div style={{ height: '100%', width: `${sb.user_accuracy}%`, backgroundColor: ahead ? 'var(--success-green)' : 'var(--warning-yellow)', borderRadius: 'var(--radius)' }} />
                  </div>
                </div>
              );
            })}
            {subjects.visible.length === 0 && <div style={EMPTY_STATE_STYLE}>No subject benchmark data yet.</div>}
          </div>
        </div>
        <PagerFooter page={subjects.page} totalPages={subjects.totalPages} setPage={subjects.setPage} label="subject" />
      </div>
    </div>
  );
}
