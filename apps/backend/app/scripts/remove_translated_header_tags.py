"""
Removes header tags left at the end of saved Hindi and Marathi text.

In some language PDFs the "[Subject: ...] [Microtheme: ...] ..." line stands above "Q10.", so imports made
before the reader handled this saved it at the end of question 9's solution. Only that closing run of tags
is cut; the rest of the text, and all English text, stays as it is.

Usage:
  python -m app.scripts.remove_translated_header_tags                 # only shows what would change
  python -m app.scripts.remove_translated_header_tags --exam-id 194   # one paper
  python -m app.scripts.remove_translated_header_tags --apply         # saves the changes

Running it twice is harmless.
"""
import argparse
import asyncio
import sys
from collections import defaultdict
from pathlib import Path

# Ensure apps/backend is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from sqlmodel import col, select

from app.db.models import Exam, OptionTranslation, Question, QuestionExplanation, QuestionOption, QuestionTranslation
from app.db.models.enums import LanguageCode
from app.db.session import managed_async_session
from app.pipeline.language_paper import without_trailing_tags
from app.services.language_pdf_service import _forget_cached_text

LANGUAGES = (LanguageCode.HINDI, LanguageCode.MARATHI)


async def main(exam_id=None, apply=False, session_factory=managed_async_session) -> int:
    """Cleans every paper (or one). Returns the number of texts changed, or that would change."""
    question = (Question.id, Question.exam_id, Question.question_number_in_paper)
    sources = (
        (select(QuestionTranslation, *question).join(Question, col(Question.id) == col(QuestionTranslation.question_id)),
         QuestionTranslation, ("question_text",)),
        (select(QuestionExplanation, *question).join(Question, col(Question.id) == col(QuestionExplanation.question_id)),
         QuestionExplanation, ("detailed_solution", "common_mistake")),
        (select(OptionTranslation, *question)
         .join(QuestionOption, col(QuestionOption.id) == col(OptionTranslation.option_id))
         .join(Question, col(Question.id) == col(QuestionOption.question_id)),
         OptionTranslation, ("option_text", "distractor_analysis")),
    )
    print("SAVING CHANGES" if apply else "DRY RUN, nothing is saved", flush=True)
    changed, texts = defaultdict(dict), 0  # (exam, language) -> {question id: number in paper}
    async with session_factory() as session:
        for query, model, columns in sources:
            query = query.where(col(model.language).in_(LANGUAGES))
            if exam_id is not None:
                query = query.where(Question.exam_id == exam_id)
            for row, qid, exam, number in (await session.exec(query)).all():
                for column in columns:
                    saved = getattr(row, column)
                    text = without_trailing_tags(saved)
                    if text == saved:
                        continue
                    texts += 1
                    changed[exam, row.language][qid] = number
                    if apply:
                        setattr(row, column, text)
                        session.add(row)
        names = dict((await session.exec(select(Exam.id, Exam.name).where(col(Exam.id).in_({e for e, _ in changed})))).all())
        if apply:
            await session.commit()

    for (exam, language), numbers in sorted(changed.items(), key=lambda item: (item[0][0], item[0][1].value)):
        if apply:
            await _forget_cached_text(exam, sorted(numbers), language)
        print(f"[exam {exam}] {names.get(exam)} {language.value}: {len(numbers)} question(s) "
              f"{sorted(n for n in numbers.values() if n is not None)}", flush=True)
    print(f"DONE: {texts} text(s) {'cleaned' if apply else 'to clean'}", flush=True)
    return texts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Remove header tags left at the end of Hindi and Marathi text")
    parser.add_argument("--exam-id", type=int, help="Only this paper")
    parser.add_argument("--apply", action="store_true", help="Save the changes (otherwise only show them)")
    args = parser.parse_args()
    asyncio.run(main(args.exam_id, args.apply))
