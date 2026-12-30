import {
  UploadExamPayload,
  UploadExamResponse,
  StartExamRequest,
  StartExamResponse,
  QuestionNavResponse,
  SaveResponseRequest,
  SaveResponseResponse,
  RevealAnswerResponse,
  HeartbeatRequest,
  HeartbeatResponse,
  ExamStatusResponse,
  SubmitExamRequest,
  SubmitExamResponse,
  PsychometricReport,
} from '../types/exam';
import { guardedFetch } from '../utils/apiGuard';
import { cleanExamTitle } from '../utils/formatEnum';

const API_BASE_URL = '/api/v1';

function getAuthHeaders(customToken?: string): Record<string, string> {
  const token = customToken || localStorage.getItem('access_token');
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
}

export async function uploadExamPaper({
  examName,
  year,
  paperType,
  set_code = 'SET_A',
  exam_type,
  exam_type_id,
  conflict_resolution,
  paper_mode = 'EXAM_WISE',
  marks_per_question,
  negative_marks_per_question,
  file,
}: UploadExamPayload & { set_code?: string }): Promise<UploadExamResponse> {
  const token = localStorage.getItem('access_token');
  const headers: Record<string, string> = {};
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const formData = new FormData();
  formData.append('paper_mode', paper_mode);
  if (paper_mode === 'EXAM_WISE') {
    // A mixed bank sends none of these: each question carries its own exam and year
    formData.append('exam_name', examName);
    formData.append('year', year);
    formData.append('paper_type', paperType);
    formData.append('set_code', set_code || 'SET_A');
    if (exam_type) formData.append('exam_type', exam_type);
    if (exam_type_id) formData.append('exam_type_id', String(exam_type_id));
  }
  if (conflict_resolution) formData.append('conflict_resolution', conflict_resolution);
  if (marks_per_question !== undefined) formData.append('marks_per_question', String(marks_per_question));
  if (negative_marks_per_question !== undefined) formData.append('negative_marks_per_question', String(negative_marks_per_question));
  formData.append('file', file);

  const response = await guardedFetch(`${API_BASE_URL}/exams/upload`, {
    method: 'POST',
    headers,
    body: formData,
  });

  const result = await response.json();
  if (!response.ok) {
    const errorMsg = typeof result.detail === 'string'
      ? result.detail
      : result.detail?.message || result.message || 'Server error occurred during file upload.';
    const error: any = new Error(errorMsg);
    error.status = response.status;
    error.payload = typeof result.detail === 'object' ? result.detail : result;
    throw error;
  }

  invalidateExamCatalogCache();
  return result;
}


/** 1. Start Exam Attempt */
export async function startExamAttempt(payload: StartExamRequest): Promise<StartExamResponse> {
  const response = await guardedFetch(`${API_BASE_URL}/attempts/start`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || 'Failed to start exam session.');
  }
  return data;
}

/** 2. Fetch Question by 1-indexed Question Number */
export async function getQuestionByNumber(
  attemptId: number | string,
  questionNumber: number,
  language: string = 'ENGLISH'
): Promise<QuestionNavResponse> {
  const url = `${API_BASE_URL}/attempts/${encodeURIComponent(attemptId)}/questions/${questionNumber}?language=${encodeURIComponent(language)}`;
  const response = await guardedFetch(url, {
    method: 'GET',
    headers: getAuthHeaders(),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || `Failed to fetch question #${questionNumber}.`);
  }
  return data;
}

/** 3. Save Question Response & Telemetry */
export async function saveQuestionResponse(
  attemptId: number | string,
  payload: SaveResponseRequest
): Promise<SaveResponseResponse> {
  const response = await guardedFetch(`${API_BASE_URL}/attempts/${encodeURIComponent(attemptId)}/responses`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || 'Failed to save question response.');
  }
  return data;
}

/** 4. Reveal Answer (Practice / Revision mode) */
export async function revealQuestionAnswer(
  attemptId: number | string,
  questionId: number | string
): Promise<RevealAnswerResponse> {
  const response = await guardedFetch(`${API_BASE_URL}/attempts/${encodeURIComponent(attemptId)}/reveal/${encodeURIComponent(questionId)}`, {
    method: 'POST',
    headers: getAuthHeaders(),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || 'Failed to reveal answer for question.');
  }
  return data;
}

