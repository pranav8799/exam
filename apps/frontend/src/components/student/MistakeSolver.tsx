import { MarkdownText } from '../common/MarkdownText';
import { useEffect, useState } from 'react';
import { CheckCircle2, Loader2, XCircle } from 'lucide-react';
import { guardedFetch } from '../../utils/apiGuard';
import { recordPracticeAnswer, FreeQuotaReachedError } from '../../services/freePlanService';
import { QuestionSolutionMarkdownCard, type QuestionSolutionData } from '../exam/QuestionSolutionMarkdownCard';
import { HowOthersAnswered } from '../exam/HowOthersAnswered';

/**
 * Solve a Mistake Notebook question in place: pick an option, check it, then see the correct answer,
 * the full solution and how other students answered. The answer is saved as practice, so a right
 * answer takes the question off the notebook (onSolved).
 */

interface Option {
  option_id: string;
  option_label: string;
  option_text: string;
  is_correct: boolean;
}

interface QuestionDetail {
  question_text: string;
  passage_text?: string | null;
  options: Option[];
}

interface Props {
  questionId: string;
  onSolved: (correct: boolean) => void;
}

const authHeaders = (): Record<string, string> => {
  const token = localStorage.getItem('access_token');
  return token ? { Authorization: `Bearer ${token}` } : {};
};

const cleanLabel = (l: string) => l.replace(/[()\s.]/g, '').toUpperCase();

export function MistakeSolver({ questionId, onSolved }: Props) {
  const [q, setQ] = useState<QuestionDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);
  const [checking, setChecking] = useState(false);
  const [limitHit, setLimitHit] = useState<string | null>(null);
  const [solution, setSolution] = useState<QuestionSolutionData | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    guardedFetch(`/api/v1/questions/${encodeURIComponent(questionId)}?language=en`, { headers: authHeaders(), signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`Could not load this question (${r.status})`))))
      .then((d) => setQ({ question_text: d.question_text, passage_text: d.passage_text, options: d.options || [] }))
      .catch((e) => { if (e?.name !== 'AbortError') setLoadError(e?.message || 'Could not load this question.'); });
    return () => ctrl.abort();
  }, [questionId]);

  const pickedOpt = q?.options.find((o) => o.option_id === picked) || null;
  const isCorrect = Boolean(pickedOpt?.is_correct);

  const check = async () => {
    if (!pickedOpt || checking) return;
    setChecking(true);
    setLimitHit(null);
    try {
      await recordPracticeAnswer(questionId, pickedOpt.option_id);
    } catch (err) {
      if (err instanceof FreeQuotaReachedError) {
        setLimitHit(err.message || 'You have used all your free practice questions.');
        setChecking(false);
        return;
      }
      // A network hiccup shouldn't block revision; the answer just isn't saved
    }
    setChecked(true);
    setChecking(false);
    onSolved(isCorrect);
    guardedFetch(`/api/v1/questions/${encodeURIComponent(questionId)}/solution?language=en`, { headers: authHeaders() })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (d) setSolution(d); })
      .catch(() => {});
  };

  if (loadError) return <p role="alert" style={{ fontSize: 13, color: '#B91C1C', margin: '12px 0 0' }}>{loadError}</p>;
  if (!q) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--text-muted)', marginTop: 12 }}>
        <Loader2 size={14} className="animate-spin" /> Loading question…
      </div>
    );
  }

  return (
    <div style={{ marginTop: 14, paddingTop: 14, borderTop: '1px solid var(--border-default)' }}>
      {q.passage_text && (
        <p style={{ fontSize: 13.5, lineHeight: 1.55, color: 'var(--text-secondary)', margin: '0 0 10px', whiteSpace: 'pre-line', padding: '10px 12px', background: 'var(--bg-subtle)', borderRadius: 8 }}>
          {q.passage_text}
        </p>
      )}
      <div style={{ fontSize: 14.5, lineHeight: 1.55, color: 'var(--text-primary)', margin: '0 0 12px', whiteSpace: 'pre-line', wordBreak: 'break-word' }}>
        <MarkdownText text={q.question_text} />
      </div>

      <div role="radiogroup" aria-label="Options" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {q.options.map((o) => {
          const sel = picked === o.option_id;
          const showRight = checked && o.is_correct;
          const showWrong = checked && sel && !o.is_correct;
          return (
            <button
              key={o.option_id}
              type="button"
              role="radio"
              aria-checked={sel}
              disabled={checked}
              onClick={() => setPicked(o.option_id)}
              style={{
                display: 'flex', alignItems: 'flex-start', gap: 10, width: '100%', textAlign: 'left', padding: '10px 12px',
                borderRadius: 8, cursor: checked ? 'default' : 'pointer', fontSize: 14, lineHeight: 1.45,
                color: 'var(--text-primary)',
                border: `1.5px solid ${showRight ? '#16A34A' : showWrong ? '#DC2626' : sel ? 'var(--primary-red)' : 'var(--border-default)'}`,
                background: showRight ? 'rgba(22,163,74,0.08)' : showWrong ? 'rgba(220,38,38,0.07)' : sel ? 'var(--primary-red-bg)' : 'var(--bg-card)',
              }}
            >
              <b style={{ flexShrink: 0 }}>{cleanLabel(o.option_label)}.</b>
              <span style={{ flex: 1, minWidth: 0, wordBreak: 'break-word' }}><MarkdownText text={o.option_text} inline /></span>
              {showRight && <CheckCircle2 size={17} color="#16A34A" style={{ flexShrink: 0 }} aria-label="Correct answer" />}
              {showWrong && <XCircle size={17} color="#DC2626" style={{ flexShrink: 0 }} aria-label="Your answer" />}
            </button>
          );
        })}
      </div>

      {limitHit && <p role="alert" style={{ fontSize: 13, color: '#B45309', margin: '10px 0 0' }}>{limitHit}</p>}

      {!checked ? (
        <button
          type="button"
          onClick={check}
          disabled={!picked || checking}
          style={{
            marginTop: 12, display: 'inline-flex', alignItems: 'center', gap: 6, padding: '10px 18px', minHeight: 40,
            borderRadius: 'var(--radius)', border: 'none', fontWeight: 700, fontSize: 13,
            background: picked ? 'var(--primary-red)' : 'var(--bg-subtle)', color: picked ? '#fff' : 'var(--text-muted)',
            cursor: picked && !checking ? 'pointer' : 'not-allowed',
          }}
        >
          {checking ? <Loader2 size={14} className="animate-spin" /> : <CheckCircle2 size={14} />}
          Check answer
        </button>
      ) : (
        <>
          <p role="status" style={{ margin: '12px 0 0', fontSize: 14, fontWeight: 700, color: isCorrect ? '#16A34A' : '#DC2626' }}>
            {isCorrect ? 'Correct! This question is now marked as fixed.' : 'Not quite. Read the solution and try it again later.'}
          </p>
          <HowOthersAnswered questionId={questionId} yourLabel={pickedOpt?.option_label} />
          {solution && (
            <div style={{ marginTop: 12 }}>
              <QuestionSolutionMarkdownCard
                isUserCorrect={isCorrect}
                selectedOptionLabel={pickedOpt ? cleanLabel(pickedOpt.option_label) : undefined}
                solution={solution}
                options={q.options}
              />
            </div>
          )}
        </>
      )}
    </div>
  );
}
