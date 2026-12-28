import React, { useEffect, useState } from 'react';
import {
  Edit3,
  Save,
  X,
  Loader2,
  Plus,
  Trash2,
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  FolderTree,
} from 'lucide-react';
import { AdminQuestionPublicationCard, AdminQuestionPublicationData } from './AdminQuestionPublicationCard';
import { RichTextArea } from './RichTextArea';
import { MarkdownText } from '../common/MarkdownText';
import { PAPER_LANGUAGES, PaperLanguage } from '../../services/languagePdfService';
import { resolveQuestionType } from '../../utils/questionType';

export interface QuestionReviewOption {
  option_id?: string | number;
  option_label: string;
  option_text: string;
  is_correct: boolean;
  distractor_analysis?: string | null;
  why_tempting?: string | null;
  whats_actually_true?: string | null;
  closeness_score?: number | null;
  translations?: Record<string, string>;
}

export interface QuestionReviewHierarchyLink {
  subject_id?: string | number;
  subject_name?: string;
  topic_id?: string | number;
  topic_name?: string;
  subtopic_id?: string | number;
  subtopic_name?: string;
  is_primary?: boolean;
  relevance_percentage?: number;
  relevance_weight?: number;
  concept_name?: string;
}

export interface QuestionReviewData extends AdminQuestionPublicationData {
  id: string;
  status: string;
  negative_marks?: number;
  expected_time_seconds?: number;
  hierarchy?: QuestionReviewHierarchyLink[];
  // Header tags from newer papers (read-only); absent for questions from older papers
  core_concept_raw?: string | null;
  nature_raw?: string | null;
  approach_raw?: string | null;
  // Which languages have their own text (question_text falls back to English)
  translations?: Record<string, string>;
  explanation?: {
    language?: string;
    detailed_solution?: string | null;
    reverse_logic?: string | null;
    common_traps?: string[];
    key_takeaways?: string[];
  } | null;
}

export interface QuestionReviewSavePayload {
  language: PaperLanguage;
  question_text: string;
  passage_text?: string | null;
  // The fields below are shared by all languages; a Hindi or Marathi edit does not send them
  difficulty?: string;
  marks?: number;
  negative_marks?: number;
  expected_time_seconds?: number;
  status: string;
  question_type_tag?: string | null;
  cognitive_skill?: string | null;
  subject_name?: string | null;
  topic_name?: string | null;
  subtopic_name?: string | null;
  hierarchy_links?: QuestionReviewHierarchyLink[];
  detailed_solution?: string;
  common_traps?: string[];
  key_takeaways?: string[];
  options: {
    option_id?: string | number;
    option_label: string;
    option_text: string;
    is_correct: boolean;
    display_order: number;
    distractor_analysis: string;
    closeness_score?: number;
  }[];
}

interface EditableOption {
  option_id?: string | number;
  option_label: string;
  option_text: string;
  is_correct: boolean;
  // Not edited here (the solution covers every option); sent back unchanged so saving keeps it
  distractor_analysis?: string;
  closeness_score?: number;
}

interface QuestionReviewCardProps {
  question: QuestionReviewData;
  /** Language shown and edited */
  language?: PaperLanguage;
  isEditing: boolean;
  saving: boolean;
  onStartEdit: () => void;
  onCancelEdit: () => void;
  onSave: (payload: QuestionReviewSavePayload, publishAfterSave: boolean) => void | Promise<void>;
}

const inputStyle: React.CSSProperties = {
  width: '100%',
  padding: '11px 14px',
  fontSize: 15,
  lineHeight: 1.55,
  borderRadius: 'var(--radius)',
  border: '1px solid #CBD5E1',
  boxSizing: 'border-box',
  fontFamily: 'inherit',
  outline: 'none',
};

const textareaStyle: React.CSSProperties = {
  ...inputStyle,
  resize: 'vertical',
  minHeight: 80,
};

const labelStyle: React.CSSProperties = {
  display: 'block',
  fontSize: 12.5,
  fontWeight: 700,
  color: '#475569',
  marginBottom: 6,
};

const sectionStyle: React.CSSProperties = {
  backgroundColor: 'var(--bg-card)',
  border: '1px solid #E2E8F0',
  padding: '16px 18px',
  marginBottom: 16,
};

