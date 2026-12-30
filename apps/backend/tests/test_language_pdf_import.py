"""Hindi and Marathi PDFs of a paper: reading them, matching them to the English questions, admin edits."""
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.security import create_access_token, get_password_hash
from app.db.models.enums import LanguageCode as L, QuestionSourceType, QuestionStatus
from app.db.models.explanation import QuestionExplanation
from app.db.models.hierarchy import Exam
from app.db.models.pipeline_run import PipelineRun
from app.db.models.question import OptionTranslation, Question, QuestionOption, QuestionTranslation
from app.db.models.user import User, UserRole
from app.db.session import get_async_session
from app.fastapi_server import app
from app.pipeline import language_paper
from app.pipeline.language_paper import LanguagePaperError, read_language_paper
from app.pipeline.rich_format import bold_markdown, correct_option_markdown, strip_markdown
from app.pipeline.rich_pdf_text import RichLine, RichPage
from app.services import language_pdf_service as service

FILLER = "यह इस परीक्षा का एक साधारण वाक्य है और इसमें कोई विशेष जानकारी नहीं है।"


def _line(text, bold="", bullet=False, x=50.0):
    flags = [False] * len(text)
    if bold:
        at = text.index(bold)
        flags[at:at + len(bold)] = [True] * len(bold)
    return RichLine(text, flags, [x + i for i in range(len(text))], 0.0, 11.0, bullet)


def _question(number, letters="ABCD", answer="B", label="उत्तर:"):
    return [
        _line(f"प्रश्न {number}. भारत की राजधानी {number} क्या है?"),
        *[_line(f"({letter}) विकल्प {name}") for letter, name in zip(letters, ("एक", "दो", "तीन", "चार"))],
        _line(f"{label} ({answer}) विकल्प दो"),
        _line("व्याख्या:"),
        _line("अवधारणा", bold="अवधारणा"),
        _line("दिल्ली भारत की राजधानी है।", bold="दिल्ली", bullet=True),
        _line(FILLER, bullet=True),
    ]


def _pages(*questions):
    lines = [line for q in questions for line in q]
    for i, line in enumerate(lines):
        line.y = 40.0 + 14.0 * i
    return [RichPage(1, 2000.0, lines)]


@pytest.fixture
def pdf(monkeypatch):
    def use(*questions):
        monkeypatch.setattr(language_paper, "read_rich_pages", lambda path, tables=False: _pages(*questions))
    return use


# ---- Reading -------------------------------------------------------------------------------------

def test_translated_labels_options_and_bold_are_read(pdf):
    pdf(_question(1), _question("२"))
    records = read_language_paper("x.pdf", "Hindi").records
    assert [r.question_number for r in records] == [1, 2]
    first = records[0]
    assert first.stem == "भारत की राजधानी 1 क्या है?"
    assert first.options == {"A": "विकल्प एक", "B": "विकल्प दो", "C": "विकल्प तीन", "D": "विकल्प चार"}
    assert first.answer_label == "B"
    assert first.solution_text.startswith("**अवधारणा**\n\n- **दिल्ली** भारत की राजधानी है।\n- ")


def test_devanagari_option_letters_become_latin(pdf):
    pdf(_question(1, letters="अबकड", answer="ब"))
    record = read_language_paper("x.pdf", "Hindi").records[0]
    assert list(record.options) == ["A", "B", "C", "D"] and record.answer_label == "B"


@pytest.mark.parametrize("lines,language,message", [
    ([_line("short")], "Hindi", "no readable text"),
    ([_line("This paper is in English only. " * 12)], "Hindi", "not in Hindi"),
    ([_line(FILLER)] * 8, "Marathi", "is in Hindi, not Marathi"),
    ([_line(FILLER)] * 8, "Hindi", "No questions were found"),
])
def test_unusable_pdfs_are_refused_with_a_reason(pdf, lines, language, message):
    pdf(lines)
    with pytest.raises(LanguagePaperError, match=message):
        read_language_paper("x.pdf", language)