/** 5. Periodic Exam Heartbeat Sync */
export async function sendExamHeartbeat(
  attemptId: number | string,
  payload: HeartbeatRequest
): Promise<HeartbeatResponse> {
  const response = await guardedFetch(`${API_BASE_URL}/attempts/${encodeURIComponent(attemptId)}/heartbeat`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || 'Failed to sync exam timer heartbeat.');
  }
  return data;
}

/** 6. Get Exam Session Status & Palette (Resume Session) */
export async function getExamAttemptStatus(attemptId: number | string): Promise<ExamStatusResponse> {
  const response = await guardedFetch(`${API_BASE_URL}/attempts/${encodeURIComponent(attemptId)}/status`, {
    method: 'GET',
    headers: getAuthHeaders(),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || 'Failed to fetch exam session status.');
  }
  return data;
}

/** 7. Submit Exam Attempt */
export async function submitExamAttempt(
  attemptId: number | string,
  payload: SubmitExamRequest = { submission_reason: 'USER_CLICKED_SUBMIT' }
): Promise<SubmitExamResponse> {
  const response = await guardedFetch(`${API_BASE_URL}/attempts/${encodeURIComponent(attemptId)}/submit`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || 'Failed to submit exam attempt.');
  }
  return data;
}

/** 8. Get Submitted Attempt Summary Result */
export async function getAttemptResult(attemptId: number | string): Promise<SubmitExamResponse> {
  const response = await guardedFetch(`${API_BASE_URL}/attempts/${encodeURIComponent(attemptId)}/result`, {
    method: 'GET',
    headers: getAuthHeaders(),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || 'Failed to fetch attempt result.');
  }
  return data;
}

/** 9. Fetch Psychometric Diagnostic Report JSON */
export async function getPsychometricReportJson(attemptId: number | string): Promise<PsychometricReport> {
  const response = await guardedFetch(`${API_BASE_URL}/analytics/reports/attempts/${encodeURIComponent(attemptId)}/json`, {
    method: 'GET',
    headers: getAuthHeaders(),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || 'Psychometric report is not yet available or failed to compute.');
  }
  return data;
}

/** Download an attempt's report as a PDF file. */
export async function downloadAttemptReportPdf(attemptId: number | string): Promise<void> {
  const response = await guardedFetch(`${API_BASE_URL}/analytics/reports/attempts/${encodeURIComponent(attemptId)}/pdf`, {
    method: 'GET',
    headers: getAuthHeaders(),
  });
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail;
    throw new Error((typeof detail === 'string' ? detail : detail?.message) || 'Could not download the report. Please try again.');
  }
  const name = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') || '')?.[1] || 'test-report.pdf';
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  // Safari needs the address to stay valid until the save has started
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

export interface ExamItem {
  id: number | string;
  code: string;
  name: string;
  title?: string;
  exam_name?: string;
  exam_type: 'PYQ' | 'STATIC_MOCK' | string;
  stage?: string;
  subject_code?: string;
  source_year?: number;
  paper_set_code?: string;
  total_duration_minutes?: number;
  total_marks?: number;
  total_questions?: number;
  description?: string;
  is_active: boolean;
  status?: string;
}

interface ExamCacheEntry<T> {
  data: T;
  timestamp: number;
}
// Short: the API cache is invalidated on every exam edit, this only dedupes calls within one page load
const EXAM_CACHE_TTL_MS = 30 * 1000;
const listExamsCache = new Map<string, ExamCacheEntry<ExamItem[]>>();
let examsByYearCache: ExamCacheEntry<any> | null = null;

export function invalidateExamCatalogCache(): void {
  listExamsCache.clear();
  examsByYearCache = null;
}

/** 11. Fetch All Available Registered Exams (Cached in-memory for 30 seconds) */
export async function listExams(
  status?: string,
  includeInactive: boolean = false,
  customToken?: string,
  forceRefresh: boolean = false
): Promise<ExamItem[]> {
  const cacheKey = `${status || 'all'}::${includeInactive}::${customToken ? 'auth' : 'anon'}`;
  const now = Date.now();
  if (!forceRefresh) {
    const hit = listExamsCache.get(cacheKey);
    if (hit && (now - hit.timestamp < EXAM_CACHE_TTL_MS)) {
      return hit.data;
    }
  }
  try {
    let url = `${API_BASE_URL}/exams`;
    if (status) {
      url += `?status=${encodeURIComponent(status)}`;
    }
    const response = await guardedFetch(url, {
      method: 'GET',
      headers: getAuthHeaders(customToken),
    });
    if (!response.ok) {
      return [];
    }
    const data = await response.json();
    listExamsCache.set(cacheKey, { data, timestamp: now });
    return data;
  } catch (err) {
    const hit = listExamsCache.get(cacheKey);
    if (hit) return hit.data;
    console.warn('Failed to fetch registered exams:', err);
    return [];
  }
}

