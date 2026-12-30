import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import { Target, ArrowRight, X } from 'lucide-react';

/** One question from /api/v1/questions/recommended. */
export interface FeaturedQuestion {
  question_id: string;
  text?: string;
  question_text?: string;
  options?: { option_id: string; option_label?: string; text: string }[];
  subject_name?: string | null;
  topic_name?: string | null;
  exam_name?: string | null;
  source_year?: number | string | null;
  difficulty?: string | null;
}

interface Solution {
  correctId: string | null;
  correctLabel: string | null;
  explanation: string;
}

const SHOWN = 3;
const INK = '#14213D';
const MUTE = '#5B6478';
const LINE = '#E2E6EE';
const RED = '#E31B23';
const RED_SOFT = '#FDECEE';
const OK = '#1F8A5B';
const OK_SOFT = '#E6F5EE';

function dayNumber(): number {
  const now = new Date();
  return Math.floor((now.getTime() - now.getTimezoneOffset() * 60000) / 86400000);
}

/** Same three questions all day for everyone, a new set each day. */
function dailyPick(pool: FeaturedQuestion[]): FeaturedQuestion[] {
  if (pool.length <= SHOWN) return pool;
  const stable = [...pool].sort((a, b) => String(a.question_id).localeCompare(String(b.question_id)));
  const start = (dayNumber() * SHOWN) % stable.length;
  return Array.from({ length: SHOWN }, (_, i) => stable[(start + i) % stable.length]);
}

function difficultyPill(d?: string | null): { label: string; bg: string; fg: string } | null {
  const v = (d || '').toUpperCase();
  if (!v) return null;
  if (v === 'EASY') return { label: 'Easy', bg: OK_SOFT, fg: OK };
  if (v === 'HARD') return { label: 'Hard', bg: RED_SOFT, fg: RED };
  return { label: v.charAt(0) + v.slice(1).toLowerCase(), bg: '#FBF1DE', fg: '#B7791F' };
}

/** Text that is hard-wrapped mid-sentence: join the lines, but keep list items and numbered statements on lines of their own. */
function joinLines(text: string): string {
  const listItem = /^([-•]|\d+[.)]|\([a-z0-9]+\))\s/i;
  return (text || '')
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
    .reduce((acc, line) => (!acc ? line : listItem.test(line) ? `${acc}\n${line}` : `${acc} ${line}`), '');
}

