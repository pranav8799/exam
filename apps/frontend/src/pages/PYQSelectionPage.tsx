import React, { useState, useEffect, useMemo } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { StudentLayout } from '../components/student/StudentLayout';
import {
  listExams,
  getAttemptStatusByExam,
  formatCanonicalExamTitle,
  fetchMasterSyllabus,
  fetchExamsByYear,
  startExamAttempt,
  listSubjectWiseAttempts,
  countDynamicQuestions,
  type AttemptHistoryItem,
  type DynamicTestFilters,
} from '../services/examService';
import { guardedFetch } from '../utils/apiGuard';
import { StatusBadge } from '../components/common/StatusBadge';
import { extractCanonicalExamName, sortExamLabels, defaultExamLabel } from '../utils/formatEnum';
import { fetchActiveExamTypes } from '../services/examTypeService';
import { formatTaxonomyParam } from '../utils/taxonomyParam';
import { SUPPORTED_LANGUAGES } from '../constants/languages';
import {
  PlayCircle, BarChart2, RotateCcw, BookOpen, Target,
  ChevronDown, ArrowRight, ArrowLeft, Search, Check, X,
  Calendar, Layers, TrendingUp, Clock, Zap, AlertTriangle, ChevronLeft, ChevronRight,
  Landmark, Shield, Briefcase, Building2, GraduationCap, FileText,
} from 'lucide-react';
import { Ico } from '../components/common/Icons';
import { MultiSelectDropdown } from '../components/common/MultiSelectDropdown';
import { useBreakpoint } from '../hooks/useBreakpoint';

const API_BASE_URL = '/api/v1';
type Screen = 'choice' | 'year' | 'subject' | 'analysis';

/** A topic and the years it was asked in, for "Most repeated topics". */
interface RepeatedTopic {
  subject: string;
  topic: string;
  questions: number;
  years: number[];
}

interface DisplayExam {
  id: number | string;
  code: string;
  year: number | string;
  /** Paper set, e.g. SET_A */
  paperSet: string;
  title: string;
  totalQuestions: number;
  duration: string;
  status: 'COMPLETED' | 'IN_PROGRESS' | 'NOT_STARTED';
  completedAttemptId?: number | string;
  inProgressAttemptId?: number | string;
  scoreText?: string;
}

/* ─── Shared data loaders ─────────────────────────────────────────── */
function usePublishedExams() {
  const [exams, setExams] = useState<DisplayExam[]>([]);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    (async () => {
      setLoading(true);
      try {
        const token = localStorage.getItem('access_token');
        const [liveExams, statusByExam] = await Promise.all([
          listExams('PUBLISHED', true, token || undefined),
          getAttemptStatusByExam(token || undefined),
          fetchActiveExamTypes().catch(() => []),
        ]);
        const published = liveExams.filter((e) => {
          if (!e.is_active || (e.status !== 'PUBLISHED' && e.status !== 'ExamStatus.PUBLISHED')) return false;
          // A mixed question bank is not a paper of one year; its questions come through practice instead
          if ((e as any).is_mixed_bank) return false;
          
          const nameToExtract = e.name || e.title || e.exam_name || e.code || '';
          const lowerName = nameToExtract.toLowerCase();
          
          // Ignore dynamic/simulation exams
          if (lowerName.includes('subject-wise') || lowerName.includes('simulation') || e.code?.startsWith('DYN_')) {
            return false;
          }
          
          return true;
        });
        setExams(
          published.map((e) => {
            const att = statusByExam[String(e.id)];
            let status: DisplayExam['status'] = 'NOT_STARTED';
            if (att?.in_progress_attempt_id) status = 'IN_PROGRESS';
            else if (att?.completed_attempt_id) status = 'COMPLETED';
            return {
              id: e.id, code: e.code, year: e.source_year || 2025, paperSet: (e.paper_set_code || 'SET_A').toUpperCase(),
              title: formatCanonicalExamTitle(e),
              totalQuestions: 100, duration: `${e.total_duration_minutes || 120} mins`,
              status,
              completedAttemptId: att?.completed_attempt_id,
              inProgressAttemptId: att?.in_progress_attempt_id,
              scoreText: att?.completed_attempt_id ? `${att.total_score} / ${att.max_possible_score}` : undefined,
            };
          }),
        );
      } catch (_) {}
      finally { setLoading(false); }
    })();
  }, []);
  return { exams, loading };
}

/* ─── Reusable panel header ─────────────────────────────────────────── */
function BackToModesButton({ onBack }: { onBack: () => void }) {
  return (
    <button
      onClick={onBack}
      style={{
        display: 'inline-flex', alignItems: 'center', gap: 6, marginBottom: 18,
        fontSize: 13.5, fontWeight: 600, color: 'var(--text-muted)', cursor: 'pointer',
        padding: '6px 12px', borderRadius: 10, border: '1px solid var(--border-default)',
        backgroundColor: 'var(--bg-subtle)', transition: 'all 0.15s ease',
      }}
      onMouseEnter={(e) => { (e.currentTarget as HTMLButtonElement).style.color = 'var(--accent-primary)'; (e.currentTarget as HTMLButtonElement).style.borderColor = 'var(--accent-primary)'; }}
      onMouseLeave={(e) => { (e.currentTarget as HTMLButtonElement).style.color = 'var(--text-muted)'; (e.currentTarget as HTMLButtonElement).style.borderColor = 'var(--border-default)'; }}
    >
      <ArrowLeft size={14} /> Change practice mode
    </button>
  );
}

function PanelHead({
  icon, iconBg, iconColor, title, desc, onBack,
}: {
  icon: React.ReactNode; iconBg: string; iconColor: string;
  title: string; desc: string; onBack: () => void;
}) {
  return (
    <>
      <BackToModesButton onBack={onBack} />
      <div style={{
        padding: '20px 24px', borderRadius: 'var(--radius)',
        border: '1px solid var(--border-default)', background: 'var(--bg-card)',
        marginBottom: 20, display: 'flex', alignItems: 'center', gap: 14,
      }}>
        <div style={{
          width: 46, height: 46, borderRadius: 'var(--radius)', flexShrink: 0,
          background: iconBg, color: iconColor,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
        }}>{icon}</div>
        <div>
          <h2 style={{ fontSize: 20, fontWeight: 800, margin: 0, letterSpacing: '-0.015em' }}>{title}</h2>
          <p style={{ fontSize: 13.5, color: 'var(--text-muted)', margin: '2px 0 0 0' }}>{desc}</p>
        </div>
      </div>
    </>
  );
}

/* ══════════════════════════════════════════════════════════════════════
   SCREEN 0 — Choice
══════════════════════════════════════════════════════════════════════ */
function ChoiceScreen({ onChoose }: { onChoose: (s: Screen) => void }) {
  const { isMobile } = useBreakpoint();
  return (
    <div style={{ maxWidth: 720, margin: '0 auto' }}>
      {/* Intro */}
      <div style={{ textAlign: 'center', marginBottom: 36 }}>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '4px 12px', backgroundColor: 'var(--accent-bg)', borderRadius: 999, marginBottom: 14, border: '1px solid var(--accent-border)' }}>
          <Target size={12} />
          <span style={{ fontSize: 11.5, fontWeight: 700, color: 'var(--accent-primary)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>PYQs Simulation</span>
        </div>
        <h1 style={{ fontSize: 28, fontWeight: 800, margin: '0 0 10px 0', letterSpacing: '-0.025em' }}>How do you want to practise?</h1>
        <p style={{ fontSize: 15, color: 'var(--text-muted)', margin: 0, maxWidth: '50ch', marginInline: 'auto', lineHeight: 1.6 }}>
          Pick a year to relive a full past paper, or build a set from any subject and topic. Both are timed like the real exam.
        </p>
      </div>

      {/* 2-column top cards + full-width bottom card */}
      <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr', gap: 16 }}>
        {/* Year-wise card */}
        <ChoiceCard
          kind="year"
          icon={<Calendar size={22} />}
          iconBg="#eef0ff" iconColor="#4f46e5"
          title="Year-wise"
          desc="Solve every question from one year's paper, in order, as it actually appeared."
          bullets={['Pick a year and exam', 'Full original paper, no filtering']}
          cta="Start year-wise"
          onClick={() => onChoose('year')}
        />
        {/* Subject-wise card */}
        <ChoiceCard
          kind="subj"
          icon={<Layers size={22} />}
          iconBg="#fdebec" iconColor="#c73338"
          title="Subject-wise"
          desc="Choose a subject and topic. Every matching question from every year is pulled in — no limit."
          bullets={['Subject, topic and subtopic filters', 'Optionally narrow by year']}
          cta="Start subject-wise"
          onClick={() => onChoose('subject')}
        />
        {/* Analysis card — full width */}
        <button
          onClick={() => onChoose('analysis')}
          style={{
            gridColumn: '1 / -1', background: 'var(--bg-card)',
            border: '1px solid var(--border-default)', borderRadius: 'var(--radius)',
            padding: '18px 22px', display: 'flex', alignItems: 'center', gap: 16,
            textAlign: 'left', cursor: 'pointer', transition: 'all 0.18s ease',
          }}
          onMouseEnter={(e) => {
            const b = e.currentTarget as HTMLButtonElement;
            b.style.borderColor = '#b9b4ff'; b.style.transform = 'translateY(-2px)';
            b.style.boxShadow = '0 14px 28px -16px rgba(79,70,229,.4)';
          }}
          onMouseLeave={(e) => {
            const b = e.currentTarget as HTMLButtonElement;
            b.style.borderColor = 'var(--border-default)'; b.style.transform = '';
            b.style.boxShadow = '';
          }}
        >
          <div style={{ width: 44, height: 44, borderRadius: 12, background: '#eafaf0', color: '#1b8a5b', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
            <TrendingUp size={20} />
          </div>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: 16, fontWeight: 800, marginBottom: 2 }}>PYQ frequency analysis</div>
            <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>How many past-year questions exist for each subject and topic in the bank.</div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13.5, fontWeight: 700, color: 'var(--accent-primary)', flexShrink: 0 }}>
            View analysis <ArrowRight size={15} />
          </div>
        </button>
      </div>
    </div>
  );
}

