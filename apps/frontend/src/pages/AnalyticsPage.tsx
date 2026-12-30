import React, { useState, useEffect, useMemo, useCallback } from 'react';
import { ReportPreparingLoader } from '../components/common/ReportPreparingLoader';
import { useSearchParams } from 'react-router-dom';
import { StudentLayout } from '../components/student/StudentLayout';
import { PsychometricReportView } from '../components/student/PsychometricReportView';
import { SpeedNegativeTrends } from '../components/student/SpeedNegativeTrends';
import { Ico } from '../components/common/Icons';
import {
  getPsychometricReportJson,
  downloadAttemptReportPdf,
  listCandidateAttempts,
  getAttemptEvaluationStatus,
  pollAttemptReportUntilReady,
  retryAttemptEvaluation,
  getUserCumulativeAggregateReport,
  AttemptHistoryItem,
} from '../services/examService';
import { PsychometricReport } from '../types/exam';
import { Download, Loader2, RefreshCw, AlertCircle, BarChart3 } from 'lucide-react';
import { useMinimumLoadingTime } from '../hooks/useMinimumLoadingTime';
import { useBreakpoint } from '../hooks/useBreakpoint';
import { PerformanceAnalyticsSkeleton } from '../components/student/PerformanceAnalyticsSkeleton';
import { formatEnum } from '../utils/formatEnum';

// ─── Static Style Constants (extracted to avoid per-render allocation) ───



const headerSectionStyle: React.CSSProperties = {
  marginBottom: 24,
  padding: 32,
  borderRadius: 'var(--radius)',
  backgroundColor: 'var(--bg-card)',
  border: '1px solid var(--border-default)',
  boxShadow: 'var(--shadow-color-base)',
  backgroundImage: 'linear-gradient(135deg, rgba(91,92,235,0.06) 0%, rgba(var(--primary-red-rgb), 0.06) 100%)',
  display: 'flex',
  justifyContent: 'space-between',
  alignItems: 'center',
  flexWrap: 'wrap',
  gap: 20,
};


const downloadBtnStyle: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  gap: 8,
  minHeight: 44,
  padding: '0 18px',
  border: 'none',
  borderRadius: 'var(--radius)',
  backgroundColor: 'var(--primary-red)',
  color: '#fff',
  fontSize: 14,
  fontWeight: 700,
};

const hasAiWrapperStyle: React.CSSProperties = { display: 'inline-flex', alignItems: 'center', gap: 6, marginTop: 4 };


const aiBadgePendingStyle: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 6,
  padding: '4px 12px',
  backgroundColor: 'var(--status-warning-bg)',
  border: '1px solid #FDE68A',
  borderRadius: 'var(--radius)',
  color: '#D97706',
  fontSize: 12,
  fontWeight: 800,
  letterSpacing: '0.03em',
};

const attemptSwitcherStyle: React.CSSProperties = {
  marginBottom: 20,
  padding: '14px 20px',
  borderRadius: 'var(--radius)',
  backgroundColor: 'var(--bg-card)',
  border: '1px solid var(--border-default)',
  boxShadow: 'var(--shadow-color-base)',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  flexWrap: 'wrap',
  gap: 12,
};

const attemptSwitcherLabelStyle: React.CSSProperties = { display: 'flex', alignItems: 'center', gap: 10 };
const attemptSwitcherTitleStyle: React.CSSProperties = { fontSize: 13, fontWeight: 800, color: 'var(--text-primary)' };
const attemptSwitcherControlStyle: React.CSSProperties = { display: 'flex', alignItems: 'center', gap: 8 };
const attemptSwitcherHintStyle: React.CSSProperties = { fontSize: 12, color: 'var(--text-muted)' };

const attemptSwitcherSelectStyle: React.CSSProperties = {
  padding: '6px 14px',
  borderRadius: 'var(--radius)',
  backgroundColor: 'var(--bg-subtle)',
  border: '1px solid var(--primary-red)',
  color: 'var(--text-primary)',
  fontSize: 12.5,
  fontWeight: 700,
  cursor: 'pointer',
};

const emptyStateContainerStyle: React.CSSProperties = {
  padding: '64px 32px',
  textAlign: 'center',
  backgroundColor: 'var(--bg-card)',
  borderRadius: 'var(--radius)',
  border: '1px solid var(--border-default)',
  boxShadow: 'var(--shadow-color-base)',
  display: 'flex',
  flexDirection: 'column',
  alignItems: 'center',
  justifyContent: 'center',
  gap: 20,
  maxWidth: 640,
  margin: '40px auto',
};

const emptyStateIconStyle: React.CSSProperties = {
  width: 80,
  height: 80,
  borderRadius: 'var(--radius)',
  backgroundColor: 'rgba(var(--primary-red-rgb), 0.1)',
  border: '1px solid rgba(var(--primary-red-rgb), 0.25)',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  fontSize: 36,
};

const emptyStateCTAStyle: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 8,
  padding: '14px 28px',
  borderRadius: 'var(--radius)',
  backgroundColor: 'var(--primary-red)',
  color: 'var(--bg-card)',
  border: 'none',
  fontSize: 14,
  fontWeight: 700,
  cursor: 'pointer',
  boxShadow: '0 4px 16px rgba(var(--primary-red-rgb), 0.3)',
  transition: 'all 0.15s ease',
};

const historyTableSectionStyle: React.CSSProperties = {
  marginBottom: 24,
  padding: 24,
  borderRadius: 'var(--radius)',
  backgroundColor: 'var(--bg-card)',
  border: '1px solid var(--border-default)',
  boxShadow: 'var(--shadow-color-base)',
};

