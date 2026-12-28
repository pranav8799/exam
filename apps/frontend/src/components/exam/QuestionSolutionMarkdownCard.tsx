import React, { useState } from 'react';
import {
  CheckCircle2,
  XCircle,
  Lightbulb,
  BookOpen,
  AlertTriangle,
  Award,
  Loader2,
  BrainCircuit,
  Layers,
  FileCheck2,
  BookmarkCheck,
} from 'lucide-react';
import { formatEnum } from '../../utils/formatEnum';
import { resolveQuestionType } from '../../utils/questionType';
import { useExamText, ExamTextKey } from '../../i18n/examText';
import { MarkdownText } from '../common/MarkdownText';

export interface DistractorItem {
  option_id?: number | string;
  label?: string;
  text?: string;
  closeness_score?: number;
  is_correct?: boolean;
  classification?: string;
  distractor_analysis?: string;
}

export interface QuestionSolutionData {
  question_id?: number | string;
  question_number?: number;
  correct_option_id?: number | string;
  correct_option_label?: string;
  difficulty?: string;
  blooms_level?: string;
  cognitive_skill?: string;
  question_type_tag?: string;
  primary_concept_tag?: string;
  subject?: string;
  topic?: string;
  subtopic?: string;
  concepts?: Array<{
    subject?: string;
    topic?: string;
    subtopic?: string;
    concept_name?: string;
    relevance_weight?: number;
    is_primary?: boolean;
  }>;
  explanation?: {
    core_concept?: string;
    detailed_solution?: string;
    detailed_text?: string;
    text?: string;
    reverse_logic?: string;
    common_traps?: string[];
    traps?: string[];
    key_takeaways?: string[];
    key_takeaway?: string;
    points_to_remember?: string[];
  };
  distractor_scores?: Record<string, DistractorItem> | DistractorItem[];
  presigned_url?: string;
  source?: string;
}

interface QuestionSolutionMarkdownCardProps {
  isUserCorrect?: boolean;
  selectedOptionLabel?: string;
  solution: QuestionSolutionData;
  isLoading?: boolean;
  /** Not shown: the option-by-option analysis it fed was removed; kept so callers need not change. */
  options?: Array<{
    option_id?: number | string;
    id?: number | string;
    label?: string;
    option_label?: string;
    text?: string;
    option_text?: string;
    is_correct?: boolean;
    distractor_analysis?: string;
    analysis?: string;
    closeness_score?: number;
    classification?: string;
  }>;
}

