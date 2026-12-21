"""Central log: warnings, errors and key events from every service, saved in app_logs (Admin -> Logs).

What is saved
- Every WARNING, ERROR and CRITICAL record of any logger in the process (our loggers and libraries).
- INFO records only when they are key events, written with log_event() (a translation run started or
  finished, ...). Ordinary INFO lines, health checks and cache hits stay in the console only.
- Each row has: time, level, service (RAILWAY_SERVICE_NAME: api / worker / worker-translation, else
  "local"), category (translation, extraction, vectors, payments, auth, notifications, database, ai, api,
  app), logger, message, task id, paper id (when the message names one), traceback, details.

Floods
- The same message (numbers ignored) from the same logger and service within a minute updates one row:
  repeat_count goes up and last_seen_at moves on. A retry storm of 10,000 identical warnings is one row.
- The queue holds at most QUEUE_MAX records; when the database is slow, extra records are dropped (and
  counted), never blocking the code that logs.

How
- install() adds DatabaseLogHandler to the root logger (once per process): emit() only formats and queues.
  A daemon thread with its own event loop and a NullPool engine writes in batches every couple of seconds,
  and deletes rows older than RETENTION_DAYS once an hour. Records from the writer itself are ignored.
- Called from the API startup and from each Celery worker process. Off for SQLite and under pytest
  (APP_LOGS_ENABLED=false turns it off too).
"""
import asyncio
import hashlib
import json
import logging
import os
import queue
import re
import sys
import threading
import time
import traceback as tb
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

RETENTION_DAYS = 30
DEDUPE_SECONDS = 60
QUEUE_MAX = 5000
BATCH_MAX = 200
FLUSH_SECONDS = 2.0
WRITER_LOGGER = "AppLogWriter"

EVENT_ATTR = "app_event"
_IGNORED_LOGGERS = ("sqlalchemy", "asyncpg", WRITER_LOGGER, "uvicorn.access")

# Logger-name keywords -> category (first match wins; a log_event category overrides)
_CATEGORY_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("translation", ("translat", "gemini")),
    ("vectors", ("search", "vector", "embed", "similar", "bm25", "jina")),
    ("extraction", ("extract", "pipeline", "vision", "ocr", "pdf", "answerkey", "answer_key", "exam_task", "examtask", "upload", "graph")),
    ("payments", ("payment", "razorpay", "subscription", "billing", "invoice")),
    ("auth", ("auth", "security", "login", "mfa", "otp", "token")),
    ("notifications", ("email", "notif", "digest", "scheduler", "push", "sms")),
    ("database", ("database", "migration", "alembic")),
    ("ai", ("llm", "usage", "openai", "anthropic", "langchain", "model")),
    ("api", ("uvicorn", "fastapi", "starlette", "http", "request", "router", "api")),
)
_EXAM_ID = re.compile(r"(?:exam|paper)[_\s]*(?:#|id\s*[#:=]?\s*#?)(\d{1,10})", re.IGNORECASE)
_DIGITS = re.compile(r"\d+")

_installed = False
_handler: Optional["DatabaseLogHandler"] = None


def service_name() -> str:
    return (os.getenv("RAILWAY_SERVICE_NAME") or os.getenv("APP_SERVICE_NAME") or "local")[:64]


def category_for(logger_name: str) -> str:
    name = (logger_name or "").lower()
    for category, words in _CATEGORY_RULES:
        if any(w in name for w in words):
            return category
    return "app"


def log_event(event: str, message: str, level: str = "INFO", category: Optional[str] = None,
              exam_id: Optional[int] = None, details: Optional[Dict[str, Any]] = None,
              logger_name: str = "Events") -> None:
    """A key event: shown in the console like any log line and always saved in the central log."""
    from app.config.logger import setup_logger

    levelno = getattr(logging, (level or "INFO").upper(), logging.INFO)
    lg = setup_logger(logger_name)
    # handle() skips the logger's level check: a key event is saved even when LOG_LEVEL is WARNING
    record = lg.makeRecord(lg.name, levelno, "(event)", 0, message, None, None, extra={
        EVENT_ATTR: event, "app_category": category, "app_exam_id": exam_id, "app_details": details,
    })
    lg.handle(record)