export function formatCanonicalExamTitle(exam: ExamItem): string {
  if (exam.name) return cleanExamTitle(exam.name);
  return cleanExamTitle(`${exam.exam_type} ${exam.source_year || ''}`.trim());
}
export interface AttemptHistoryItem {
  attempt_id: number | string;
  exam_id: number | string;
  exam?: ExamItem;
  exam_code?: string;
  exam_name: string;
  mode: string;
  status: 'IN_PROGRESS' | 'SUBMITTED' | 'AUTO_SUBMITTED' | 'EVALUATED' | string;
  total_score: number;
  max_possible_score: number;
  total_questions: number;
  max_duration_seconds?: number;
  started_at: string;
  submitted_at?: string;
}

function cleanAttemptId(attemptId: number | string): number | string {
  if (typeof attemptId === 'number') return attemptId;
  const str = String(attemptId).trim();
  const parsed = parseInt(str, 10);
  return (!isNaN(parsed) && String(parsed) === str) ? parsed : attemptId;
}

/** 12. Fetch Candidate Attempts History with clean pagination */
export async function listCandidateAttempts(
  options?: { page?: number; limit?: number; status?: string; customToken?: string } | string
): Promise<AttemptHistoryItem[]> {
  try {
    let customToken: string | undefined;
    let page = 1;
    let limit = 20;
    let statusFilter: string | undefined;

    if (typeof options === 'string') {
      customToken = options;
    } else if (options && typeof options === 'object') {
      page = options.page || 1;
      limit = options.limit || 20;
      statusFilter = options.status;
      customToken = options.customToken;
    }

    let url = `${API_BASE_URL}/attempts?page=${page}&page_size=${limit}`;
    if (statusFilter) {
      url += `&status_filter=${encodeURIComponent(statusFilter)}`;
    }

    const response = await guardedFetch(url, {
      method: 'GET',
      headers: getAuthHeaders(customToken),
    });
    if (!response.ok) {
      return [];
    }
    const data = await response.json();
    return data.items || (Array.isArray(data) ? data : []);
  } catch (err) {
    console.warn('Failed to fetch candidate attempt history:', err);
    return [];
  }
}

export interface AttemptHistoryPage {
  items: AttemptHistoryItem[];
  total: number;
  totalPages: number;
}

/** One page of the user's Subject-wise simulation attempts, newest first. */
export async function listSubjectWiseAttempts(page: number, pageSize: number): Promise<AttemptHistoryPage> {
  const response = await guardedFetch(
    `${API_BASE_URL}/attempts?subject_wise=true&page=${page}&page_size=${pageSize}`,
    { method: 'GET', headers: getAuthHeaders() }
  );
  if (!response.ok) {
    throw new Error('Failed to load subject-wise tests.');
  }
  const data = await response.json();
  return { items: data.items || [], total: data.total || 0, totalPages: data.total_pages || 1 };
}

export interface DynamicTestFilters {
  dynamic_exams?: string;
  dynamic_years?: string;
  dynamic_subject?: string;
  dynamic_topic?: string;
  dynamic_subtopic?: string;
  /** Comma separated EASY / MEDIUM / HARD; omitted for all levels. */
  dynamic_difficulty?: string;
  /** Comma separated paper sets, e.g. SET_A,SET_B; omitted for all sets. */
  dynamic_sets?: string;
}

/** How many questions a Subject-wise test with these filters can draw from. */
export async function countDynamicQuestions(filters: DynamicTestFilters): Promise<number> {
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([k, v]) => { if (v) params.append(k, v); });
  const response = await guardedFetch(`${API_BASE_URL}/attempts/dynamic-question-count?${params.toString()}`, {
    method: 'GET',
    headers: getAuthHeaders(),
  });
  if (!response.ok) {
    throw new Error('Failed to count matching questions.');
  }
  const data = await response.json();
  return Number(data.count) || 0;
}