const historyTableHeaderStyle: React.CSSProperties = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16, flexWrap: 'wrap', gap: 10 };
const tableContainerStyle: React.CSSProperties = { overflowX: 'auto' };
const tableStyle: React.CSSProperties = { width: '100%', borderCollapse: 'collapse', fontSize: 13 };
const theadRowStyle: React.CSSProperties = { borderBottom: '2px solid var(--border-default)', textAlign: 'left' };
const thStyle: React.CSSProperties = { padding: '10px 12px', color: 'var(--text-muted)' };
const thRightStyle: React.CSSProperties = { padding: '10px 12px', color: 'var(--text-muted)', textAlign: 'right' };
const tbodyRowStyle: React.CSSProperties = { borderBottom: '1px solid var(--border-default)' };
const tdIndexStyle: React.CSSProperties = { padding: '12px', fontWeight: 800, color: 'var(--primary-red)' };
const tdNameStyle: React.CSSProperties = { padding: '12px', fontWeight: 700, color: 'var(--text-primary)' };
const tdNameInnerStyle: React.CSSProperties = { display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' };

const attemptBadgeStyle: React.CSSProperties = {
  fontSize: 10.5,
  fontWeight: 800,
  padding: '2px 7px',
  borderRadius: 'var(--radius)',
  backgroundColor: 'rgba(var(--primary-red-rgb), 0.12)',
  color: 'var(--primary-red)',
  border: '1px solid rgba(var(--primary-red-rgb), 0.25)',
};

const tdCellStyle: React.CSSProperties = { padding: '12px' };
const tdMutedStyle: React.CSSProperties = { padding: '12px', color: 'var(--text-muted)' };
const tdScoreStyle: React.CSSProperties = { padding: '12px', fontWeight: 800, color: 'var(--text-primary)' };
const tdScoreMaxStyle: React.CSSProperties = { fontSize: 11, color: 'var(--text-muted)' };
const tdActionStyle: React.CSSProperties = { padding: '12px', textAlign: 'right' };

const viewReportBtnStyle: React.CSSProperties = {
  padding: '8px 16px',
  borderRadius: 'var(--radius)',
  backgroundColor: 'var(--primary-red)',
  color: 'var(--bg-card)',
  border: 'none',
  fontSize: 12.5,
  fontWeight: 700,
  cursor: 'pointer',
  boxShadow: '0 2px 8px rgba(var(--primary-red-rgb), 0.2)',
  transition: 'all 0.15s ease',
};

const paginationWrapperStyle: React.CSSProperties = {
  marginTop: 18,
  display: 'flex',
  justifyContent: 'space-between',
  alignItems: 'center',
  flexWrap: 'wrap',
  gap: 12,
  paddingTop: 14,
  borderTop: '1px solid var(--border-default)',
};

const paginationInfoStyle: React.CSSProperties = { fontSize: 12.5, color: 'var(--text-muted)' };
const paginationControlsStyle: React.CSSProperties = { display: 'flex', alignItems: 'center', gap: 6 };

const errorBannerStyle: React.CSSProperties = {
  padding: '20px 24px',
  borderRadius: 'var(--radius)',
  backgroundColor: 'rgba(var(--primary-red-rgb), 0.1)',
  border: '1px solid rgba(var(--primary-red-rgb), 0.3)',
  color: 'var(--text-primary)',
  marginBottom: 24,
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  flexWrap: 'wrap',
  gap: 16,
};

const errorBannerContentStyle: React.CSSProperties = { display: 'flex', alignItems: 'center', gap: 12, flex: 1, minWidth: 240 };
const errorBannerTextStyle: React.CSSProperties = { fontSize: 13.5, lineHeight: 1.5 };
const errorBannerLabelStyle: React.CSSProperties = { color: 'var(--primary-red)' };

const retryBtnStyle: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 8,
  padding: '10px 20px',
  borderRadius: 'var(--radius)',
  backgroundColor: 'var(--primary-red)',
  color: 'var(--bg-card)',
  border: 'none',
  fontSize: 13,
  fontWeight: 700,
  boxShadow: '0 4px 12px rgba(var(--primary-red-rgb), 0.25)',
  transition: 'all 0.15s ease',
};

const noReportContainerStyle: React.CSSProperties = {
  padding: 48,
  textAlign: 'center',
  backgroundColor: 'var(--bg-card)',
  borderRadius: 'var(--radius)',
  border: '1px solid var(--border-default)',
  boxShadow: 'var(--shadow-color-base)',
  display: 'flex',
  flexDirection: 'column',
  alignItems: 'center',
  justifyContent: 'center',
  gap: 16,
  maxWidth: 680,
  margin: '32px auto',
};

const noReportIconStyle: React.CSSProperties = {
  width: 64,
  height: 64,
  borderRadius: 'var(--radius)',
  backgroundColor: 'rgba(var(--primary-red-rgb), 0.1)',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  color: 'var(--primary-red)',
  fontSize: 28,
};

const refreshBtnStyle: React.CSSProperties = {
  padding: '12px 20px',
  borderRadius: 'var(--radius)',
  border: '1px solid var(--border-default)',
  backgroundColor: 'var(--bg-subtle)',
  color: 'var(--text-primary)',
  fontSize: 13.5,
  fontWeight: 700,
  cursor: 'pointer',
  transition: 'all 0.15s ease',
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
};

const practiceExamBtnStyle: React.CSSProperties = {
  padding: '12px 22px',
  borderRadius: 'var(--radius)',
  border: 'none',
  backgroundColor: 'var(--accent-primary, var(--primary-red))',
  color: 'var(--bg-card)',
  fontSize: 13.5,
  fontWeight: 700,
  cursor: 'pointer',
  boxShadow: '0 4px 14px rgba(var(--primary-red-rgb), 0.3)',
  transition: 'all 0.15s ease',
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
};

const skeletonWrapperStyle: React.CSSProperties = { marginTop: 16 };

// ─── Component ───

