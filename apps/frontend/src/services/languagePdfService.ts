const API_BASE_URL = '/api/v1/pipeline';

export type PaperLanguage = 'en' | 'hi' | 'mr';

export const PAPER_LANGUAGES: { code: PaperLanguage; name: string; native: string; dbName: string }[] = [
  { code: 'en', name: 'English', native: 'English', dbName: 'ENGLISH' },
  { code: 'hi', name: 'Hindi', native: 'हिन्दी', dbName: 'HINDI' },
  { code: 'mr', name: 'Marathi', native: 'मराठी', dbName: 'MARATHI' },
];

export interface LanguagePdfIssue {
  question: number;
  level: 'error' | 'check';
  message: string;
}

export interface LanguagePdfStatus {
  code: PaperLanguage;
  name: string;
  native_name: string;
  questions_with_text: number;
  status: string | null;
  step: string | null;
  error: string | null;
  finished_at: string | null;
  report: {
    english_questions: number;
    questions_in_pdf: number;
    saved_questions: number;
    saved_options: number;
    saved_explanations: number;
    issues: LanguagePdfIssue[];
  } | null;
}

const authHeader = (): Record<string, string> => ({ Authorization: `Bearer ${localStorage.getItem('access_token') || ''}` });

async function readResponse(res: Response, fallback: string): Promise<any> {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : fallback);
  return data;
}

/** Adds the paper's Hindi or Marathi PDF to its English questions. */
export async function uploadLanguagePdf(examId: number | string, language: PaperLanguage, file: File): Promise<{ state: string; message: string }> {
  const body = new FormData();
  body.append('language', language);
  body.append('file', file);
  const res = await fetch(`${API_BASE_URL}/exams/${examId}/language-pdf`, { method: 'POST', headers: authHeader(), body });
  return readResponse(res, 'The PDF could not be uploaded.');
}

export async function fetchLanguagePdfs(examId: number | string): Promise<{ english_questions: number; languages: LanguagePdfStatus[] }> {
  const res = await fetch(`${API_BASE_URL}/exams/${examId}/language-pdfs`, { headers: authHeader() });
  return readResponse(res, 'Could not load the Hindi and Marathi PDFs of this paper.');
}