export interface ExamAttemptStatusEntry {
  in_progress_attempt_id?: number | string;
  completed_attempt_id?: number | string;
  total_score?: number;
  max_possible_score?: number;
  /** For an in-progress attempt: questions answered so far, and the attempt's question count. */
  in_progress_answered?: number;
  in_progress_total?: number;
}

/** Lightweight per-exam attempt status map, for catalog/listing pages (e.g. PYQ list)
 * that only need status badges — not the full attempt history payload. */
export async function getAttemptStatusByExam(
  customToken?: string
): Promise<Record<string, ExamAttemptStatusEntry>> {
  try {
    const response = await guardedFetch(`${API_BASE_URL}/attempts/status-by-exam`, {
      method: 'GET',
      headers: getAuthHeaders(customToken),
    });
    if (!response.ok) {
      return {};
    }
    return await response.json();
  } catch (err) {
    console.warn('Failed to fetch attempt status summary:', err);
    return {};
  }
}


export async function getAllAttemptQuestionsBulk(
  attemptId: number | string,
  language: string = 'ENGLISH',
  offset: number = 0,
  limit?: number
): Promise<any> {
  // Fetch from FastAPI backend bulk questions endpoint with chunking support
  try {
    let url = `${API_BASE_URL}/attempts/${encodeURIComponent(attemptId)}/questions/bulk?language=${encodeURIComponent(language)}&offset=${offset}`;
    if (limit !== undefined && limit !== null) {
      url += `&limit=${limit}`;
    }
    const response = await guardedFetch(url, {
      method: 'GET',
      headers: getAuthHeaders(),
    });

    if (response.ok) {
      const data = await response.json();
      return {
        questions: data.questions || (Array.isArray(data) ? data : []),
        total_questions: data.total_questions,
        offset: data.offset,
        limit: data.limit,
      };
    }
  } catch (err) {
    console.warn('Failed to fetch bulk questions from API:', err);
  }

  return { questions: [] };
}

export async function prefetchQuestion(attemptId: number | string, qNum: number, lang: string = 'ENGLISH'): Promise<void> {
  try {
    const url = `${API_BASE_URL}/attempts/${encodeURIComponent(attemptId)}/questions/${qNum}?language=${encodeURIComponent(lang)}`;
    fetch(url, {
      method: 'GET',
      headers: getAuthHeaders(),
    }).catch(() => { });
  } catch (_) { }
}

export async function saveQuestionResponsesBatch(attemptId: number | string, payload: any): Promise<any> {
  try {
    const response = await guardedFetch(`${API_BASE_URL}/attempts/${encodeURIComponent(attemptId)}/responses/batch`, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      const errBody = await response.json().catch(() => ({}));
      console.warn('Batch response sync warning:', response.status, errBody);
      return { status: 'FAILED', error: errBody };
    }
    return await response.json();
  } catch (err) {
    console.warn('Network error during saveQuestionResponsesBatch:', err);
    return { status: 'FAILED', error: String(err) };
  }
}

export async function getResponseBatchStatus(attemptId: number | string, batchId: string): Promise<any> {
  try {
    const response = await guardedFetch(`${API_BASE_URL}/attempts/${encodeURIComponent(attemptId)}/responses/batch/${batchId}`, {
      method: 'GET',
      headers: getAuthHeaders(),
    });
    if (!response.ok) {
      return { status: 'PROCESSED' };
    }
    return await response.json();
  } catch (err) {
    console.warn('Network error during getResponseBatchStatus:', err);
    return { status: 'PROCESSED' };
  }
}

export async function getAttemptEvaluationStatus(attemptId: number | string): Promise<any> {
  try {
    const cleanId = cleanAttemptId(attemptId);
    if (String(cleanId) === 'CUMULATIVE_ALL' || isNaN(Number(cleanId))) {
      return { is_ready: true, status: 'COMPLETED' };
    }
    const response = await guardedFetch(`${API_BASE_URL}/analytics/reports/attempts/${encodeURIComponent(cleanId)}/status`, {
      method: 'GET',
      headers: getAuthHeaders(),
    });
    if (!response.ok) {
      return { is_ready: false, status: 'UNKNOWN' };
    }
    return await response.json();
  } catch (err) {
    console.warn('Failed to fetch attempt evaluation status:', err);
    return { is_ready: false, status: 'UNKNOWN' };
  }
}

