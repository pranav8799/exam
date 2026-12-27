"""Public question pages: only useful, published PYQs get one, with cleaned text and no Reverse Logic box."""
import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from app.cache import build_cache_key, get_cache
from app.db.models import (
    Exam, ExamType, OptionTranslation, Question, QuestionExplanation, QuestionOption, QuestionTranslation,
)
from app.db.models.enums import ExamStatus, LanguageCode, QuestionStatus
from app.db.session import get_async_session
from app.fastapi_server import app
from app.services.public_question_text import plain_text, question_markdown, solution_markdown

BASE = "/api/v1/public/exams/upsccse/questions"
SOLUTION = "The Rowlatt Act of 1919 allowed detention without trial, which set off protests across the country. " * 2

test_engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool, echo=False,
)
_ids: dict = {}


async def _add(session, name, exam, number, text=None, solution=SOLUTION, correct="A", **fields):
    q = Question(**{"exam_id": exam.id, "question_number_in_paper": number, "status": QuestionStatus.PUBLISHED,
                    "topic_raw": "Rowlatt", "subject_raw": "Modern History", **fields})
    session.add(q)
    await session.commit()
    session.add(QuestionTranslation(question_id=q.id, language=LanguageCode.ENGLISH,
                                    question_text=text or f"What did the Rowlatt Act allow, version {name}?"))
    session.add(QuestionExplanation(question_id=q.id, language=LanguageCode.ENGLISH, detailed_solution=solution))
    for i, label in enumerate("ABCD"):
        option = QuestionOption(question_id=q.id, option_label=label, display_order=i, is_correct=label == correct)
        session.add(option)
        await session.commit()
        session.add(OptionTranslation(option_id=option.id, language=LanguageCode.ENGLISH, option_text=f"Choice {label}",
                                      distractor_analysis="Internal note"))
    await session.commit()
    _ids[name] = q.id


async def _seed(session: AsyncSession):
    exam_type = ExamType(type="upsccse", name="UPSC CSE")
    session.add(exam_type)
    await session.commit()

    async def paper(code, year, **fields):
        exam = Exam(**{"code": code, "name": code, "exam_type_id": exam_type.id, "source_year": year,
                       "status": ExamStatus.PUBLISHED, **fields})
        session.add(exam)
        await session.commit()
        return exam

    p2023, p2024 = await paper("P-2023", 2023), await paper("P-2024", 2024)
    await _add(session, "old", p2023, 1)
    await _add(session, "first", p2024, 1)
    await _add(session, "second", p2024, 2, topic_raw="Other topic")
    await _add(session, "repeat", p2023, 2, text="What did the Rowlatt Act allow, version first?")
    # None of these may get a page
    await _add(session, "draft", p2024, 3, status=QuestionStatus.DRAFT)
    await _add(session, "thin", p2024, 4, solution="Option A is right.")
    await _add(session, "cut", p2024, 5, solution=SOLUTION + "It was then")
    await _add(session, "no_answer", p2024, 6, correct="-")
    await _add(session, "image", p2024, 7, has_image=True)
    await _add(session, "figure", p2024, 8, text="Which river is marked in the map given below?")
    await _add(session, "review", p2024, 9, requires_human_review=True)
    await _add(session, "partial", p2024, 10, text="Consider: 1. First claim 2. Second claim Which of the above is correct?",
               solution=SOLUTION + "So Statement 1 is correct.")
    await _add(session, "pending_paper", await paper("P-2022", 2022, status=ExamStatus.PENDING_HUMAN_REVIEW), 1)
    await _add(session, "subject_test", await paper("DYN_1", 2024), 1)
    await _add(session, "bank", await paper("BANK", 2024, is_mixed_bank=True), 1)


