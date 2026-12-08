"""082_paper_size_from_pdf

Revision ID: 082_paper_size_from_pdf
Revises: 081_current_affair_bookmarks
Create Date: 2026-12-09 00:00:00.000000

A paper's size (`exams.total_questions`) was the exam type's usual one (UPSC: 100) whatever its PDF
held, so the admin queue showed "Extracted (150/100 Qs)" for 150-question papers and
"97/100" for 97-question ones. Extraction now sets it from the PDF: the highest question number
found (a question bank: its lowest to highest number), each lower number with no question
counting as missing. This applies the same rule to papers already extracted, and sets
`total_marks` to size x marks per question as upload does.

Papers with no extracted questions are left as they are. `downgrade` restores the earlier values
from `exams_question_counts_backup_082`.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "082_paper_size_from_pdf"
down_revision: Union[str, None] = "081_current_affair_bookmarks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BACKUP = "exams_question_counts_backup_082"


def upgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table(BACKUP):
        bind.execute(sa.text(f"DROP TABLE {BACKUP}"))
    bind.execute(sa.text(
        f"CREATE TABLE {BACKUP} AS SELECT id, total_questions, total_marks, extracted_questions_count, "
        "missing_questions_count, missing_question_numbers_json FROM exams"
    ))

    exams = bind.execute(sa.text(
        "SELECT id, is_mixed_bank, marks_per_question FROM exams "
        "WHERE EXISTS (SELECT 1 FROM questions q WHERE q.exam_id = exams.id)"
    )).all()
    exams_t = sa.table(
        "exams",
        sa.column("id", sa.Integer),
        sa.column("total_questions", sa.Integer),
        sa.column("total_marks", sa.Float),
        sa.column("extracted_questions_count", sa.Integer),
        sa.column("missing_questions_count", sa.Integer),
        sa.column("missing_question_numbers_json", sa.JSON),
    )
    for exam_id, is_bank, marks_per_q in exams:
        nums = {
            n for (n,) in bind.execute(
                sa.text("SELECT DISTINCT question_number_in_paper FROM questions WHERE exam_id = :id"),
                {"id": exam_id},
            )
            if isinstance(n, int) and n > 0
        }
        if not nums:
            continue
        low = min(nums) if is_bank else 1
        high = max(nums)
        missing = [n for n in range(low, high + 1) if n not in nums]
        values = {
            "total_questions": high - low + 1,
            "extracted_questions_count": len(nums),
            "missing_questions_count": len(missing),
            "missing_question_numbers_json": missing,
        }
        if marks_per_q:
            values["total_marks"] = round((high - low + 1) * float(marks_per_q), 2)
        bind.execute(exams_t.update().where(exams_t.c.id == exam_id).values(**values))


def downgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(BACKUP):
        return
    bind.execute(sa.text(
        f"UPDATE exams e SET total_questions = b.total_questions, total_marks = b.total_marks, "
        "extracted_questions_count = b.extracted_questions_count, "
        "missing_questions_count = b.missing_questions_count, "
        "missing_question_numbers_json = b.missing_question_numbers_json "
        f"FROM {BACKUP} b WHERE b.id = e.id"
    ))
    bind.execute(sa.text(f"DROP TABLE {BACKUP}"))