function ChoiceCard({
  kind, icon, iconBg, iconColor, title, desc, bullets, cta, onClick,
}: {
  kind: string; icon: React.ReactNode; iconBg: string; iconColor: string;
  title: string; desc: string; bullets: string[]; cta: string; onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      style={{
        background: 'var(--bg-card)', border: '1px solid var(--border-default)',
        borderRadius: 'var(--radius)', padding: '28px 24px', textAlign: 'left',
        display: 'flex', flexDirection: 'column', gap: 14, cursor: 'pointer',
        transition: 'all 0.18s ease',
      }}
      onMouseEnter={(e) => {
        const b = e.currentTarget as HTMLButtonElement;
        b.style.borderColor = '#b9b4ff'; b.style.transform = 'translateY(-2px)';
        b.style.boxShadow = '0 18px 34px -20px rgba(79,70,229,.5)';
      }}
      onMouseLeave={(e) => {
        const b = e.currentTarget as HTMLButtonElement;
        b.style.borderColor = 'var(--border-default)'; b.style.transform = '';
        b.style.boxShadow = '';
      }}
    >
      <div style={{ width: 44, height: 44, borderRadius: 12, background: iconBg, color: iconColor, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        {icon}
      </div>
      <div>
        <h2 style={{ fontSize: 20, fontWeight: 800, margin: '0 0 6px 0', letterSpacing: '-0.01em' }}>{title}</h2>
        <p style={{ fontSize: 14, color: 'var(--text-muted)', margin: 0, lineHeight: 1.5 }}>{desc}</p>
      </div>
      <ul style={{ listStyle: 'none', padding: 0, display: 'flex', flexDirection: 'column', gap: 7 }}>
        {bullets.map((b) => (
          <li key={b} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5, color: 'var(--text-secondary)' }}>
            <Check size={14} style={{ color: '#22a06b', flexShrink: 0 }} /> {b}
          </li>
        ))}
      </ul>
      <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13.5, fontWeight: 700, color: 'var(--accent-primary)' }}>
        {cta} <ArrowRight size={14} />
      </div>
    </button>
  );
}

/* ══════════════════════════════════════════════════════════════════════
   SCREEN 1 — Year-wise: pick an exam, then one of its papers
══════════════════════════════════════════════════════════════════════ */
interface ExamGroup {
  name: string;
  papers: DisplayExam[];
  years: number[];
  completed: number;
  inProgress: number;
}

/** White card with a faint red wash in the corner; only theme colours, so site themes still apply. */
const heroBackground = 'linear-gradient(135deg, rgba(var(--primary-red-rgb), 0.06) 0%, rgba(var(--primary-red-rgb), 0) 55%), var(--bg-card)';

/** An icon that hints at what kind of exam it is, so tiles don't just repeat the name. */
function examIcon(name: string) {
  const n = name.toUpperCase();
  if (n.includes('UPSC')) return Landmark;
  if (/CAPF|CDS|NDA|AFCAT/.test(n)) return Shield;
  if (/EPFO|SSC|IBPS|SBI|RBI|BANK/.test(n)) return Briefcase;
  if (n.includes('PSC')) return Building2;
  return GraduationCap;
}

function yearRange(years: number[]) {
  if (!years.length) return '—';
  const lo = Math.min(...years);
  const hi = Math.max(...years);
  return lo === hi ? String(lo) : `${lo} – ${hi}`;
}

/** Newest paper first; within a year, Set A before Set B. */
const byYearDesc = (a: DisplayExam, b: DisplayExam) =>
  Number(b.year) - Number(a.year) || a.paperSet.localeCompare(b.paperSet);

const matchesSearch = (e: DisplayExam, q: string) =>
  !q || e.title.toLowerCase().includes(q) || String(e.code || '').toLowerCase().includes(q) || String(e.year).includes(q);

const filterLabelStyle: React.CSSProperties = {
  display: 'block', fontSize: 10.5, fontWeight: 700, color: 'var(--text-muted)',
  textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 4,
};
const filterSelectStyle: React.CSSProperties = {
  width: '100%', height: 36, padding: '0 10px', borderRadius: 'var(--radius)',
  border: '1px solid var(--border-default)', backgroundColor: 'var(--bg-subtle)',
  color: 'var(--text-primary)', fontSize: 13, fontWeight: 600, outline: 'none',
};

function PaperSearch({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder: string }) {
  return (
    <div style={{ position: 'relative' }}>
      <Search size={13} color="var(--text-muted)" style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)' }} />
      <input
        type="search"
        aria-label="Search papers"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        style={{ width: '100%', height: 36, padding: '0 10px 0 30px', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)', backgroundColor: 'var(--bg-subtle)', color: 'var(--text-primary)', fontSize: 13, outline: 'none', boxSizing: 'border-box' }}
      />
    </div>
  );
}

/* ─── Header used on both year-wise steps ─── */
function HeroStat({ label, value, highlight }: { label: string; value: React.ReactNode; highlight?: boolean }) {
  return (
    <div style={{ padding: '10px 14px', borderRadius: 12, background: 'var(--bg-subtle)', border: '1px solid var(--border-default)', minWidth: 0 }}>
      <div style={{ fontSize: 10.5, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em' }}>{label}</div>
      <div style={{ fontSize: 17, fontWeight: 800, color: highlight ? 'var(--primary-red)' : 'var(--text-primary)', marginTop: 3, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{value}</div>
    </div>
  );
}

function YearHero({
  icon, eyebrow, title, desc, stats, action,
}: {
  icon: React.ReactNode; eyebrow: React.ReactNode; title: string; desc: string;
  stats: React.ReactNode; action?: React.ReactNode;
}) {
  return (
    <div style={{ position: 'relative', overflow: 'hidden', marginBottom: 18, padding: '22px 24px', borderRadius: 'var(--radius)', background: heroBackground, border: '1px solid var(--border-default)', boxShadow: '0 2px 8px rgba(15,23,42,.05)' }}>
      <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: 3, background: 'var(--primary-red)' }} />
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', minHeight: 32 }}>
        <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>{eyebrow}</div>
        {action}
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 14, marginTop: 12 }}>
        <div style={{ width: 52, height: 52, borderRadius: 14, flexShrink: 0, background: 'var(--primary-red)', boxShadow: '0 10px 20px -10px rgba(var(--primary-red-rgb), 0.7)', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#fff' }}>
          {icon}
        </div>
        <div style={{ minWidth: 0 }}>
          <h2 style={{ fontSize: 24, fontWeight: 800, margin: 0, letterSpacing: '-0.02em', color: 'var(--text-primary)' }}>{title}</h2>
          <p style={{ fontSize: 13.5, color: 'var(--text-muted)', margin: '3px 0 0 0', lineHeight: 1.5 }}>{desc}</p>
        </div>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 10, marginTop: 18 }}>
        {stats}
      </div>
    </div>
  );
}

function AllExamsButton({ onClick }: { onClick: () => void }) {
  const [hover, setHover] = useState(false);
  return (
    <button
      type="button"
      onClick={onClick}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      onFocus={() => setHover(true)}
      onBlur={() => setHover(false)}
      style={{
        display: 'inline-flex', alignItems: 'center', gap: 7, height: 34, padding: '0 14px',
        borderRadius: 999, fontSize: 13, fontWeight: 700, cursor: 'pointer',
        color: hover ? '#fff' : 'var(--text-secondary)',
        background: hover ? 'var(--primary-red)' : 'var(--bg-card)',
        border: `1px solid ${hover ? 'var(--primary-red)' : 'var(--border-default)'}`,
        boxShadow: hover ? '0 8px 16px -8px rgba(var(--primary-red-rgb), 0.7)' : '0 1px 2px rgba(15,23,42,.05)',
        transition: 'all 0.18s ease',
      }}
    >
      <ArrowLeft size={14} style={{ transform: hover ? 'translateX(-3px)' : 'none', transition: 'transform 0.18s ease' }} />
      All exams
    </button>
  );
}

function CrumbLink({ onClick, children }: { onClick: () => void; children: React.ReactNode }) {
  const [hover, setHover] = useState(false);
  return (
    <button
      type="button"
      onClick={onClick}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{ background: 'none', border: 'none', padding: 0, font: 'inherit', cursor: 'pointer', color: hover ? 'var(--primary-red)' : 'var(--text-muted)', textDecoration: hover ? 'underline' : 'none', textUnderlineOffset: 3, transition: 'color 0.15s ease' }}
    >
      {children}
    </button>
  );
}