TAGS = ("[Subject: Ancient History] [Microtheme: Philosophical Schools] [Nano Theme: Schools & Their Founders] "
        "[Core Concept: Scholars] [Difficulty: Moderate] [Nature: Static – Advanced] [Approach: Elimination]")


def test_tags_printed_above_the_next_question_are_not_read_into_this_one(pdf):
    pdf(_question(1) + [_line(TAGS, bold=TAGS)], _question(2))
    paper = read_language_paper("x.pdf", "Hindi")
    first, second = paper.records
    assert "[" not in first.solution_text and first.solution_text.rstrip().endswith(FILLER)
    assert first.solution_text == second.solution_text and "**दिल्ली**" in first.solution_text


@pytest.mark.parametrize("tags", [
    TAGS,
    f"**{TAGS}**",
    TAGS.replace("Their Founders", "Their**\n\n**Founders").replace("[Approach: ", "[Approach:**\n\n**"),
    TAGS.replace("[Core Concept", "[Core**\n\n**Concept"),
])
def test_only_closing_tags_are_removed(tags):
    assert language_paper.without_trailing_tags(f"दिल्ली **राजधानी** है।\n\n{tags}") == "दिल्ली **राजधानी** है।"
    for kept in (f"{tags}\n\nदिल्ली", "दिल्ली [Subject: History]", "सूची [1] [2]", "", None):
        assert language_paper.without_trailing_tags(kept) == kept


def test_bold_marks_are_placed_where_markdown_accepts_them():
    text = "एक (दो) तीन"
    flags = [ch in "(दो)" for ch in text]
    assert bold_markdown(text, flags) == "एक **(दो)** तीन"
    assert bold_markdown("abc", [False] * 3) == "abc"
    assert strip_markdown("**Head**\n\n- **a** b") == "Head\n\na b"
    assert correct_option_markdown("**Open").count("**") % 2 == 0


# ---- Saving and the API --------------------------------------------------------------------------

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
)


def _session():
    return AsyncSession(engine, expire_on_commit=False)


async def _override():
    async with _session() as session:
        yield session


@pytest.fixture
async def exam_id(monkeypatch):
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
        await conn.run_sync(SQLModel.metadata.create_all)

    async def local(key):
        return key

    monkeypatch.setattr("app.utils.pdf_utils.ensure_local_pdf", local)
    monkeypatch.setattr("app.utils.pdf_utils.clear_pdf_cache", lambda key: None)
    async with _session() as s:
        exam = Exam(code="LANG-2009", name="MPSC 2009", source_year=2009, exam_type=QuestionSourceType.PYQ)
        s.add(exam)
        s.add_all([
            User(id=1, email="admin@x.test", username="adm", full_name="A", role=UserRole.ADMIN,
                 hashed_password=get_password_hash("x"), is_active=True, is_verified=True),
            User(id=2, email="student@x.test", username="stu", full_name="S", role=UserRole.STUDENT,
                 hashed_password=get_password_hash("x"), is_active=True, is_verified=True),
        ])
        await s.flush()
        for number in (1, 2):
            q = Question(exam_id=exam.id, question_number_in_paper=number, status=QuestionStatus.PENDING_HUMAN_REVIEW)
            s.add(q)
            await s.flush()
            s.add(QuestionTranslation(question_id=q.id, language=L.ENGLISH, question_text=f"Capital {number}?"))
            s.add(QuestionExplanation(question_id=q.id, language=L.ENGLISH, detailed_solution="**Concept**\n\n- Delhi.\n- More."))
            for i, letter in enumerate("ABCD"):
                o = QuestionOption(question_id=q.id, option_label=letter, display_order=i + 1, is_correct=letter == "B")
                s.add(o)
                await s.flush()
                s.add(OptionTranslation(option_id=o.id, language=L.ENGLISH, option_text=f"Option {letter}"))
        await s.commit()
        app.dependency_overrides[get_async_session] = _override
        yield exam.id
    app.dependency_overrides.pop(get_async_session, None)


