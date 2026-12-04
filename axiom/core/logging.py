"""AXIOM logging: custom levels, in-memory ring buffer and rotating file.

Levels (numeric value used for filtering by verbosity):

    DEBUG 10 < INFO 20 < VISION 21 < STRATEGY 22 < TASK 23 < MEMORY 24
    < SUCCESS 25 < WARNING 30 < ERROR 40

VISION / STRATEGY / TASK / MEMORY are domain channels that rank like INFO.
"""

from __future__ import annotations

import logging
import logging.handlers
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

VISION = 21
STRATEGY = 22
TASK = 23
MEMORY = 24
SUCCESS = 25

CUSTOM_LEVELS = {VISION: "VISION", STRATEGY: "STRATEGY", TASK: "TASK",
                 MEMORY: "MEMORY", SUCCESS: "SUCCESS"}
ALL_LEVEL_NAMES = ("INFO", "SUCCESS", "WARNING", "ERROR", "DEBUG",
                   "VISION", "STRATEGY", "TASK", "MEMORY")

for _value, _name in CUSTOM_LEVELS.items():
    logging.addLevelName(_value, _name)

ROOT_LOGGER = "axiom"


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name if name.startswith(ROOT_LOGGER) else f"{ROOT_LOGGER}.{name}")


def log_success(logger: logging.Logger, msg: str, *args) -> None:
    logger.log(SUCCESS, msg, *args)


@dataclass(frozen=True)
class LogEntry:
    seq: int
    ts: float
    level: str
    levelno: int
    source: str
    message: str

    def format(self) -> str:
        t = time.strftime("%H:%M:%S", time.localtime(self.ts))
        ms = int((self.ts % 1) * 1000)
        return f"{t}.{ms:03d} [{self.level:<8}] {self.source}: {self.message}"


class LogBuffer(logging.Handler):
    """Thread-safe bounded buffer of recent log entries, polled by the UI."""

    def __init__(self, capacity: int = 5000):
        super().__init__(level=logging.DEBUG)
        self._entries: deque[LogEntry] = deque(maxlen=capacity)
        self._lock = threading.Lock()
        self._seq = 0
        self._listeners: list[Callable[[LogEntry], None]] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
            if record.exc_info and record.exc_info[1] is not None:
                message += f" ({type(record.exc_info[1]).__name__}: {record.exc_info[1]})"
            source = record.name
            if source.startswith(ROOT_LOGGER + "."):
                source = source[len(ROOT_LOGGER) + 1:]
            with self._lock:
                self._seq += 1
                entry = LogEntry(self._seq, record.created, record.levelname,
                                 record.levelno, source, message)
                self._entries.append(entry)
                listeners = list(self._listeners)
            for cb in listeners:
                try:
                    cb(entry)
                except Exception:
                    pass
        except Exception:
            self.handleError(record)

    def add_listener(self, cb: Callable[[LogEntry], None]) -> None:
        with self._lock:
            self._listeners.append(cb)

    def since(self, seq: int) -> list[LogEntry]:
        with self._lock:
            if not self._entries or self._entries[-1].seq <= seq:
                return []
            return [e for e in self._entries if e.seq > seq]

    def all(self) -> list[LogEntry]:
        with self._lock:
            return list(self._entries)

    @property
    def last_seq(self) -> int:
        with self._lock:
            return self._seq

    def last_where(self, predicate: Callable[[LogEntry], bool], scan: int = 500) -> LogEntry | None:
        with self._lock:
            for i, e in enumerate(reversed(self._entries)):
                if i >= scan:
                    break
                if predicate(e):
                    return e
        return None

    def last_of_level(self, levels: Iterable[str]) -> LogEntry | None:
        wanted = set(levels)
        with self._lock:
            for e in reversed(self._entries):
                if e.level in wanted:
                    return e
        return None


_buffer: LogBuffer | None = None
_file_handler: logging.Handler | None = None
_console_handler: logging.Handler | None = None


def setup_logging(log_file: Path | None, level: str = "INFO", console: bool = False) -> LogBuffer:
    """Configure the ``axiom`` logger tree. Safe to call several times."""
    global _buffer, _file_handler, _console_handler
    root = logging.getLogger(ROOT_LOGGER)
    root.setLevel(logging.DEBUG)
    root.propagate = False

    if _buffer is None:
        _buffer = LogBuffer()
        root.addHandler(_buffer)

    fmt = logging.Formatter("%(asctime)s.%(msecs)03d [%(levelname)-8s] %(name)s: %(message)s",
                            "%Y-%m-%d %H:%M:%S")
    if log_file is not None and _file_handler is None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        _file_handler = logging.handlers.RotatingFileHandler(
            log_file, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
        _file_handler.setFormatter(fmt)
        root.addHandler(_file_handler)
    if console and _console_handler is None and sys.stderr is not None:
        _console_handler = logging.StreamHandler(sys.stderr)
        _console_handler.setFormatter(fmt)
        root.addHandler(_console_handler)

    set_verbosity(level)
    return _buffer


def set_verbosity(level: str) -> None:
    """Apply the user-selected verbosity to the buffer, file and console."""
    numeric = {"DEBUG": logging.DEBUG, "INFO": logging.INFO,
               "WARNING": logging.WARNING}.get(level.upper(), logging.INFO)
    for h in (_buffer, _file_handler, _console_handler):
        if h is not None:
            h.setLevel(numeric)


def get_buffer() -> LogBuffer:
    if _buffer is None:
        return setup_logging(None)
    return _buffer


def install_exception_hooks() -> None:
    """Route uncaught exceptions (main and worker threads) to the log."""
    log = get_logger("core.crash")

    def excepthook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        log.error("Exception non gérée : %s", exc, exc_info=(exc_type, exc, tb))

    def thread_hook(args: threading.ExceptHookArgs):
        log.error("Exception non gérée dans le thread %s : %s",
                  args.thread.name if args.thread else "?", args.exc_value,
                  exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = excepthook
    threading.excepthook = thread_hook