function YearWiseScreen({ onBack }: { onBack: () => void }) {
  const { exams: examsList, loading: isExamsLoading } = usePublishedExams();
  const [selectedExam, setSelectedExam] = useState<string | null>(null);
  const [yearFilter, setYearFilter] = useState('all');
  const [setFilter, setSetFilter] = useState('all');
  const [searchQuery, setSearchQuery] = useState('');
  const q = searchQuery.trim().toLowerCase();

  // One group per exam, each holding its papers newest first
  const examGroups = useMemo<ExamGroup[]>(() => {
    const byName = new Map<string, DisplayExam[]>();
    examsList.forEach((e) => {
      const name = extractCanonicalExamName(e.title) || e.title;
      if (!byName.has(name)) byName.set(name, []);
      byName.get(name)!.push(e);
    });
    return sortExamLabels(Array.from(byName.keys())).map((name) => {
      const papers = [...(byName.get(name) || [])].sort(byYearDesc);
      return {
        name,
        papers,
        years: Array.from(new Set(papers.map((p) => Number(p.year)))).sort((a, b) => b - a),
        completed: papers.filter((p) => p.completedAttemptId).length,
        inProgress: papers.filter((p) => p.inProgressAttemptId).length,
      };
    });
  }, [examsList]);

  const activeIndex = examGroups.findIndex((g) => g.name === selectedExam);
  const activeGroup = activeIndex >= 0 ? examGroups[activeIndex] : null;
  const activeSets = useMemo(() => Array.from(new Set(activeGroup?.papers.map((p) => p.paperSet) || [])).sort(), [activeGroup]);
  const allYears = useMemo(() => Array.from(new Set(examsList.map((e) => Number(e.year)))), [examsList]);

  const visiblePapers = useMemo(() => {
    if (activeGroup) {
      return activeGroup.papers.filter((e) =>
        (yearFilter === 'all' || String(e.year) === yearFilter)
        && (setFilter === 'all' || e.paperSet === setFilter)
        && matchesSearch(e, q));
    }
    // No exam picked: searching looks across every paper
    return q ? examsList.filter((e) => matchesSearch(e, q)).sort(byYearDesc) : [];
  }, [activeGroup, examsList, yearFilter, setFilter, q]);

  const resetFilters = () => { setYearFilter('all'); setSetFilter('all'); setSearchQuery(''); };
  const openExam = (name: string) => { setSelectedExam(name); resetFilters(); };
  const closeExam = () => { setSelectedExam(null); resetFilters(); };

  const emptyBox = (title: string, desc: string, action?: React.ReactNode) => (
    <div style={{ padding: 48, textAlign: 'center', backgroundColor: 'var(--bg-card)', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)' }}>
      <h3 style={{ fontSize: 16, fontWeight: 700, margin: '0 0 6px 0' }}>{title}</h3>
      <p style={{ fontSize: 14, color: 'var(--text-muted)', margin: 0 }}>{desc}</p>
      {action}
    </div>
  );

  const paperGrid = (papers: DisplayExam[]) => (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(290px, 1fr))', gap: 18 }}>
      {papers.map((exam) => <PaperCard key={exam.id} exam={exam} />)}
    </div>
  );

  const crumbSep = <ChevronRight size={13} color="var(--text-muted)" />;

  return (
    <>
      <BackToModesButton onBack={onBack} />

      {isExamsLoading ? (
        <div style={{ padding: 48, textAlign: 'center', color: 'var(--text-muted)' }}>
          <div className="spinner" style={{ marginBottom: 12 }} />
          Fetching exam archive and attempt status...
        </div>
      ) : examsList.length === 0 ? (
        <div style={{ padding: 56, textAlign: 'center', backgroundColor: 'var(--bg-card)', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)' }}>
          <h3 style={{ fontSize: 18, fontWeight: 700, margin: '12px 0 6px 0' }}>No Approved PYQ Papers Available Yet</h3>
          <p style={{ fontSize: 14, color: 'var(--text-muted)', margin: 0 }}>Papers appear here once published by an administrator.</p>
        </div>
      ) : activeGroup ? (
        /* ── Step 2: one exam's papers ── */
        <>
          {(() => {
            const Icon = examIcon(activeGroup.name);
            return (
              <YearHero
                icon={<Icon size={24} />}
                eyebrow={<>
                  <CrumbLink onClick={closeExam}>Year-wise Analysis</CrumbLink>
                  {crumbSep}
                  <span style={{ color: 'var(--primary-red)', fontWeight: 700 }}>{activeGroup.name}</span>
                </>}
                title={activeGroup.name}
                desc="Pick a paper below. Every question from that paper is included, in its original order."
                action={<AllExamsButton onClick={closeExam} />}
                stats={<>
                  <HeroStat label="Papers" value={activeGroup.papers.length} />
                  <HeroStat label="Years covered" value={yearRange(activeGroup.years)} />
                  <HeroStat label="Completed" value={`${activeGroup.completed} / ${activeGroup.papers.length}`} />
                  <HeroStat label="In progress" value={activeGroup.inProgress} highlight={activeGroup.inProgress > 0} />
                </>}
              />
            );
          })()}

          {/* Filter bar */}
          <div style={{ marginBottom: 18, padding: '12px 16px', backgroundColor: 'var(--bg-card)', border: '1px solid var(--border-default)', borderRadius: 'var(--radius)', display: 'flex', flexWrap: 'wrap', alignItems: 'flex-end', gap: '10px 14px' }}>
            <div style={{ width: 160 }}>
              <label htmlFor="pyq-year-filter" style={filterLabelStyle}>Year</label>
              <select id="pyq-year-filter" value={yearFilter} onChange={(e) => setYearFilter(e.target.value)} style={filterSelectStyle}>
                <option value="all">All years</option>
                {activeGroup.years.map((y) => <option key={y} value={String(y)}>{y}</option>)}
              </select>
            </div>
            {activeSets.length > 1 && (
              <div style={{ width: 140 }}>
                <label htmlFor="pyq-set-filter" style={filterLabelStyle}>Paper set</label>
                <select id="pyq-set-filter" value={setFilter} onChange={(e) => setSetFilter(e.target.value)} style={filterSelectStyle}>
                  <option value="all">All sets</option>
                  {activeSets.map((s) => <option key={s} value={s}>{s.replace('SET_', 'Set ')}</option>)}
                </select>
              </div>
            )}
            <div style={{ flex: 1, minWidth: 200 }}>
              <span style={filterLabelStyle}>Search</span>
              <PaperSearch value={searchQuery} onChange={setSearchQuery} placeholder={`Search ${activeGroup.name} papers...`} />
            </div>
          </div>

          {visiblePapers.length === 0
            ? emptyBox('No papers match your filters', 'Try a different year or clear your search.', (
              <button type="button" onClick={resetFilters} style={{ marginTop: 14, padding: '8px 14px', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)', backgroundColor: 'var(--bg-subtle)', color: 'var(--text-primary)', fontSize: 13, fontWeight: 600, cursor: 'pointer' }}>
                Clear filters
              </button>
            ))
            : paperGrid(visiblePapers)}
        </>
      ) : (
        /* ── Step 1: choose an exam ── */
        <>
          <YearHero
            icon={<Calendar size={24} />}
            eyebrow={<span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '3px 10px', borderRadius: 999, background: 'var(--accent-bg)', border: '1px solid var(--accent-border)', color: 'var(--primary-red)', fontSize: 11, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.05em' }}><BookOpen size={12} /> Authentic PYQ archive</span>}
            title="Year-wise Analysis"
            desc="Choose an exam to see its past papers, or search across all of them."
            stats={<>
              <HeroStat label="Exams" value={examGroups.length} />
              <HeroStat label="Papers" value={examsList.length} />
              <HeroStat label="Years covered" value={yearRange(allYears)} />
              <HeroStat label="Completed" value={`${examsList.filter((e) => e.completedAttemptId).length} / ${examsList.length}`} />
            </>}
          />

          <div style={{ marginBottom: 18, padding: '12px 16px', backgroundColor: 'var(--bg-card)', border: '1px solid var(--border-default)', borderRadius: 'var(--radius)' }}>
            <span style={filterLabelStyle}>Search</span>
            <PaperSearch value={searchQuery} onChange={setSearchQuery} placeholder="Search papers by exam or year, e.g. UPSC 2013" />
          </div>

          {q ? (
            <>
              <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-muted)', marginBottom: 12 }}>
                {visiblePapers.length} {visiblePapers.length === 1 ? 'paper matches' : 'papers match'} “{searchQuery.trim()}”
              </div>
              {visiblePapers.length === 0
                ? emptyBox('No papers match your search', 'Try an exam name or a year, or clear the search to browse by exam.')
                : paperGrid(visiblePapers)}
            </>
          ) : (
            <>
              <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--text-secondary)', margin: '4px 0 12px' }}>Choose an exam</div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 16 }}>
                {examGroups.map((g) => (
                  <ExamTile key={g.name} group={g} onOpen={() => openExam(g.name)} />
                ))}
              </div>
            </>
          )}
        </>
      )}
    </>
  );
}

/** Rectangular exam card in the red and white theme: icon, name, years, paper count. */
function ExamTile({ group, onOpen }: { group: ExamGroup; onOpen: () => void }) {
  const [hover, setHover] = useState(false);
  const Icon = examIcon(group.name);
  const total = group.papers.length;
  return (
    <button
      type="button"
      onClick={onOpen}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      onFocus={() => setHover(true)}
      onBlur={() => setHover(false)}
      aria-label={`${group.name}: ${total} ${total === 1 ? 'paper' : 'papers'}, ${yearRange(group.years)}`}
      style={{
        position: 'relative', overflow: 'hidden', padding: 0, textAlign: 'left', cursor: 'pointer',
        background: 'var(--bg-card)', borderRadius: 'var(--radius)',
        border: `1px solid ${hover ? 'var(--primary-red)' : 'var(--border-default)'}`,
        boxShadow: hover ? '0 14px 28px -18px rgba(var(--primary-red-rgb), 0.55)' : '0 1px 3px rgba(15,23,42,0.05)',
        transform: hover ? 'translateY(-3px)' : 'none', transition: 'all 0.2s ease',
        display: 'flex', flexDirection: 'column',
      }}
    >
      {/* Red line that sweeps in on hover, same as the paper cards */}
      <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: 3, background: 'var(--primary-red)', transform: hover ? 'scaleX(1)' : 'scaleX(0)', transformOrigin: 'left center', transition: 'transform 250ms cubic-bezier(0.16,1,0.3,1)' }} />

      <div style={{ padding: '18px 18px 16px', display: 'flex', alignItems: 'center', gap: 14 }}>
        <div style={{
          width: 46, height: 46, borderRadius: 12, flexShrink: 0,
          background: hover ? 'var(--primary-red)' : 'var(--accent-bg)',
          border: `1px solid ${hover ? 'var(--primary-red)' : 'var(--accent-border)'}`,
          color: hover ? '#fff' : 'var(--primary-red)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', transition: 'all 0.2s ease',
        }}>
          <Icon size={21} />
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontSize: 17, fontWeight: 800, color: 'var(--text-primary)', letterSpacing: '-0.01em', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{group.name}</div>
          <div style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text-muted)', marginTop: 2 }}>{yearRange(group.years)}</div>
        </div>
        <ChevronRight size={18} color={hover ? 'var(--primary-red)' : 'var(--text-muted)'} style={{ flexShrink: 0, transform: hover ? 'translateX(2px)' : 'none', transition: 'all 0.2s ease' }} />
      </div>

      <div style={{ margin: '0 18px', height: 1, background: 'var(--border-default)' }} />

      <div style={{ padding: '12px 18px 14px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 13.5, fontWeight: 700, color: 'var(--text-secondary)' }}>
          <FileText size={14} color="var(--text-muted)" /> {total} {total === 1 ? 'paper' : 'papers'}
        </span>
        {group.inProgress > 0 && (
          <span style={{ fontSize: 11.5, fontWeight: 700, color: 'var(--primary-red)', background: 'var(--accent-bg)', border: '1px solid var(--accent-border)', borderRadius: 999, padding: '2px 9px', whiteSpace: 'nowrap' }}>
            {group.inProgress} in progress
          </span>
        )}
      </div>
    </button>
  );
}