const sectionTitleStyle: React.CSSProperties = {
  fontSize: 13.5,
  fontWeight: 700,
  color: 'var(--deep-navy)',
  marginBottom: 12,
};

// The review-questions API serializes ids as strings, but the update endpoint's
// columns are integers — numbers must be sent back on save or the query fails.
function toNumericId(id: string | number | undefined): number | undefined {
  if (id === undefined || id === '') return undefined;
  const n = Number(id);
  return Number.isNaN(n) ? undefined : n;
}

function TextChipList({
  items,
  onRemove,
  onAdd,
  placeholder,
  color,
}: {
  items: string[];
  onRemove: (idx: number) => void;
  onAdd: (value: string) => void;
  placeholder: string;
  color: { bg: string; border: string; text: string };
}) {
  const [draft, setDraft] = useState('');
  const submit = () => {
    if (draft.trim()) {
      onAdd(draft.trim());
      setDraft('');
    }
  };
  return (
    <div>
      <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
        <input
          type="text"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder={placeholder}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              submit();
            }
          }}
          style={{ ...inputStyle, flex: 1 }}
        />
        <button
          type="button"
          onClick={submit}
          style={{ padding: '8px 14px', fontSize: 12.5, fontWeight: 700, border: 'none', backgroundColor: color.text, color: 'var(--bg-card)', cursor: 'pointer' }}
        >
          Add
        </button>
      </div>
      {items.length > 0 ? (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          {items.map((item, idx) => (
            <div
              key={idx}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '5px 10px',
                backgroundColor: color.bg,
                border: `1px solid ${color.border}`,
                fontSize: 12,
                color: color.text,
              }}
            >
              <span>{item}</span>
              <button
                type="button"
                onClick={() => onRemove(idx)}
                style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#DC2626', padding: 0, display: 'flex' }}
                title="Remove"
              >
                <X size={13} />
              </button>
            </div>
          ))}
        </div>
      ) : (
        <div style={{ fontSize: 12, color: 'var(--text-disabled)', fontStyle: 'italic' }}>None added yet.</div>
      )}
    </div>
  );
}