def _enabled() -> bool:
    if os.getenv("APP_LOGS_ENABLED", "true").lower() in ("0", "false", "no", "off"):
        return False
    if "pytest" in sys.modules or os.getenv("PYTEST_CURRENT_TEST"):
        return False
    try:
        from app.config.settings import get_settings
        url = get_settings().DATABASE_URL or ""
    except Exception:
        return False
    return url.startswith(("postgres://", "postgresql://", "postgresql+asyncpg://"))


def install() -> bool:
    """Adds the database handler to the root logger once per process. Returns whether it is on."""
    global _installed, _handler
    if _installed:
        return True
    if not _enabled():
        return False
    _handler = DatabaseLogHandler()
    logging.getLogger().addHandler(_handler)
    _installed = True
    logging.getLogger(WRITER_LOGGER).info(f"Central log on (service '{service_name()}', kept {RETENTION_DAYS} days).")
    return True


def record_to_row(record: logging.LogRecord) -> Dict[str, Any]:
    """The app_logs row for a log record (also used by tests)."""
    try:
        message = record.getMessage()
    except Exception:
        message = str(record.msg)
    trace = None
    if record.exc_info:
        trace = "".join(tb.format_exception(*record.exc_info))[-20000:]
    elif record.stack_info:
        trace = str(record.stack_info)[-20000:]
    exam_id = getattr(record, "app_exam_id", None)
    if exam_id is None:
        match = _EXAM_ID.search(message or "")
        exam_id = int(match.group(1)) if match else None
    task_id = getattr(record, "task_id", None)
    if task_id in (None, "", "N/A"):
        task_id = None
    event = getattr(record, EVENT_ATTR, None)
    category = getattr(record, "app_category", None) or category_for(record.name)
    level = "INFO" if record.levelno < logging.WARNING else ("CRITICAL" if record.levelno >= logging.CRITICAL else record.levelname)
    service = service_name()
    key = f"{service}|{record.name}|{level}|{event or ''}|{_DIGITS.sub('#', (message or '')[:300])}"
    return {
        "created_at": datetime.fromtimestamp(record.created, tz=timezone.utc),
        "level": level[:10],
        "service": service,
        "category": category[:32],
        "logger": (record.name or "")[:128],
        "event": (event or None) and str(event)[:64],
        "message": (message or "")[:20000],
        "task_id": str(task_id)[:64] if task_id else None,
        "exam_id": int(exam_id) if exam_id is not None else None,
        "details": getattr(record, "app_details", None) or {"file": f"{record.filename}:{record.lineno}"},
        "traceback": trace,
        "fingerprint": hashlib.sha1(key.encode("utf-8", "replace")).hexdigest(),
    }


def should_save(record: logging.LogRecord) -> bool:
    if any(record.name == n or record.name.startswith(n + ".") for n in _IGNORED_LOGGERS):
        return False
    return record.levelno >= logging.WARNING or bool(getattr(record, EVENT_ATTR, None))