async def _texts(language):
    async with _session() as s:
        stems = (await s.exec(select(QuestionTranslation.question_text).where(
            QuestionTranslation.language == language).order_by(QuestionTranslation.question_id))).all()
        options = (await s.exec(select(OptionTranslation.option_text).where(OptionTranslation.language == language))).all()
        solutions = (await s.exec(select(QuestionExplanation.detailed_solution).where(
            QuestionExplanation.language == language))).all()
    return list(stems), list(options), list(solutions)


async def _import(exam_id, code="hi"):
    async with _session() as s:
        await service._set_run(s, exam_id, code, "QUEUED", "WAITING_FOR_WORKER")
    return await service.import_language_pdf(exam_id, code, session_factory=_session)


async def _run(exam_id, code="hi"):
    async with _session() as s:
        return (await s.exec(select(PipelineRun).where(
            PipelineRun.exam_id == exam_id, PipelineRun.pipeline_type == service.run_type(code)))).one()


@pytest.mark.anyio
async def test_import_adds_the_language_and_leaves_english_alone(exam_id, pdf):
    english = await _texts(L.ENGLISH)
    pdf(_question(1), _question(2))
    report = await _import(exam_id)
    assert (report["saved_questions"], report["saved_options"], report["saved_explanations"]) == (2, 8, 2)
    stems, options, solutions = await _texts(L.HINDI)
    assert stems == ["भारत की राजधानी 1 क्या है?", "भारत की राजधानी 2 क्या है?"] and len(options) == 8
    assert all("**दिल्ली**" in s for s in solutions)
    assert await _texts(L.ENGLISH) == english and await _texts(L.MARATHI) == ([], [], [])
    assert (await _run(exam_id)).status == "COMPLETED"
    # A second worker finds nothing left to take
    assert await service.import_language_pdf(exam_id, "hi", session_factory=_session) is None


@pytest.mark.anyio
async def test_importing_again_replaces_and_does_not_duplicate(exam_id, pdf):
    pdf(_question(1), _question(2))
    await _import(exam_id)
    changed = _question(1)
    changed[0] = _line("प्रश्न 1. नया प्रश्न 1 क्या है?")
    pdf(changed, _question(2))
    await _import(exam_id)
    stems, options, solutions = await _texts(L.HINDI)
    assert stems[0] == "नया प्रश्न 1 क्या है?"
    assert (len(stems), len(options), len(solutions)) == (2, 8, 2)


@pytest.mark.anyio
async def test_other_answer_or_missing_question_is_reported_not_saved(exam_id, pdf):
    pdf(_question(1, answer="C"))
    report = await _import(exam_id)
    assert report["saved_questions"] == 0 and await _texts(L.HINDI) == ([], [], [])
    messages = {i["question"]: i["message"] for i in report["issues"] if i["level"] == "error"}
    assert "It was not saved" in messages[1] and "missing from the PDF" in messages[2]


@pytest.mark.anyio
async def test_a_failed_import_says_why_and_changes_nothing(exam_id, pdf):
    pdf(_question(1), _question(2))
    await _import(exam_id)
    before = await _texts(L.HINDI)
    pdf([_line("scan")])
    assert await _import(exam_id) is None
    run = await _run(exam_id)
    assert run.status == "FAILED" and "no readable text" in run.error_log
    assert await _texts(L.HINDI) == before


def _auth(uid, role):
    return {"Authorization": f"Bearer {create_access_token(subject=uid, role=role)}"}


ADMIN, STUDENT = _auth(1, "ADMIN"), _auth(2, "STUDENT")


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.anyio
async def test_upload_endpoint_checks_role_language_and_file(exam_id):
    url = f"/api/v1/pipeline/exams/{exam_id}/language-pdf"
    not_pdf = {"file": ("a.pdf", b"hello", "application/pdf")}
    async with _client() as ac:
        assert (await ac.post(url, files=not_pdf, data={"language": "hi"})).status_code == 401
        assert (await ac.post(url, files=not_pdf, data={"language": "hi"}, headers=STUDENT)).status_code == 403
        assert (await ac.get(url + "s", headers=STUDENT)).status_code == 403
        assert (await ac.post(url, files=not_pdf, data={"language": "en"}, headers=ADMIN)).status_code == 422
        res = await ac.post(url, files=not_pdf, data={"language": "hi"}, headers=ADMIN)
        assert res.status_code == 422 and "not a readable PDF" in res.text
        missing = await ac.post("/api/v1/pipeline/exams/999/language-pdf", files=not_pdf, data={"language": "hi"}, headers=ADMIN)
        assert missing.status_code == 404
        status = (await ac.get(url + "s", headers=ADMIN)).json()
    assert status["english_questions"] == 2
    assert [l["code"] for l in status["languages"]] == ["hi", "mr"]


