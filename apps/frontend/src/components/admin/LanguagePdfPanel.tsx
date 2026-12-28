import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronUp, Loader2, Upload } from 'lucide-react';
import { fetchLanguagePdfs, LanguagePdfStatus, PaperLanguage, uploadLanguagePdf } from '../../services/languagePdfService';

const STEP_TEXT: Record<string, string> = {
  WAITING_FOR_ENGLISH_PAPER: 'Waiting for the English paper to finish',
  WAITING_FOR_WORKER: 'Queued',
  READING_PDF: 'Reading the PDF',
  SAVING_QUESTIONS: 'Matching and saving questions',
};
const isBusy = (l: LanguagePdfStatus) => l.status === 'QUEUED' || l.status === 'RUNNING';

const buttonStyle: React.CSSProperties = {
  display: 'inline-flex', alignItems: 'center', gap: 6, padding: '6px 12px', fontSize: 12.5, fontWeight: 600,
  borderRadius: 'var(--radius)', border: '1px solid #CBD5E1', backgroundColor: 'var(--bg-card)', color: 'var(--deep-navy)', cursor: 'pointer',
};

interface LanguagePdfPanelProps {
  examId: number | string;
  /** Opens one question in the given language */
  onOpenQuestion: (questionNumber: number, language: PaperLanguage) => void;
  /** Called when an upload has finished, so the questions on screen can be reloaded */
  onImported: () => void;
}