async def _override_session():
    async with AsyncSession(test_engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    async with test_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(test_engine, expire_on_commit=False) as session:
        await _seed(session)
    # Any exam type id: the test database starts at 1, and the cache may be shared with other tests
    cache_key = build_cache_key("public:questions", 1)
    await get_cache().delete(cache_key)
    app.dependency_overrides[get_async_session] = _override_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.pop(get_async_session, None)
    await get_cache().delete(cache_key)


@pytest.mark.anyio
async def test_list_has_only_useful_published_questions_newest_first(client):
    res = await client.get(BASE)
    assert res.status_code == 200
    body = res.json()
    assert [i["id"] for i in body["items"]] == [_ids["first"], _ids["second"], _ids["old"]]
    assert body["total"] == 3
    assert set(body["items"][0]) == {"id", "number", "year", "subject", "topic", "title", "updated_at"}


@pytest.mark.anyio
async def test_detail_has_answer_solution_neighbours_and_related(client):
    body = (await client.get(f"{BASE}/{_ids['first']}")).json()
    assert [o["label"] for o in body["options"] if o["is_correct"]] == ["A"]
    assert body["solution_md"] == SOLUTION.strip()
    assert body["previous"] is None and body["next"]["id"] == _ids["second"]
    assert [r["id"] for r in body["related"]] == [_ids["old"]]
    assert "Internal note" not in str(body)


@pytest.mark.anyio
async def test_questions_without_a_page_and_unknown_exams_are_404(client):
    for name in ("repeat", "draft", "thin", "cut", "no_answer", "image", "figure", "review", "partial",
                 "pending_paper", "subject_test", "bank"):
        assert (await client.get(f"{BASE}/{_ids[name]}")).status_code == 404, name
    assert (await client.get("/api/v1/public/exams/nope/questions")).status_code == 404


@pytest.mark.anyio
async def test_unpublished_question_disappears_while_the_list_is_cached(client):
    assert (await client.get(BASE)).json()["total"] == 3
    async with AsyncSession(test_engine) as session:
        q = await session.get(Question, _ids["first"])
        q.status = QuestionStatus.ARCHIVED
        session.add(q)
        await session.commit()
    assert (await client.get(f"{BASE}/{_ids['first']}")).status_code == 404


def test_question_text_is_rejoined_and_inline_statements_become_a_list():
    text = ("Consider the following technologies: 1. Closed-circuit Television 2. Radio\nFrequency Identification "
            "3. Wireless LAN Which of the above are\nshort-range devices?")
    assert question_markdown(text).split("\n\n") == [
        "Consider the following technologies:", "1. Closed-circuit Television", "2. Radio Frequency Identification",
        "3. Wireless LAN", "Which of the above are short-range devices?",
    ]


def test_question_text_keeps_tables_and_ordinary_numbers():
    table = "Match the lists:\n\n| List I | List II |\n|---|---|\n| A | 1 |"
    assert question_markdown(table) == table
    assert plain_text(question_markdown(table)) == "Match the lists: List I List II A 1"
    assert question_markdown("India became free in 1947. Who was\nits first Prime Minister?") == (
        "India became free in 1947. Who was its first Prime Minister?")


@pytest.mark.parametrize("box", [
    "\n\n◆ Reverse Logic Box — Why the other options are wrong\n\nOption (A): Why it seems tempting",
    " u Reverse Logic Box — Why the other options are wrong Option (A): x",
    "\n\nWhy the other options are wrong\n\nOption (B): x",
])
def test_solution_drops_the_reverse_logic_box(box):
    assert solution_markdown("[Type: Static]\n\nDelhi is the\n\ncapital." + box) == "Delhi is the capital."


def test_solution_section_labels_become_headings():
    text = "Concept / Background\n\nThe Act of\n\n1919. Must Know / Related Facts\n\nFact one.\n\nFact two. Exam Tip: Read dates."
    assert solution_markdown(text).split("\n\n") == [
        "### Concept / Background", "The Act of 1919.", "### Must Know / Related Facts", "Fact one.", "Fact two.",
        "### Exam Tip", "Read dates.",
    ]
