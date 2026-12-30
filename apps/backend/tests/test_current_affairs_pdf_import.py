"""Prelims Facts / Mains Analysis / One-liners: PDF extraction, the admin upload → review → publish
flow, the student feeds by section and day, and PYQs matched on the Subject › Microtheme › Nano-Theme tags."""
import datetime as dt
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from app.cache import get_cache
from app.core.security import create_access_token, get_password_hash
from app.current_affairs_import import ParseError, parse_pdf
from app.db.models.current_affairs import CurrentAffair
from app.db.models.enums import QuestionSourceType, QuestionStatus
from app.db.models.hierarchy import Exam, Subject, Subtopic, SyllabusVersion, Topic
from app.db.models.question import Question
from app.db.models.user import StudentProfile, SubscriptionTier, User, UserRole
from app.db.session import get_async_session
from app.fastapi_server import app
from app.services.current_affairs_pyq_service import clear_taxonomy_cache

FIX = Path(__file__).parent / "fixtures" / "current_affairs"
PRELIMS = (FIX / "prelims_facts_oct2026.pdf").read_bytes()
MAINS = (FIX / "mains_analysis_oct2026.pdf").read_bytes()
ONE_LINERS = (FIX / "mains_one_liners_oct2026.pdf").read_bytes()

API = "/api/v1/current-affairs"
UPLOADS = f"{API}/uploads"


# ── Extraction ──────────────────────────────────────────────────────────────────────────────


def test_prelims_pdf_is_read_completely():
    r = parse_pdf("prelims", PRELIMS)
    assert r.month == "2026-10" and r.warnings == []
    assert len(r.items) == 37
    first = r.items[0]
    assert first["title"] == "3 New Indian Sites on UNESCO Tentative List"
    assert (first["gs_paper"], first["subject"], first["microtheme"]) == ("GS1", "Art & Culture", "Historical Sites")
    assert first["nano_theme"] == "UNESCO World Heritage Sites — Monuments"
    assert first["source"] == "UNESCO (Permanent Delegation of India)"
    assert first["data"]["why_in_news"].startswith("India's Permanent Delegation to UNESCO announced")
    assert len(first["data"]["background"]) == 2 and len(first["data"]["key_facts"]) == 8
    # A wrapped bullet is one point; "Karst–Mud-Volcano" keeps its dash
    assert first["data"]["key_facts"][0].endswith("formed by chemical dissolution")
    # An item that runs onto the next page keeps its key facts (WMO: page 3 -> 4)
    wmo = next(i for i in r.items if i["title"].startswith("WMO forecast"))
    assert len(wmo["data"]["key_facts"]) == 7
    assert "Page 4" not in str(wmo["data"])
    assert r.items[-1]["title"] == "Peace bond" and len(r.items[-1]["data"]["key_facts"]) == 5


def test_mains_pdf_is_read_completely():
    r = parse_pdf("mains", MAINS)
    assert r.warnings == [] and len(r.items) == 9
    privileges = r.items[1]
    d = privileges["data"]
    assert privileges["title"] == "Codification of parliamentary privileges"
    # Three short lines in the PDF stay three paragraphs
    assert d["introduction"] == [
        "Briefly describe parliamentary privileges.",
        "Governed by Articles 105 and 194 of the Constitution.",
        "Despite the constitutional provision enabling Parliament to define them by law, no comprehensive law has yet been enacted to codify parliamentary privileges.",
    ]
    assert [s["heading"] for s in d["sections"]] == ["Arguments in favour of codification", "Arguments against codification", "Suitable framework"]
    assert d["practice_questions"][1]["marks"] == 15 and d["practice_questions"][1]["words"] == 250
    assert not d["practice_questions"][0]["text"].endswith("words)")
    who = r.items[3]["data"]["sections"][0]["points"][0]
    assert who["sub"] == ["Recognises that countries have different healthcare capacities, epidemiological risks and development needs"]


def test_one_liners_pdf_is_read_completely():
    r = parse_pdf("one_liner", ONE_LINERS)
    assert r.warnings == [] and len(r.items) == 47
    assert [i["data"]["number"] for i in r.items] == list(range(1, 48))
    assert r.items[0]["subject"] == "Society"
    assert r.items[1]["data"]["answer"] == "Nuclear families, migration, smaller families"
    assert r.items[-1]["subject"] == "Internal Security & Defence"


def test_a_pdf_of_another_section_is_refused():
    with pytest.raises(ParseError, match="Mains Analysis PDF"):
        parse_pdf("prelims", MAINS)
    with pytest.raises(ParseError, match="not be opened as a PDF"):
        parse_pdf("prelims", b"%PDF-1.4 broken")


