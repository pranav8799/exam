"""
Puts back tables of Hindi and Marathi papers that an earlier version of the reader lost.

Papers imported before 29 Dec 2026 have each table row as a plain line; before 31 Dec 2026, a single row
printed on the next page was left out of its table. This reads the stored PDFs again and rewrites a
question (or explanation) only when it differs from the PDF in layout alone: text an admin has
corrected in review is listed and left as it is. English text, options and answers are never touched.

Usage:
  python -m app.scripts.repair_language_tables                 # only shows what would change
  python -m app.scripts.repair_language_tables --exam-id 194   # one paper
  python -m app.scripts.repair_language_tables --apply         # saves the changes

Running it twice is harmless: a repaired question already has its whole table.
"""
import argparse
import asyncio
import sys
from pathlib import Path

# Ensure apps/backend is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from sqlmodel import col, select

from app.db.models import Exam
from app.db.models.pipeline_run import PipelineRun
from app.db.session import managed_async_session
from app.services.language_pdf_service import READABLE_LANGUAGES, repair_tables, run_type


async def main(exam_id=None, apply=False, session_factory=managed_async_session) -> int:
    """Repairs every imported language PDF (or one paper's). Returns the number of PDFs that failed."""
    codes = {run_type(code): code for code in READABLE_LANGUAGES}
    async with session_factory() as session:
        query = select(PipelineRun.exam_id, PipelineRun.pipeline_type, Exam.name, Exam.source_year).join(
            Exam, col(Exam.id) == col(PipelineRun.exam_id)
        ).where(col(PipelineRun.pipeline_type).in_(list(codes)), PipelineRun.status == "COMPLETED")
        if exam_id is not None:
            query = query.where(PipelineRun.exam_id == exam_id)
        found = (await session.exec(query.order_by(col(PipelineRun.exam_id), col(PipelineRun.pipeline_type)))).all()

    print(f"{'SAVING CHANGES' if apply else 'DRY RUN, nothing is saved'}: {len(found)} imported PDF(s)", flush=True)
    repaired = corrected = failed = 0
    for paper, kind, name, year in found:
        title = f"[exam {paper}] {name} {year or ''} {codes[kind]}".strip()
        try:
            result = await repair_tables(paper, codes[kind], apply=apply, session_factory=session_factory)
        except Exception as err:
            failed += 1
            print(f"{title}: FAILED, nothing changed ({type(err).__name__}: {str(err)[:300]})", flush=True)
            continue
        repaired += len(result["repaired"])
        corrected += len(result["different_words"])
        print(f"{title}: {'repaired' if apply else 'would repair'} {result['repaired']}, "
              f"left alone (words differ from the PDF) {result['different_words']}", flush=True)
    print(f"DONE: {repaired} question(s) {'repaired' if apply else 'to repair'}, "
          f"{corrected} left for a manual check, {failed} PDF(s) failed", flush=True)
    return failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Put back lost tables in Hindi and Marathi papers")
    parser.add_argument("--exam-id", type=int, help="Only this paper")
    parser.add_argument("--apply", action="store_true", help="Save the changes (otherwise only show them)")
    args = parser.parse_args()
    sys.exit(1 if asyncio.run(main(args.exam_id, args.apply)) else 0)