class DatabaseLogHandler(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.INFO)
        self.queue: "queue.Queue[Dict[str, Any]]" = queue.Queue(maxsize=QUEUE_MAX)
        self.dropped = 0
        self._thread = threading.Thread(target=self._run, name="app-log-writer", daemon=True)
        self._thread_id: Optional[int] = None
        self._thread.start()

    def emit(self, record: logging.LogRecord) -> None:
        if threading.get_ident() == self._thread_id or not should_save(record):
            return
        try:
            self.queue.put_nowait(record_to_row(record))
        except queue.Full:
            self.dropped += 1
        except Exception:
            pass  # logging must never break the caller

    # -- writer thread --------------------------------------------------------------------------------

    def _run(self) -> None:
        self._thread_id = threading.get_ident()
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._writer())
        except Exception as err:  # the writer stopping only means no rows are saved
            print(f"[AppLogWriter] stopped: {err}", file=sys.stderr)

    async def _writer(self) -> None:
        from sqlalchemy.ext.asyncio import create_async_engine
        from sqlalchemy.pool import NullPool
        from app.db.session import db_url

        engine = create_async_engine(db_url, poolclass=NullPool)
        recent: Dict[str, Tuple[int, float]] = {}  # fingerprint -> (row id, monotonic time of first write)
        last_cleanup = 0.0
        while True:
            # This thread and its loop only write logs, so waiting on the queue here blocks nothing else
            batch = self._take_batch()
            now = time.monotonic()
            recent = {k: v for k, v in recent.items() if now - v[1] < DEDUPE_SECONDS}
            try:
                if batch or self.dropped:
                    await self._write(engine, batch, recent)
                if now - last_cleanup > 3600:
                    last_cleanup = now
                    await self._cleanup(engine)
            except Exception as err:
                print(f"[AppLogWriter] could not save {len(batch)} log row(s): {err}", file=sys.stderr)
                await asyncio.sleep(10)

    def _take_batch(self) -> List[Dict[str, Any]]:
        batch: List[Dict[str, Any]] = []
        try:
            batch.append(self.queue.get(timeout=FLUSH_SECONDS))
        except queue.Empty:
            return batch
        deadline = time.monotonic() + 0.5
        while len(batch) < BATCH_MAX and time.monotonic() < deadline:
            try:
                batch.append(self.queue.get_nowait())
            except queue.Empty:
                time.sleep(0.05)
        return batch

    async def _write(self, engine, batch: List[Dict[str, Any]], recent: Dict[str, Tuple[int, float]]) -> None:
        from sqlalchemy import text

        if self.dropped:
            dropped, self.dropped = self.dropped, 0
            batch.append({
                "created_at": datetime.now(timezone.utc), "level": "WARNING", "service": service_name(),
                "category": "app", "logger": WRITER_LOGGER, "event": "LOGS_DROPPED",
                "message": f"{dropped} log record(s) were dropped because the log queue was full.",
                "task_id": None, "exam_id": None, "details": None, "traceback": None,
                "fingerprint": hashlib.sha1(f"{service_name()}|dropped".encode()).hexdigest(),
            })
        # Fold repeats inside the batch first
        folded: Dict[str, Dict[str, Any]] = {}
        for row in batch:
            same = folded.get(row["fingerprint"])
            if same is None:
                folded[row["fingerprint"]] = {**row, "repeat": 1, "last_seen_at": row["created_at"]}
            else:
                same["repeat"] += 1
                same["last_seen_at"] = max(same["last_seen_at"], row["created_at"])
        async with engine.begin() as conn:
            for fp, row in folded.items():
                seen = recent.get(fp)
                if seen is not None:
                    await conn.execute(text(
                        "UPDATE app_logs SET repeat_count = repeat_count + :n, last_seen_at = :seen WHERE id = :id"
                    ), {"n": row["repeat"], "seen": row["last_seen_at"], "id": seen[0]})
                    continue
                new_id = (await conn.execute(text(
                    "INSERT INTO app_logs (created_at, last_seen_at, level, service, category, logger, event, message, "
                    "task_id, exam_id, details, traceback, fingerprint, repeat_count) VALUES (:created_at, :last_seen_at, "
                    ":level, :service, :category, :logger, :event, :message, :task_id, :exam_id, CAST(:details AS JSONB), "
                    ":traceback, :fingerprint, :repeat) RETURNING id"
                ), {**{k: row[k] for k in ("created_at", "last_seen_at", "level", "service", "category", "logger",
                                           "event", "message", "task_id", "exam_id", "traceback", "fingerprint", "repeat")},
                    "details": json.dumps(row["details"], default=str) if row.get("details") is not None else None})).scalar()
                recent[fp] = (int(new_id), time.monotonic())

    async def _cleanup(self, engine) -> None:
        from sqlalchemy import text
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM app_logs WHERE created_at < :cutoff"),
                               {"cutoff": datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)})