function PaperCard({ exam }: { exam: DisplayExam }) {
  const [isHov, setIsHov] = useState(false);
  const hasCompleted = Boolean(exam.completedAttemptId);
  const hasInProgress = Boolean(exam.inProgressAttemptId);
  return (
    <div
      onMouseEnter={() => setIsHov(true)}
      onMouseLeave={() => setIsHov(false)}
      style={{
        backgroundColor: 'var(--bg-card)', borderRadius: 'var(--radius)', position: 'relative', overflow: 'hidden',
        padding: '20px 22px', display: 'flex', flexDirection: 'column', gap: 14,
        border: `1px solid ${isHov ? 'var(--primary-red)' : hasCompleted ? '#A7F3D0' : 'var(--border-color)'}`,
        boxShadow: isHov ? '0 8px 20px -4px rgba(15,23,42,0.10)' : '0 1px 3px rgba(15,23,42,0.04)',
        transition: 'all 200ms cubic-bezier(0.16,1,0.3,1)', transform: isHov ? 'translateY(-3px)' : 'translateY(0)',
      }}
    >
      <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: 3, backgroundColor: 'var(--primary-red)', transform: isHov ? 'scaleX(1)' : 'scaleX(0)', transformOrigin: 'left center', transition: 'transform 250ms cubic-bezier(0.16,1,0.3,1)' }} />
      <div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
          {hasInProgress
            ? <StatusBadge status="in-progress" label="In Progress" size="sm" />
            : hasCompleted
              ? <StatusBadge status="completed" label="Completed" size="sm" />
              : <StatusBadge status="pyq" label={`${exam.year} Paper`} size="sm" />}
          <Ico.Book size={18} />
        </div>
        <h3 style={{ fontSize: 16.5, fontWeight: 700, color: 'var(--text-primary)', margin: '0 0 7px 0', lineHeight: 1.35 }}>{exam.title}</h3>
        <div style={{ display: 'flex', gap: 12, fontSize: 13, color: 'var(--text-muted)', fontWeight: 500 }}>
          <span>{exam.totalQuestions} Qs</span><span>•</span><span>{exam.duration}</span>
        </div>
        {hasCompleted && exam.scoreText && (
          <div style={{ marginTop: 10, padding: '7px 11px', borderRadius: 10, backgroundColor: 'rgba(16,185,129,0.08)', border: '1px solid rgba(16,185,129,0.2)', fontSize: 12.5, color: '#3A8B53', fontWeight: 700, display: 'flex', justifyContent: 'space-between' }}>
            <span>Report Ready</span><span>Score: {exam.scoreText}</span>
          </div>
        )}
      </div>
      <div style={{ paddingTop: 12, borderTop: '1px solid var(--border-default)', display: 'flex', gap: 8 }}>
        {hasInProgress ? (
          <>
            <Link to={`/exam/${exam.id}?type=PYQ`} style={{ flex: 1, padding: '8px 12px', borderRadius: 'var(--radius)', backgroundColor: '#F2B623', color: '#000', fontWeight: 700, fontSize: 13, textDecoration: 'none', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 5 }}><PlayCircle size={13} /> Resume</Link>
            {hasCompleted && <Link to={`/analytics?attemptId=${exam.completedAttemptId}`} style={{ padding: '8px 12px', borderRadius: 'var(--radius)', backgroundColor: 'var(--primary-red)', color: '#fff', fontWeight: 700, fontSize: 13, textDecoration: 'none', display: 'flex', alignItems: 'center', gap: 4 }}><BarChart2 size={13} /> Report</Link>}
            <Link to={`/exam/${exam.id}?forceNew=true&type=PYQ`} style={{ padding: '8px 12px', borderRadius: 'var(--radius)', backgroundColor: 'var(--bg-subtle)', color: 'var(--text-primary)', fontWeight: 600, fontSize: 13, textDecoration: 'none', display: 'flex', alignItems: 'center', gap: 4, border: '1px solid var(--border-default)' }}><RotateCcw size={13} /></Link>
          </>
        ) : hasCompleted ? (
          <>
            <Link to={`/analytics?attemptId=${exam.completedAttemptId}`} style={{ flex: 1, padding: '8px 12px', borderRadius: 'var(--radius)', backgroundColor: 'var(--primary-red)', color: '#fff', fontWeight: 700, fontSize: 13, textDecoration: 'none', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 5 }}><BarChart2 size={13} /> View Report</Link>
            <Link to={`/exam/${exam.id}?forceNew=true&type=PYQ`} style={{ padding: '8px 12px', borderRadius: 'var(--radius)', backgroundColor: 'var(--bg-subtle)', color: 'var(--text-primary)', fontWeight: 600, fontSize: 13, textDecoration: 'none', display: 'flex', alignItems: 'center', gap: 4, border: '1px solid var(--border-default)' }}><RotateCcw size={13} /> Retake</Link>
          </>
        ) : (
          <Link to={`/exam/${exam.id}?type=PYQ`} style={{ flex: 1, padding: '8px 12px', borderRadius: 'var(--radius)', backgroundColor: 'var(--accent-primary)', color: '#fff', fontWeight: 700, fontSize: 13, textDecoration: 'none', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 5 }}>
            Start Paper <ArrowRight size={13} />
          </Link>
        )}
      </div>
    </div>
  );
}

/* ══════════════════════════════════════════════════════════════════════
   Past Subject-wise Tests — paginated table, newest first
   ══════════════════════════════════════════════════════════════════════ */
const PAST_TESTS_PAGE_SIZE = 10;
const COMPLETED_STATUSES = new Set(['COMPLETED', 'SUBMITTED', 'AUTO_SUBMITTED', 'EVALUATED']);

function formatAttemptDate(iso?: string | null) {
  if (!iso) return '—';
  const d = new Date(iso);
  return `${d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}, ${d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}`;
}

