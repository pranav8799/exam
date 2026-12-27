import type { APIRoute } from 'astro';
import { api } from '../lib/api';
import { questionExams, questionPath, questionsPath, yearPath } from '../lib/questions';
import { absoluteUrl } from '../lib/site';

export const prerender = false;

/** The hub, year and question pages of every exam with `questionPages: true` (max 50,000 URLs per file). */
export const GET: APIRoute = async () => {
  const urls: { path: string; lastmod: string }[] = [];
  try {
    for (const exam of await questionExams()) {
      const questions = await api.publicQuestions(exam.data.examCode);
      if (!questions.length) continue;
      const newest = (list: typeof questions) => list.reduce((max, q) => (q.updated_at > max ? q.updated_at : max), '');
      urls.push({ path: questionsPath(exam.id), lastmod: newest(questions) });
      for (const year of new Set(questions.map((q) => q.year))) {
        if (year) urls.push({ path: yearPath(exam.id, year), lastmod: newest(questions.filter((q) => q.year === year)) });
      }
      urls.push(...questions.map((q) => ({ path: questionPath(exam.id, q), lastmod: q.updated_at })));
    }
  } catch (err) {
    console.error('sitemap-questions: failed', err);
    return new Response('Sitemap temporarily unavailable', { status: 503, headers: { 'Retry-After': '300' } });
  }
  const body = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls.map((u) => `  <url><loc>${absoluteUrl(u.path)}</loc><lastmod>${u.lastmod.slice(0, 10)}</lastmod></url>`).join('\n')}
</urlset>`;
  return new Response(body, { headers: { 'Content-Type': 'application/xml; charset=utf-8', 'Cache-Control': 'public, max-age=3600' } });
};