@pytest.mark.anyio
async def test_pdf_waits_for_the_english_paper(exam_id):
    async with _session() as s:
        s.add(PipelineRun(exam_id=exam_id, pipeline_type="DOCUMENT_EXTRACTION", status="RUNNING"))
        await s.commit()
        exam = await s.get(Exam, exam_id)
        assert await service.start_import(s, exam, "mr") == "WAITING_FOR_ENGLISH_PAPER"
    run = await _run(exam_id, "mr")
    assert (run.status, run.current_step) == ("QUEUED", "WAITING_FOR_ENGLISH_PAPER")


@pytest.mark.anyio
async def test_admin_corrects_the_hindi_text_and_students_get_it(exam_id, pdf):
    pdf(_question(1), _question(2))
    await _import(exam_id)
    english = await _texts(L.ENGLISH)
    async with _client() as ac:
        shown = (await ac.get(f"/api/v1/exams/{exam_id}/review-questions?language=hi", headers=ADMIN)).json()
        q = next(i for i in shown["items"] if str(i.get("question_number_in_paper", i.get("q_num"))) == "1")
        assert q["question_text"] == "भारत की राजधानी 1 क्या है?"
        # Read first, so the correction must also replace the cached solution
        url = f"/api/v1/questions/{q['question_id']}/solution?language=hi"
        await ac.get(url, headers=STUDENT)
        payload = {
            "language": "hi", "status": "PUBLISHED", "question_text": "भारत की **राजधानी** क्या है?",
            "detailed_solution": "**सही** उत्तर दिल्ली है।",
            "options": [{"option_id": int(o["option_id"]), "option_label": o["option_label"],
                         "option_text": f"**{o['option_text']}**", "is_correct": o["option_label"] == "B"} for o in q["options"]],
        }
        res = await ac.put(f"/api/v1/questions/{q['question_id']}", json=payload, headers=ADMIN)
        assert res.status_code == 200, res.text
        solution = (await ac.get(url, headers=STUDENT)).json()
    assert solution["explanation"]["detailed_solution"] == "**सही** उत्तर दिल्ली है।"
    stems, options, _ = await _texts(L.HINDI)
    assert stems[0] == "भारत की **राजधानी** क्या है?" and options.count("**विकल्प दो**") == 1
    assert await _texts(L.ENGLISH) == english


@pytest.mark.anyio
async def test_saved_tags_are_removed_only_when_applied_and_never_from_english(exam_id, pdf, monkeypatch):
    from app.scripts import remove_translated_header_tags as script

    forgotten = []

    async def forget(exam, questions, language):
        forgotten.append((exam, questions, language))

    monkeypatch.setattr(script, "_forget_cached_text", forget)
    pdf(_question(1), _question(2))
    await _import(exam_id)
    clean = await _texts(L.HINDI)
    async with _session() as s:
        for row in (await s.exec(select(QuestionExplanation).where(QuestionExplanation.question_id == 1))).all():
            row.detailed_solution += f"\n\n{TAGS}"
            s.add(row)
        await s.commit()
    dirty, english = await _texts(L.HINDI), await _texts(L.ENGLISH)

    assert await script.main(session_factory=_session) == 1
    assert await _texts(L.HINDI) == dirty and not forgotten
    assert await script.main(exam_id=exam_id + 1, apply=True, session_factory=_session) == 0
    assert await script.main(apply=True, session_factory=_session) == 1
    assert await _texts(L.HINDI) == clean and await _texts(L.ENGLISH) == english
    assert forgotten == [(exam_id, [1], L.HINDI)]
    assert await script.main(apply=True, session_factory=_session) == 0