/** The main part of an explanation as plain text: stops before the per-option breakdown. */
function plainText(markdown: string, max = 900): string {
  const cleaned = (markdown || '')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/[*_`>|]+/g, '');
  const t = joinLines(cleaned).split(/\s*◆|\s*Why the other options are wrong/i)[0].trim();
  return t.length > max ? `${t.slice(0, max).replace(/\s+\S*$/, '')}…` : t;
}

const pillStyle = (bg: string, fg: string): React.CSSProperties => ({
  display: 'inline-block', borderRadius: 20, padding: '1px 10px', fontSize: 12, fontWeight: 600, whiteSpace: 'nowrap', background: bg, color: fg,
});

function sourceLine(q: FeaturedQuestion): string {
  return `${q.exam_name || 'PYQ'} ${q.source_year || ''}`.trim();
}

function QuestionModal({ q, onClose }: { q: FeaturedQuestion; onClose: () => void }) {
  const [picked, setPicked] = useState<string | null>(null);
  const [solution, setSolution] = useState<Solution | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const pill = difficultyPill(q.difficulty);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = prev;
    };
  }, [onClose]);

  const choose = async (optionId: string) => {
    if (picked) return;
    setPicked(optionId);
    setLoading(true);
    try {
      const res = await fetch(`/api/v1/questions/${encodeURIComponent(q.question_id)}/solution`);
      if (!res.ok) throw new Error('solution');
      const data = await res.json();
      setSolution({
        correctId: data.correct_option_id ?? null,
        correctLabel: data.correct_option_label ?? null,
        explanation: plainText(data.explanation?.detailed_solution || data.explanation?.text || ''),
      });
    } catch {
      setFailed(true);
    } finally {
      setLoading(false);
    }
  };

  // Portal to <body> so the modal sits above the site header, whatever stacking context the page section creates.
  return createPortal(
    <div
      role="presentation"
      onClick={onClose}
      style={{ position: 'fixed', inset: 0, background: 'rgba(20,33,61,.55)', zIndex: 1000, display: 'grid', placeItems: 'center', padding: 16 }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Question"
        onClick={(e) => e.stopPropagation()}
        style={{
          background: '#fff', color: INK, border: `1.5px solid ${INK}`, borderRadius: 14, width: '100%', maxWidth: 560,
          maxHeight: 'calc(100dvh - 32px)', overflowY: 'auto', textAlign: 'left',
        }}
      >
        <div style={{ padding: 20 }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}>
            <small style={{ display: 'block', color: MUTE, marginBottom: 8, fontSize: 13, flex: 1, lineHeight: 1.6 }}>
              {sourceLine(q)}
              {q.subject_name ? ` · ${q.subject_name}` : ''}
              {q.topic_name ? ` › ${q.topic_name}` : ''}
              {pill && <> · <span style={pillStyle(pill.bg, pill.fg)}>{pill.label}</span></>}
            </small>
            <button type="button" aria-label="Close" onClick={onClose} style={{ background: 'none', border: 0, cursor: 'pointer', color: MUTE, padding: 2 }}>
              <X size={18} />
            </button>
          </div>
          <h3 style={{ fontSize: 18, fontWeight: 600, lineHeight: 1.45, margin: '0 0 14px', whiteSpace: 'pre-line' }}>{joinLines(q.text || q.question_text || '')}</h3>
          {(q.options || []).map((o, i) => {
            const isRight = solution && o.option_id === solution.correctId;
            const isWrong = solution && picked === o.option_id && !isRight;
            return (
              <button
                key={o.option_id}
                type="button"
                disabled={!!picked}
                onClick={() => choose(o.option_id)}
                style={{
                  display: 'block', width: '100%', textAlign: 'left', font: 'inherit', fontSize: 15, borderRadius: 10, padding: '10px 12px',
                  marginBottom: 8, cursor: picked ? 'default' : 'pointer', color: INK,
                  border: `1.5px solid ${isRight ? OK : isWrong ? RED : picked === o.option_id ? INK : LINE}`,
                  background: isRight ? OK_SOFT : isWrong ? RED_SOFT : '#fff',
                }}
              >
                {o.option_label || 'ABCD'[i]}. {o.text}
              </button>
            );
          })}
          {!picked && <p style={{ fontSize: 13, color: MUTE, margin: '4px 0 0' }}>Pick an option to see the answer and explanation.</p>}
          {loading && <p style={{ fontSize: 14, color: MUTE, margin: '8px 0 0' }}>Checking…</p>}
          {failed && <p style={{ fontSize: 14, color: RED, margin: '8px 0 0' }}>Could not load the answer right now. Please try again later.</p>}
          {solution && (
            <div style={{ marginTop: 8, fontSize: 14.5, lineHeight: 1.6, background: '#F6F7FA', borderRadius: 10, padding: '12px 14px', whiteSpace: 'pre-line' }}>
              <b>Answer: {solution.correctLabel || '—'}.</b> {solution.explanation || 'No explanation is available for this question yet.'}
            </div>
          )}
        </div>
        <div style={{ borderTop: `1px solid ${LINE}`, padding: '12px 20px', display: 'flex', justifyContent: 'flex-end' }}>
          <button
            type="button"
            onClick={onClose}
            style={{ borderRadius: 10, padding: '8px 18px', border: `1.5px solid ${INK}`, background: 'none', cursor: 'pointer', font: 'inherit', fontWeight: 600, color: INK }}
          >
            Close
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

interface FeaturedPyqsProps {
  questions: FeaturedQuestion[];
  loading: boolean;
  selectedExam: string;
}

/** "Featured Solved PYQs" on the home page: three questions a day, each opens in a modal with the answer. */
export function FeaturedPyqs({ questions, loading, selectedExam }: FeaturedPyqsProps): React.ReactElement {
  const navigate = useNavigate();
  const [open, setOpen] = useState<FeaturedQuestion | null>(null);
  const close = useCallback(() => setOpen(null), []);
  const shown = useMemo(() => dailyPick(questions.filter((q) => (q.options || []).length > 0)), [questions]);
  const examParam = selectedExam !== 'All Exams' ? (selectedExam === 'UPSC' ? 'UPSC CSE' : selectedExam) : '';

  const practiseSimilar = (q: FeaturedQuestion) => {
    const params = new URLSearchParams({ count: '10' });
    params.set('exam', examParam || q.exam_name || 'UPSC CSE');
    if (q.subject_name) params.set('subject', q.subject_name);
    if (q.topic_name) params.set('topic', q.topic_name);
    navigate(`/guest-exam?${params.toString()}`);
  };

  return (
    <div id="featured-pyqs" className="ep-featured" style={{ maxWidth: 1080, margin: '64px auto 0', padding: '0 clamp(16px, 4vw, 24px)', textAlign: 'left' }}>
      <style>{`
        .ep-featured .fgrid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
        @media(max-width:960px){.ep-featured .fgrid{grid-template-columns:repeat(2,minmax(0,1fr))}}
        @media(max-width:640px){.ep-featured .fgrid{grid-template-columns:minmax(0,1fr)}}
        .ep-featured .fc h3{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
        .ep-featured .vq{display:inline-flex;align-items:center;gap:6px;border:0;border-radius:999px;padding:7px 14px;font:inherit;font-size:13px;font-weight:600;line-height:1.4;white-space:nowrap;color:#fff;cursor:pointer;background:linear-gradient(135deg,${RED},#B3151C);box-shadow:0 2px 8px rgba(227,27,35,.22);transition:box-shadow .2s,transform .2s}
        .ep-featured .vq svg{transition:transform .2s}
        .ep-featured .vq:hover{box-shadow:0 5px 14px rgba(227,27,35,.34);transform:translateY(-1px)}
        .ep-featured .vq:hover svg{transform:translateX(3px)}
        .ep-featured .vq:focus-visible{outline:2px solid ${INK};outline-offset:2px}
        @media(prefers-reduced-motion:reduce){.ep-featured .vq,.ep-featured .vq svg{transition:none}}
      `}</style>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', gap: 16, flexWrap: 'wrap', marginBottom: 20 }}>
        <div>
          <h2 style={{ fontSize: 'clamp(20px, 3vw, 24px)', fontWeight: 800, color: 'var(--deep-navy)', margin: 0 }}>Featured Solved PYQs</h2>
          <p style={{ fontSize: 15, color: MUTE, margin: '6px 0 0' }}>Today&rsquo;s featured questions. New ones every day.</p>
        </div>
        <a
          href="#"
          onClick={(e) => {
            e.preventDefault();
            const params = new URLSearchParams({ count: '20' });
            if (examParam) params.set('exam', examParam);
            navigate(`/guest-exam?${params.toString()}`);
          }}
          style={{ fontSize: 15, color: RED, fontWeight: 600, textDecoration: 'none' }}
        >
          View all questions &rarr;
        </a>
      </div>

      {shown.length === 0 && !loading ? (
        <div style={{ display: 'flex', justifyContent: 'center' }}>
          <button
            type="button"
            onClick={() => {
              const params = new URLSearchParams({ count: '10' });
              if (examParam) params.set('exam', examParam);
              navigate(`/guest-exam?${params.toString()}`);
            }}
            style={{
              background: '#fff', border: `1px solid ${LINE}`, borderRadius: 14, padding: 24, display: 'flex', flexDirection: 'column',
              alignItems: 'center', gap: 10, cursor: 'pointer', maxWidth: 400, width: '100%', font: 'inherit', color: INK,
            }}
          >
            <Target size={32} style={{ color: RED }} />
            <strong style={{ fontSize: 18 }}>Start Random Practice</strong>
            <span style={{ fontSize: 14, color: MUTE }}>Jump into a random mix of questions for <strong>{selectedExam}</strong> right away!</span>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, color: RED, fontWeight: 600, fontSize: 14 }}>
              Launch Session <ArrowRight size={16} />
            </span>
          </button>
        </div>
      ) : (
        <div className="fgrid" aria-live="polite" aria-busy={loading}>
          {(loading && shown.length === 0 ? Array.from({ length: SHOWN }, () => null) : shown).map((q, i) =>
            q === null ? (
              <div key={i} style={{ background: '#fff', border: `1px solid ${LINE}`, borderRadius: 14, height: 190, opacity: 0.6 }} />
            ) : (
              <div
                key={q.question_id}
                className="fc"
                style={{ background: '#fff', border: `1px solid ${LINE}`, borderRadius: 14, padding: 18, display: 'flex', flexDirection: 'column', color: INK }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 8 }}>
                  {i === 0 && <span style={pillStyle(RED_SOFT, RED)}>Question of the Day</span>}
                  <span style={{ fontWeight: 600, fontSize: 14 }}>{sourceLine(q)}</span>
                </div>
                <small style={{ color: MUTE, display: 'block', marginBottom: 8, fontSize: 13, lineHeight: 1.6 }}>
                  {q.subject_name || 'General'}
                </small>
                <h3 style={{ fontSize: 17, fontWeight: 600, lineHeight: 1.4, margin: '0 0 14px' }}>{q.text || q.question_text}</h3>
                <div style={{ marginTop: 'auto', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="vq"
                    onClick={() => setOpen(q)}
                  >
                    View Question <ArrowRight size={14} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    onClick={() => practiseSimilar(q)}
                    style={{
                      background: 'none', border: 0, padding: 0, font: 'inherit', fontSize: 14, color: RED, cursor: 'pointer',
                      textDecoration: 'underline', textUnderlineOffset: 3,
                    }}
                  >
                    Similar questions
                  </button>
                </div>
              </div>
            ),
          )}
        </div>
      )}

      {open && <QuestionModal q={open} onClose={close} />}
    </div>
  );
}
