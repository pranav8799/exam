import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import { Swords, Crown, X, Globe, Lock, Database, AlertTriangle } from 'lucide-react';
import {
  createChallenge,
  fetchChallengeOptions,
  fetchChallengeQuestionCount,
  ChallengeQuotaError,
  ChallengeDuration,
  ChallengeOptions,
  CHALLENGE_DURATION_OPTIONS,
} from '../../services/challengeService';
import { MultiSelectDropdown } from '../common/MultiSelectDropdown';

const DIFFICULTIES = ['EASY', 'MEDIUM', 'HARD'] as const;

// What the two settings mean: the link works for everyone, or only for the people the creator invites
const VISIBILITY_CHOICES = [
  {
    value: 'PUBLIC' as const,
    title: 'Anyone with the link',
    hint: 'Share it on WhatsApp or anywhere. Whoever opens it can sign in and take it.',
    Icon: Globe,
  },
  {
    value: 'INVITE_ONLY' as const,
    title: 'Only people I invite',
    hint: 'Invite friends by their ExamPlanner email; they get a notification. The link works only for them.',
    Icon: Lock,
  },
];

interface CreateChallengeModalProps {
  onClose: () => void;
}

const inputStyle: React.CSSProperties = {
  width: '100%',
  padding: '10px 12px',
  borderRadius: 'var(--radius)',
  border: '1px solid var(--border-color)',
  backgroundColor: 'var(--bg-body)',
  color: 'var(--text-main)',
  fontSize: 14,
  boxSizing: 'border-box',
};
const labelStyle: React.CSSProperties = {
  fontSize: 13,
  fontWeight: 600,
  color: 'var(--text-main)',
  marginBottom: 6,
  display: 'block',
};
const hintStyle: React.CSSProperties = { fontWeight: 400, color: 'var(--text-muted)' };
const twoCol: React.CSSProperties = {
  display: 'grid',
  gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
  gap: 14,
};

