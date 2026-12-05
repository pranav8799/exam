/**
 * Short exam label for question tags: the paper set is dropped and the year appears once.
 *
 *   formatExamTag('UPSCCS (1981) - Set A', 1981)  -> 'UPSCCS (1981)'
 *   formatExamTag('UPSC CSE', 2021)               -> 'UPSC CSE (2021)'
 *   formatExamTag('', 2021)                       -> '2021'
 */
export function formatExamTag(name?: string | null, year?: number | string | null): string {
  const clean = String(name || '')
    // "- Set A", "– Set B", "(Set C)", "Set D" at the end
    .replace(/\s*[-–—]?\s*\(?\s*set\s*[a-z0-9]{1,3}\s*\)?\s*$/i, '')
    .trim();
  const yr = year != null && String(year).trim() ? String(year).trim() : '';
  if (!clean) return yr;
  if (!yr || clean.includes(yr)) return clean;
  return `${clean} (${yr})`;
}
