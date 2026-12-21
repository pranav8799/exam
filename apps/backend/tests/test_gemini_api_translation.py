"""Gemini Developer API translator: masking, failure isolation, and failed texts not saved as English.

No network: the HTTP request (`_request`) is replaced by a fake.
"""
import unittest
import unittest.mock
from typing import List, Optional

from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.models import (
    Exam,
    LanguageCode,
    OptionTranslation,
    Question,
    QuestionOption,
    QuestionTranslation,
)
from app.services.gemini_api_translation_service import GeminiApiTranslationService
from app.services.translation_service import QuestionTranslationService


def make_service(fake_request) -> GeminiApiTranslationService:
    svc = GeminiApiTranslationService(api_key="test-key", model="gemini-test", max_items_per_request=4)
    svc._request = fake_request  # type: ignore[method-assign]
    return svc


class TestGeminiApiTranslator(unittest.IsolatedAsyncioTestCase):
    async def test_masks_formulas_and_skips_numbers(self):
        sent: List[List[str]] = []

        async def fake(client, texts, lang_name, lang_native) -> Optional[List[str]]:
            sent.append(list(texts))
            return [f"HI:{t}" for t in texts]

        svc = make_service(fake)
        texts = ["Find $x^2$ when x is 3", "1947", "", "$$E=mc^2$$"]
        out = await svc.translate_batch(texts, target_language="hi")

        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0], ["Find ___EXAM_BLOCK_0___ when x is 3"])  # only prose goes out
        self.assertEqual(out[0], "HI:Find $x^2$ when x is 3")  # formula restored
        self.assertEqual(out[1:], ["1947", "", "$$E=mc^2$$"])  # numbers / formulas kept as they are
        self.assertEqual(svc.failed_texts, set())

    async def test_one_bad_text_fails_alone(self):
        async def fake(client, texts, lang_name, lang_native):
            if any("BAD" in t for t in texts):
                return None  # the request keeps failing while the bad text is in it
            return [f"HI:{t}" for t in texts]

        svc = make_service(fake)
        texts = ["one", "two", "BAD three", "four", "five", "six"]
        out = await svc.translate_batch(texts, target_language="hi")

        self.assertEqual(out, ["HI:one", "HI:two", "BAD three", "HI:four", "HI:five", "HI:six"])
        self.assertEqual(svc.failed_texts, {"BAD three"})

    async def test_lost_formula_token_counts_as_failed(self):
        async def fake(client, texts, lang_name, lang_native):
            return ["translated without the token" for _ in texts]

        svc = make_service(fake)
        out = await svc.translate_batch(["Solve $a+b$ now"], target_language="mr")

        self.assertEqual(out, ["Solve $a+b$ now"])
        self.assertEqual(svc.failed_texts, {"Solve $a+b$ now"})

    async def test_failed_texts_reset_per_call(self):
        calls = {"n": 0}

        async def fake(client, texts, lang_name, lang_native):
            calls["n"] += 1
            return None if calls["n"] == 1 else [f"MR:{t}" for t in texts]

        svc = make_service(fake)
        await svc.translate_batch(["hello"], target_language="hi")
        self.assertEqual(svc.failed_texts, {"hello"})
        await svc.translate_batch(["hello"], target_language="mr")
        self.assertEqual(svc.failed_texts, set())


class FakeTranslator:
    """Translates everything except texts containing 'FAIL', which it reports as failed."""

    def __init__(self):
        self.failed_texts = set()

    async def translate_batch(self, texts, target_language, source_language="en"):
        self.failed_texts = {t for t in texts if "FAIL" in t}
        return [t if "FAIL" in t else f"[{target_language}] {t}" for t in texts]