export function CreateChallengeModal({ onClose }: CreateChallengeModalProps) {
  const navigate = useNavigate();
  const titleRef = useRef<HTMLInputElement>(null);
  const [optionsLoaded, setOptionsLoaded] = useState(false);
  const [options, setOptions] = useState<ChallengeOptions>({ exams: [], years: [], subject_years: {} });
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [examTypeIds, setExamTypeIds] = useState<number[]>([]);
  const [years, setYears] = useState<number[]>([]);
  const [subjectNames, setSubjectNames] = useState<string[]>([]);
  const [difficulty, setDifficulty] = useState<string>('');
  const [questionCount, setQuestionCount] = useState(10);
  const [timeLimitMinutes, setTimeLimitMinutes] = useState(15);
  const [duration, setDuration] = useState<ChallengeDuration>('ONE_WEEK');
  const [visibility, setVisibility] = useState<'INVITE_ONLY' | 'PUBLIC'>('INVITE_ONLY');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [limitReached, setLimitReached] = useState(false);

  useEffect(() => {
    fetchChallengeOptions().then((o) => {
      setOptions(o);
      setOptionsLoaded(true);
    });
    titleRef.current?.focus();
  }, []);

  // Close on Escape and stop the page behind the modal from scrolling.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !submitting) onClose();
    };
    document.addEventListener('keydown', onKey);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = previousOverflow;
    };
  }, [onClose, submitting]);

  const selectedExams = useMemo(
    () => options.exams.filter((e) => examTypeIds.includes(e.id)),
    [options.exams, examTypeIds]
  );

  // Years on offer follow the chosen exams (any of them); with no exam chosen, every year that has questions.
  const availableYears = useMemo(() => {
    if (selectedExams.length === 0) return options.years;
    return Array.from(new Set(selectedExams.flatMap((e) => e.years))).sort((a, b) => b - a);
  }, [selectedExams, options.years]);

  // Subjects follow the chosen exams and, once years are picked, only those with questions in those years.
  const availableSubjects = useMemo(() => {
    const map: Record<string, number[]> = {};
    if (selectedExams.length === 0) {
      Object.assign(map, options.subject_years);
    } else {
      selectedExams.forEach((e) =>
        Object.entries(e.subject_years).forEach(([name, ys]) => {
          map[name] = [...(map[name] || []), ...ys];
        })
      );
    }
    return Object.entries(map)
      .filter(([, subjectYears]) => years.length === 0 || subjectYears.some((y) => years.includes(y)))
      .map(([name]) => name)
      .sort((a, b) => a.localeCompare(b));
  }, [selectedExams, options.subject_years, years]);

  // Never keep a selection the current exam/years can't produce.
  useEffect(() => {
    setYears((prev) => (prev.every((y) => availableYears.includes(y)) ? prev : prev.filter((y) => availableYears.includes(y))));
  }, [availableYears]);
  useEffect(() => {
    setSubjectNames((prev) => (prev.every((n) => availableSubjects.includes(n)) ? prev : prev.filter((n) => availableSubjects.includes(n))));
  }, [availableSubjects]);

  const toggleExam = (id: number) =>
    setExamTypeIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const toggleYear = (year: number) =>
    setYears((prev) => (prev.includes(year) ? prev.filter((y) => y !== year) : [...prev, year]));
  const toggleSubject = (name: string) =>
    setSubjectNames((prev) => (prev.includes(name) ? prev.filter((n) => n !== name) : [...prev, name]));

  // Live count of questions the current filters can draw from (null while counting or if it failed)
  const [matchCount, setMatchCount] = useState<number | null>(null);
  const [counting, setCounting] = useState(false);
  useEffect(() => {
    if (!optionsLoaded) return;
    let cancelled = false;
    setCounting(true);
    const timer = setTimeout(() => {
      fetchChallengeQuestionCount({ exam_type_ids: examTypeIds, years, subject_names: subjectNames, difficulty: difficulty || undefined })
        .then((n) => { if (!cancelled) setMatchCount(n); })
        .finally(() => { if (!cancelled) setCounting(false); });
    }, 300);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [optionsLoaded, examTypeIds, years, subjectNames, difficulty]);
  const noMatches = !counting && matchCount === 0;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setError('Please give your challenge a title.');
      return;
    }
    setSubmitting(true);
    setError(null);
    setLimitReached(false);
    try {
      const challenge = await createChallenge({
        title: title.trim(),
        description: description.trim() || undefined,
        question_count: questionCount,
        difficulty: (difficulty || undefined) as any,
        subject_names: subjectNames.length ? subjectNames : undefined,
        exam_type_ids: examTypeIds.length ? examTypeIds : undefined,
        years: years.length ? years : undefined,
        time_limit_minutes: timeLimitMinutes,
        visibility,
        duration,
      });
      onClose();
      navigate(`/challenges/${challenge.id}`);
    } catch (err) {
      if (err instanceof ChallengeQuotaError) {
        setLimitReached(true);
      } else {
        setError(err instanceof Error ? err.message : 'Failed to create challenge.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Create a challenge"
      onClick={() => !submitting && onClose()}
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 1000,
        backgroundColor: 'rgba(15, 23, 42, 0.6)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 'clamp(8px, 3vw, 16px)',
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          width: '100%',
          maxWidth: 600,
          maxHeight: '92vh',
          display: 'flex',
          flexDirection: 'column',
          background: 'var(--bg-card)',
          borderRadius: 'var(--radius)',
          border: '1px solid var(--border-color)',
          boxShadow: '0 24px 60px -12px rgba(15, 23, 42, 0.45)',
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '16px 20px',
            borderBottom: '1px solid var(--border-color)',
            flexShrink: 0,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 18, fontWeight: 800, color: 'var(--text-main)' }}>
            <Swords size={20} color="var(--accent-primary)" /> Create a Challenge
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close"
            style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)', display: 'flex', padding: 4 }}
          >
            <X size={20} />
          </button>
        </div>

        <div style={{ overflowY: 'auto', padding: 20, WebkitOverflowScrolling: 'touch' }}>
          {limitReached ? (
            <div
              style={{
                border: '1px solid var(--accent-primary)',
                backgroundColor: 'var(--accent-bg)',
                borderRadius: 'var(--radius)',
                padding: 24,
                textAlign: 'center',
              }}
            >
              <Crown size={28} color="var(--accent-primary)" style={{ marginBottom: 8 }} />
              <h3 style={{ margin: '0 0 8px', color: 'var(--text-main)' }}>Free plan limit reached</h3>
              <p style={{ color: 'var(--text-muted)', fontSize: 14, marginBottom: 16 }}>
                You've created the maximum of 5 free challenges. Upgrade to Pro for unlimited challenges.
              </p>
              <button
                onClick={() => {
                  onClose();
                  navigate('/billing');
                }}
                style={{
                  backgroundColor: 'var(--accent-primary)',
                  color: '#fff',
                  border: 'none',
                  borderRadius: 'var(--radius)',
                  padding: '10px 24px',
                  fontWeight: 700,
                  cursor: 'pointer',
                }}
              >
                Upgrade to Pro
              </button>
            </div>
          ) : (
            <form id="create-challenge-form" onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              <div>
                <label style={labelStyle} htmlFor="cc-title">Title</label>
                <input
                  id="cc-title"
                  ref={titleRef}
                  style={inputStyle}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. Modern History Sprint"
                  maxLength={255}
                />
              </div>
              <div>
                <label style={labelStyle} htmlFor="cc-desc">Description (optional)</label>
                <textarea
                  id="cc-desc"
                  style={{ ...inputStyle, minHeight: 64, resize: 'vertical' }}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="What's this challenge about?"
                />
              </div>

              <div>
                <span style={labelStyle}>
                  Exams <span style={hintStyle}>(pick one or more, or leave on all)</span>
                </span>
                {options.exams.length === 0 ? (
                  <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                    {optionsLoaded ? 'No exams available yet. Questions will be drawn from every exam.' : 'Loading exams…'}
                  </div>
                ) : (
                  <MultiSelectDropdown
                    ariaLabel="Exams"
                    allLabel="All exams"
                    searchable
                    searchPlaceholder="Search exams..."
                    value={examTypeIds.map(String)}
                    options={options.exams.map((ex) => ({ value: String(ex.id), label: ex.name }))}
                    onToggle={(v) => (v === 'all' ? setExamTypeIds([]) : toggleExam(Number(v)))}
                  />
                )}
              </div>

              <div style={twoCol}>
                <div>
                  <span style={labelStyle}>
                    Subjects <span style={hintStyle}>(optional)</span>
                  </span>
                  {availableSubjects.length === 0 ? (
                    <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                      {!optionsLoaded
                        ? 'Loading subjects…'
                        : years.length > 0
                          ? 'No subjects have questions for the selected year(s). Questions will be drawn from the whole exam.'
                          : selectedExams.length > 0
                            ? `No subject breakdown is available for ${selectedExams.length === 1 ? 'this exam' : 'these exams'} yet. Questions will be drawn from the whole exam.`
                            : 'No subjects available yet.'}
                    </div>
                  ) : (
                    <MultiSelectDropdown
                      ariaLabel="Subjects"
                      allLabel="All subjects"
                      searchable
                      searchPlaceholder="Search subjects..."
                      value={subjectNames}
                      options={availableSubjects.map((name) => ({ value: name, label: name }))}
                      onToggle={(v) => (v === 'all' ? setSubjectNames([]) : toggleSubject(v))}
                    />
                  )}
                </div>
                <div>
                  <span style={labelStyle}>
                    Exam Years <span style={hintStyle}>(optional)</span>
                  </span>
                  {availableYears.length === 0 ? (
                    <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>No year data available yet.</div>
                  ) : (
                    <MultiSelectDropdown
                      ariaLabel="Exam years"
                      allLabel="All years"
                      searchable
                      searchPlaceholder="Search years..."
                      value={years.map(String)}
                      options={availableYears.map((y) => ({ value: String(y), label: String(y) }))}
                      onToggle={(v) => (v === 'all' ? setYears([]) : toggleYear(Number(v)))}
                    />
                  )}
                </div>
              </div>

              <div style={twoCol}>
                <div>
                  <label style={labelStyle} htmlFor="cc-diff">Difficulty</label>
                  <select id="cc-diff" style={inputStyle} value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
                    <option value="">Any Difficulty</option>
                    {DIFFICULTIES.map((d) => (
                      <option key={d} value={d}>{d.charAt(0) + d.slice(1).toLowerCase()}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label style={labelStyle} htmlFor="cc-count">Number of Questions</label>
                  <input
                    id="cc-count"
                    type="number"
                    min={1}
                    max={50}
                    style={inputStyle}
                    value={questionCount}
                    onChange={(e) => setQuestionCount(Math.max(1, Math.min(50, parseInt(e.target.value, 10) || 1)))}
                  />
                </div>
              </div>

              <div
                role="status"
                aria-live="polite"
                style={{
                  display: 'flex', alignItems: 'center', gap: 10, padding: '10px 14px',
                  borderRadius: 'var(--radius)',
                  border: `1px solid ${noMatches ? 'var(--accent-border)' : 'var(--border-color)'}`,
                  backgroundColor: noMatches ? 'var(--accent-bg)' : 'var(--bg-body)',
                  fontSize: 13, color: 'var(--text-main)',
                }}
              >
                {noMatches
                  ? <AlertTriangle size={16} color="var(--accent-primary)" style={{ flexShrink: 0 }} />
                  : <Database size={16} color="var(--text-muted)" style={{ flexShrink: 0 }} />}
                <span>
                  {counting || matchCount === null ? (
                    counting ? 'Counting matching questions…' : 'Could not count matching questions right now.'
                  ) : matchCount === 0 ? (
                    <><strong>No questions match</strong> these filters. Try fewer subjects or years, or another exam.</>
                  ) : (
                    <>
                      <strong>{matchCount.toLocaleString()}</strong> {matchCount === 1 ? 'question matches' : 'questions match'} these filters
                      {questionCount > matchCount
                        ? <>, so the challenge will have <strong>{matchCount}</strong> instead of {questionCount}.</>
                        : <>. The challenge picks <strong>{questionCount}</strong> of them at random.</>}
                    </>
                  )}
                </span>
              </div>

              <div style={twoCol}>
                <div>
                  <label style={labelStyle} htmlFor="cc-time">Time Per Attempt (minutes)</label>
                  <input
                    id="cc-time"
                    type="number"
                    min={1}
                    max={180}
                    style={inputStyle}
                    value={timeLimitMinutes}
                    onChange={(e) => setTimeLimitMinutes(Math.max(1, Math.min(180, parseInt(e.target.value, 10) || 1)))}
                  />
                </div>
                <div>
                  <label style={labelStyle} htmlFor="cc-open">Challenge Stays Open For</label>
                  <select id="cc-open" style={inputStyle} value={duration} onChange={(e) => setDuration(e.target.value as ChallengeDuration)}>
                    {CHALLENGE_DURATION_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>{opt.label}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label style={labelStyle}>Who can take this challenge?</label>
                <div role="radiogroup" aria-label="Who can take this challenge" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 }}>
                  {VISIBILITY_CHOICES.map(({ value, title, hint, Icon }) => {
                    const on = visibility === value;
                    return (
                      <button
                        type="button"
                        key={value}
                        role="radio"
                        aria-checked={on}
                        onClick={() => setVisibility(value)}
                        style={{
                          display: 'flex', gap: 10, alignItems: 'flex-start', textAlign: 'left',
                          padding: '12px 14px', borderRadius: 'var(--radius)', cursor: 'pointer',
                          border: on ? '2px solid var(--accent-primary)' : '1px solid var(--border-color)',
                          backgroundColor: on ? 'var(--accent-bg)' : 'var(--bg-body)',
                          color: 'var(--text-main)',
                        }}
                      >
                        <Icon size={18} color={on ? 'var(--accent-primary)' : 'var(--text-muted)'} style={{ flexShrink: 0, marginTop: 1 }} />
                        <span>
                          <span style={{ display: 'block', fontWeight: 700, fontSize: 13.5 }}>{title}</span>
                          <span style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)', marginTop: 2, lineHeight: 1.45 }}>{hint}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
                <p style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 8, marginBottom: 0 }}>
                  Everyone gets a single attempt at a challenge, and it stops accepting attempts once the open period ends.
                </p>
              </div>

              {error && <div role="alert" style={{ color: '#d32f2f', fontSize: 13 }}>{error}</div>}
            </form>
          )}
        </div>

        {!limitReached && (
          <div
            style={{
              display: 'flex',
              justifyContent: 'flex-end',
              gap: 10,
              padding: '14px 20px',
              borderTop: '1px solid var(--border-color)',
              flexShrink: 0,
            }}
          >
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              style={{
                padding: '11px 18px',
                borderRadius: 'var(--radius)',
                border: '1px solid var(--border-color)',
                backgroundColor: 'transparent',
                color: 'var(--text-main)',
                fontWeight: 600,
                fontSize: 14,
                cursor: 'pointer',
              }}
            >
              Cancel
            </button>
            <button
              type="submit"
              form="create-challenge-form"
              disabled={submitting || noMatches}
              style={{
                backgroundColor: 'var(--accent-primary)',
                color: '#fff',
                border: 'none',
                borderRadius: 'var(--radius)',
                padding: '11px 22px',
                fontWeight: 700,
                fontSize: 14,
                cursor: submitting || noMatches ? 'not-allowed' : 'pointer',
                opacity: submitting || noMatches ? 0.6 : 1,
              }}
            >
              {submitting ? 'Creating…' : 'Create Challenge'}
            </button>
          </div>
        )}
      </div>
    </div>,
    document.body
  );
}