// A block that markdown must keep separate: heading, list item, table, quote, code fence or rule.
const STRUCTURAL_BLOCK =/^\s*(#{1,6}\s|[-*+]\s|\d+[.)]\s|\||>|```|---|\*\*\*)/;
// A line that is bold from start to end is a heading ("**Concept / Background**")
const BOLD_HEADING = /^\s*\*\*[^*]+\*\*\s*$/;
const isStructural = (line: string) => STRUCTURAL_BLOCK.test(line) || BOLD_HEADING.test(line);

/**
 * Re-joins sentences that the source text (often PDF extraction) split with blank lines, e.g.
 * "…wrote Mahaviracharita,\n\nMalatimadhava and\n\nUttararamacharita." — markdown would
 * otherwise render every fragment as its own paragraph. A block is merged into the previous one
 * only when the previous one does not end a sentence and neither is structural markdown.
 */
function reflowBrokenParagraphs(md: string): string {
  if (!md) return md;
  const blocks = md.split(/\n[ \t]*\n+/);
  const out: string[] = [];
  for (const block of blocks) {
    const prev = out[out.length - 1];
    const prevLastLine = prev?.split('\n').pop() ?? '';
    const endsSentence = /[.!?:;।॥]["'”’)\]*_]*\s*$/.test(prevLastLine);
    if (
      prev !== undefined &&
      !endsSentence &&
      !isStructural(prevLastLine) &&
      !isStructural(block) &&
      block.trim()
    ) {
      out[out.length - 1] = `${prev.trimEnd()} ${block.trimStart()}`;
    } else {
      out.push(block);
    }
  }
  return out.join('\n\n');
}

export function QuestionSolutionMarkdownCard({
  isUserCorrect,
  selectedOptionLabel,
  solution,
  isLoading = false,
}: QuestionSolutionMarkdownCardProps) {
  const { t } = useExamText();
  if (isLoading) {
    return (
      <div
        style={{
          marginTop: 20,
          padding: '24px',
          borderRadius: 'var(--radius)',
          backgroundColor: 'var(--bg-subtle)',
          border: '1px solid #E2E8F0',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          gap: 12,
          color: 'var(--text-muted)',
          fontFamily: "'Plus Jakarta Sans', sans-serif",
        }}
      >
        <Loader2 size={18} className="animate-spin text-blue-600" />
        <span style={{ fontSize: 14, fontWeight: 600 }}>{t('loadingFullSolution')}</span>
      </div>
    );
  }

  const correctLabel = (solution.correct_option_label || 'A').replace(/[\(\)\.\s]/g, '').toUpperCase();
  const difficulty = solution.difficulty || 'MEDIUM';
  // Real question type only; placeholders like "Conceptual Reasoning" are skipped
  const questionType = resolveQuestionType(solution.question_type_tag, solution.cognitive_skill);
  const cognitiveSkill = resolveQuestionType(solution.cognitive_skill);

  const explObj = typeof solution.explanation === 'object' && solution.explanation !== null ? solution.explanation : null;
  const rawFullExplanation =
    explObj?.detailed_solution ||
    explObj?.detailed_text ||
    explObj?.text ||
    (typeof solution.explanation === 'string' ? solution.explanation : '');

  // detailedMarkdown for Section 1 (Detailed Explanation & Reference):
  // Strip out the Reverse Logic Box so Section 1 contains ONLY the core explanation/reference
  let rawDetailed = rawFullExplanation;
  const rlIdx = rawDetailed.search(/(?:[◆■•·*#-]*\s*(?:Reverse\s+Logic(?:\s+Box)?|Why\s+(?:the\s+)?other\s+options\s+are\s+wrong))/i);
  if (rlIdx !== -1) {
    rawDetailed = rawDetailed.slice(0, rlIdx).trim();
  }

  const detailedMarkdown = reflowBrokenParagraphs(rawDetailed);

  // Determine whether the source actually had authored explanation in the PDF
  const hasAuthoredExplanation = Boolean(
    rawDetailed &&
    rawDetailed.trim() &&
    !/^Detailed explanation is available\.?$/i.test(rawDetailed.trim()) &&
    !/evaluates core conceptual mastery/i.test(rawDetailed) &&
    !new RegExp(`^(?:\\*\\*)?(?:(?:Option|विकल्प|पर्याय)\\s*\\(?${correctLabel}\\)?|\\(?${correctLabel}\\))(?:\\s+is\\s+correct\\.?)?(?:\\*\\*)?\\.?$`, 'i').test(rawDetailed.trim())
  );

  // Extract all takeaways and points to remember safely
  const keyTakeaways: string[] = Array.isArray(explObj?.key_takeaways)
    ? explObj.key_takeaways
    : Array.isArray(explObj?.points_to_remember)
    ? explObj.points_to_remember
    : explObj?.key_takeaway
    ? [explObj.key_takeaway]
    : [];

  // Extract common traps
  const commonTraps: string[] = Array.isArray(explObj?.common_traps)
    ? explObj.common_traps
    : Array.isArray(explObj?.traps)
    ? explObj.traps
    : [];

  return (
    <div
      style={{
        marginTop: 20,
        borderRadius: 'var(--radius)',
        border: '1px solid #E2E8F0',
        backgroundColor: 'var(--bg-card)',
        boxShadow: '0 4px 20px -2px rgba(15, 23, 42, 0.06)',
        overflow: 'visible',
        fontFamily: "'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif",
      }}
    >
      {/* Header Banner with Accuracy & Badges */}
      <div
        style={{
          padding: '16px 20px',
          backgroundColor: isUserCorrect ? '#F0FDF4' : isUserCorrect === false ? '#FEF2F2' : 'var(--bg-subtle)',
          borderBottom: `1px solid ${isUserCorrect ? 'var(--status-success-bg)' : isUserCorrect === false ? 'var(--primary-red-bg)' : 'var(--border-color)'}`,
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 12,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          {isUserCorrect === true ? (
            <div
              style={{
                width: 32,
                height: 32,
                borderRadius: 'var(--radius)',
                backgroundColor: 'var(--status-success-bg)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: 'var(--status-success)',
              }}
            >
              <CheckCircle2 size={20} />
            </div>
          ) : isUserCorrect === false ? (
            <div
              style={{
                width: 32,
                height: 32,
                borderRadius: 'var(--radius)',
                backgroundColor: 'var(--primary-red-bg)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: '#DC2626',
              }}
            >
              <XCircle size={20} />
            </div>
          ) : (
            <div
              style={{
                width: 32,
                height: 32,
                borderRadius: 'var(--radius)',
                backgroundColor: '#E0E7FF',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: '#4F46E5',
              }}
            >
              <Lightbulb size={20} />
            </div>
          )}

          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span
                style={{
                  fontSize: 16,
                  fontWeight: 700,
                  color: isUserCorrect ? '#15803D' : isUserCorrect === false ? '#B91C1C' : 'var(--deep-navy)',
                }}
              >
                {t('optionIsCorrect', { label: correctLabel })}
              </span>
              {selectedOptionLabel && selectedOptionLabel !== correctLabel && (
                <span style={{ fontSize: 13, fontWeight: 600, color: '#DC2626' }}>
                  {t('yourSelection', { label: selectedOptionLabel })}
                </span>
              )}
            </div>
            <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
              {t('solutionSubtitle')}
            </span>
          </div>
        </div>

        {/* Cognitive & Taxonomy Badges */}
        <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 6 }}>
          <span
            style={{
              padding: '4px 10px',
              borderRadius: 'var(--radius)',
              fontSize: 11,
              fontWeight: 700,
              backgroundColor:
                difficulty === 'EASY' ? '#ECFDF5' : difficulty === 'HARD' ? '#FEF2F2' : '#FFFBEB',
              color:
                difficulty === 'EASY' ? '#3A8B53' : difficulty === 'HARD' ? '#DC2626' : '#F2B623',
              border: `1px solid ${
                difficulty === 'EASY' ? '#A7F3D0' : difficulty === 'HARD' ? '#FECACA' : '#FDE68A'
              }`,
            }}
          >
            {['EASY', 'MEDIUM', 'HARD'].includes(String(difficulty).toUpperCase())
              ? t(`${String(difficulty).toUpperCase()}_TIER` as ExamTextKey)
              : `${formatEnum(difficulty)} Tier`}
          </span>
          {solution.topic && (
            <span
              style={{
                padding: '4px 10px',
                borderRadius: 'var(--radius)',
                fontSize: 11,
                fontWeight: 600,
                backgroundColor: 'var(--bg-hover)',
                color: 'var(--text-secondary)',
                border: '1px solid #E2E8F0',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
              }}
            >
              <Layers size={12} />
              {formatEnum(solution.topic)}
            </span>
          )}
          {questionType && (
            <span
              style={{
                padding: '4px 10px',
                borderRadius: 'var(--radius)',
                fontSize: 11,
                fontWeight: 600,
                backgroundColor: '#EFF6FF',
                color: '#1D4ED8',
                border: '1px solid #BFDBFE',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
              }}
            >
              <BrainCircuit size={12} />
              {questionType}
            </span>
          )}
        </div>
      </div>

      {/* Main Solution Body - Unified Comprehensive Sections */}
      <div style={{ padding: '24px', display: 'flex', flexDirection: 'column', gap: 20 }}>

        {/* Section 2: Detailed Explanation & Reference (Markdown + Option Breakdown, unified) */}
        <div>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              fontSize: 14,
              fontWeight: 700,
              color: 'var(--deep-navy)',
              marginBottom: 10,
            }}
          >
            <BookOpen size={16} style={{ color: 'var(--primary-red)' }} />
            {t('detailedExplanation')}
          </div>
          <div
            style={{
              borderRadius: 'var(--radius)',
              border: '1px solid #F1F5F9',
              backgroundColor: 'var(--bg-subtle)',
              overflow: 'hidden',
            }}
          >
            {hasAuthoredExplanation ? (
              <div
                className="prose prose-slate max-w-none text-slate-800"
                style={{
                  fontSize: 14,
                  lineHeight: 1.7,
                  color: 'var(--deep-navy)',
                  padding: '16px 18px',
                }}
              >
                <MarkdownText text={detailedMarkdown} />
              </div>
            ) : (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  fontSize: 13.5,
                  color: 'var(--text-secondary)',
                  padding: '16px 18px',
                }}
              >
                <CheckCircle2 size={18} style={{ color: 'var(--status-success)', flexShrink: 0 }} />
                <span>
                  <strong>{t('optionIsCorrect', { label: correctLabel })}</strong> — {t('officialAnswerKeyConfirmed')}
                </span>
              </div>
            )}
          </div>
        </div>

        {/* Section 4: Common Traps to Avoid */}
        {commonTraps.length > 0 && (
          <div
            style={{
              padding: '16px 18px',
              borderRadius: 'var(--radius)',
              backgroundColor: '#FFFBEB',
              border: '1px solid #FDE68A',
            }}
          >
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                fontSize: 14,
                fontWeight: 700,
                color: '#92400E',
                marginBottom: 8,
              }}
            >
              <AlertTriangle size={17} style={{ color: '#F2B623' }} />
              {t('commonTraps')}
            </div>
            <ul style={{ margin: 0, paddingLeft: 20, fontSize: 13.5, color: '#78350F', lineHeight: 1.6 }}>
              {commonTraps.map((trap, idx) => (
                <li key={idx} style={{ marginBottom: 4 }}>
                  <MarkdownText text={trap} inline />
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* Footer Info: only when the question has a real type */}
      {cognitiveSkill && (
        <div
          style={{
            padding: '12px 20px',
            backgroundColor: 'var(--bg-subtle)',
            borderTop: '1px solid #F1F5F9',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            fontSize: 12,
            color: 'var(--text-disabled)',
          }}
        >
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            <FileCheck2 size={14} />
            {t('cognitiveSkill')}: {cognitiveSkill}
          </span>
        </div>
      )}
    </div>
  );
}