function PastSubjectWiseTests() {
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState<AttemptHistoryItem[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    listSubjectWiseAttempts(page, PAST_TESTS_PAGE_SIZE)
      .then((res) => {
        if (cancelled) return;
        setRows(res.items);
        setTotal(res.total);
        setTotalPages(res.totalPages);
      })
      .catch(() => { if (!cancelled) setError('Could not load your past tests.'); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [page]);

  // Nothing to show until the student has taken a subject-wise test
  if (!loading && !error && total === 0) return null;

  const th: React.CSSProperties = { textAlign: 'left', padding: '11px 14px', fontSize: 11.5, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.04em', borderBottom: '1px solid var(--border-default)', whiteSpace: 'nowrap', backgroundColor: 'var(--bg-subtle)' };
  const td: React.CSSProperties = { padding: '12px 14px', fontSize: 13.5, color: 'var(--text-primary)', borderBottom: '1px solid var(--border-default)', verticalAlign: 'middle' };
  const actionBtn = (primary: string, fg = '#fff'): React.CSSProperties => ({ height: 30, padding: '0 12px', borderRadius: 8, backgroundColor: primary, color: fg, fontWeight: 700, fontSize: 12.5, textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 5, whiteSpace: 'nowrap', border: primary === 'var(--bg-subtle)' ? '1px solid var(--border-default)' : 'none' });
  const pageBtn = (disabled: boolean): React.CSSProperties => ({ height: 32, padding: '0 12px', borderRadius: 8, border: '1px solid var(--border-default)', backgroundColor: disabled ? 'var(--bg-subtle)' : 'var(--bg-card)', color: disabled ? 'var(--text-muted)' : 'var(--text-primary)', fontWeight: 600, fontSize: 12.5, cursor: disabled ? 'not-allowed' : 'pointer', display: 'inline-flex', alignItems: 'center', gap: 4, opacity: disabled ? 0.6 : 1 });
  const first = total === 0 ? 0 : (page - 1) * PAST_TESTS_PAGE_SIZE + 1;
  const last = Math.min(page * PAST_TESTS_PAGE_SIZE, total);

  return (
    <div style={{ marginTop: 40 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 14 }}>
        <RotateCcw size={20} color="var(--accent-primary)" />
        <h3 style={{ fontSize: 18, fontWeight: 800, margin: 0 }}>Past Subject-wise Tests</h3>
        {total > 0 && <span style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text-muted)' }}>{total} total</span>}
      </div>

      <div style={{ backgroundColor: 'var(--bg-card)', border: '1px solid var(--border-default)', borderRadius: 'var(--radius)', overflow: 'hidden' }}>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 760 }}>
            <thead>
              <tr>
                <th style={th}>Test</th>
                <th style={th}>Status</th>
                <th style={{ ...th, textAlign: 'right' }}>Questions</th>
                <th style={{ ...th, textAlign: 'right' }}>Score</th>
                <th style={th}>Started</th>
                <th style={{ ...th, textAlign: 'right' }}>Actions</th>
              </tr>
            </thead>
            <tbody style={{ opacity: loading ? 0.5 : 1, transition: 'opacity 0.15s ease' }}>
              {error ? (
                <tr><td colSpan={6} style={{ ...td, textAlign: 'center', color: 'var(--text-muted)' }}>{error}</td></tr>
              ) : loading && rows.length === 0 ? (
                <tr><td colSpan={6} style={{ ...td, textAlign: 'center', color: 'var(--text-muted)' }}>Loading...</td></tr>
              ) : rows.map((attempt) => {
                // Named at creation from the chosen subject and exams, e.g. "Polity · UPSC CSE"
                const title = attempt.exam_name || 'Subject-wise Test';
                const examRef = attempt.exam_code || attempt.exam_id;
                const isDone = COMPLETED_STATUSES.has(attempt.status);
                const inProgress = attempt.status === 'IN_PROGRESS';
                const minutes = Math.round((attempt.max_duration_seconds || 0) / 60);
                return (
                  <tr key={attempt.attempt_id}>
                    <td style={{ ...td, fontWeight: 700, maxWidth: 320 }}>
                      <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={title}>{title}</div>
                      {minutes > 0 && <div style={{ fontSize: 12, fontWeight: 500, color: 'var(--text-muted)', marginTop: 2 }}>{minutes} min</div>}
                    </td>
                    <td style={td}>
                      {inProgress
                        ? <StatusBadge status="in-progress" label="In Progress" size="sm" />
                        : isDone
                          ? <StatusBadge status="completed" label="Completed" size="sm" />
                          : <StatusBadge status="incomplete" label="Abandoned" size="sm" />}
                    </td>
                    <td style={{ ...td, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>{attempt.total_questions}</td>
                    <td style={{ ...td, textAlign: 'right', fontWeight: 700, fontVariantNumeric: 'tabular-nums' }}>
                      {isDone ? `${attempt.total_score} / ${attempt.max_possible_score}` : <span style={{ color: 'var(--text-muted)', fontWeight: 500 }}>—</span>}
                    </td>
                    <td style={{ ...td, whiteSpace: 'nowrap', color: 'var(--text-secondary)' }}>{formatAttemptDate(attempt.started_at)}</td>
                    <td style={{ ...td, textAlign: 'right' }}>
                      <div style={{ display: 'inline-flex', gap: 6 }}>
                        {inProgress && <Link to={`/exam/${examRef}?type=PYQ`} style={actionBtn('#F2B623', '#000')}><PlayCircle size={13} /> Resume</Link>}
                        {isDone && <Link to={`/analytics?attemptId=${attempt.attempt_id}`} style={actionBtn('var(--primary-red)')}><BarChart2 size={13} /> Report</Link>}
                        <Link to={`/exam/${examRef}?forceNew=true&type=PYQ`} style={actionBtn('var(--bg-subtle)', 'var(--text-primary)')}><RotateCcw size={13} /> Retake</Link>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {totalPages > 1 && (
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, padding: '12px 14px', fontSize: 12.5, color: 'var(--text-muted)' }}>
            <span>Showing <strong>{first}–{last}</strong> of <strong>{total}</strong></span>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <button type="button" disabled={page <= 1 || loading} onClick={() => setPage((p) => Math.max(1, p - 1))} style={pageBtn(page <= 1 || loading)}><ChevronLeft size={14} /> Previous</button>
              <span style={{ fontWeight: 700, color: 'var(--text-primary)', padding: '0 4px' }}>Page {page} of {totalPages}</span>
              <button type="button" disabled={page >= totalPages || loading} onClick={() => setPage((p) => Math.min(totalPages, p + 1))} style={pageBtn(page >= totalPages || loading)}>Next <ChevronRight size={14} /></button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

/* ══════════════════════════════════════════════════════════════════════
   SCREEN 2 — Subject-wise form
══════════════════════════════════════════════════════════════════════ */
/** Toggles one value of a multi-select whose ['all'] means everything. */
function toggleMulti(cur: string[], v: string): string[] {
  if (v === 'all') return ['all'];
  const next = cur.filter((x) => x !== 'all');
  const updated = next.includes(v) ? next.filter((x) => x !== v) : [...next, v];
  return updated.length ? updated : ['all'];
}

/** Keeps only picks still offered; falls back to ['all'] when none remain. Same array when nothing changes. */
function keepOffered(cur: string[], offered: string[]): string[] {
  if (cur.includes('all')) return cur;
  const kept = cur.filter((x) => offered.includes(x));
  if (kept.length === cur.length) return cur;
  return kept.length ? kept : ['all'];
}

/** The API value for a multi-select: undefined for "all", names joined by ';;' otherwise. */
function joinPicked(cur: string[]): string | undefined {
  const picked = cur.filter((x) => x !== 'all');
  return picked.length ? picked.join(';;') : undefined;
}

function SubjectWiseScreen({ onBack }: { onBack: () => void }) {
  const { isMobile } = useBreakpoint();
  const navigate = useNavigate();
  const [masterSyllabus, setMasterSyllabus] = useState<any>(null);
  const [availableExams, setAvailableExams] = useState<string[]>([]);
  const [availableYears, setAvailableYears] = useState<number[]>([]);
  const [examToYears, setExamToYears] = useState<Record<string, number[]>>({});
  const [loading, setLoading] = useState(true);

  // Form state
  const [selExams, setSelExams] = useState<string[]>(['all']);
  const [selYears, setSelYears] = useState<string[]>(['all']);
  const [selSubjects, setSelSubjects] = useState<string[]>(['all']);
  const [selTopics, setSelTopics] = useState<string[]>(['all']);
  const [selSubtopics, setSelSubtopics] = useState<string[]>(['all']);
  const [selDifficulty, setSelDifficulty] = useState<string[]>(['all']);
  const [selSets, setSelSets] = useState<string[]>(['all']);
  const [availableSets, setAvailableSets] = useState<string[]>([]);
  // The test's language, fixed once it starts; English unless the student picks another
  const [testLanguage, setTestLanguage] = useState('en');
  const [qSize, setQSize] = useState('all');
  const [customCount, setCustomCount] = useState('');
  
  const [isStarting, setIsStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);

  // A warning about the previous filters no longer applies once they change
  useEffect(() => { setStartError(null); }, [selExams, selYears, selSubjects, selTopics, selSubtopics, selDifficulty, selSets, qSize, customCount]);

  const dynamicFilters = useMemo<DynamicTestFilters>(() => {
    const exs = selExams.filter((x) => x !== 'all');
    const yrs = selYears.filter((x) => x !== 'all');
    return {
      dynamic_exams: exs.length ? exs.join(',') : undefined,
      dynamic_years: yrs.length ? yrs.join(',') : undefined,
      // Several syllabus names go joined by ';;' (names themselves can contain commas)
      dynamic_subject: joinPicked(selSubjects),
      dynamic_topic: joinPicked(selTopics),
      dynamic_subtopic: joinPicked(selSubtopics),
      dynamic_difficulty: selDifficulty.includes('all') ? undefined : selDifficulty.join(','),
      dynamic_sets: selSets.includes('all') ? undefined : selSets.join(','),
    };
  }, [selExams, selYears, selSubjects, selTopics, selSubtopics, selDifficulty, selSets]);

  // Questions the current filters match (null while counting or when the count failed)
  const [matchCount, setMatchCount] = useState<number | null>(null);
  useEffect(() => {
    let cancelled = false;
    setMatchCount(null);
    const timer = setTimeout(() => {
      countDynamicQuestions(dynamicFilters)
        .then((n) => { if (!cancelled) setMatchCount(n); })
        .catch(() => {});
    }, 250);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [dynamicFilters]);

  useEffect(() => {
    (async () => {
      setLoading(true);
      try {
        const [yearsData, publishedExams, syllabus] = await Promise.all([
          fetchExamsByYear().catch(() => null),
          listExams('PUBLISHED').catch(() => []),
          fetchMasterSyllabus().catch(() => null),
          fetchActiveExamTypes().catch(() => []),
        ]);
        if (syllabus) setMasterSyllabus(syllabus);
        if (yearsData?.years) setAvailableYears([...yearsData.years].sort((a: number, b: number) => b - a));
        
        const names: string[] = [];
        const mapping: Record<string, Set<number>> = {};
        const sets = new Set<string>();
        
        if (Array.isArray(publishedExams)) {
          publishedExams.forEach((e: any) => {
            if (!e.code?.startsWith('DYN_') && !e.is_mixed_bank && e.paper_set_code) sets.add(String(e.paper_set_code).toUpperCase());
            const nameToExtract = e.name || e.title || e.exam_name || e.code || '';
            const lowerName = nameToExtract.toLowerCase();
            
            // Ignore dynamic/simulation exams
            if (lowerName.includes('subject-wise') || lowerName.includes('simulation') || e.code?.startsWith('DYN_')) {
              return;
            }
            
            const c = extractCanonicalExamName(nameToExtract);
            if (c) {
              names.push(c);
              const year = e.is_mixed_bank ? null : e.source_year || e.year; // a bank's year is a placeholder
              if (year) {
                if (!mapping[c]) mapping[c] = new Set();
                mapping[c].add(Number(year));
              }
            }
          });
        }
        
        const finalMapping: Record<string, number[]> = {};
        for (const ex in mapping) {
          finalMapping[ex] = Array.from(mapping[ex]).sort((a, b) => b - a);
        }
        setExamToYears(finalMapping);
        setAvailableSets(Array.from(sets).sort());
        
        const distinct = sortExamLabels(names);
        setAvailableExams(distinct.length > 0 ? distinct : [defaultExamLabel()]);

      } catch (_) {}
      finally { setLoading(false); }
    })();
  }, []);

  const subjectsList = useMemo<string[]>(() => Object.keys(masterSyllabus?.hierarchy || {}), [masterSyllabus]);
  const pickedSubjects = useMemo(() => selSubjects.filter((x) => x !== 'all'), [selSubjects]);
  const pickedTopics = useMemo(() => selTopics.filter((x) => x !== 'all'), [selTopics]);
  // Topics of the picked subjects (every subject's when none is picked)
  const topicsList = useMemo<string[]>(() => {
    const h = masterSyllabus?.hierarchy || {};
    const subs = pickedSubjects.length ? pickedSubjects : Object.keys(h);
    const set = new Set<string>();
    subs.forEach((subj) => Object.keys(h[subj] || {}).forEach((t) => set.add(t)));
    return Array.from(set).sort();
  }, [pickedSubjects, masterSyllabus]);
  // Subtopics of the picked topics, within the picked subjects (widest available when nothing is picked)
  const subtopicsList = useMemo<string[]>(() => {
    const h = masterSyllabus?.hierarchy || {};
    const subs = pickedSubjects.length ? pickedSubjects : Object.keys(h);
    const set = new Set<string>();
    subs.forEach((subj) => {
      const topicsMap = h[subj] || {};
      const tops = pickedTopics.length ? pickedTopics : Object.keys(topicsMap);
      tops.forEach((t) => (topicsMap[t] || []).forEach((st: string) => { if (!st.startsWith('All')) set.add(st); }));
    });
    return Array.from(set).sort();
  }, [pickedSubjects, pickedTopics, masterSyllabus]);

  // A narrower subject or topic choice drops picks that are no longer on offer
  useEffect(() => {
    setSelTopics((cur) => keepOffered(cur, topicsList));
  }, [topicsList]);
  useEffect(() => {
    setSelSubtopics((cur) => keepOffered(cur, subtopicsList));
  }, [subtopicsList]);

  const toggleSubject = (v: string) => setSelSubjects((cur) => toggleMulti(cur, v));
  const toggleTopic = (v: string) => setSelTopics((cur) => toggleMulti(cur, v));
  const toggleSubtopic = (v: string) => setSelSubtopics((cur) => toggleMulti(cur, v));

  const toggleExam = (v: string) => {
    if (v === 'all') { setSelExams(['all']); return; }
    const next = selExams.filter((x) => x !== 'all');
    const updated = next.includes(v) ? next.filter((x) => x !== v) : [...next, v];
    setSelExams(updated.length ? updated : ['all']);
  };
  const toggleYear = (v: string) => {
    if (v === 'all') { setSelYears(['all']); return; }
    const next = selYears.filter((x) => x !== 'all');
    const updated = next.includes(v) ? next.filter((x) => x !== v) : [...next, v];
    setSelYears(updated.length ? updated : ['all']);
  };

  // Years offered: every year, or only those the selected exams have papers for
  const yearsToShow = useMemo<number[]>(() => {
    if (selExams.includes('all')) return availableYears;
    const yearsSet = new Set<number>();
    selExams.forEach((ex) => { (examToYears[ex] || []).forEach((yr) => yearsSet.add(yr)); });
    return Array.from(yearsSet).sort((a, b) => b - a);
  }, [selExams, availableYears, examToYears]);

  const toggleDifficulty = (v: string) => {
    if (v === 'all') { setSelDifficulty(['all']); return; }
    const next = selDifficulty.filter((x) => x !== 'all');
    const updated = next.includes(v) ? next.filter((x) => x !== v) : [...next, v];
    setSelDifficulty(updated.length ? updated : ['all']);
  };
  const toggleSet = (v: string) => {
    if (v === 'all') { setSelSets(['all']); return; }
    const next = selSets.filter((x) => x !== 'all');
    const updated = next.includes(v) ? next.filter((x) => x !== v) : [...next, v];
    setSelSets(updated.length ? updated : ['all']);
  };

  // A test never has more questions than the filters match
  const requestedCount = qSize === 'all' ? matchCount : (qSize === 'custom' ? Number(customCount) || 0 : Number(qSize));
  const testCount = requestedCount !== null && matchCount !== null ? Math.min(requestedCount, matchCount) : requestedCount;

  const estTime = (() => {
    if (!testCount) return '—';
    const n = testCount;
    const m = Math.round((n * 72) / 60);
    return `${m} min`;
  })();

  const handleStart = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isStarting) return;
    setIsStarting(true);
    setStartError(null);
    
    try {
      // "All available" takes every matching question, not the API's default of 100
      const qLimit = qSize === 'all' ? matchCount : (qSize === 'custom' && customCount ? Number(customCount) : Number(qSize));

      const payload: any = {
        exam_id: 'dynamic',
        force_new: true,
        language: testLanguage,
        dynamic_limit: qLimit || 100,
        ...dynamicFilters,
      };

      const res = await startExamAttempt(payload);
      // The exam engine route takes an exam id/code and resumes its in-progress attempt
      navigate(`/exam/${res.exam_id}?type=PYQ`);
    } catch (err) {
      console.error(err);
      const noMatch = err instanceof Error && err.message.startsWith('NO_QUESTIONS_MATCH');
      setStartError(noMatch
        ? 'No questions match these filters yet. Try a different topic, exam or year.'
        : 'Could not start the test. Please try again.');
      setIsStarting(false);
    }
  };

  const selStyle = {
    appearance: 'none' as const, width: '100%', height: 40, padding: '0 32px 0 12px',
    border: '1px solid var(--border-default)', borderRadius: 'var(--radius)',
    background: 'var(--bg-subtle)', fontWeight: 600, fontSize: 13.5,
    color: 'var(--text-primary)', outline: 'none',
  };
  const selChevron = <ChevronDown size={15} color="var(--text-muted)" style={{ position: 'absolute', right: 12, top: '50%', transform: 'translateY(-50%)', pointerEvents: 'none' }} />;
  const labelStyle: React.CSSProperties = { display: 'block', fontSize: 13, fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 6 };
  // Every field gets the same medium width; fields wrap onto the next line instead of stretching
  const fieldGrid: React.CSSProperties = {
    display: 'grid', gap: '14px 16px', alignItems: 'start',
    gridTemplateColumns: isMobile ? '1fr' : 'repeat(auto-fill, minmax(210px, 260px))',
  };
  const sectionHead = (step: number, title: string, hint: string) => (
    <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10, marginBottom: 12 }}>
      <span aria-hidden style={{ width: 22, height: 22, borderRadius: 999, flexShrink: 0, marginTop: 1, background: 'var(--bg-subtle)', border: '1px solid var(--border-default)', fontSize: 12, fontWeight: 700, color: 'var(--text-secondary)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>{step}</span>
      <div>
        <div style={{ fontSize: 14, fontWeight: 700, color: 'var(--text-primary)' }}>{title}</div>
        <div style={{ fontSize: 12.5, color: 'var(--text-muted)', marginTop: 2 }}>{hint}</div>
      </div>
    </div>
  );

  return (
    <>
      <PanelHead
        icon={<Layers size={22} />} iconBg="#fdebec" iconColor="#c73338"
        title="Subject-wise simulation"
        desc="Choose a subject and topic. Every matching question is included, from any year."
        onBack={onBack}
      />

      {/* No overflow clipping here, so the dropdown lists can open past the card's edge */}
      <div style={{ backgroundColor: 'var(--bg-card)', border: '1px solid var(--border-default)', borderRadius: 'var(--radius)', boxShadow: '0 2px 8px rgba(15,23,42,.06)' }}>
        {/* Dark header */}
        <div style={{ padding: '16px 20px', borderRadius: 'calc(var(--radius) - 1px) calc(var(--radius) - 1px) 0 0', background: 'radial-gradient(120% 90% at 100% 0,rgba(217,36,58,.3) 0,transparent 60%),linear-gradient(120deg,#141c31 0%,#241c4a 65%,#33193c 100%)', color: '#fff', display: 'flex', alignItems: 'center', gap: 12 }}>
          <div style={{ width: 40, height: 40, borderRadius: 12, background: 'linear-gradient(135deg,#6d5ef0,#4f46e5)', color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', boxShadow: '0 10px 20px -8px rgba(79,70,229,.9)' }}><Zap size={18} fill="#fff" color="#fff" /></div>
          <div>
            <div style={{ fontSize: 16, fontWeight: 800, letterSpacing: '-0.015em' }}>Build your test set</div>
            <div style={{ fontSize: 12, color: '#b9c3e2', marginTop: 2 }}>Filter questions by exam, subject, topic and year</div>
          </div>
        </div>

        <form onSubmit={handleStart} style={{ padding: '22px 24px 22px', display: 'flex', flexDirection: 'column', gap: 20 }}>
          {loading ? (
            <div style={{ padding: 24, textAlign: 'center', color: 'var(--text-muted)' }}><div className="spinner" style={{ marginBottom: 8 }} />Loading...</div>
          ) : (
            <>
              {/* 1. What to practise */}
              <section>
                {sectionHead(1, 'What to practise', 'Pick the exams and the part of the syllabus. Questions come from every exam you pick.')}
                <div style={fieldGrid}>
                  <div>
                    <span style={labelStyle}>Exams</span>
                    <MultiSelectDropdown
                      ariaLabel="Exams"
                      allLabel="All exams"
                      value={selExams}
                      options={availableExams.map((ex) => ({ value: ex, label: ex }))}
                      onToggle={toggleExam}
                    />
                  </div>
                  <div>
                    <span style={labelStyle}>Subject</span>
                    <MultiSelectDropdown
                      ariaLabel="Subject"
                      allLabel="All subjects"
                      value={selSubjects}
                      options={subjectsList.map((v) => ({ value: v, label: v }))}
                      onToggle={toggleSubject}
                      searchable
                      searchPlaceholder="Search subject..."
                    />
                  </div>
                  <div>
                    <span style={labelStyle}>Topic</span>
                    <MultiSelectDropdown
                      ariaLabel="Topic"
                      allLabel="All topics"
                      value={selTopics}
                      options={topicsList.map((v) => ({ value: v, label: v }))}
                      onToggle={toggleTopic}
                      searchable
                      searchPlaceholder="Search topic..."
                    />
                  </div>
                  <div>
                    <span style={labelStyle}>Subtopic</span>
                    <MultiSelectDropdown
                      ariaLabel="Subtopic"
                      allLabel="All subtopics"
                      value={selSubtopics}
                      options={subtopicsList.map((v) => ({ value: v, label: v }))}
                      onToggle={toggleSubtopic}
                      searchable
                      searchPlaceholder="Search subtopic..."
                    />
                  </div>
                </div>
              </section>

              <div style={{ height: 1, background: 'var(--border-default)' }} />

              {/* 2. Optional filters */}
              <section>
                {sectionHead(2, 'Narrow it down', 'Optional. Leave these on "All" to include everything.')}
                <div style={fieldGrid}>
                  <div>
                    <span style={labelStyle}>Years</span>
                    <MultiSelectDropdown
                      ariaLabel="Years"
                      allLabel="All years"
                      value={selYears}
                      options={yearsToShow.map((yr) => ({ value: String(yr), label: String(yr) }))}
                      onToggle={toggleYear}
                      searchable
                      searchPlaceholder="Search year..."
                    />
                  </div>
                  <div>
                    <span style={labelStyle}>Difficulty</span>
                    <MultiSelectDropdown
                      ariaLabel="Difficulty"
                      allLabel="All levels"
                      value={selDifficulty}
                      options={[{ value: 'EASY', label: 'Easy' }, { value: 'MEDIUM', label: 'Medium' }, { value: 'HARD', label: 'Hard' }]}
                      onToggle={toggleDifficulty}
                    />
                  </div>
                  {/* Paper set only matters when papers come in more than one set */}
                  {availableSets.length > 1 && (
                    <div>
                      <span style={labelStyle}>Paper set</span>
                      <MultiSelectDropdown
                        ariaLabel="Paper set"
                        allLabel="All sets"
                        value={selSets}
                        options={availableSets.map((code) => ({ value: code, label: code.replace('SET_', 'Set ') }))}
                        onToggle={toggleSet}
                      />
                    </div>
                  )}
                </div>
              </section>

              <div style={{ height: 1, background: 'var(--border-default)' }} />

              {/* 3. Test setup */}
              <section>
                {sectionHead(3, 'Test setup', 'All questions are shown in the chosen language until you submit.')}
                <div style={fieldGrid}>
                  <div>
                    <label htmlFor="pyq-test-language" style={labelStyle}>Language</label>
                    <div style={{ position: 'relative' }}>
                      <select id="pyq-test-language" value={testLanguage} onChange={(e) => setTestLanguage(e.target.value)} style={selStyle}>
                        {SUPPORTED_LANGUAGES.map((lang) => <option key={lang.code} value={lang.code}>{lang.nativeName}</option>)}
                      </select>
                      {selChevron}
                    </div>
                  </div>
                  <div>
                    <label htmlFor="pyq-question-count" style={labelStyle}>Number of questions</label>
                    <div style={{ position: 'relative' }}>
                      <select id="pyq-question-count" value={qSize} onChange={(e) => setQSize(e.target.value)} style={selStyle}>
                        {['all', '10', '20', '30', '50', 'custom'].map((v) => (
                          <option key={v} value={v}>
                            {v === 'all' ? `All available${matchCount !== null ? ` (${matchCount})` : ''}` : v === 'custom' ? 'Custom' : v}
                          </option>
                        ))}
                      </select>
                      {selChevron}
                    </div>
                  </div>
                  {qSize === 'custom' && (
                    <div>
                      <label htmlFor="pyq-custom-count" style={labelStyle}>How many?</label>
                      <input id="pyq-custom-count" type="number" value={customCount} onChange={(e) => setCustomCount(e.target.value)} placeholder="e.g. 75" min={1} autoFocus style={{ ...selStyle, appearance: 'auto', padding: '0 12px', boxSizing: 'border-box' }} />
                    </div>
                  )}
                </div>
                <div style={{ fontSize: 12.5, color: matchCount === 0 ? 'var(--warning-primary)' : 'var(--text-muted)', marginTop: 10 }}>
                  {matchCount === 0
                    ? 'No questions match these filters yet. Try a different topic, exam or year.'
                    : qSize === 'all'
                      ? (matchCount !== null ? `Test will include all ${matchCount} matching questions` : 'Test will include all matching questions')
                      : matchCount !== null && requestedCount !== null && requestedCount > matchCount
                        ? `Only ${matchCount} questions match these filters, so the test will include ${matchCount}`
                        : `Test will include ${qSize === 'custom' ? customCount || '—' : qSize} questions`}
                </div>
              </section>

              {/* Timebox */}
              <div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '14px 16px', backgroundColor: 'var(--bg-subtle)', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)' }}>
                <div style={{ width: 38, height: 38, borderRadius: 10, backgroundColor: 'var(--bg-card)', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, border: '1px solid var(--border-default)' }}>
                  <Clock size={16} color="var(--text-muted)" />
                </div>
                <div>
                  <div style={{ fontWeight: 700, fontSize: 14 }}>{estTime === '—' ? 'Time will be calculated from question count' : `Estimated time: ${estTime}`}</div>
                  <div style={{ fontSize: 12.5, color: 'var(--text-muted)', marginTop: 2 }}>One overall timer for the whole set, worked out from the question count</div>
                </div>
              </div>

              {startError && (
                <div role="alert" style={{ display: 'flex', alignItems: 'flex-start', gap: 10, padding: '12px 14px', borderRadius: 'var(--radius)', backgroundColor: 'var(--warning-bg)', border: '1px solid var(--warning-primary)', color: 'var(--text-primary)', fontSize: 13.5, fontWeight: 600, lineHeight: 1.45 }}>
                  <AlertTriangle size={17} color="var(--warning-primary)" style={{ flexShrink: 0, marginTop: 1 }} />
                  <span>{startError}</span>
                </div>
              )}

              {/* Footer */}
              <div style={{ display: 'flex', gap: 10, paddingTop: 4, borderTop: '1px solid var(--border-default)' }}>
                <button type="button" onClick={onBack} style={{ height: 50, padding: '0 20px', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)', backgroundColor: 'var(--bg-subtle)', color: 'var(--text-secondary)', fontWeight: 600, fontSize: 14, cursor: 'pointer' }}>Cancel</button>
                <button type="submit" disabled={isStarting} style={{ flex: 1, height: 50, borderRadius: 'var(--radius)', background: 'linear-gradient(90deg,#5236d9 0%,#d9243a 100%)', color: '#fff', fontWeight: 800, fontSize: 15.5, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8, cursor: isStarting ? 'not-allowed' : 'pointer', border: 'none', boxShadow: '0 14px 26px -12px rgba(217,36,58,.75)', letterSpacing: '-0.01em', opacity: isStarting ? 0.7 : 1 }}>
                  {isStarting ? 'Preparing test...' : 'Start test'} <ArrowRight size={16} />
                </button>
              </div>
            </>
          )}
        </form>
      </div>

      <PastSubjectWiseTests />
    </>
  );
}

/* ══════════════════════════════════════════════════════════════════════
   SCREEN 3 — Frequency Analysis
══════════════════════════════════════════════════════════════════════ */
function AnalysisScreen({ onBack }: { onBack: () => void }) {
  const { isMobile } = useBreakpoint();
  const navigate = useNavigate();
  const [freqExamFilter, setFreqExamFilter] = useState('all');
  const [freqYearFilter, setFreqYearFilter] = useState('all');
  const [freqData, setFreqData] = useState<{ name: string; count: number }[]>([]);
  const [freqTopicData, setFreqTopicData] = useState<Record<string, { topic: string; count: number }[]>>({});
  const [yearwiseTableData, setYearwiseTableData] = useState<any>(null);
  const [repeatedTopics, setRepeatedTopics] = useState<RepeatedTopic[]>([]);
  const [freqLoading, setFreqLoading] = useState(true);
  const [expandedSubject, setExpandedSubject] = useState<string | null>(null);
  const [availableExams, setAvailableExams] = useState<{ val: string; label: string }[]>([]);
  const [availableYears, setAvailableYears] = useState<number[]>([]);
  const [summary, setSummary] = useState('Showing: all exams, all years');

  const [allExamsData, setAllExamsData] = useState<any[]>([]);

  useEffect(() => {
    (async () => {
      try {
        const [publishedExams] = await Promise.all([
          listExams('PUBLISHED').catch(() => []),
          fetchActiveExamTypes().catch(() => []),
        ]);
        setAllExamsData(publishedExams);
        const names: { val: string; label: string }[] = [];
        (publishedExams as any[]).forEach((e: any) => {
          const c = extractCanonicalExamName(e.name || e.title || e.exam_name || e.code);
          if (c) {
            const val = c.toLowerCase().includes('upsc') ? 'upsc' : c.toLowerCase().split(' ')[0];
            names.push({ val, label: c });
          }
        });
        const distinct = Array.from(new Map(names.map((n) => [n.val, n])).values());
        setAvailableExams(distinct);
      } catch (_) {}
    })();
  }, []);

  useEffect(() => {
    if (allExamsData.length === 0) return;
    const years = new Set<number>();
    allExamsData.forEach(e => {
       const c = extractCanonicalExamName(e.name || e.title || e.exam_name || e.code);
       if (c) {
          const val = c.toLowerCase().includes('upsc') ? 'upsc' : c.toLowerCase().split(' ')[0];
          if (freqExamFilter === 'all' || freqExamFilter === val) {
             const y = e.is_mixed_bank ? NaN : Number(e.source_year || e.year);
             if (y && !isNaN(y)) years.add(y);
          }
       }
    });
    const sortedYears = Array.from(years).sort((a,b) => b-a);
    setAvailableYears(sortedYears);
    if (freqYearFilter !== 'all' && !sortedYears.includes(Number(freqYearFilter))) {
       setFreqYearFilter('all');
    }
  }, [allExamsData, freqExamFilter]);

  useEffect(() => {
    (async () => {
      setFreqLoading(true);
      try {
        const params = new URLSearchParams({ limit: '100', language: 'en', include_solutions: 'false' });
        if (freqExamFilter !== 'all') params.set('exam_name', freqExamFilter);
        if (freqYearFilter !== 'all') params.set('exam_year', freqYearFilter);
        const firstRes = await guardedFetch(`${API_BASE_URL}/questions?${params}`);
        const firstData = await firstRes.json();
        let items: any[] = firstData?.items || [];
        
        const totalPages = firstData?.pages || 1;
        if (totalPages > 1) {
           const maxPages = Math.min(totalPages, 50);
           const promises = [];
           for (let p = 2; p <= maxPages; p++) {
              const pParams = new URLSearchParams(params);
              pParams.set('page', String(p));
              promises.push(guardedFetch(`${API_BASE_URL}/questions?${pParams}`).then(r => r.json()).catch(() => ({items: []})));
           }
           const results = await Promise.all(promises);
           results.forEach(res => {
              if (res?.items) items = items.concat(res.items);
           });
        }

        const subjCount: Record<string, number> = {};
        const subjTopicCount: Record<string, Record<string, number>> = {};
        const subjYearCount: Record<string, Record<number, number>> = {};
        const allYearsSet = new Set<number>();
        const topicStats = new Map<string, RepeatedTopic>();

        items.forEach((q: any) => {
          const h = q.hierarchy?.[0] || {};
          const subj = h.subject_name || 'Uncategorized';
          const topic = h.topic_name || 'General';
          const year = q.source_year;
          subjCount[subj] = (subjCount[subj] || 0) + 1;
          if (!subjTopicCount[subj]) subjTopicCount[subj] = {};
          subjTopicCount[subj][topic] = (subjTopicCount[subj][topic] || 0) + 1;
          if (year) {
            allYearsSet.add(year);
            if (!subjYearCount[subj]) subjYearCount[subj] = {};
            subjYearCount[subj][year] = (subjYearCount[subj][year] || 0) + 1;
          }
          if (subj !== 'Uncategorized' && topic !== 'General') {
            const k = `${subj}|${topic}`;
            const ts: RepeatedTopic = topicStats.get(k) || { subject: subj, topic, questions: 0, years: [] };
            ts.questions += 1;
            if (year && !ts.years.includes(year)) ts.years.push(year);
            topicStats.set(k, ts);
          }
        });

        // Same order as the exam practice pages: asked in the most years, then most questions
        setRepeatedTopics(
          [...topicStats.values()]
            .map((ts) => ({ ...ts, years: [...ts.years].sort((a, b) => a - b) }))
            .sort((a, b) => b.years.length - a.years.length || b.questions - a.questions || a.topic.localeCompare(b.topic))
            .slice(0, 10),
        );

        const sorted = Object.entries(subjCount).sort((a, b) => b[1] - a[1]).map(([name, count]) => ({ name, count }));
        setFreqData(sorted);
        const topicBD: Record<string, { topic: string; count: number }[]> = {};
        Object.entries(subjTopicCount).forEach(([s, tm]) => {
          topicBD[s] = Object.entries(tm).sort((a, b) => b[1] - a[1]).map(([topic, count]) => ({ topic, count }));
        });
        setFreqTopicData(topicBD);

        const sortedYears = [...allYearsSet].sort((a, b) => b - a);
        const tableSubjects = sorted.map((s) => s.name);
        const table: any = { subjects: tableSubjects, years: sortedYears, cells: {}, rowTotals: {}, colTotals: {} };
        tableSubjects.forEach((subj) => {
          table.cells[subj] = {};
          // Row total is the sum of the year columns, so the table adds up across and down
          table.rowTotals[subj] = 0;
          sortedYears.forEach((yr) => {
            table.cells[subj][yr] = (subjYearCount[subj] || {})[yr] || 0;
            table.rowTotals[subj] += table.cells[subj][yr];
            table.colTotals[yr] = (table.colTotals[yr] || 0) + table.cells[subj][yr];
          });
        });
        setYearwiseTableData(table);

        const examLabel = freqExamFilter === 'all' ? 'all exams' : (availableExams.find((x) => x.val === freqExamFilter)?.label ?? freqExamFilter);
        const yearLabel = freqYearFilter === 'all' ? 'all years' : freqYearFilter;
        setSummary(`Showing: ${examLabel}, ${yearLabel}`);
      } catch (_) {}
      finally { setFreqLoading(false); }
    })();
  }, [freqExamFilter, freqYearFilter, availableExams]);

  return (
    <>
      <PanelHead
        icon={<TrendingUp size={22} />} iconBg="#eafaf0" iconColor="#1b8a5b"
        title="PYQ frequency analysis"
        desc="How many past-year questions exist for each subject and topic. Tap a subject to see its topic-wise split."
        onBack={onBack}
      />

      <div style={{ backgroundColor: 'var(--bg-card)', border: '1px solid var(--border-default)', borderRadius: 'var(--radius)', overflow: 'hidden', boxShadow: '0 2px 8px rgba(15,23,42,.06)' }}>
        {/* Filters */}
        <div style={{ padding: '18px 24px', borderBottom: '1px solid var(--border-default)' }}>
          <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <div>
              <label style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 5 }}>Exam</label>
              <div style={{ position: 'relative' }}>
                <select value={freqExamFilter} onChange={(e) => setFreqExamFilter(e.target.value)} style={{ height: 40, padding: '0 36px 0 12px', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)', backgroundColor: 'var(--bg-subtle)', color: 'var(--text-primary)', fontSize: 13, fontWeight: 600, outline: 'none', appearance: 'none' }}>
                  <option value="all">All exams</option>
                  {availableExams.map((ex) => <option key={ex.val} value={ex.val}>{ex.label}</option>)}
                </select>
                <ChevronDown size={13} color="var(--text-muted)" style={{ position: 'absolute', right: 10, top: '50%', transform: 'translateY(-50%)', pointerEvents: 'none' }} />
              </div>
            </div>
            <div>
              <label style={{ display: 'block', fontSize: 11, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 5 }}>Year</label>
              <div style={{ position: 'relative' }}>
                <select value={freqYearFilter} onChange={(e) => setFreqYearFilter(e.target.value)} style={{ height: 40, padding: '0 36px 0 12px', borderRadius: 'var(--radius)', border: '1px solid var(--border-default)', backgroundColor: 'var(--bg-subtle)', color: 'var(--text-primary)', fontSize: 13, fontWeight: 600, outline: 'none', appearance: 'none' }}>
                  <option value="all">All years</option>
                  {availableYears.map((yr) => <option key={yr} value={String(yr)}>{yr}</option>)}
                </select>
                <ChevronDown size={13} color="var(--text-muted)" style={{ position: 'absolute', right: 10, top: '50%', transform: 'translateY(-50%)', pointerEvents: 'none' }} />
              </div>
            </div>
          </div>
          <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: '10px 0 0 0' }}>{summary}</p>
        </div>

        <div style={{ padding: '22px 24px', display: 'flex', flexDirection: 'column', gap: 28 }}>
          {freqLoading ? (
            <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-muted)' }}><div className="spinner" style={{ marginBottom: 10 }} />Computing frequency data...</div>
          ) : (
            <>
              {/* Subject frequency bars */}
              <div>
                <h3 style={{ fontSize: 14, fontWeight: 700, color: 'var(--text-primary)', margin: '0 0 14px 0', textTransform: 'uppercase', letterSpacing: '0.04em' }}>Subject-wise count</h3>
                {freqData.length === 0
                  ? <p style={{ color: 'var(--text-muted)', fontSize: 14 }}>No data for selected filters.</p>
                  : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      {freqData.slice(0, 10).map(({ name, count }, i) => {
                        const pct = Math.round((count / (freqData[0]?.count || 1)) * 100);
                        const isExp = expandedSubject === name;
                        return (
                          <div key={name}>
                            <button
                              onClick={() => setExpandedSubject(isExp ? null : name)}
                              style={{
                                width: '100%', display: 'flex', alignItems: 'center', gap: 12,
                                padding: '10px 14px', borderRadius: 12,
                                border: `1px solid ${isExp ? 'var(--accent-primary)' : 'var(--border-default)'}`,
                                background: isExp ? 'var(--accent-bg)' : 'var(--bg-subtle)',
                                cursor: 'pointer', textAlign: 'left', transition: 'all 0.15s ease',
                              }}
                            >
                              <div style={{ width: 28, height: 28, borderRadius: 8, background: isExp ? 'var(--accent-primary)' : 'var(--border-default)', color: isExp ? '#fff' : 'var(--text-muted)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 11, fontWeight: 800, flexShrink: 0 }}>{i + 1}</div>
                              <div style={{ flex: 1, minWidth: 0 }}>
                                <div style={{ fontSize: 13.5, fontWeight: 700, color: isExp ? 'var(--accent-primary)' : 'var(--text-primary)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{name}</div>
                                <div style={{ marginTop: 5, height: 5, borderRadius: 3, background: 'var(--border-default)', overflow: 'hidden' }}>
                                  <div style={{ width: `${pct}%`, height: '100%', borderRadius: 3, background: isExp ? 'var(--accent-primary)' : 'linear-gradient(90deg,#5236d9,#d9243a)', transition: 'width 0.4s ease' }} />
                                </div>
                              </div>
                              <span style={{ fontSize: 15, fontWeight: 800, color: isExp ? 'var(--accent-primary)' : 'var(--text-primary)', minWidth: 36, textAlign: 'right' }}>{count}</span>
                              <ChevronDown size={14} color="var(--text-muted)" style={{ transform: isExp ? 'rotate(180deg)' : 'none', transition: 'transform 0.15s', flexShrink: 0 }} />
                            </button>
                            {isExp && freqTopicData[name] && (
                              <div style={{ margin: '6px 0 6px 12px', padding: '14px 16px', borderRadius: 12, backgroundColor: 'var(--bg-card)', border: '1px solid var(--accent-border)', display: 'flex', flexDirection: 'column', gap: 8 }}>
                                <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--accent-primary)', textTransform: 'uppercase', letterSpacing: '0.04em', marginBottom: 4 }}>{name} — topic-wise</div>
                                {freqTopicData[name].slice(0, 10).map(({ topic, count: tc }) => (
                                  <div key={topic} style={{ display: 'grid', gridTemplateColumns: '1fr auto auto', gap: 10, alignItems: 'center' }}>
                                    <span style={{ fontSize: 13, color: 'var(--text-secondary)', fontWeight: 500, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{topic}</span>
                                    <span style={{ fontSize: 12.5, fontWeight: 800, color: 'var(--text-primary)' }}>{tc} Qs</span>
                                    <button
                                      type="button"
                                      onClick={(e) => { e.stopPropagation(); navigate(`/practice-exam?subject=${encodeURIComponent(name)}&topic=${encodeURIComponent(topic)}`); }}
                                      style={{ height: 28, padding: '0 10px', borderRadius: 8, background: 'var(--accent-bg)', color: 'var(--accent-primary)', border: '1px solid var(--accent-border)', fontSize: 12, fontWeight: 700, cursor: 'pointer', whiteSpace: 'nowrap' }}
                                    >
                                      Practice
                                    </button>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
              </div>

              {/* Year-wise table */}
              {yearwiseTableData && yearwiseTableData.years.length > 0 && (() => {
                const T = yearwiseTableData;
                // Subjects whose questions carry no year have nothing to show here
                const rows: string[] = T.subjects.filter((subj: string) => (T.rowTotals[subj] || 0) > 0);
                const grand = rows.reduce((sum: number, subj: string) => sum + (T.rowTotals[subj] || 0), 0);
                // Soft band per subject, cycling: mint, lavender, peach, slate
                const bands = ['rgba(34,160,107,.12)', 'rgba(130,70,190,.14)', 'rgba(220,130,50,.18)', 'rgba(90,80,160,.15)'];
                const examLabel = freqExamFilter === 'all' ? 'all exams' : (availableExams.find((x) => x.val === freqExamFilter)?.label ?? freqExamFilter);
                const th: React.CSSProperties = { padding: '10px 16px 14px', fontSize: 12, fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.04em', whiteSpace: 'nowrap', textAlign: 'right' };
                const td: React.CSSProperties = { padding: '12px 16px', fontSize: 14, color: 'var(--text-primary)', textAlign: 'right', fontVariantNumeric: 'tabular-nums' };
                // The subject column stays in view while the year columns scroll sideways
                const stickyCol: React.CSSProperties = { position: 'sticky', left: 0, zIndex: 1, boxShadow: 'inset -1px 0 0 var(--border-default), 6px 0 8px -8px rgba(15,23,42,.35)' };
                return (
                  <div>
                    <h3 id="pyqYrH" style={{ fontSize: 16, fontWeight: 800, color: 'var(--text-primary)', margin: '0 0 14px 0' }}>
                      Year-wise PYQ Analysis, {examLabel}
                    </h3>
                    <div style={{ overflowX: 'auto' }}>
                      <table aria-labelledby="pyqYrH" style={{ width: '100%', borderCollapse: 'collapse', minWidth: 480 }}>
                        <thead>
                          <tr>
                            <th scope="col" style={{ ...th, ...stickyCol, textAlign: 'left', background: 'var(--bg-card)', zIndex: 2 }}>Subject</th>
                            {T.years.map((yr: number) => <th scope="col" key={yr} style={th}>{yr}</th>)}
                            <th scope="col" style={th}>Total</th>
                          </tr>
                        </thead>
                        <tbody>
                          {rows.map((subj: string, i: number) => (
                            <tr key={subj} style={{ background: bands[i % bands.length] }}>
                              <th scope="row" style={{ ...td, ...stickyCol, textAlign: 'left', fontWeight: 700, maxWidth: isMobile ? 130 : 200, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', background: `linear-gradient(${bands[i % bands.length]}, ${bands[i % bands.length]}), var(--bg-card)` }} title={subj}>{subj}</th>
                              {T.years.map((yr: number) => {
                                const val = T.cells[subj]?.[yr] || 0;
                                return <td key={yr} style={{ ...td, fontWeight: 500, color: val > 0 ? 'var(--text-primary)' : 'var(--text-muted)' }}>{val}</td>;
                              })}
                              <td style={{ ...td, fontWeight: 800 }}>{T.rowTotals[subj] || 0}</td>
                            </tr>
                          ))}
                          <tr>
                            <th scope="row" style={{ ...td, ...stickyCol, textAlign: 'left', fontWeight: 700, paddingTop: 16, background: 'var(--bg-card)' }}>Total</th>
                            {T.years.map((yr: number) => <td key={yr} style={{ ...td, fontWeight: 800, paddingTop: 16 }}>{T.colTotals[yr] || 0}</td>)}
                            <td style={{ ...td, fontWeight: 800, paddingTop: 16 }}>{grand}</td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </div>
                );
              })()}

              {/* Most repeated topics: asked in the most years */}
              {repeatedTopics.length > 0 && (() => {
                const examLabel = freqExamFilter === 'all' ? 'all exams' : (availableExams.find((x) => x.val === freqExamFilter)?.label ?? freqExamFilter);
                const yearCount = yearwiseTableData?.years?.length || 0;
                return (
                  <div>
                    <h3 id="pyqRepH" style={{ fontSize: 16, fontWeight: 800, color: 'var(--text-primary)', margin: '0 0 4px 0' }}>
                      Most repeated topics, {examLabel}
                    </h3>
                    <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: '0 0 14px 0' }}>
                      Topics asked in the most years{yearCount > 1 ? ` (out of ${yearCount} years)` : ''}. Start with these.
                    </p>
                    <ol aria-labelledby="pyqRepH" style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: 10 }}>
                      {repeatedTopics.map((rt, i) => (
                        <li
                          key={`${rt.subject}|${rt.topic}`}
                          style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '12px 14px', borderRadius: 12, border: '1px solid var(--border-default)', background: 'var(--bg-subtle)', flexWrap: isMobile ? 'wrap' : 'nowrap' }}
                        >
                          <span style={{ width: 30, height: 30, borderRadius: '50%', background: 'var(--primary-red)', color: '#fff', display: 'grid', placeItems: 'center', fontSize: 13, fontWeight: 800, flexShrink: 0 }}>{i + 1}</span>
                          <div style={{ flex: 1, minWidth: 0 }}>
                            <div style={{ fontSize: 14, fontWeight: 700, color: 'var(--text-primary)' }}>{rt.topic}</div>
                            <div style={{ fontSize: 12.5, color: 'var(--text-muted)', marginTop: 2 }}>
                              {rt.subject} · {rt.questions} {rt.questions === 1 ? 'question' : 'questions'} · asked in {rt.years.length} {rt.years.length === 1 ? 'year' : 'years'}
                            </div>
                            {rt.years.length > 0 && (
                              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 6 }}>
                                {rt.years.map((y) => (
                                  <span key={y} style={{ fontSize: 11, fontWeight: 600, padding: '1px 7px', borderRadius: 6, background: 'var(--bg-card)', border: '1px solid var(--border-default)', color: 'var(--text-secondary)' }}>{y}</span>
                                ))}
                              </div>
                            )}
                          </div>
                          <button
                            type="button"
                            onClick={() => navigate(`/practice-exam?subject=${encodeURIComponent(rt.subject)}&topic=${encodeURIComponent(rt.topic)}`)}
                            style={{ height: 34, padding: '0 14px', borderRadius: 8, background: 'var(--accent-bg)', color: 'var(--accent-primary)', border: '1px solid var(--accent-border)', fontSize: 12.5, fontWeight: 700, cursor: 'pointer', whiteSpace: 'nowrap', flexShrink: 0, ...(isMobile && { marginLeft: 42 }) }}
                          >
                            Practise
                          </button>
                        </li>
                      ))}
                    </ol>
                  </div>
                );
              })()}
            </>
          )}
        </div>
      </div>
    </>
  );
}

/* ══════════════════════════════════════════════════════════════════════
   ROOT PAGE
══════════════════════════════════════════════════════════════════════ */
const SCREENS: Screen[] = ['choice', 'year', 'subject', 'analysis'];

export function PYQSelectionPage() {
  // The open screen lives in the URL (?view=year), so "PYQs Simulation" in the sidebar (plain /pyq)
  // and the browser's Back button both return to the first screen.
  const [params, setParams] = useSearchParams();
  const view = params.get('view') as Screen | null;
  const screen: Screen = view && SCREENS.includes(view) ? view : 'choice';
  const setScreen = (next: Screen) => {
    setParams(next === 'choice' ? {} : { view: next });
    window.scrollTo(0, 0);
  };

  return (
    <StudentLayout pageTitle="PYQs Simulation">
      <div style={{ animation: 'fadeIn 0.22s ease' }}>
        {screen === 'choice' && <ChoiceScreen onChoose={setScreen} />}
        {screen === 'year' && <YearWiseScreen onBack={() => setScreen('choice')} />}
        {screen === 'subject' && <SubjectWiseScreen onBack={() => setScreen('choice')} />}
        {screen === 'analysis' && <AnalysisScreen onBack={() => setScreen('choice')} />}
      </div>
    </StudentLayout>
  );
}
