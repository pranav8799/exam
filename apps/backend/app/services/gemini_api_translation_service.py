"""Translation through the Gemini Developer API (generativelanguage.googleapis.com, GEMINI_API_KEY).

The only translator of the platform. It runs only when an admin starts a translation run
(Admin -> Translations): nothing translates on upload, on a student request or on a schedule. It needs only the API key the embeddings already use: no Vertex AI,
no GCP project or service-account file.

Texts go to the model in chunks; each request asks for a JSON array with one translation per input,
in order. Formulas, images, HTML and tables are masked first, so the model only sees prose and
sentinel tokens it must keep.

A text the model could not translate (request kept failing, wrong number of items back, a sentinel
token lost) comes back as the original English, and is listed in `failed_texts` so callers can skip
saving it: the next run translates it again instead of it being stored as "translated" English.

Errors that no retry can fix (out of credit / billing, invalid key, no permission) raise
TranslationAborted at once and stop every request still running, so a run never keeps calling the
API after the money runs out. A run can also pass `should_stop`, checked before each request, to stop
on the admin's Stop button or when its spending cap is reached.
"""
import asyncio
import json
import re
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set, Tuple

import httpx

from app.config.logger import setup_logger
from app.config.settings import get_settings
from app.core.languages import get_language_info, normalize_language
from app.services.text_protection import TextProtectionHandler

logger = setup_logger("GeminiApiTranslation")

API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

# A text with no letters left after masking (a number, a year, a formula) needs no translation
_HAS_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)


class TranslationAborted(Exception):
    """A translation that must stop now: retrying cannot help, or the run was told to stop.

    code: out_of_credit | auth | stopped | budget
    """

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def classify_fatal(status_code: int, body: str) -> Optional[str]:
    """The TranslationAborted code for a response no retry can fix, else None."""
    text = (body or "").lower()
    if status_code == 402:
        return "out_of_credit"
    if status_code in (400, 403, 429) and any(word in text for word in ("billing", "prepay", "credit")):
        return "out_of_credit"
    if status_code in (401, 403) or (status_code == 400 and "api key not valid" in text):
        return "auth"
    return None


FATAL_MESSAGES = {
    "out_of_credit": "Gemini says the account is out of credit (billing). Add credit in Google AI Studio, then start the run again.",
    "auth": "Gemini rejected the API key or its permissions (GEMINI_API_KEY). Fix the key, then start the run again.",
}


def _needs_translation(masked: str) -> bool:
    stripped = TextProtectionHandler.SENTINEL_REGEX.sub("", masked)
    return bool(_HAS_LETTER.search(stripped))


def _chunk(items: List[Tuple[int, str]], max_items: int, max_chars: int) -> List[List[Tuple[int, str]]]:
    """Splits (index, text) pairs into requests of at most max_items texts and about max_chars chars."""
    chunks: List[List[Tuple[int, str]]] = []
    current: List[Tuple[int, str]] = []
    size = 0
    for item in items:
        length = len(item[1])
        if current and (len(current) >= max_items or size + length > max_chars):
            chunks.append(current)
            current, size = [], 0
        current.append(item)
        size += length
    if current:
        chunks.append(current)
    return chunks