/** Hindi and Marathi PDFs of a paper: upload, progress, and what to look at in review. */
export function LanguagePdfPanel({ examId, onOpenQuestion, onImported }: LanguagePdfPanelProps) {
  const [languages, setLanguages] = useState<LanguagePdfStatus[]>([]);
  const [total, setTotal] = useState(0);
  const [uploading, setUploading] = useState<PaperLanguage | null>(null);
  const [toReplace, setToReplace] = useState<{ language: LanguagePdfStatus; file: File } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openIssues, setOpenIssues] = useState<PaperLanguage | null>(null);
  const busyBefore = useRef<Set<string>>(new Set());
  const importedRef = useRef(onImported);
  importedRef.current = onImported;

  const load = useCallback(async () => {
    try {
      const data = await fetchLanguagePdfs(examId);
      const finished = data.languages.some((l) => busyBefore.current.has(l.code) && !isBusy(l));
      busyBefore.current = new Set(data.languages.filter(isBusy).map((l) => l.code));
      setLanguages(data.languages);
      setTotal(data.english_questions);
      if (finished) importedRef.current();
    } catch (err: any) {
      setError(err.message);
    }
  }, [examId]);

  useEffect(() => {
    busyBefore.current = new Set();
    setLanguages([]);
    setError(null);
    setToReplace(null);
    setOpenIssues(null);
    load();
  }, [load]);

  const busy = languages.some(isBusy);
  useEffect(() => {
    if (!busy) return;
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [busy, load]);

  const send = async (code: PaperLanguage, file: File) => {
    setToReplace(null);
    setError(null);
    setUploading(code);
    try {
      await uploadLanguagePdf(examId, code, file);
      busyBefore.current.add(code);
      await load();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setUploading(null);
    }
  };

  const choose = (language: LanguagePdfStatus, file?: File) => {
    if (!file) return;
    if (language.questions_with_text > 0) setToReplace({ language, file });
    else send(language.code, file);
  };

  if (!languages.length && !error) return null;

  return (
    <section
      aria-label="Hindi and Marathi PDFs"
      style={{ border: '1px solid #E2E8F0', borderRadius: 'var(--radius)', backgroundColor: 'var(--bg-card)', padding: '12px 16px', marginBottom: 16 }}
    >
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '10px 28px' }}>
        {languages.map((l) => {
          const issues = l.report?.issues || [];
          const questions = Array.from(new Set(issues.map((i) => i.question)));
          return (
            <div key={l.code} style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', fontSize: 13 }}>
              <strong style={{ color: 'var(--deep-navy)' }}>{l.native_name}</strong>
              <span role="status" style={{ display: 'inline-flex', alignItems: 'center', gap: 5, color: l.status === 'FAILED' ? '#B91C1C' : 'var(--text-secondary)' }}>
                {isBusy(l) || uploading === l.code ? (
                  <>
                    <Loader2 size={14} className="animate-spin" />
                    {uploading === l.code ? 'Uploading' : STEP_TEXT[l.step || ''] || 'Working'}
                  </>
                ) : l.questions_with_text > 0 ? (
                  <>
                    <CheckCircle2 size={14} color={l.questions_with_text >= total ? '#15803D' : '#B45309'} />
                    {l.questions_with_text} of {total} questions
                  </>
                ) : (
                  'Not added'
                )}
              </span>
              {questions.length > 0 && !isBusy(l) && (
                <button type="button" aria-expanded={openIssues === l.code} onClick={() => setOpenIssues(openIssues === l.code ? null : l.code)} style={{ ...buttonStyle, color: '#92400E', borderColor: '#FDE68A', backgroundColor: '#FFFBEB' }}>
                  <AlertTriangle size={13} /> {questions.length} to check
                  {openIssues === l.code ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                </button>
              )}
              <label style={{ ...buttonStyle, opacity: busy || uploading ? 0.5 : 1, cursor: busy || uploading ? 'not-allowed' : 'pointer' }}>
                <Upload size={13} /> {l.questions_with_text > 0 ? 'Replace PDF' : `Upload ${l.name} PDF`}
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  aria-label={`${l.name} PDF`}
                  disabled={busy || uploading !== null}
                  onChange={(e) => {
                    choose(l, e.target.files?.[0]);
                    e.target.value = '';
                  }}
                  style={{ position: 'absolute', width: 1, height: 1, opacity: 0 }}
                />
              </label>
            </div>
          );
        })}
      </div>

      {languages.filter((l) => l.status === 'FAILED' && l.error).map((l) => (
        <p key={l.code} role="alert" style={{ margin: '10px 0 0', fontSize: 13, color: '#B91C1C' }}>{l.name}: {l.error}</p>
      ))}
      {error && <p role="alert" style={{ margin: '10px 0 0', fontSize: 13, color: '#B91C1C' }}>{error}</p>}

      {toReplace && (
        <div role="alertdialog" aria-label={`Replace the ${toReplace.language.name} text`} style={{ marginTop: 12, padding: '10px 14px', backgroundColor: '#FFFBEB', border: '1px solid #FDE68A', borderRadius: 'var(--radius)', fontSize: 13, color: '#92400E' }}>
          Replace the {toReplace.language.name} text of this paper with “{toReplace.file.name}”? Corrections you made to the {toReplace.language.name} text in review will be overwritten.
          <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
            <button type="button" onClick={() => send(toReplace.language.code, toReplace.file)} style={{ ...buttonStyle, backgroundColor: 'var(--primary-red)', borderColor: 'var(--primary-red)', color: '#fff' }}>
              Replace {toReplace.language.name}
            </button>
            <button type="button" onClick={() => setToReplace(null)} style={buttonStyle}>Keep current text</button>
          </div>
        </div>
      )}

      {languages.filter((l) => l.code === openIssues).map((l) => {
        const byQuestion = new Map<number, { messages: string[]; error: boolean }>();
        (l.report?.issues || []).forEach((i) => {
          const entry = byQuestion.get(i.question) || { messages: [], error: false };
          entry.messages.push(i.message);
          entry.error = entry.error || i.level === 'error';
          byQuestion.set(i.question, entry);
        });
        return (
          <ul key={l.code} style={{ listStyle: 'none', margin: '12px 0 0', padding: 0, maxHeight: 220, overflowY: 'auto', fontSize: 13 }}>
            {Array.from(byQuestion.entries()).map(([number, entry]) => (
              <li key={number} style={{ display: 'flex', gap: 10, alignItems: 'baseline', padding: '5px 0', borderTop: '1px solid var(--border-color)' }}>
                <button type="button" onClick={() => onOpenQuestion(number, l.code)} style={{ background: 'none', border: 'none', cursor: 'pointer', fontWeight: 700, color: entry.error ? '#B91C1C' : 'var(--accent-primary)', textDecoration: 'underline', padding: 0, minWidth: 44, textAlign: 'left' }}>
                  Q{number}
                </button>
                <span style={{ color: 'var(--text-secondary)' }}>{entry.messages.join(' ')}</span>
              </li>
            ))}
          </ul>
        );
      })}
    </section>
  );
}