export function QuestionReviewCard({ question, language = 'en', isEditing, saving, onStartEdit, onCancelEdit, onSave }: QuestionReviewCardProps) {
  const displayType = resolveQuestionType(
    question.question_type_tag,
    question.cognitive_skill,
    (question as any).metadata?.cognitive_skill,
  );
  const languageInfo = PAPER_LANGUAGES.find((l) => l.code === language) || PAPER_LANGUAGES[0];
  const isTranslation = language !== 'en';
  // Without text of its own the question arrives in English; that text must not be saved as Hindi or Marathi
  const hasOwnText = !isTranslation || Boolean(question.translations?.[language]?.trim());
  const hasOwnSolution = !isTranslation || question.explanation?.language === languageInfo.dbName;
  const [formError, setFormError] = useState<string | null>(null);
  const [questionText, setQuestionText] = useState('');
  const [passageText, setPassageText] = useState('');
  const [showPassage, setShowPassage] = useState(false);
  const [subjectName, setSubjectName] = useState('');
  const [topicName, setTopicName] = useState('');
  const [subtopicName, setSubtopicName] = useState('');
  const [difficulty, setDifficulty] = useState('MEDIUM');
  const [questionTypeTag, setQuestionTypeTag] = useState('');
  const [marks, setMarks] = useState(2.0);
  const [negativeMarks, setNegativeMarks] = useState(0.66);
  const [expectedTime, setExpectedTime] = useState(60);
  const [detailedSolution, setDetailedSolution] = useState('');
  const [commonTraps, setCommonTraps] = useState<string[]>([]);
  const [keyTakeaways, setKeyTakeaways] = useState<string[]>([]);
  const [hierarchyLinks, setHierarchyLinks] = useState<QuestionReviewHierarchyLink[]>([]);
  const [showConceptLinks, setShowConceptLinks] = useState(false);
  const [options, setOptions] = useState<EditableOption[]>([]);

  useEffect(() => {
    if (!isEditing) return;

    setFormError(null);
    setQuestionText(hasOwnText ? question.question_text || '' : '');
    setPassageText(question.passage_text || '');
    setShowPassage(Boolean(question.passage_text && question.passage_text.trim().length > 0));
    setSubjectName(question.subject_name || '');
    setTopicName(question.topic_name || '');
    setSubtopicName(question.subtopic_name || '');
    setDifficulty(question.difficulty || 'MEDIUM');
    const initialType =
      resolveQuestionType(
        question.question_type_tag,
        question.cognitive_skill,
        (question as any).metadata?.cognitive_skill,
      ) || '';
    setQuestionTypeTag(initialType);
    setMarks(question.marks ?? 2.0);
    setNegativeMarks(question.negative_marks ?? 0.66);
    setExpectedTime(question.expected_time_seconds ?? 60);
    setDetailedSolution(hasOwnSolution ? question.explanation?.detailed_solution || '' : '');
    setCommonTraps(hasOwnSolution && question.explanation?.common_traps ? [...question.explanation.common_traps] : []);
    setKeyTakeaways(hasOwnSolution && question.explanation?.key_takeaways ? [...question.explanation.key_takeaways] : []);
    setShowConceptLinks(false);

    const rawH = question.hierarchy && question.hierarchy.length > 0 ? question.hierarchy : [];
    setHierarchyLinks(
      rawH.length > 0
        ? rawH.map((h) => ({
            ...h,
            subject_name: h.subject_name || question.subject_name || '',
            topic_name: h.topic_name || question.topic_name || '',
            subtopic_name: h.subtopic_name || question.subtopic_name || '',
            relevance_percentage: h.relevance_percentage ?? (h.relevance_weight ? Math.round(h.relevance_weight * 100) : 100),
          }))
        : [
            {
              subject_name: question.subject_name || '',
              topic_name: question.topic_name || '',
              subtopic_name: question.subtopic_name || '',
              is_primary: true,
              relevance_percentage: 100,
              concept_name: question.topic_name || '',
            },
          ]
    );

    const rawOpts: QuestionReviewOption[] =
      question.options && question.options.length > 0
        ? question.options
        : ['A', 'B', 'C', 'D'].map((label) => ({ option_label: label, option_text: '', is_correct: false }));

    setOptions(
      rawOpts.map((opt) => {
        const ownText = !isTranslation || Boolean(opt.translations?.[language]?.trim());
        return {
          option_id: opt.option_id,
          option_label: opt.option_label,
          option_text: ownText ? opt.option_text || '' : '',
          is_correct: Boolean(opt.is_correct),
          distractor_analysis: ownText ? opt.distractor_analysis || '' : '',
          closeness_score: opt.closeness_score ?? undefined,
        };
      })
    );
  }, [isEditing, question, language]);

  if (!isEditing) {
    const commonTrapsList = question.explanation?.common_traps || [];
    const keyTakeawaysList = question.explanation?.key_takeaways || [];

    return (
      <div>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 10,
            padding: '10px 14px',
            border: '1px solid #E2E8F0',
            backgroundColor: 'var(--bg-subtle)',
            fontSize: 12.5,
            color: 'var(--text-secondary)',
            marginBottom: 16,
          }}
        >
          <span>
            {[question.subject_name, question.topic_name, question.subtopic_name].filter(Boolean).join(' › ')}
            {'  ·  '}
            <strong>{question.difficulty}</strong>
            {displayType && (
              <>
                {'  ·  '}
                <span style={{ color: '#1D4ED8', fontWeight: 600 }}>
                  {displayType}
                </span>
              </>
            )}
            {'  ·  '}
            {question.marks} marks
            {(question.core_concept_raw || question.nature_raw || question.approach_raw) && (
              <span style={{ display: 'block', marginTop: 4 }}>
                {[
                  question.core_concept_raw && `Core concept: ${question.core_concept_raw}`,
                  question.nature_raw && `Nature: ${question.nature_raw}`,
                  question.approach_raw && `Approach: ${question.approach_raw}`,
                ]
                  .filter(Boolean)
                  .join('  ·  ')}
              </span>
            )}
          </span>
          <button
            type="button"
            onClick={onStartEdit}
            style={{
              padding: '6px 14px',
              fontSize: 12.5,
              fontWeight: 600,
              border: '1px solid #CBD5E1',
              backgroundColor: 'var(--bg-card)',
              color: 'var(--deep-navy)',
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
            }}
          >
            <Edit3 size={13} color="var(--primary-red)" />
            {isTranslation ? `Edit ${languageInfo.name} text` : 'Edit Question'}
          </button>
        </div>

        {!hasOwnText && (
          <p role="status" style={{ margin: '0 0 12px', padding: '10px 14px', fontSize: 13, color: '#92400E', backgroundColor: '#FFFBEB', border: '1px solid #FDE68A' }}>
            This question has no {languageInfo.name} text yet, so students see the English text below.
          </p>
        )}

        <AdminQuestionPublicationCard question={question} questionNumber={question.question_number_in_paper} style={{ marginBottom: 16 }} />

        {(commonTrapsList.length > 0 || keyTakeawaysList.length > 0) && (
          <div style={{ backgroundColor: 'var(--status-warning-bg)', border: '1px solid #FDE68A', padding: '14px 18px', marginBottom: 16 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, fontWeight: 700, color: 'var(--status-warning)', marginBottom: 8 }}>
              <AlertTriangle size={15} />
              Points to Remember
            </div>
            <ul style={{ margin: 0, paddingLeft: 20, fontSize: 13, color: '#92400E', lineHeight: 1.6 }}>
              {commonTrapsList.map((trap, i) => (
                <li key={`trap-${i}`}><MarkdownText text={trap} inline /></li>
              ))}
              {keyTakeawaysList.map((tk, i) => (
                <li key={`takeaway-${i}`}><MarkdownText text={tk} inline /></li>
              ))}
            </ul>
          </div>
        )}
      </div>
    );
  }

  const setOption = (idx: number, patch: Partial<EditableOption>) => {
    setOptions((prev) => prev.map((o, i) => (i === idx ? { ...o, ...patch } : o)));
  };

  const save = (publishAfterSave: boolean) => {
    if (isTranslation && (!questionText.trim() || options.some((o) => !o.option_text.trim()))) {
      setFormError(`Fill in the ${languageInfo.name} question and every option before saving.`);
      return;
    }
    setFormError(null);
    onSave(buildPayload(publishAfterSave), publishAfterSave);
  };

  const buildPayload = (publishAfterSave: boolean): QuestionReviewSavePayload => {
    const optionRows = options.map((opt, idx) => ({
      option_id: toNumericId(opt.option_id),
      option_label: opt.option_label,
      option_text: opt.option_text,
      is_correct: opt.is_correct,
      display_order: idx + 1,
      distractor_analysis: opt.distractor_analysis || '',
      closeness_score: opt.closeness_score,
    }));
    if (isTranslation) {
      const writesSolution = hasOwnSolution || Boolean(detailedSolution.trim());
      return {
        language,
        question_text: questionText,
        // Unchanged passages stay out: they may be the English one shown as a stand-in
        passage_text: passageText !== (question.passage_text || '') ? passageText : undefined,
        status: publishAfterSave ? 'PUBLISHED' : question.status,
        detailed_solution: writesSolution ? detailedSolution : undefined,
        common_traps: writesSolution ? commonTraps : undefined,
        key_takeaways: writesSolution ? keyTakeaways : undefined,
        options: optionRows,
      };
    }
    const primary = hierarchyLinks.find((h) => h.is_primary) || hierarchyLinks[0];
    const finalSubject = subjectName || primary?.subject_name || null;
    const finalTopic = topicName || primary?.topic_name || null;
    const finalSubtopic = subtopicName || primary?.subtopic_name || null;

    const syncedHierarchy: QuestionReviewHierarchyLink[] = hierarchyLinks.map((h, i) => {
      const isPrimary = Boolean(h.is_primary) || i === 0;
      return {
        subject_id: toNumericId(h.subject_id),
        subject_name: isPrimary ? finalSubject || undefined : h.subject_name || finalSubject || undefined,
        topic_id: toNumericId(h.topic_id),
        topic_name: isPrimary ? finalTopic || undefined : h.topic_name || finalTopic || undefined,
        subtopic_id: toNumericId(h.subtopic_id),
        subtopic_name: isPrimary ? finalSubtopic || undefined : h.subtopic_name || finalSubtopic || undefined,
        is_primary: isPrimary,
        relevance_weight: (h.relevance_percentage ?? 100) / 100,
        concept_name: h.concept_name || (isPrimary ? finalTopic || undefined : undefined),
      };
    });

    return {
      language,
      question_text: questionText,
      passage_text: passageText || null,
      difficulty,
      marks,
      negative_marks: negativeMarks,
      expected_time_seconds: expectedTime,
      status: publishAfterSave ? 'PUBLISHED' : question.status,
      question_type_tag: questionTypeTag.trim() || null,
      cognitive_skill: questionTypeTag.trim() || null,
      subject_name: finalSubject,
      topic_name: finalTopic,
      subtopic_name: finalSubtopic,
      hierarchy_links: syncedHierarchy,
      detailed_solution: detailedSolution,
      common_traps: commonTraps,
      key_takeaways: keyTakeaways,
      options: optionRows,
    };
  };

  return (
    <div lang={language}>
      {isTranslation && (
        <p style={{ margin: '0 0 14px', padding: '10px 14px', fontSize: 13, color: '#1D4ED8', backgroundColor: '#EFF6FF', border: '1px solid #BFDBFE' }}>
          You are editing the {languageInfo.name} text. The correct answer, marks and classification are shared by all languages: switch to English to change them.
        </p>
      )}
      <div style={{ ...sectionStyle, display: isTranslation ? 'none' : undefined }}>
        <div style={sectionTitleStyle}>Classification</div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 12, marginBottom: 12 }}>
          <div>
            <label style={labelStyle}>Subject</label>
            <input type="text" value={subjectName} onChange={(e) => setSubjectName(e.target.value)} style={inputStyle} />
          </div>
          <div>
            <label style={labelStyle}>Topic</label>
            <input type="text" value={topicName} onChange={(e) => setTopicName(e.target.value)} style={inputStyle} />
          </div>
          <div>
            <label style={labelStyle}>Subtopic</label>
            <input type="text" value={subtopicName} onChange={(e) => setSubtopicName(e.target.value)} style={inputStyle} />
          </div>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))', gap: 12 }}>
          <div>
            <label style={labelStyle}>Difficulty</label>
            <select value={difficulty} onChange={(e) => setDifficulty(e.target.value)} style={{ ...inputStyle, backgroundColor: 'var(--bg-card)' }}>
              <option value="EASY">EASY</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="HARD">HARD</option>
            </select>
          </div>
          <div>
            <label style={labelStyle}>Question Type</label>
            <input
              type="text"
              value={questionTypeTag}
              onChange={(e) => setQuestionTypeTag(e.target.value)}
              placeholder="e.g. Static, Conceptual"
              style={inputStyle}
            />
          </div>
          <div>
            <label style={labelStyle}>Marks</label>
            <input type="number" step="0.5" value={marks} onChange={(e) => setMarks(parseFloat(e.target.value) || 0)} style={inputStyle} />
          </div>
          <div>
            <label style={labelStyle}>Negative Marks</label>
            <input type="number" step="0.01" value={negativeMarks} onChange={(e) => setNegativeMarks(parseFloat(e.target.value) || 0)} style={inputStyle} />
          </div>
          <div>
            <label style={labelStyle}>Expected Time (s)</label>
            <input type="number" value={expectedTime} onChange={(e) => setExpectedTime(parseInt(e.target.value, 10) || 0)} style={inputStyle} />
          </div>
        </div>

        <button
          type="button"
          onClick={() => setShowConceptLinks((v) => !v)}
          style={{
            marginTop: 14,
            display: 'inline-flex',
            alignItems: 'center',
            gap: 6,
            fontSize: 12,
            fontWeight: 600,
            color: 'var(--text-secondary)',
            background: 'none',
            border: 'none',
            cursor: 'pointer',
            padding: 0,
          }}
        >
          <FolderTree size={13} />
          Additional concept links ({hierarchyLinks.length})
          {showConceptLinks ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
        </button>

        {showConceptLinks && (
          <div style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 10 }}>
            {hierarchyLinks.map((h, idx) => {
              const pct = h.relevance_percentage ?? 100;
              return (
                <div key={idx} style={{ border: '1px solid #E2E8F0', padding: 10, backgroundColor: '#F8FAFC' }}>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 8, marginBottom: 8 }}>
                    <input
                      type="text"
                      value={h.subject_name || ''}
                      onChange={(e) => setHierarchyLinks((prev) => prev.map((item, i) => (i === idx ? { ...item, subject_name: e.target.value } : item)))}
                      placeholder="Subject"
                      style={{ ...inputStyle, fontSize: 14 }}
                    />
                    <input
                      type="text"
                      value={h.topic_name || ''}
                      onChange={(e) => setHierarchyLinks((prev) => prev.map((item, i) => (i === idx ? { ...item, topic_name: e.target.value } : item)))}
                      placeholder="Topic"
                      style={{ ...inputStyle, fontSize: 14 }}
                    />
                    <input
                      type="text"
                      value={h.subtopic_name || ''}
                      onChange={(e) => setHierarchyLinks((prev) => prev.map((item, i) => (i === idx ? { ...item, subtopic_name: e.target.value } : item)))}
                      placeholder="Subtopic"
                      style={{ ...inputStyle, fontSize: 14 }}
                    />
                    <input
                      type="number"
                      min={10}
                      max={100}
                      value={pct}
                      onChange={(e) =>
                        setHierarchyLinks((prev) =>
                          prev.map((item, i) => (i === idx ? { ...item, relevance_percentage: parseInt(e.target.value, 10) || 0 } : item))
                        )
                      }
                      placeholder="Relevance %"
                      style={{ ...inputStyle, fontSize: 14 }}
                    />
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 11.5, color: 'var(--text-muted)' }}>
                      <input
                        type="radio"
                        name="primary-concept"
                        checked={Boolean(h.is_primary)}
                        onChange={() => setHierarchyLinks((prev) => prev.map((item, i) => ({ ...item, is_primary: i === idx })))}
                      />
                      Primary
                    </label>
                    {hierarchyLinks.length > 1 && (
                      <button
                        type="button"
                        onClick={() => setHierarchyLinks((prev) => prev.filter((_, i) => i !== idx))}
                        style={{ border: 'none', background: 'none', color: 'var(--primary-red)', cursor: 'pointer', padding: 2 }}
                        title="Remove"
                      >
                        <Trash2 size={13} />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
            <button
              type="button"
              onClick={() =>
                setHierarchyLinks((prev) => [
                  ...prev,
                  { subject_name: subjectName, topic_name: '', subtopic_name: '', is_primary: false, relevance_percentage: 75, concept_name: '' },
                ])
              }
              style={{
                alignSelf: 'flex-start',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                padding: '5px 10px',
                fontSize: 11.5,
                fontWeight: 700,
                color: 'var(--accent-primary)',
                backgroundColor: 'var(--accent-bg)',
                border: '1px solid #BFDBFE',
                cursor: 'pointer',
              }}
            >
              <Plus size={13} />
              Add Concept Link
            </button>
          </div>
        )}
      </div>

      <div style={sectionStyle}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
          <label style={{ ...labelStyle, marginBottom: 0 }}>Question Text</label>
          <button
            type="button"
            onClick={() => setShowPassage((v) => !v)}
            style={{ fontSize: 11.5, fontWeight: 600, color: showPassage ? '#DC2626' : 'var(--accent-primary)', background: 'none', border: 'none', cursor: 'pointer' }}
          >
            {showPassage ? '− Remove reading passage' : '+ Add reading passage'}
          </button>
        </div>
        {showPassage && (
          <textarea
            rows={5}
            value={passageText}
            onChange={(e) => setPassageText(e.target.value)}
            placeholder="Reading passage / reference context (if applicable)..."
            style={{ ...textareaStyle, marginBottom: 10, backgroundColor: '#F8FAFC' }}
          />
        )}
        <RichTextArea
          label="question text"
          rows={8}
          value={questionText}
          onChange={setQuestionText}
          placeholder="Enter the full question statement..."
          style={{ ...textareaStyle, minHeight: 160 }}
        />
      </div>

      <div style={sectionStyle}>
        <div style={sectionTitleStyle}>Options</div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {options.map((opt, idx) => (
            <div
              key={opt.option_label || idx}
              style={{
                padding: 14,
                backgroundColor: opt.is_correct ? '#F0FDF4' : 'var(--bg-card)',
                border: opt.is_correct ? '1.5px solid #16A34A' : '1px solid #E2E8F0',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                <div
                  style={{
                    width: 28,
                    height: 28,
                    backgroundColor: opt.is_correct ? 'var(--status-success)' : 'var(--text-secondary)',
                    color: 'var(--bg-card)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontWeight: 700,
                    fontSize: 13,
                    flexShrink: 0,
                  }}
                >
                  {opt.option_label}
                </div>
                <RichTextArea
                  label={`option ${opt.option_label}`}
                  rows={2}
                  value={opt.option_text}
                  onChange={(v) => setOption(idx, { option_text: v })}
                  placeholder={`Option ${opt.option_label} text...`}
                  style={{ ...textareaStyle, minHeight: 56, flex: 1, minWidth: 180, borderColor: opt.is_correct ? '#86EFAC' : '#CBD5E1' }}
                />
                <button
                  type="button"
                  disabled={isTranslation}
                  onClick={() => setOptions((prev) => prev.map((o, i) => ({ ...o, is_correct: i === idx })))}
                  style={{
                    display: isTranslation && !opt.is_correct ? 'none' : 'inline-flex',
                    alignItems: 'center',
                    gap: 6,
                    fontSize: 12,
                    fontWeight: 700,
                    color: opt.is_correct ? '#15803D' : 'var(--text-muted)',
                    cursor: 'pointer',
                    padding: '6px 12px',
                    backgroundColor: opt.is_correct ? 'var(--status-success-bg)' : 'var(--bg-hover)',
                    border: `1px solid ${opt.is_correct ? '#86EFAC' : 'var(--border-color)'}`,
                    flexShrink: 0,
                  }}
                >
                  {opt.is_correct ? '✓ Correct Answer' : 'Mark as Correct'}
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div style={sectionStyle}>
        <div style={sectionTitleStyle}>Detailed Solution</div>
        <RichTextArea
          label="solution"
          rows={12}
          value={detailedSolution}
          onChange={setDetailedSolution}
          placeholder="Step-by-step comprehensive solution..."
          style={{ ...textareaStyle, minHeight: 220 }}
        />
        <p style={{ margin: '6px 0 0', fontSize: 12, color: 'var(--text-muted)' }}>
          Start a line with “- ” for a bullet. Leave an empty line before and after a heading.
        </p>
      </div>

      <div style={sectionStyle}>
        <div style={sectionTitleStyle}>Common Traps</div>
        <TextChipList
          items={commonTraps}
          onAdd={(v) => setCommonTraps((prev) => [...prev, v])}
          onRemove={(idx) => setCommonTraps((prev) => prev.filter((_, i) => i !== idx))}
          placeholder="Add a common trap or memory tip... (Enter to add)"
          color={{ bg: 'var(--status-warning-bg)', border: '#FDE68A', text: 'var(--status-warning)' }}
        />
      </div>

      <div style={sectionStyle}>
        <div style={sectionTitleStyle}>Key Takeaways</div>
        <TextChipList
          items={keyTakeaways}
          onAdd={(v) => setKeyTakeaways((prev) => [...prev, v])}
          onRemove={(idx) => setKeyTakeaways((prev) => prev.filter((_, i) => i !== idx))}
          placeholder="Add a key takeaway... (Enter to add)"
          color={{ bg: '#DBEAFE', border: 'var(--accent-border)', text: '#1D4ED8' }}
        />
      </div>


      {formError && (
        <p role="alert" style={{ margin: '0 0 10px', fontSize: 13, fontWeight: 600, color: '#B91C1C', textAlign: 'right' }}>{formError}</p>
      )}
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
        <button
          type="button"
          onClick={onCancelEdit}
          disabled={saving}
          style={{ padding: '9px 16px', border: '1px solid #CBD5E1', backgroundColor: 'var(--bg-card)', color: 'var(--text-secondary)', fontSize: 13, fontWeight: 600, cursor: 'pointer' }}
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={() => save(false)}
          disabled={saving}
          style={{ padding: '9px 16px', border: '1px solid #CBD5E1', backgroundColor: 'var(--bg-card)', color: 'var(--deep-navy)', fontSize: 13, fontWeight: 600, cursor: 'pointer' }}
        >
          Save Draft
        </button>
        <button
          type="button"
          onClick={() => save(true)}
          disabled={saving}
          style={{
            padding: '9px 18px',
            border: 'none',
            backgroundColor: 'var(--status-success)',
            color: 'var(--bg-card)',
            fontSize: 13,
            fontWeight: 600,
            cursor: 'pointer',
            display: 'inline-flex',
            alignItems: 'center',
            gap: 6,
          }}
        >
          {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
          Save & Mark Verified
        </button>
      </div>
    </div>
  );
}