class GeminiApiTranslationService:
    """Same interface as the other translators: translate_text / translate_batch."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        max_items_per_request: int = 25,
        max_chars_per_request: int = 12000,
        concurrency: int = 6,
        max_retries: int = 4,
        timeout_seconds: float = 120.0,
        should_stop: Optional[Callable[[], Awaitable[Optional[Tuple[str, str]]]]] = None,
    ):
        settings = get_settings()
        self.api_key = api_key or settings.GEMINI_API_KEY
        self.model = model or settings.GEMINI_TRANSLATION_MODEL
        self.max_items = max_items_per_request
        self.max_chars = max_chars_per_request
        self.concurrency = concurrency
        self.max_retries = max_retries
        self.timeout = timeout_seconds
        # Dropped (set to None) the first time the model rejects it, so later requests don't repeat the error
        self.thinking_level: Optional[str] = settings.GEMINI_TRANSLATION_THINKING_LEVEL or None
        # English texts whose translation failed in the last translate_batch call; callers skip saving
        # these so a later run retries them
        self.failed_texts: Set[str] = set()
        # Checked before every request: returns (code, message) to stop the run, else None
        self.should_stop = should_stop
        # Set once a request hits a fatal error, so the other requests of the batch stop too
        self.aborted: Optional[TranslationAborted] = None
        # What this translator has spent so far (successful requests), for run budgets and summaries
        self.spent_usd: float = 0.0
        self.requests_ok = 0
        self.requests_failed = 0
        self.input_tokens = 0
        self.output_tokens = 0
        if not self.api_key:
            logger.warning("GEMINI_API_KEY is not set; Gemini translations will fail until it is configured.")

    async def translate_text(self, text: str, target_language: str, source_language: str = "en") -> str:
        if not text or not str(text).strip():
            return text or ""
        results = await self.translate_batch([text], target_language=target_language, source_language=source_language)
        return results[0] if results else text

    async def translate_batch(self, texts: List[str], target_language: str, source_language: str = "en") -> List[str]:
        self.failed_texts = set()
        if not texts:
            return []
        target_iso, _ = normalize_language(target_language)
        source_iso, _ = normalize_language(source_language)
        if target_iso == source_iso:
            return list(texts)

        results: List[str] = [t or "" for t in texts]
        masked: Dict[int, Tuple[str, Dict[str, str]]] = {}
        todo: List[Tuple[int, str]] = []
        for i, text in enumerate(texts):
            if not text or not str(text).strip():
                continue
            m, store = TextProtectionHandler.mask(str(text))
            if not _needs_translation(m):
                continue  # numbers / formulas only: the English is the translation
            masked[i] = (m, store)
            todo.append((i, m))
        if not todo:
            return results

        if not self.api_key:
            self.failed_texts.update(texts[i] for i, _ in todo)
            logger.error("GEMINI_API_KEY is not set; returning the original texts untranslated.")
            return results

        info = get_language_info(target_iso)
        chunks = _chunk(todo, self.max_items, self.max_chars)
        started = time.monotonic()
        sem = asyncio.Semaphore(self.concurrency)
        failed_count = 0

        async with httpx.AsyncClient(timeout=self.timeout) as client:

            async def run(chunk: List[Tuple[int, str]]) -> List[Tuple[int, Optional[str]]]:
                async with sem:
                    return await self._translate_chunk(client, chunk, info.name, info.native_name)

            gathered = await asyncio.gather(*(run(c) for c in chunks), return_exceptions=True)
            if self.aborted is not None:
                raise self.aborted
            for pairs in gathered:
                if isinstance(pairs, BaseException):
                    raise pairs
                for i, translated in pairs:
                    if translated is None:
                        failed_count += 1
                        self.failed_texts.add(texts[i])
                    else:
                        results[i] = TextProtectionHandler.unmask(translated, masked[i][1])

        logger.info(
            f"Gemini {self.model}: {len(todo) - failed_count}/{len(todo)} texts into '{target_iso}' "
            f"in {len(chunks)} request(s), {time.monotonic() - started:.1f}s"
            + (f"; {failed_count} failed (left for retry)" if failed_count else "")
        )
        return results

    async def _translate_chunk(
        self, client: httpx.AsyncClient, chunk: List[Tuple[int, str]], lang_name: str, lang_native: str
    ) -> List[Tuple[int, Optional[str]]]:
        """Translates one chunk; a chunk that keeps failing is split in two so one bad text loses only itself."""
        texts = [t for _, t in chunk]
        translated = await self._request(client, texts, lang_name, lang_native)
        if translated is not None:
            out: List[Tuple[int, Optional[str]]] = []
            for (i, src), dst in zip(chunk, translated):
                # Every masked block must survive, or the formula/image it stands for would be lost
                tokens = set(TextProtectionHandler.SENTINEL_REGEX.findall(src))
                ok = tokens <= set(TextProtectionHandler.SENTINEL_REGEX.findall(dst)) and bool(dst.strip())
                out.append((i, dst if ok else None))
            return out
        if len(chunk) == 1:
            return [(chunk[0][0], None)]
        mid = len(chunk) // 2
        return (
            await self._translate_chunk(client, chunk[:mid], lang_name, lang_native)
            + await self._translate_chunk(client, chunk[mid:], lang_name, lang_native)
        )

    def _prompt(self, texts: List[str], lang_name: str, lang_native: str) -> str:
        return (
            f"You translate Indian competitive-exam questions from English into {lang_name} ({lang_native}).\n"
            f"Translate each of the {len(texts)} items in the JSON array below.\n"
            "Rules:\n"
            "1. Use the standard terms of official Indian government exams in that language; keep proper "
            "names, abbreviations (UPSC, GDP, RBI) and units as exam papers write them.\n"
            "2. Copy every token like ___EXAM_BLOCK_0___ exactly; never translate, move into another item or drop it.\n"
            "3. Keep numbers, option labels such as (a) or A., numbering, line breaks, Markdown and punctuation.\n"
            "4. Return a JSON array of exactly the same length, item i being the translation of input item i.\n\n"
            + json.dumps(texts, ensure_ascii=False)
        )

    async def _request(
        self, client: httpx.AsyncClient, texts: List[str], lang_name: str, lang_native: str
    ) -> Optional[List[str]]:
        """One generateContent call with retries; the list of translations, or None if it kept failing."""
        url = f"{API_BASE}/{self.model}:generateContent"
        body = {
            "contents": [{"role": "user", "parts": [{"text": self._prompt(texts, lang_name, lang_native)}]}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                "responseSchema": {"type": "ARRAY", "items": {"type": "STRING"}},
            },
        }
        if self.thinking_level:
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": self.thinking_level}
        for attempt in range(1, self.max_retries + 1):
            await self._check_stop()
            started = time.monotonic()
            error: Optional[str] = None
            try:
                # Key in a header, not the URL: httpx logs request URLs
                resp = await client.post(url, headers={"x-goog-api-key": self.api_key}, json=body)
            except httpx.HTTPError as net_err:
                error = f"{type(net_err).__name__}: {net_err}"
                resp = None

            if resp is not None and resp.status_code == 200:
                data = resp.json()
                await self._record_usage(data.get("usageMetadata") or {}, started, "ok", None, lang_name)
                try:
                    parsed = json.loads(data["candidates"][0]["content"]["parts"][0]["text"])
                except (KeyError, IndexError, TypeError, ValueError) as parse_err:
                    error = f"unreadable response: {parse_err}"
                else:
                    if isinstance(parsed, list) and len(parsed) == len(texts):
                        return [str(x) for x in parsed]
                    error = f"expected {len(texts)} items, got {len(parsed) if isinstance(parsed, list) else type(parsed).__name__}"
            elif resp is not None:
                error = f"HTTP {resp.status_code}: {resp.text[:300]}"
                await self._record_usage({}, started, "error", error, lang_name)
                gen = body["generationConfig"]
                if resp.status_code == 400 and "thinking" in resp.text.lower() and "thinkingConfig" in gen:
                    # Not every model accepts every thinking level; fall back to the model's default
                    logger.warning(f"{self.model} rejects thinkingLevel={self.thinking_level}; using its default from now on.")
                    self.thinking_level = None
                    del gen["thinkingConfig"]
                    continue
                fatal = classify_fatal(resp.status_code, resp.text)
                if fatal:
                    logger.error(f"Gemini translation stopped: {FATAL_MESSAGES[fatal]} ({error})")
                    if self.aborted is None:
                        self.aborted = TranslationAborted(fatal, FATAL_MESSAGES[fatal])
                    raise self.aborted
                if resp.status_code in (400, 404):
                    logger.error(f"Gemini translation request rejected ({error}); not retrying.")
                    return None

            backoff = min(60.0, 2.0 * (2 ** (attempt - 1)))
            if resp is not None and resp.status_code == 429:
                backoff = max(backoff, 10.0)
            logger.warning(f"Gemini translation attempt {attempt}/{self.max_retries} failed ({error}); retrying in {backoff:.0f}s")
            if attempt < self.max_retries:
                await asyncio.sleep(backoff)
        return None

    async def _check_stop(self) -> None:
        if self.aborted is not None:
            raise self.aborted
        if self.should_stop is not None:
            reason = await self.should_stop()
            if reason:
                self.aborted = TranslationAborted(reason[0], reason[1])
                raise self.aborted

    async def _record_usage(
        self, usage: Dict[str, Any], started: float, status: str, error: Optional[str], lang_name: str
    ) -> None:
        """One llm_usage_events row per request, like the LangChain-based features write."""
        from app.llm.usage import _as_int, _usage_context, compute_cost_usd, record_usage_event

        context = dict(_usage_context.get())
        tokens = {
            "input_tokens": int(usage.get("promptTokenCount") or 0),
            "cached_tokens": int(usage.get("cachedContentTokenCount") or 0),
            "output_tokens": int(usage.get("candidatesTokenCount") or 0),
            "thinking_tokens": int(usage.get("thoughtsTokenCount") or 0),
        }
        fields: Dict[str, Any] = {
            "feature": "translation",
            "model": self.model,
            "latency_ms": int((time.monotonic() - started) * 1000),
            "exam_id": _as_int(context.get("exam_id")),
            "attempt_id": _as_int(context.get("attempt_id")),
            "user_id": _as_int(context.get("user_id")),
            "detail": str(context.get("detail") or lang_name)[:128],
            "status": status,
        }
        if status == "ok":
            cost_usd = compute_cost_usd(self.model, **tokens)
            self.spent_usd += cost_usd
            self.requests_ok += 1
            self.input_tokens += tokens["input_tokens"]
            self.output_tokens += tokens["output_tokens"] + tokens["thinking_tokens"]
            fields.update(tokens, cost_usd=round(cost_usd, 6), cost_inr=round(cost_usd * get_settings().LLM_USD_TO_INR, 4))
        else:
            self.requests_failed += 1
            fields["error"] = (error or "")[:500]
        await record_usage_event(**fields)