export async function retryAttemptEvaluation(attemptId: number | string): Promise<any> {
  const cleanId = cleanAttemptId(attemptId);
  const response = await guardedFetch(`${API_BASE_URL}/analytics/reports/attempts/${encodeURIComponent(cleanId)}/retry`, {
    method: 'POST',
    headers: getAuthHeaders(),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(err.detail || 'Failed to retry evaluation.');
  }
  return await response.json();
}

export async function pollAttemptReportUntilReady(
  attemptId: number | string,
  onUpdate: (status: any) => void,
  maxRetries: number = 30,
  delay: number = 6000,
  isCancelled?: () => boolean
): Promise<boolean> {
  const cleanId = cleanAttemptId(attemptId);
  for (let i = 0; i < maxRetries; i++) {
    if (isCancelled && isCancelled()) return false;
    try {
      const status = await getAttemptEvaluationStatus(cleanId);
      if (isCancelled && isCancelled()) return false;
      if (onUpdate) onUpdate(status);
      if (status) {
        if (status.is_failed || status.status === 'FAILED') {
          return false;
        }
        if (status.is_ready || status.status === 'COMPLETED' || status.status === 'EVALUATED') {
          return true;
        }
      }
    } catch (err) {
      console.warn('Polling error:', err);
    }
    // Responsive wait that aborts immediately if isCancelled is triggered
    const sleepInterval = 200;
    let elapsed = 0;
    while (elapsed < delay) {
      if (isCancelled && isCancelled()) return false;
      await new Promise((resolve) => setTimeout(resolve, Math.min(sleepInterval, delay - elapsed)));
      elapsed += sleepInterval;
    }
  }
  return false;
}

export async function getAttemptQuestionReport(attemptId: number | string): Promise<any> {
  try {
    const response = await guardedFetch(`${API_BASE_URL}/analytics/reports/attempts/${encodeURIComponent(attemptId)}/questions`, {
      method: 'GET',
      headers: getAuthHeaders(),
    });
    if (!response.ok) return null;
    return await response.json();
  } catch (err) {
    console.warn('Failed to fetch attempt question report:', err);
    return null;
  }
}

export async function getAttemptUserProgressionReport(attemptId: number | string): Promise<any> {
  try {
    const response = await guardedFetch(`${API_BASE_URL}/analytics/reports/attempts/${encodeURIComponent(attemptId)}/user-delta`, {
      method: 'GET',
      headers: getAuthHeaders(),
    });
    if (!response.ok) return null;
    return await response.json();
  } catch (err) {
    console.warn('Failed to fetch user progression report:', err);
    return null;
  }
}

export async function getUserCumulativeAggregateReport(userId?: number | string): Promise<any> {
  try {
    const target = userId || 'me';
    const response = await guardedFetch(`${API_BASE_URL}/analytics/users/${encodeURIComponent(target)}/aggregate-report`, {
      method: 'GET',
      headers: getAuthHeaders(),
    });
    if (response.status === 403) {
      // Free questions used up: the all-tests analysis is locked
      const body = await response.json().catch(() => null);
      if (body?.detail?.code === 'FREE_PLAN_ANALYSIS_LOCKED') return { analysis_locked: true };
    }
    if (!response.ok) return null;
    return await response.json();
  } catch (err) {
    console.warn('Failed to fetch user cumulative aggregate report:', err);
    return null;
  }
}

const _examSyllabusCache = new Map<string, { data: any; timestamp: number }>();
const EXAM_SYLLABUS_CACHE_TTL = 10 * 60 * 1000;

export async function fetchMasterSyllabus(examId?: number | string, examName?: string): Promise<any> {
  const cacheKey = examId ? `exam_${examId}` : (examName ? `exam_name_${examName}` : 'master');
  const cached = _examSyllabusCache.get(cacheKey);
  if (cached && Date.now() - cached.timestamp < EXAM_SYLLABUS_CACHE_TTL) {
    return cached.data;
  }
  try {
    let url = `${API_BASE_URL}/syllabus`;
    const params = new URLSearchParams();
    if (examId) params.append('exam_id', String(examId));
    if (examName && examName !== 'All Exams') params.append('exam_name', examName);
    if (params.toString()) {
      url += `?${params.toString()}`;
    }
    const response = await guardedFetch(url, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    });
    if (!response.ok) return null;
    const data = await response.json();
    _examSyllabusCache.set(cacheKey, { data, timestamp: Date.now() });
    return data;
  } catch (err) {
    console.warn('Failed to fetch master syllabus hierarchy:', err);
    return null;
  }
}

