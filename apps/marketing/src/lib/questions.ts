import { getCollection, type CollectionEntry } from 'astro:content';
import type { PublicQuestionSummary } from './api';
import { slugify } from './site';

export type QuestionExam = CollectionEntry<'exams'> & { data: { examCode: string } };

/** Exams whose PYQs have public pages (`questionPages: true` in the exam's frontmatter). */
export const questionExams = async () =>
  (await getCollection('exams', (e) => e.data.questionPages && !!e.data.examCode)) as QuestionExam[];

export const questionExam = async (slug?: string) => (await questionExams()).find((e) => e.id === slug);

export const questionsPath = (examSlug: string) => `/exams/${examSlug}/questions`;
export const yearPath = (examSlug: string, year: number) => `${questionsPath(examSlug)}/year/${year}`;

/** Cuts at a word boundary; adds an ellipsis when something was cut. */
export function shorten(text: string, max: number): string {
  return text.length <= max ? text : `${text.slice(0, max - 1).replace(/\s+\S*$/, '').replace(/[\s,;:.–—-]+$/, '')}…`;
}

/** /exams/{exam}/questions/{id}-{first words of the question}-{year}. The id decides; the rest is for readers. */
export function questionPath(examSlug: string, q: PublicQuestionSummary): string {
  const words = slugify(shorten(q.title, 70));
  return `${questionsPath(examSlug)}/${q.id}-${words}${q.year ? `-${q.year}` : ''}`;
}

/** API failure: tell crawlers to come back instead of dropping the page. */
export const unavailable = () =>
  new Response('Questions are temporarily unavailable.', { status: 503, headers: { 'Retry-After': '120' } });
