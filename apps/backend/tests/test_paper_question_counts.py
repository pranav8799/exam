"""A paper's size, extracted count and missing numbers come from the questions found in its PDF."""
from types import SimpleNamespace

from app.pipeline.batch_processor import reconcile_exam_question_counts


def _exam(total=100, bank=False, marks=2.0):
    return SimpleNamespace(
        total_questions=total, is_mixed_bank=bank, marks_per_question=marks, total_marks=None,
        extracted_questions_count=0, missing_questions_count=0, missing_question_numbers_json=[],
    )


def test_paper_larger_than_exam_type_default_takes_its_pdf_size():
    exam = _exam(total=100)
    reconcile_exam_question_counts(exam, range(1, 151))
    assert (exam.total_questions, exam.extracted_questions_count, exam.missing_questions_count) == (150, 150, 0)
    assert exam.total_marks == 300.0


def test_paper_smaller_than_exam_type_default_is_not_padded_to_it():
    exam = _exam(total=100)
    reconcile_exam_question_counts(exam, range(1, 98))
    assert (exam.total_questions, exam.extracted_questions_count, exam.missing_questions_count) == (97, 97, 0)


def test_gaps_below_the_highest_number_are_missing():
    exam = _exam(total=100)
    reconcile_exam_question_counts(exam, [n for n in range(1, 101) if n != 42])
    assert exam.total_questions == 100
    assert exam.extracted_questions_count == 99
    assert exam.missing_question_numbers_json == [42]


def test_bank_counts_from_its_lowest_number():
    exam = _exam(total=None, bank=True)
    reconcile_exam_question_counts(exam, [101, 102, 104])
    assert (exam.total_questions, exam.missing_question_numbers_json) == (4, [103])


def test_nothing_extracted_keeps_expected_size():
    exam = _exam(total=100)
    reconcile_exam_question_counts(exam, [])
    assert (exam.total_questions, exam.extracted_questions_count, exam.missing_questions_count) == (100, 0, 100)