export async function fetchExamsByYear(forceRefresh: boolean = false): Promise<any> {
  const now = Date.now();
  if (!forceRefresh && examsByYearCache && (now - examsByYearCache.timestamp < EXAM_CACHE_TTL_MS)) {
    return examsByYearCache.data;
  }
  try {
    const response = await guardedFetch(`${API_BASE_URL}/exams/by-year`, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    });
    if (!response.ok) return null;
    const data = await response.json();
    examsByYearCache = { data, timestamp: now };
    return data;
  } catch (err) {
    if (examsByYearCache) return examsByYearCache.data;
    console.warn('Failed to fetch exams grouped by year:', err);
    return null;
  }
}

const syllabusNodeVerificationCache = new Map<string, any>();

export async function verifySyllabusNode(payload: { subject?: string; topic?: string; subtopic?: string }): Promise<any> {
  const cacheKey = `${payload.subject || ''}::${payload.topic || ''}::${payload.subtopic || ''}`;
  if (syllabusNodeVerificationCache.has(cacheKey)) {
    return syllabusNodeVerificationCache.get(cacheKey);
  }
  try {
    const response = await guardedFetch(`${API_BASE_URL}/syllabus/verify`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!response.ok) return null;
    const data = await response.json();
    syllabusNodeVerificationCache.set(cacheKey, data);
    return data;
  } catch (err) {
    console.warn('Failed to verify syllabus node:', err);
    return null;
  }
}

export async function fetchExamSyllabusTree(examId: number | string): Promise<any> {
  try {
    const response = await guardedFetch(`${API_BASE_URL}/exams/${encodeURIComponent(examId)}/syllabus`, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    });
    if (!response.ok) return null;
    return await response.json();
  } catch (err) {
    console.warn('Failed to fetch exam syllabus tree:', err);
    return null;
  }
}

export async function fetchExamIntegrityQuestions(examId: string, status?: string): Promise<any> {
  try {
    const url = status
      ? `${API_BASE_URL}/exams/${encodeURIComponent(examId)}/integrity-questions?page=1&limit=250&issue_type=${encodeURIComponent(status)}`
      : `${API_BASE_URL}/exams/${encodeURIComponent(examId)}/integrity-questions?page=1&limit=250`;
    const response = await guardedFetch(url, {
      method: 'GET',
      headers: { 'Content-Type': 'application/json' },
    });
    if (!response.ok) return null;
    return await response.json();
  } catch (err) {
    console.warn('Failed to fetch exam integrity diagnostics:', err);
    return null;
  }
}

export async function bulkAddStudyTasksFromReport(payload: {
  attempt_id: string;
  tasks: any[];
}): Promise<any> {
  const response = await guardedFetch(`${API_BASE_URL}/study-plan/tasks/bulk-from-report`, {
    method: 'POST',
    headers: getAuthHeaders(),
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || 'Failed to schedule study tasks.');
  }
  return data;
}

export async function getAttemptScheduledTasksStatus(attemptId: string): Promise<{ attempt_id: string; scheduled_task_titles: string[]; tasks: any[] }> {
  try {
    const response = await guardedFetch(`${API_BASE_URL}/study-plan/tasks/attempt/${encodeURIComponent(attemptId)}/status`, {
      method: 'GET',
      headers: getAuthHeaders(),
    });
    if (!response.ok) return { attempt_id: attemptId, scheduled_task_titles: [], tasks: [] };
    return await response.json();
  } catch (err) {
    console.warn('Failed to fetch attempt scheduled tasks status:', err);
    return { attempt_id: attemptId, scheduled_task_titles: [], tasks: [] };
  }
}



/** The in-progress attempt that opening this exam would resume (and its language), if any. */
export async function getInProgressAttempt(
  examId: string | number
): Promise<{ attempt_id: string | null; language: string | null }> {
  const response = await guardedFetch(
    `${API_BASE_URL}/attempts/in-progress?exam_id=${encodeURIComponent(String(examId))}`,
    { method: 'GET', headers: getAuthHeaders() }
  );
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || 'Failed to check for an in-progress attempt.');
  }
  return data;
}
