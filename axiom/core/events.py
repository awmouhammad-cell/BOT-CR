"""Thread-safe publish/subscribe event bus used for inter-module communication.

Handlers run synchronously in the publisher's thread. UI code must hop to the
Qt main thread itself (see ``axiom.ui.bridge.QtEventBridge``).
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

log = logging.getLogger("axiom.core.events")


@dataclass(frozen=True)
class Event:
    topic: str
    data: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)


Handler = Callable[[Event], None]


class EventBus:
    """Topics are dotted strings; subscribing to ``"capture.*"`` receives
    every ``capture.<x>`` event and ``"*"`` receives everything."""

    def __init__(self) -> None:
        self._subs: dict[str, list[Handler]] = {}
        self._lock = threading.Lock()

    def subscribe(self, topic: str, handler: Handler) -> Callable[[], None]:
        with self._lock:
            self._subs.setdefault(topic, []).append(handler)

        def unsubscribe() -> None:
            with self._lock:
                handlers = self._subs.get(topic, [])
                if handler in handlers:
                    handlers.remove(handler)
        return unsubscribe

    def publish(self, topic: str, **data: Any) -> Event:
        event = Event(topic, data)
        with self._lock:
            handlers = list(self._subs.get(topic, ()))
            prefix = topic.split(".", 1)[0] + ".*"
            handlers += self._subs.get(prefix, ())
            handlers += self._subs.get("*", ())
        for h in handlers:
            try:
                h(event)
            except Exception:
                log.exception("Erreur dans un gestionnaire de l'événement %s", topic)
        return event