# ── API ─────────────────────────────────────────────────────────────────────────────────────

test_engine = create_async_engine("sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
_state: dict = {}


async def _add(session, obj):
    session.add(obj)
    await session.commit()
    await session.refresh(obj)
    return obj


async def _seed(session: AsyncSession):
    admin = await _add(session, User(full_name="A", email="admin@ca.test", role=UserRole.ADMIN, password_hash=get_password_hash("x")))
    student = await _add(session, User(full_name="S", email="student@ca.test", role=UserRole.STUDENT, password_hash=get_password_hash("x")))
    # Current affairs in the app are Plan 2 (Premium without a level-1 plan counts as Plan 2)
    await _add(session, StudentProfile(user_id=student.id, subscription_tier=SubscriptionTier.PREMIUM))
    exam = await _add(session, Exam(code="U25", name="UPSC (2025)", source_year=2025, exam_type=QuestionSourceType.PYQ, is_active=True))
    ver = await _add(session, SyllabusVersion(exam_id=exam.id, version_code="v1"))
    art = await _add(session, Subject(version_id=ver.id, name="Art and Culture"))  # "&" vs "and" still matches
    sites = await _add(session, Topic(subject_id=art.id, name="Historical Sites"))
    unesco = await _add(session, Subtopic(topic_id=sites.id, name="UNESCO World Heritage Sites - Monuments"))
    forts = await _add(session, Subtopic(topic_id=sites.id, name="Forts & Palaces"))
    temple = await _add(session, Topic(subject_id=art.id, name="Architecture – Temple"))
    builders = await _add(session, Subtopic(topic_id=temple.id, name="Temples & Their Builder Dynasties"))

    def q(n, subtopic, status=QuestionStatus.PUBLISHED):
        return Question(exam_id=exam.id, question_number_in_paper=n, status=status, subtopic_id=subtopic.id, source_year=2025)

    exact = await _add(session, q(1, unesco))
    await _add(session, q(2, unesco, status=QuestionStatus.PENDING_HUMAN_REVIEW))  # never shown to students
    fort_q = await _add(session, q(3, forts))
    await _add(session, q(4, builders, status=QuestionStatus.PENDING_HUMAN_REVIEW))
    news = await _add(session, CurrentAffair(title="Hand-written news", content="text", topic="Polity", date=dt.date(2026, 10, 2)))
    _state.update(admin=admin.id, student=student.id, exact_q=exact.id, fort_q=fort_q.id, news=news.id)


async def _override_session():
    async with test_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    async with AsyncSession(test_engine, expire_on_commit=False) as session:
        if not _state:
            await _seed(session)
        yield session


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    app.dependency_overrides[get_async_session] = _override_session
    clear_taxonomy_cache()
    # Users are cached by id; this file's ids would otherwise leak into the next test file's users
    await get_cache().delete_pattern("*")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        await c.get("/api/v1/public/current-affairs")  # triggers the seed
        yield c
    app.dependency_overrides.pop(get_async_session, None)
    await get_cache().delete_pattern("*")


def _admin():
    return {"Authorization": f"Bearer {create_access_token(subject=_state['admin'], role='ADMIN')}"}


def _student():
    return {"Authorization": f"Bearer {create_access_token(subject=_state['student'], role='STUDENT')}"}


async def _upload(client, kind, pdf, date="2026-10-15", **extra):
    return await client.post(
        UPLOADS,
        headers=_admin(),
        data={"kind": kind, "default_date": date, **extra},
        files={"file": (f"{kind}.pdf", pdf, "application/pdf")},
    )


@pytest.mark.anyio
async def test_upload_review_publish_and_student_feeds(client):
    res = await _upload(client, "prelims", PRELIMS)
    assert res.status_code == 200, res.text
    up = res.json()
    assert up["status"] == "draft" and up["item_count"] == 37 and up["pdf_month"] == "2026-10"
    assert up["dates"] == {"2026-10-15": 37}
    items = up["items"]
    assert items[0]["subject"] == "Art & Culture" and items[0]["microtheme"] == "Historical Sites"

    # Drafts are invisible to students
    assert (await client.get(f"{API}/", params={"kind": "prelims"}, headers=_student())).json() == []

    # Students can't upload
    denied = await client.post(UPLOADS, headers=_student(), data={"kind": "prelims", "default_date": "2026-10-15"},
                               files={"file": ("p.pdf", PRELIMS, "application/pdf")})
    assert denied.status_code == 403

    # The same file again is refused unless asked for
    dup = await _upload(client, "prelims", PRELIMS)
    assert dup.status_code == 409 and dup.json()["detail"]["upload_id"] == up["id"]

    # Review: move the first two items to other days, drop the last one
    patch = {"dates": [{"id": items[0]["id"], "date": "2026-09-30"}, {"id": items[1]["id"], "date": "2026-10-01"}],
             "remove_ids": [items[-1]["id"]]}
    res = await client.patch(f"{UPLOADS}/{up['id']}/items", json=patch, headers=_admin())
    assert res.status_code == 200, res.text
    assert res.json()["dates"] == {"2026-09-30": 1, "2026-10-01": 1, "2026-10-15": 34}
    assert res.json()["item_count"] == 36

    # Items of another upload can't be changed through this one
    bad = await client.patch(f"{UPLOADS}/{up['id']}/items", json={"dates": [{"id": _state["news"], "date": "2026-10-01"}]}, headers=_admin())
    assert bad.status_code == 400

    res = await client.post(f"{UPLOADS}/{up['id']}/publish", headers=_admin())
    assert res.status_code == 200 and res.json()["status"] == "published"

    day = (await client.get(f"{API}/", params={"kind": "prelims", "date": "2026-10-15"}, headers=_student())).json()
    assert len(day) == 34 and day[0]["kind"] == "prelims"
    assert [i["position"] for i in day] == sorted(i["position"] for i in day)  # in the PDF's order
    assert day[0]["data"]["key_facts"] and day[0]["nano_theme"]
    september = (await client.get(f"{API}/", params={"kind": "prelims", "month": "2026-09"}, headers=_student())).json()
    assert [i["title"] for i in september] == ["3 New Indian Sites on UNESCO Tentative List"]

    index = (await client.get(f"{API}/index", params={"kind": "prelims"}, headers=_student())).json()
    assert len(index) == 36 and index[0]["date"] == "2026-10-15" and "content" not in index[0]

    # The daily news feed still only shows hand-written news
    news = (await client.get(f"{API}/", headers=_student())).json()
    assert [n["id"] for n in news] == [_state["news"]]
    # The public marketing site lists the published items too, as headlines without the article
    public = (await client.get("/api/v1/public/current-affairs", params={"size": 50})).json()
    assert public["total"] == 37 and {n["id"] for n in public["items"]} == {_state["news"], *(i["id"] for i in index)}
    assert all("content" not in n and "data" not in n for n in public["items"])
    detail = await client.get(f"/api/v1/public/current-affairs/{day[0]['id']}")
    assert detail.status_code == 200 and "content" not in detail.json()

    # PDF items can be bookmarked like news articles
    assert (await client.post(f"{API}/{day[0]['id']}/bookmark", headers=_student())).status_code == 200
    saved = (await client.get(f"{API}/bookmarks", headers=_student())).json()
    assert saved[0]["id"] == day[0]["id"] and saved[0]["kind"] == "prelims"

    # Unpublish hides them again; delete removes the upload, its items and their bookmarks
    assert (await client.post(f"{UPLOADS}/{up['id']}/unpublish", headers=_admin())).json()["status"] == "draft"
    assert (await client.get(f"{API}/", params={"kind": "prelims"}, headers=_student())).json() == []
    res = await client.delete(f"{UPLOADS}/{up['id']}", headers=_admin())
    assert res.json() == {"status": "deleted", "items_deleted": 36}
    assert (await client.get(f"{API}/bookmarks", headers=_student())).json() == []
    assert (await client.get(UPLOADS, headers=_admin())).json() == []


@pytest.mark.anyio
async def test_upload_refuses_wrong_section_and_non_pdf(client):
    res = await _upload(client, "prelims", MAINS)
    assert res.status_code == 422 and "Mains Analysis PDF" in res.json()["detail"]
    res = await _upload(client, "prelims", b"hello")
    assert res.status_code == 400
    res = await _upload(client, "news", PRELIMS)
    assert res.status_code == 400


@pytest.mark.anyio
async def test_upload_warns_when_default_date_is_outside_the_pdfs_month(client):
    res = await _upload(client, "one_liner", ONE_LINERS, date="2026-12-01")
    assert res.status_code == 200, res.text
    up = res.json()
    assert up["item_count"] == 47 and "check the dates" in up["warnings"][0]
    assert (await client.delete(f"{UPLOADS}/{up['id']}", headers=_admin())).status_code == 200


@pytest.mark.anyio
async def test_pyqs_match_all_three_tags_then_the_microtheme(client):
    up = (await _upload(client, "prelims", PRELIMS)).json()
    await client.post(f"{UPLOADS}/{up['id']}/publish", headers=_admin())
    by_title = {i["title"]: i["id"] for i in up["items"]}

    # Art & Culture › Historical Sites › UNESCO World Heritage Sites — Monuments: one published PYQ
    res = await client.get(f"{API}/{by_title['3 New Indian Sites on UNESCO Tentative List']}/pyqs", headers=_student())
    body = res.json()
    assert res.status_code == 200 and body["match"] == "exact"
    assert [int(q["question_id"]) for q in body["items"]] == [_state["exact_q"]]  # the unpublished one is left out
    assert body["items"][0]["options"] is not None

    # Temples & Their Builder Dynasties has no published PYQ, and neither has the rest of its Microtheme
    res = await client.get(f"{API}/{by_title['Ramappa Temple and the proposed PVNR coal mine']}/pyqs", headers=_student())
    assert res.json()["match"] == "none" and res.json()["items"] == []

    # Kashipur: subject not in the bank at all
    res = await client.get(f"{API}/{by_title['Kashipur excavation, Uttarakhand']}/pyqs", headers=_student())
    assert res.json()["match"] == "none"
    await client.delete(f"{UPLOADS}/{up['id']}", headers=_admin())


@pytest.mark.anyio
async def test_pyqs_fall_back_to_the_microtheme(client):
    up = (await _upload(client, "prelims", PRELIMS)).json()
    await client.post(f"{UPLOADS}/{up['id']}/publish", headers=_admin())
    item = up["items"][0]
    # Give the UNESCO item a nano-theme with no questions: the Historical Sites questions are offered instead
    async with AsyncSession(test_engine, expire_on_commit=False) as session:
        row = await session.get(CurrentAffair, item["id"])
        row.nano_theme = "Caves & Rock-cut Architecture"
        session.add(row)
        await session.commit()
    body = (await client.get(f"{API}/{item['id']}/pyqs", headers=_student())).json()
    assert body["match"] == "microtheme"
    assert sorted(int(q["question_id"]) for q in body["items"]) == sorted([_state["exact_q"], _state["fort_q"]])
    await client.delete(f"{UPLOADS}/{up['id']}", headers=_admin())


@pytest.mark.anyio
async def test_all_sections_feed_and_timestamps(client):
    prelims = (await _upload(client, "prelims", PRELIMS, date="2026-10-02")).json()
    one = (await _upload(client, "one_liner", ONE_LINERS, date="2026-10-02")).json()

    # Uploaded, then extracted; not published yet
    assert prelims["created_at"] <= prelims["extracted_at"] and prelims["published_at"] is None
    assert prelims["uploaded_by"] == "A"
    item = prelims["items"][0]
    assert item["created_at"] and item["published_at"] is None

    await client.post(f"{UPLOADS}/{prelims['id']}/publish", headers=_admin())
    await client.post(f"{UPLOADS}/{one['id']}/publish", headers=_admin())
    listed = {u["id"]: u for u in (await client.get(UPLOADS, headers=_admin())).json()}
    assert listed[prelims["id"]]["published_at"] and listed[prelims["id"]]["uploaded_by"] == "A"

    # The "Current Affairs" tab: every section of a day, news first, then prelims, then one-liners, each in PDF order
    day = (await client.get(f"{API}/", params={"kind": "all", "date": "2026-10-02"}, headers=_student())).json()
    kinds = [a["kind"] for a in day]
    assert kinds == ["news"] + ["prelims"] * 37 + ["one_liner"] * 47  # the seeded news article is on 2 Oct too
    assert day[1]["published_at"] and day[1]["upload_id"] == prelims["id"]
    index = (await client.get(f"{API}/index", params={"kind": "all"}, headers=_student())).json()
    assert {i["kind"] for i in index} == {"news", "prelims", "one_liner"}
    assert (await client.get(f"{API}/", params={"kind": "everything"}, headers=_student())).status_code == 400

    # Bookmarks say which section an item came from, and when it was published
    await client.post(f"{API}/{day[-1]['id']}/bookmark", headers=_student())
    saved = (await client.get(f"{API}/bookmarks", headers=_student())).json()
    assert saved[0]["kind"] == "one_liner" and saved[0]["published_at"]

    # Unpublishing clears the items' published time
    res = (await client.post(f"{UPLOADS}/{one['id']}/unpublish", headers=_admin())).json()
    assert res["published_at"] is None and all(i["published_at"] is None for i in res["items"])

    for up in (prelims, one):
        await client.delete(f"{UPLOADS}/{up['id']}", headers=_admin())