export function AnalyticsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const attemptIdParam = searchParams.get('attemptId') || searchParams.get('attempt_id');

  // Single source of truth: selectedAttemptId derived directly from searchParams
  const selectedAttemptId = attemptIdParam || 'CUMULATIVE_ALL';

  // Responsive Breakpoint Hook
  const { isMobile, isTabletOrBelow, width } = useBreakpoint();
  const isSmallScreen = width < 768;

  const [attemptsHistory, setAttemptsHistory] = useState<AttemptHistoryItem[]>([]);
  const [historyPage, setHistoryPage] = useState(1);
  const historyPageSize = 10;
  const [report, setReport] = useState<PsychometricReport | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isEvaluating, setIsEvaluating] = useState(false);
  const [evalProgress, setEvalProgress] = useState(25);
  const [isHistoryLoading, setIsHistoryLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cumulativeLocked, setCumulativeLocked] = useState(false);
  const [reloadTrigger, setReloadTrigger] = useState(0);
  const [isRetrying, setIsRetrying] = useState(false);

  // ─── A. Memoized exam-attempt lookup map (O(1) instead of O(n) per lookup) ───
  const examAttemptsMap = useMemo(() => {
    const map = new Map<string, AttemptHistoryItem[]>();
    for (const att of attemptsHistory) {
      const key = String(att.exam_id);
      const existing = map.get(key);
      if (existing) {
        existing.push(att);
      } else {
        map.set(key, [att]);
      }
    }
    return map;
  }, [attemptsHistory]);

  // ─── B. Memoized pagination values (shared by table body + controls) ───
  const paginationData = useMemo(() => {
    const totalPages = Math.ceil(attemptsHistory.length / historyPageSize) || 1;
    const validPage = Math.min(Math.max(1, historyPage), totalPages);
    const startIndex = (validPage - 1) * historyPageSize;
    const paginatedItems = attemptsHistory.slice(startIndex, startIndex + historyPageSize);
    const startItem = startIndex + 1;
    const endItem = Math.min(validPage * historyPageSize, attemptsHistory.length);
    return { totalPages, validPage, startIndex, paginatedItems, startItem, endItem };
  }, [attemptsHistory, historyPage]);

  // ─── C. Helper to verify if AI mentorship results have already been generated/fetched ───
  const checkHasAi = useCallback((rep: any): boolean => {
    if (!rep) return false;
    return Boolean(
      rep?.llm_insight?.executive_summary ||
      rep?.llm_insight?.study_plan_tasks?.length ||
      rep?.ai_cognitive_insights?.executive_summary ||
      rep?.ai_cognitive_insights?.study_plan_tasks?.length ||
      rep?.ai_cognitive_insights?.actionable_study_tasks?.length ||
      rep?.part_2_exam_macro_scorecard?.mentorship_insight?.executive_summary ||
      rep?.part_2_exam_macro_scorecard?.mentorship_insight?.study_plan_tasks?.length ||
      rep?.part_2_exam_macro_scorecard?.actionable_tasks?.length ||
      rep?.part_2_exam_macro_scorecard?.ai_cognitive_insights?.executive_summary ||
      rep?.part_3_aggregated_user_report?.mentorship_insight?.executive_summary ||
      rep?.part_3_aggregated_user_report?.mentorship_insight?.study_plan_tasks?.length ||
      rep?.part_3_aggregated_user_report?.actionable_tasks?.length ||
      rep?.part_3_aggregated_user_report?.ai_cognitive_insights?.executive_summary ||
      (rep?.llm_insight && typeof rep.llm_insight === 'object' && Object.keys(rep.llm_insight).length > 0)
    );
  }, []);

  // ─── C2. Memoized hasAi badge ───
  const hasAi = useMemo(() => checkHasAi(report), [report, checkHasAi]);

  // ─── D. Memoized attempt switcher data ───
  const attemptSwitcherData = useMemo(() => {
    if (selectedAttemptId === 'CUMULATIVE_ALL') return null;
    const currentAtt = attemptsHistory.find((a) => String(a.attempt_id) === String(selectedAttemptId));
    if (!currentAtt) return null;
    const sameExamAttempts = examAttemptsMap.get(String(currentAtt.exam_id)) || [];
    if (sameExamAttempts.length <= 1) return null;
    return { currentAtt, sameExamAttempts };
  }, [selectedAttemptId, attemptsHistory, examAttemptsMap]);

  // ─── E. Navigation & action callbacks ───
  const handleRetryEvaluation = useCallback(async () => {
    if (!selectedAttemptId || selectedAttemptId === 'CUMULATIVE_ALL') return;
    setIsRetrying(true);
    setError(null);
    try {
      await retryAttemptEvaluation(selectedAttemptId);
      setReloadTrigger((prev) => prev + 1);
    } catch (err: any) {
      setError(err.message || 'Failed to trigger evaluation retry.');
    } finally {
      setIsRetrying(false);
    }
  }, [selectedAttemptId]);

  const handleViewSingleExam = useCallback((attemptId: number | string) => {
    setSearchParams({ attemptId: String(attemptId) });
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, [setSearchParams]);

  // 1. Fetch user's attempt history on mount (using server-side status filter)
  useEffect(() => {
    async function loadAttemptHistory() {
      setIsHistoryLoading(true);
      try {
        const history = await listCandidateAttempts({ page: 1, limit: 100, status: 'SUBMITTED,EVALUATED' });
        const completed = history.filter(
          (a) => a.status === 'COMPLETED' || a.status === 'EVALUATED' || a.status === 'SUBMITTED' || a.status === 'AUTO_SUBMITTED' || a.status === 'FAILED'
        );
        setAttemptsHistory(completed);
      } catch (err) {
        console.warn('Failed to load candidate attempt history for analytics page:', err);
      } finally {
        setIsHistoryLoading(false);
      }
    }

    loadAttemptHistory();
  }, []);

  // 2. Fetch specific reports whenever selectedAttemptId changes
  useEffect(() => {
    const targetId = selectedAttemptId || 'CUMULATIVE_ALL';
    let isCancelled = false;
    let aiPollTimeoutId: ReturnType<typeof setTimeout> | null = null;

    async function fetchReportWithPolling() {
      setIsLoading(true);
      setError(null);

      // Handle All Exams Cumulative Profile
      if (targetId === 'CUMULATIVE_ALL') {
        try {
          const cumRep = await getUserCumulativeAggregateReport();
          if (isCancelled) return;
          setCumulativeLocked(Boolean(cumRep?.analysis_locked));
          if (cumRep?.analysis_locked) {
            setReport(null);
          } else if (cumRep) {
            setReport(cumRep);
          } else {
            setError('Failed to synthesize cumulative report.');
          }
        } catch (err: any) {
          if (!isCancelled) setError(err.message || 'Failed to load cumulative report.');
        } finally {
          if (!isCancelled) {
            setIsLoading(false);
            setIsEvaluating(false);
          }
        }
        return;
      }

      // Validate numeric attempt ID
      let numId = parseInt(String(targetId), 10);
      
      // If the ID is a guest attempt, try to recover the synced numeric ID from sessionStorage
      if (isNaN(numId) && String(targetId).startsWith('guest-attempt-')) {
        const syncedId = sessionStorage.getItem('latest_synced_attempt_id');
        if (syncedId) {
          numId = parseInt(syncedId, 10);
          setSearchParams({ attemptId: syncedId }, { replace: true });
        } else {
          setError(`Guest attempt not synced. Please take a practice exam to generate a report.`);
          setIsLoading(false);
          setIsEvaluating(false);
          return;
        }
      }

      if (isNaN(numId)) {
        setError(`Invalid attempt ID '${targetId}'.`);
        setIsLoading(false);
        setIsEvaluating(false);
        return;
      }

      try {
        // Step 1: Check status via lightweight polling endpoint
        const initialStatus = await getAttemptEvaluationStatus(numId);

        if (initialStatus && (initialStatus.is_failed || initialStatus.status === 'FAILED')) {
          setError(initialStatus.message || 'Psychometric evaluation failed for this attempt. Please click Retry below to re-evaluate.');
          setIsEvaluating(false);
          setIsLoading(false);
          return;
        }

        if (initialStatus && !initialStatus.is_ready && initialStatus.status !== 'COMPLETED' && initialStatus.status !== 'EVALUATED') {
          setIsEvaluating(true);
          setEvalProgress(initialStatus.progress_percentage || 40);

          // Long-polling loop with delay strictly AFTER previous response completes
          const isReady = await pollAttemptReportUntilReady(
            numId,
            (statusUpdate) => {
              if (isCancelled) return;
              setEvalProgress(statusUpdate.progress_percentage || 60);
            },
            30,
            6000,
            () => isCancelled
          );

          if (isCancelled) return;
          setIsEvaluating(false);

          if (!isReady) {
            const checkLatest = await getAttemptEvaluationStatus(numId);
            if (checkLatest && (checkLatest.is_failed || checkLatest.status === 'FAILED')) {
              setError(checkLatest.message || 'Psychometric evaluation failed. Please click Retry below.');
            } else {
              setError('The psychometric evaluation is taking longer than expected. You can click Retry or refresh later.');
            }
            setIsLoading(false);
            return;
          }
        } else {
          setIsEvaluating(false);
        }

        // Step 2: Fetch structured JSON report
        const loadedReport = await getPsychometricReportJson(numId);

        if (isCancelled) return;

        if (loadedReport) {
          setReport(loadedReport);

          // Check if AI results are ALREADY present in the report
          const alreadyHasAi = checkHasAi(loadedReport);

          // If AI phase is still generating in background (no AI results yet), poll with a strict bounded retry count
          // (free-plan reports have no AI summary to wait for)
          if (targetId !== 'CUMULATIVE_ALL' && !alreadyHasAi && !loadedReport.analysis_locked) {
            let aiPollCount = 0;
            const maxAiPolls = 4; // Bounded: stops after max 4 checks, never loops infinitely
            const pollIntervalMs = 6000;

            const pollAiInsight = async () => {
              if (isCancelled || aiPollCount >= maxAiPolls) return;
              aiPollCount++;
              try {
                const refreshedReport = await getPsychometricReportJson(numId);
                if (refreshedReport && !isCancelled) {
                  if (checkHasAi(refreshedReport)) {
                    // AI Phase completed! Update report and STOP polling immediately.
                    setReport(refreshedReport);
                    return;
                  }
                }
              } catch {
                // Ignore transient errors
              }

              // Only continue if not cancelled and still under maxAiPolls
              if (!isCancelled && aiPollCount < maxAiPolls) {
                aiPollTimeoutId = setTimeout(pollAiInsight, pollIntervalMs);
              }
            };

            aiPollTimeoutId = setTimeout(pollAiInsight, pollIntervalMs);
          }
        } else {
          setError('Report is currently compiling in background. Please refresh in a moment.');
        }
      } catch (err: any) {
        if (!isCancelled) {
          setError(err.message || 'Failed to load psychometric report.');
        }
      } finally {
        if (!isCancelled) {
          setIsLoading(false);
          setIsEvaluating(false);
        }
      }
    }

    fetchReportWithPolling();

    return () => {
      isCancelled = true;
      if (aiPollTimeoutId !== null) {
        clearTimeout(aiPollTimeoutId);
      }
    };
  }, [selectedAttemptId, reloadTrigger]);

  const [isDownloading, setIsDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  // One test's full report only: the all-exams page has no PDF, and a locked report has no analysis to download
  const canDownload =
    Boolean(report) && !isLoading && !isEvaluating && Boolean(selectedAttemptId) &&
    selectedAttemptId !== 'CUMULATIVE_ALL' && !(report as any)?.analysis_locked;

  useEffect(() => setDownloadError(null), [selectedAttemptId]);

  const handleDownloadReport = async () => {
    setIsDownloading(true);
    setDownloadError(null);
    try {
      await downloadAttemptReportPdf(selectedAttemptId);
    } catch (err: any) {
      setDownloadError(err.message || 'Could not download the report. Please try again.');
    } finally {
      setIsDownloading(false);
    }
  };

  return (
    <StudentLayout pageTitle="Deep Analytics">
      {/* Header */}
      <section
        style={{
          ...headerSectionStyle,
          padding: isMobile ? '16px 14px' : '20px 24px',
          marginBottom: isMobile ? 14 : 18,
          gap: 8,
        }}
      >
        <div>
          {selectedAttemptId !== 'CUMULATIVE_ALL' && (
            <button
              type="button"
              onClick={() => setSearchParams({})}
              style={{
                background: 'none',
                border: 'none',
                padding: 0,
                marginBottom: 6,
                color: 'var(--primary-red)',
                fontWeight: 700,
                fontSize: 13,
                cursor: 'pointer',
              }}
            >
              ← All exams overview
            </button>
          )}
          <h1
            style={{
              fontSize: isMobile ? 20 : 24,
              fontWeight: 800,
              color: 'var(--text-primary)',
              margin: '0 0 4px 0',
              lineHeight: 1.25,
            }}
          >
            {selectedAttemptId === 'CUMULATIVE_ALL'
              ? 'Your performance across all exams'
              : attemptsHistory.find((a) => a.attempt_id === selectedAttemptId)?.exam_name || 'Exam report'}
          </h1>
          <p style={{ fontSize: isMobile ? 13 : 14, color: 'var(--text-muted)', margin: 0, lineHeight: 1.5 }}>
            {selectedAttemptId === 'CUMULATIVE_ALL'
              ? 'How you are doing overall, where you are improving, and what to study next.'
              : 'How you did in this exam and what to work on next.'}
          </p>
          {/* Free plan reports have no AI study plan, so don't promise one */}
          {!isLoading && !hasAi && !cumulativeLocked && !(report as any)?.analysis_locked && (
            <div style={{ ...hasAiWrapperStyle, marginTop: 10 }}>
              <span style={aiBadgePendingStyle}>
                <Loader2 size={14} className="animate-spin" color="#D97706" />
                Preparing your personalised study plan…
              </span>
            </div>
          )}
        </div>
        {canDownload && (
          <div style={{ width: isMobile ? '100%' : 'auto' }}>
            <button
              type="button"
              onClick={handleDownloadReport}
              disabled={isDownloading}
              style={{ ...downloadBtnStyle, width: isMobile ? '100%' : 'auto', opacity: isDownloading ? 0.7 : 1, cursor: isDownloading ? 'wait' : 'pointer' }}
            >
              {isDownloading ? <Loader2 size={17} className="animate-spin" /> : <Download size={17} />}
              {isDownloading ? 'Preparing PDF…' : 'Download report'}
            </button>
            {downloadError && (
              <p role="alert" style={{ margin: '8px 0 0', fontSize: 13, color: '#DC2626', maxWidth: 260 }}>{downloadError}</p>
            )}
          </div>
        )}
      </section>

      {/* Per-Exam Attempt Switcher */}
      {attemptSwitcherData && (
        <div
          style={{
            ...attemptSwitcherStyle,
            padding: isMobile ? '12px 14px' : '14px 20px',
            flexDirection: isMobile ? 'column' : 'row',
            alignItems: isMobile ? 'stretch' : 'center',
            gap: isMobile ? 10 : 12,
          }}
        >
          <div style={attemptSwitcherLabelStyle}>
            <span style={attemptSwitcherTitleStyle}>
              You took this exam {attemptSwitcherData.sameExamAttempts.length} times
            </span>
          </div>
          <div
            style={{
              ...attemptSwitcherControlStyle,
              flexDirection: isMobile ? 'column' : 'row',
              alignItems: isMobile ? 'stretch' : 'center',
              width: isMobile ? '100%' : 'auto',
              gap: isMobile ? 6 : 8,
            }}
          >
            <span style={attemptSwitcherHintStyle}>Switch Attempt:</span>
            <select
              value={selectedAttemptId}
              onChange={(e) => handleViewSingleExam(e.target.value)}
              style={{
                ...attemptSwitcherSelectStyle,
                width: isMobile ? '100%' : 'auto',
                minHeight: isMobile ? 44 : 'auto',
                padding: isMobile ? '10px 14px' : '6px 14px',
                fontSize: isMobile ? 13 : 12.5,
              }}
            >
              {attemptSwitcherData.sameExamAttempts.map((att, idx) => (
                <option key={att.attempt_id} value={att.attempt_id}>
                  Attempt #{attemptSwitcherData.sameExamAttempts.length - idx} • {new Date(att.started_at).toLocaleDateString()} — Score: {att.total_score}/{att.max_possible_score}
                </option>
              ))}
            </select>
          </div>
        </div>
      )}

      {/* No Exams Taken Empty State Screen */}
      {!isHistoryLoading && attemptsHistory.length === 0 ? (
        <div
          style={{
            ...emptyStateContainerStyle,
            padding: isMobile ? '32px 16px' : isTabletOrBelow ? '48px 24px' : '64px 32px',
            maxWidth: isMobile ? '100%' : 640,
            margin: isMobile ? '16px auto' : '40px auto',
          }}
        >
          <div
            style={{
              ...emptyStateIconStyle,
              width: isMobile ? 60 : 80,
              height: isMobile ? 60 : 80,
              fontSize: isMobile ? 28 : 36,
            }}
          >
            📊
          </div>

          <h2
            style={{
              fontSize: isMobile ? 19 : 24,
              fontWeight: 800,
              color: 'var(--text-primary)',
              margin: 0,
            }}
          >
            No Exam Analytics Available Yet
          </h2>

          <p
            style={{
              fontSize: isMobile ? 13.5 : 15,
              color: 'var(--text-muted)',
              lineHeight: 1.6,
              maxWidth: 500,
              margin: 0,
            }}
          >
            You haven't completed any practice tests or mock exams yet. Take your first exam to unlock deep Performance Analytics, Subject Mastery Heatmaps, Speed-Accuracy Matrix, and AIR Rank Predictions!
          </p>

          <div
            style={{
              display: 'flex',
              gap: 14,
              marginTop: 12,
              flexDirection: isMobile ? 'column' : 'row',
              width: isMobile ? '100%' : 'auto',
              justifyContent: 'center',
            }}
          >
            <button
              onClick={() => (window.location.href = '/practice-exam')}
              style={{
                ...emptyStateCTAStyle,
                width: isMobile ? '100%' : 'auto',
                minHeight: 46,
                justifyContent: 'center',
              }}
            >
              <span>✍️ Take Practice Exam Now</span>
            </button>
          </div>
        </div>
      ) : (
        <>
          {/* A specific test's report: simple "Preparing your report" loader while it loads or is evaluated */}
          {isEvaluating && <ReportPreparingLoader progress={evalProgress} />}
          {isLoading && !isEvaluating && selectedAttemptId && selectedAttemptId !== 'CUMULATIVE_ALL' && (
            <ReportPreparingLoader />
          )}

          {/* Loading Skeleton (all-exams summary) */}
          {isLoading && !isEvaluating && (!selectedAttemptId || selectedAttemptId === 'CUMULATIVE_ALL') && (
            <div style={skeletonWrapperStyle}>
              <PerformanceAnalyticsSkeleton />
            </div>
          )}

          {/* Error / Processing Banner */}
          {error && !isEvaluating && (
            <div
              style={{
                ...errorBannerStyle,
                padding: isMobile ? '14px 14px' : '20px 24px',
                flexDirection: isMobile ? 'column' : 'row',
                alignItems: isMobile ? 'stretch' : 'center',
                gap: isMobile ? 14 : 16,
              }}
            >
              <div style={errorBannerContentStyle}>
                <AlertCircle size={24} color="var(--primary-red)" style={{ flexShrink: 0 }} />
                <div style={errorBannerTextStyle}>
                  <strong style={errorBannerLabelStyle}>Evaluation Notice: </strong>
                  <span>{error}</span>
                </div>
              </div>

              {selectedAttemptId && selectedAttemptId !== 'CUMULATIVE_ALL' && (
                <button
                  onClick={handleRetryEvaluation}
                  disabled={isRetrying}
                  style={{
                    ...retryBtnStyle,
                    width: isMobile ? '100%' : 'auto',
                    minHeight: 44,
                    justifyContent: 'center',
                    cursor: isRetrying ? 'not-allowed' : 'pointer',
                    opacity: isRetrying ? 0.7 : 1,
                  }}
                >
                  <RefreshCw size={16} className={isRetrying ? 'animate-spin' : ''} />
                  <span>{isRetrying ? 'Retrying Evaluation...' : 'Retry Evaluation'}</span>
                </button>
              )}
            </div>
          )}

          {/* Free questions used up: the all-tests analysis is locked; single tests keep their score and answer review */}
          {cumulativeLocked && !report && (!selectedAttemptId || selectedAttemptId === 'CUMULATIVE_ALL') && !isLoading && (
            <div
              style={{
                padding: isMobile ? 16 : 24,
                margin: '16px 0',
                borderRadius: 'var(--radius)',
                border: '1px solid #FDE68A',
                backgroundColor: '#FFFBEB',
              }}
            >
              <h2 style={{ fontSize: 18, fontWeight: 800, margin: '0 0 8px', color: '#B45309' }}>Analytics is locked</h2>
              <p style={{ fontSize: 14, lineHeight: 1.55, color: 'var(--text-secondary)', margin: '0 0 14px' }}>
                You've used all your free questions. Pick a test from the list below to see its score, answers and
                explanations, or subscribe for analysis across all your tests: subject and topic trends, strengths and weak areas.
              </p>
              <a href="/billing" style={{ display: 'inline-block', padding: '10px 18px', borderRadius: 'var(--radius)', backgroundColor: 'var(--primary-red)', color: '#fff', fontWeight: 700, fontSize: 14, textDecoration: 'none' }}>
                See plans
              </a>
            </div>
          )}

          {/* Live Saved Psychometric Report View */}
          {report ? (
            <PsychometricReportView
              report={report}
            />
          ) : (
            !isLoading && !isEvaluating && !cumulativeLocked && (
              <div
                style={{
                  ...noReportContainerStyle,
                  padding: isMobile ? '28px 14px' : isTabletOrBelow ? '36px 20px' : 48,
                  maxWidth: isMobile ? '100%' : 680,
                  margin: isMobile ? '16px auto' : '32px auto',
                }}
              >
                <div style={noReportIconStyle}>
                  ⚠️
                </div>

                <h2
                  style={{
                    fontSize: isMobile ? 18 : 22,
                    fontWeight: 800,
                    color: 'var(--text-primary)',
                    margin: 0,
                  }}
                >
                  Unable to Generate Report
                </h2>

                <p
                  style={{
                    fontSize: isMobile ? 13.5 : 14.5,
                    color: 'var(--text-muted)',
                    lineHeight: 1.6,
                    maxWidth: 520,
                    margin: 0,
                  }}
                >
                  No evaluated telemetry or psychometric data is available for this exam attempt yet. Complete and submit a practice exam or mock test to generate your 12-matrix diagnostic report.
                </p>

                <div
                  style={{
                    display: 'flex',
                    gap: 12,
                    marginTop: 12,
                    flexDirection: isMobile ? 'column' : 'row',
                    width: isMobile ? '100%' : 'auto',
                    justifyContent: 'center',
                  }}
                >
                  <button
                    type="button"
                    onClick={() => window.location.reload()}
                    style={{
                      ...refreshBtnStyle,
                      width: isMobile ? '100%' : 'auto',
                      minHeight: 44,
                    }}
                  >
                    ↻ Refresh Analysis
                  </button>

                  <button
                    type="button"
                    onClick={() => (window.location.href = '/practice')}
                    style={{
                      ...practiceExamBtnStyle,
                      width: isMobile ? '100%' : 'auto',
                      minHeight: 44,
                    }}
                  >
                    Take a Practice Exam →
                  </button>
                </div>
              </div>
            )
          )}
          {selectedAttemptId === 'CUMULATIVE_ALL' && !cumulativeLocked && attemptsHistory.length > 1 && <SpeedNegativeTrends />}
          {/* Completed Exam History Quick-Access Table/Cards (When in Cumulative Mode) */}
          {selectedAttemptId === 'CUMULATIVE_ALL' && attemptsHistory.length > 0 && (
            <section
              style={{
                ...historyTableSectionStyle,
                padding: isMobile ? '16px 12px' : isTabletOrBelow ? '20px 16px' : 24,
                marginTop: isMobile ? 16 : 24,
                marginBottom: isMobile ? 16 : 24,
              }}
            >
              <div style={historyTableHeaderStyle}>
                <div>
                  <h3
                    style={{
                      fontSize: isMobile ? 15 : 16,
                      fontWeight: 800,
                      margin: '0 0 4px 0',
                      color: 'var(--text-primary)',
                      display: 'flex',
                      alignItems: 'center',
                      gap: 8,
                    }}
                  >
                    <BarChart3 size={18} color="var(--primary-red)" /> Your completed tests ({attemptsHistory.length})
                  </h3>
                  <p
                    style={{
                      fontSize: isMobile ? 12 : 12.5,
                      color: 'var(--text-muted)',
                      margin: 0,
                    }}
                  >
                    Open any test to see the right answers, explanations and where you lost marks.
                  </p>
                </div>
              </div>

              {/* ─── Responsive View: Stacked Cards on Mobile (<768px), Table on Desktop/Tablet (≥768px) ─── */}
              {isSmallScreen ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                  {paginationData.paginatedItems.map((att, idx) => {
                    const globalIdx = paginationData.startIndex + idx;
                    const sameExamList = examAttemptsMap.get(String(att.exam_id)) || [att];
                    const attemptIndex = sameExamList.findIndex((a) => a.attempt_id === att.attempt_id);
                    const attemptNum = sameExamList.length - attemptIndex;

                    return (
                      <div
                        key={att.attempt_id}
                        style={{
                          padding: '14px 14px',
                          backgroundColor: 'var(--bg-subtle)',
                          border: '1px solid var(--border-default)',
                          borderRadius: 'var(--radius)',
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 12,
                        }}
                      >
                        {/* Card Top: Index, Exam Name, Attempt Badge & Mode */}
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', flex: 1 }}>
                            <span style={{ fontWeight: 800, color: 'var(--primary-red)', fontSize: 13 }}>#{globalIdx + 1}</span>
                            <span style={{ fontWeight: 700, color: 'var(--text-primary)', fontSize: 14 }}>{att.exam_name}</span>
                            {sameExamList.length > 1 && (
                              <span style={attemptBadgeStyle}>
                                Attempt #{attemptNum}
                              </span>
                            )}
                          </div>
                          <span
                            style={{
                              fontSize: 10.5,
                              fontWeight: 700,
                              padding: '2px 7px',
                              borderRadius: 'var(--radius)',
                              backgroundColor: att.mode === 'FULL_MOCK' ? 'rgba(var(--primary-red-rgb), 0.12)' : 'rgba(16, 185, 129, 0.12)',
                              color: att.mode === 'FULL_MOCK' ? 'var(--primary-red)' : '#3A8B53',
                              flexShrink: 0,
                            }}
                          >
                            {formatEnum(att.mode)}
                          </span>
                        </div>

                        {/* Card Metrics Grid */}
                        <div
                          style={{
                            display: 'grid',
                            gridTemplateColumns: 'repeat(3, 1fr)',
                            gap: 8,
                            padding: '8px 0',
                            borderTop: '1px solid var(--border-default)',
                            borderBottom: '1px solid var(--border-default)',
                          }}
                        >
                          <div>
                            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 2 }}>Date</div>
                            <div style={{ fontSize: 12.5, color: 'var(--text-primary)', fontWeight: 600 }}>
                              {new Date(att.started_at).toLocaleDateString()}
                            </div>
                          </div>
                          <div>
                            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 2 }}>Score</div>
                            <div style={{ fontSize: 12.5, fontWeight: 800 }}>
                              <span style={{ color: Number(att.total_score) >= 92 ? '#3A8B53' : 'var(--primary-red)' }}>
                                {att.total_score}
                              </span>
                              <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>/{att.max_possible_score}</span>
                            </div>
                          </div>
                          <div>
                            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 2 }}>Questions</div>
                            <div style={{ fontSize: 12.5, color: 'var(--text-primary)', fontWeight: 600 }}>
                              {att.total_questions} Qs
                            </div>
                          </div>
                        </div>

                        {/* Full-width Touch-Friendly Button */}
                        <button
                          onClick={() => handleViewSingleExam(att.attempt_id)}
                          style={{
                            ...viewReportBtnStyle,
                            width: '100%',
                            minHeight: 42,
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            fontSize: 13,
                          }}
                        >
                          View Exam Report →
                        </button>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div style={tableContainerStyle}>
                  <table style={tableStyle}>
                    <thead>
                      <tr style={theadRowStyle}>
                        <th style={thStyle}>#</th>
                        <th style={thStyle}>Test</th>
                        <th style={thStyle}>Mode</th>
                        <th style={thStyle}>Date</th>
                        <th style={thStyle}>Marks you got / Total marks</th>
                        <th style={thStyle}>Questions</th>
                        <th style={thRightStyle}>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {paginationData.paginatedItems.map((att, idx) => {
                        const globalIdx = paginationData.startIndex + idx;
                        const sameExamList = examAttemptsMap.get(String(att.exam_id)) || [att];
                        const attemptIndex = sameExamList.findIndex((a) => a.attempt_id === att.attempt_id);
                        const attemptNum = sameExamList.length - attemptIndex;

                        return (
                          <tr
                            key={att.attempt_id}
                            style={tbodyRowStyle}
                          >
                            <td style={tdIndexStyle}>{globalIdx + 1}</td>
                            <td style={tdNameStyle}>
                              <div style={tdNameInnerStyle}>
                                <span>{att.exam_name}</span>
                                {sameExamList.length > 1 && (
                                  <span style={attemptBadgeStyle}>
                                    Attempt #{attemptNum}
                                  </span>
                                )}
                              </div>
                            </td>
                            <td style={tdCellStyle}>
                              <span
                                style={{
                                  fontSize: 11,
                                  fontWeight: 700,
                                  padding: '3px 8px',
                                  borderRadius: 'var(--radius)',
                                  backgroundColor: att.mode === 'FULL_MOCK' ? 'rgba(var(--primary-red-rgb), 0.12)' : 'rgba(16, 185, 129, 0.12)',
                                  color: att.mode === 'FULL_MOCK' ? 'var(--primary-red)' : '#3A8B53',
                                }}
                              >
                                {formatEnum(att.mode)}
                              </span>
                            </td>
                            <td style={tdMutedStyle}>
                              {new Date(att.started_at).toLocaleDateString()}
                            </td>
                            <td style={tdScoreStyle}>
                              <span style={{ color: Number(att.total_score) >= 92 ? '#3A8B53' : 'var(--primary-red)' }}>
                                {att.total_score}
                              </span>{' '}
                              <span style={tdScoreMaxStyle}>/ {att.max_possible_score} Marks</span>
                            </td>
                            <td style={tdMutedStyle}>
                              {att.total_questions} Questions
                            </td>
                            <td style={tdActionStyle}>
                              <button
                                onClick={() => handleViewSingleExam(att.attempt_id)}
                                style={viewReportBtnStyle}
                              >
                                View Exam Report →
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}

              {/* Pagination Controls */}
              {attemptsHistory.length > historyPageSize && (
                isSmallScreen ? (
                  /* Mobile Compact Pagination */
                  <div
                    style={{
                      ...paginationWrapperStyle,
                      flexDirection: 'column',
                      gap: 12,
                      alignItems: 'stretch',
                    }}
                  >
                    <div style={{ ...paginationInfoStyle, textAlign: 'center' }}>
                      Page <strong style={{ color: 'var(--text-primary)' }}>{paginationData.validPage}</strong> of <strong style={{ color: 'var(--text-primary)' }}>{paginationData.totalPages}</strong> ({attemptsHistory.length} attempts)
                    </div>

                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
                      <button
                        disabled={historyPage <= 1}
                        onClick={() => setHistoryPage((p) => Math.max(1, p - 1))}
                        style={{
                          minHeight: 44,
                          padding: '10px 16px',
                          borderRadius: 'var(--radius)',
                          border: '1px solid var(--border-default)',
                          backgroundColor: historyPage <= 1 ? 'transparent' : 'var(--bg-subtle)',
                          color: historyPage <= 1 ? 'var(--text-muted)' : 'var(--text-primary)',
                          cursor: historyPage <= 1 ? 'not-allowed' : 'pointer',
                          fontSize: 13,
                          fontWeight: 700,
                          opacity: historyPage <= 1 ? 0.5 : 1,
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                        }}
                      >
                        ← Previous
                      </button>

                      <button
                        disabled={historyPage >= paginationData.totalPages}
                        onClick={() => setHistoryPage((p) => Math.min(paginationData.totalPages, p + 1))}
                        style={{
                          minHeight: 44,
                          padding: '10px 16px',
                          borderRadius: 'var(--radius)',
                          border: '1px solid var(--border-default)',
                          backgroundColor: historyPage >= paginationData.totalPages ? 'transparent' : 'var(--bg-subtle)',
                          color: historyPage >= paginationData.totalPages ? 'var(--text-muted)' : 'var(--text-primary)',
                          cursor: historyPage >= paginationData.totalPages ? 'not-allowed' : 'pointer',
                          fontSize: 13,
                          fontWeight: 700,
                          opacity: historyPage >= paginationData.totalPages ? 0.5 : 1,
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                        }}
                      >
                        Next →
                      </button>
                    </div>
                  </div>
                ) : (
                  /* Desktop / Tablet Full Pagination */
                  <div style={paginationWrapperStyle}>
                    <div style={paginationInfoStyle}>
                      Showing <strong style={{ color: 'var(--text-primary)' }}>{paginationData.startItem} - {paginationData.endItem}</strong> of <strong style={{ color: 'var(--text-primary)' }}>{attemptsHistory.length}</strong> attempts
                    </div>

                    <div style={paginationControlsStyle}>
                      <button
                        disabled={historyPage <= 1}
                        onClick={() => setHistoryPage((p) => Math.max(1, p - 1))}
                        style={{
                          minHeight: 36,
                          padding: '6px 12px',
                          borderRadius: 'var(--radius)',
                          border: '1px solid var(--border-default)',
                          backgroundColor: historyPage <= 1 ? 'transparent' : 'var(--bg-subtle)',
                          color: historyPage <= 1 ? 'var(--text-muted)' : 'var(--text-primary)',
                          cursor: historyPage <= 1 ? 'not-allowed' : 'pointer',
                          fontSize: 12,
                          fontWeight: 700,
                          opacity: historyPage <= 1 ? 0.5 : 1,
                        }}
                      >
                        ← Previous
                      </button>

                      {Array.from({ length: paginationData.totalPages }, (_, i) => i + 1).map((pageNum) => (
                        <button
                          key={`page_${pageNum}`}
                          onClick={() => setHistoryPage(pageNum)}
                          style={{
                            minHeight: 36,
                            minWidth: 36,
                            padding: '6px 11px',
                            borderRadius: 'var(--radius)',
                            border: pageNum === historyPage ? '1px solid var(--primary-red)' : '1px solid var(--border-default)',
                            backgroundColor: pageNum === historyPage ? 'var(--primary-red)' : 'var(--bg-subtle)',
                            color: pageNum === historyPage ? 'var(--bg-card)' : 'var(--text-primary)',
                            cursor: 'pointer',
                            fontSize: 12,
                            fontWeight: 700,
                          }}
                        >
                          {pageNum}
                        </button>
                      ))}

                      <button
                        disabled={historyPage >= paginationData.totalPages}
                        onClick={() => setHistoryPage((p) => Math.min(paginationData.totalPages, p + 1))}
                        style={{
                          minHeight: 36,
                          padding: '6px 12px',
                          borderRadius: 'var(--radius)',
                          border: '1px solid var(--border-default)',
                          backgroundColor: historyPage >= paginationData.totalPages ? 'transparent' : 'var(--bg-subtle)',
                          color: historyPage >= paginationData.totalPages ? 'var(--text-muted)' : 'var(--text-primary)',
                          cursor: historyPage >= paginationData.totalPages ? 'not-allowed' : 'pointer',
                          fontSize: 12,
                          fontWeight: 700,
                          opacity: historyPage >= paginationData.totalPages ? 0.5 : 1,
                        }}
                      >
                        Next →
                      </button>
                    </div>
                  </div>
                )
              )}
            </section>
          )}

        </>
      )}
    </StudentLayout>
  );
}