class TestTranslateExamSkipsFailedTexts(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        async with self.engine.begin() as conn:
            await conn.run_sync(SQLModel.metadata.create_all)
        self.session_factory = sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def test_failed_texts_are_not_saved_and_retry_later(self):
        async with self.session_factory() as session:
            exam = Exam(code="t-2024", name="T 2024", source_year=2024, stage="prelims")
            session.add(exam)
            await session.commit()
            await session.refresh(exam)

            q_ok = Question(exam_id=exam.id, question_number_in_paper=1)
            q_bad = Question(exam_id=exam.id, question_number_in_paper=2)
            session.add_all([q_ok, q_bad])
            await session.commit()
            await session.refresh(q_ok)
            await session.refresh(q_bad)
            session.add_all([
                QuestionTranslation(question_id=q_ok.id, language=LanguageCode.ENGLISH, question_text="Capital of India?"),
                QuestionTranslation(question_id=q_bad.id, language=LanguageCode.ENGLISH, question_text="FAIL this one"),
            ])
            opt = QuestionOption(question_id=q_ok.id, option_label="A", display_order=1, is_correct=True)
            session.add(opt)
            await session.commit()
            await session.refresh(opt)
            session.add(OptionTranslation(option_id=opt.id, language=LanguageCode.ENGLISH, option_text="New Delhi"))
            await session.commit()

            service = QuestionTranslationService(session, translation_service=FakeTranslator())
            result = await service.translate_exam(exam.id, target_languages=[LanguageCode.HINDI])
            self.assertTrue(result["success"])
            self.assertEqual(result["translations_added"], 2)  # the OK question and its option

            hindi = (await session.exec(
                select(QuestionTranslation).where(QuestionTranslation.language == LanguageCode.HINDI)
            )).all()
            self.assertEqual({t.question_id: t.question_text for t in hindi}, {q_ok.id: "[hi] Capital of India?"})


if __name__ == "__main__":
    unittest.main()


class TestFatalErrorsStopTheRun(unittest.IsolatedAsyncioTestCase):
    """Out of credit (HTTP 402) or a bad key stops at once: no retries, no further requests."""

    def _service(self, handler, **kwargs):
        import httpx
        from app.services import gemini_api_translation_service as mod

        real_client = httpx.AsyncClient
        self.calls = 0

        def counting(request):
            self.calls += 1
            return handler(request)

        svc = GeminiApiTranslationService(api_key="test-key", model="gemini-test", max_items_per_request=2, **kwargs)

        async def no_usage(*args, **kw):
            return None

        svc._record_usage = no_usage  # type: ignore[method-assign]
        self._patch = unittest.mock.patch.object(
            mod.httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(counting), **kw))
        self._patch.start()
        self.addCleanup(self._patch.stop)
        return svc

    async def test_out_of_credit_is_not_retried(self):
        import httpx
        from app.services.gemini_api_translation_service import TranslationAborted

        svc = self._service(lambda req: httpx.Response(402, text='{"error": "prepayment credits are depleted"}'))
        with self.assertRaises(TranslationAborted) as caught:
            await svc.translate_batch(["one", "two", "three", "four", "five", "six"], target_language="hi")
        self.assertEqual(caught.exception.code, "out_of_credit")
        self.assertLessEqual(self.calls, 3)  # at most the requests already in flight, never retried
        before = self.calls
        with self.assertRaises(TranslationAborted):
            await svc.translate_batch(["seven"], target_language="hi")
        self.assertEqual(self.calls, before)  # an aborted translator sends nothing more

    async def test_invalid_key_stops(self):
        import httpx
        from app.services.gemini_api_translation_service import TranslationAborted

        svc = self._service(lambda req: httpx.Response(400, text='{"error": "API key not valid. Please pass a valid API key."}'))
        with self.assertRaises(TranslationAborted) as caught:
            await svc.translate_batch(["one"], target_language="hi")
        self.assertEqual((caught.exception.code, self.calls), ("auth", 1))

    async def test_stop_hook_is_checked_before_each_request(self):
        import httpx
        from app.services.gemini_api_translation_service import TranslationAborted

        async def stop():
            return ("stopped", "Stopped by an admin.")

        svc = self._service(lambda req: httpx.Response(200, json={}), should_stop=stop)
        with self.assertRaises(TranslationAborted) as caught:
            await svc.translate_batch(["one"], target_language="hi")
        self.assertEqual((caught.exception.code, self.calls), ("stopped", 0))
