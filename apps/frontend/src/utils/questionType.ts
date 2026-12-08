/**
 * A question's type comes from a `Type:` tag in the source PDF or from an admin
 * edit. Older extractions stored a generic placeholder when neither existed;
 * those values mean "no type" and must never be displayed.
 * Mirrors apps/backend/app/utils/question_type.py.
 */
const PLACEHOLDER_QUESTION_TYPES = new Set([
  'conceptual reasoning',
  'extraction stage initialized',
  'none',
  'null',
  '',
]);

/** The trimmed type, or null if it is missing or a placeholder. */
export function cleanQuestionType(value: unknown): string | null {
  if (value === null || value === undefined) return null;
  const text = String(value).trim();
  return PLACEHOLDER_QUESTION_TYPES.has(text.toLowerCase()) ? null : text;
}

/** The first real type among the candidates, skipping placeholders. */
export function resolveQuestionType(...candidates: unknown[]): string | null {
  for (const candidate of candidates) {
    const clean = cleanQuestionType(candidate);
    if (clean) return clean;
  }
  return null;
}
