"""Capture manager: background worker that finds the game window, captures it
with the best available backend and recovers from interruptions.

The worker never blocks the UI: it publishes the latest frame into a single
slot (older frames are dropped, nothing accumulates in memory) and a status
snapshot that the UI polls.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Callable

import numpy as np

from ..core.config import CaptureConfig
from ..core.errors import CaptureError
from ..core.events import EventBus
from .backends import AUTO_ORDER, BACKENDS, CaptureBackend, WgcBackend, is_black
from .detector import DetectionResult, GameDetector
from .windows import WindowInfo, WindowProvider

log = logging.getLogger("axiom.capture.manager")


def make_backend(name: str, cfg: CaptureConfig) -> CaptureBackend:
    if name == "wgc":
        b: CaptureBackend = WgcBackend(capture_cursor=cfg.capture_cursor,
                                       draw_border=cfg.draw_border,
                                       min_interval_ms=max(1, int(1000 / cfg.target_fps)))
    else:
        b = BACKENDS[name]()
    b.crop_to_client = cfg.crop_to_client
    return b


class CaptureState(str, Enum):
    STOPPED = "stopped"
    SEARCHING = "searching"
    CONNECTING = "connecting"
    CAPTURING = "capturing"
    PAUSED = "paused"
    MINIMIZED = "minimized"
    WINDOW_CLOSED = "window_closed"
    ERROR = "error"


STATE_LABELS = {
    CaptureState.STOPPED: "Arrêtée",
    CaptureState.SEARCHING: "Recherche du jeu…",
    CaptureState.CONNECTING: "Connexion à la fenêtre…",
    CaptureState.CAPTURING: "Capture en cours",
    CaptureState.PAUSED: "En pause",
    CaptureState.MINIMIZED: "Fenêtre minimisée — capture impossible",
    CaptureState.WINDOW_CLOSED: "Fenêtre fermée — reconnexion…",
    CaptureState.ERROR: "Erreur de capture",
}


@dataclass
class CaptureStatus:
    state: CaptureState = CaptureState.STOPPED
    backend: str = ""
    backend_label: str = ""
    window: WindowInfo | None = None
    resolution: tuple[int, int] = (0, 0)
    capture_fps: float = 0.0
    frames_total: int = 0
    background_frames: int = 0
    game_foreground: bool | None = None
    last_frame_ts: float = 0.0
    unchanged_s: float = 0.0
    frozen: bool = False
    black_frame: bool = False
    error: str = ""
    test_source: bool = False
    detection: DetectionResult | None = None
    attempts: dict[str, str] = field(default_factory=dict)
    started_ts: float = 0.0

    @property
    def state_label(self) -> str:
        return STATE_LABELS[self.state]


class FrameSlot:
    """Holds only the most recent frame."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._seq = 0
        self._ts = 0.0

    def put(self, frame: np.ndarray) -> int:
        with self._lock:
            self._frame = frame
            self._seq += 1
            self._ts = time.time()
            return self._seq

    def get(self) -> tuple[int, np.ndarray | None, float]:
        with self._lock:
            return self._seq, self._frame, self._ts

    def clear(self) -> None:
        with self._lock:
            self._frame = None


class _FreezeDetector:
    def __init__(self) -> None:
        self._sig: np.ndarray | None = None
        self.last_change = time.monotonic()

    def reset(self) -> None:
        self._sig = None
        self.last_change = time.monotonic()

    def update(self, frame: np.ndarray) -> None:
        h, w = frame.shape[:2]
        sig = frame[::max(1, h // 48), ::max(1, w // 48)].astype(np.int16)
        if self._sig is None or self._sig.shape != sig.shape or \
                float(np.abs(sig - self._sig).mean()) > 0.8:
            self.last_change = time.monotonic()
        self._sig = sig

    def unchanged_for(self) -> float:
        return time.monotonic() - self.last_change


class CaptureManager:
    WINDOW_CHECK_INTERVAL = 0.5
    FIRST_FRAME_TIMEOUT = 2.0
    MAX_CONSECUTIVE_ERRORS = 5

    def __init__(self, config: Callable[[], CaptureConfig], provider: WindowProvider,
                 detector: GameDetector, bus: EventBus | None = None, db=None,
                 game_id: str | None = None):
        self._config = config
        self.provider = provider
        self.detector = detector
        self.bus = bus or EventBus()
        self.db = db
        self.game_id = game_id
        self.frames = FrameSlot()
        self._status = CaptureStatus()
        self._status_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._restart = threading.Event()
        self._fps_window: deque[float] = deque(maxlen=240)
        self._freeze = _FreezeDetector()
        self._capture_session: int | None = None
        self._session_frames = 0
        self._session_start = 0.0

    # -- public API (thread-safe) --------------------------------------------
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            if self._paused.is_set():
                self.resume()
            return
        self._stop.clear()
        self._paused.clear()
        self._thread = threading.Thread(target=self._run_safe, name="axiom-capture", daemon=True)
        self._thread.start()
        log.info("Capture démarrée.")

    def stop(self, timeout: float = 3.0) -> None:
        if not self.running:
            return
        self._stop.set()
        self._thread.join(timeout)
        if self._thread.is_alive():
            log.warning("Le thread de capture ne s'est pas arrêté en %.0f s.", timeout)
        else:
            log.info("Capture arrêtée.")
        self._thread = None

    def pause(self) -> None:
        if self.running:
            self._paused.set()
            log.info("Capture en pause.")

    def resume(self) -> None:
        if self._paused.is_set():
            self._paused.clear()
            log.info("Capture reprise.")

    def restart(self) -> None:
        """Re-detect the window and re-open the backend (e.g. after settings change)."""
        self._restart.set()

    def status(self) -> CaptureStatus:
        with self._status_lock:
            return replace(self._status, attempts=dict(self._status.attempts))

    def latest(self) -> tuple[int, np.ndarray | None, float]:
        return self.frames.get()

    # -- internals ------------------------------------------------------------
    def _set(self, **changes) -> None:
        with self._status_lock:
            old_state = self._status.state
            for k, v in changes.items():
                setattr(self._status, k, v)
            new_state = self._status.state
        if "state" in changes and new_state != old_state:
            self.bus.publish("capture.state", state=new_state.value, label=STATE_LABELS[new_state])

    def _run_safe(self) -> None:
        try:
            self._run()
        except Exception as exc:  # last-resort guard: report, never die silently
            log.exception("Erreur fatale du thread de capture")
            self._set(state=CaptureState.ERROR, error=str(exc))
        finally:
            self.frames.clear()

    def _run(self) -> None:
        backend: CaptureBackend | None = None
        window: WindowInfo | None = None
        next_search = 0.0
        next_check = 0.0
        last_client: tuple[int, int] | None = None
        consecutive_errors = 0
        failed_backends: set[str] = set()
        black_since: float | None = None
        last_window_title = None
        self._set(state=CaptureState.SEARCHING, error="", frames_total=0, background_frames=0,
                  started_ts=time.time(), test_source=False, attempts={})

        def close_backend(reason: str) -> None:
            nonlocal backend
            if backend is not None:
                try:
                    backend.close()
                except Exception as exc:
                    log.debug("Fermeture du backend : %s", exc)
                backend = None
            self._end_db_session(reason)

        try:
            while not self._stop.is_set():
                cfg = self._config()
                now = time.monotonic()

                if self._restart.is_set():
                    self._restart.clear()
                    close_backend("redémarrage")
                    window, last_client, next_search = None, None, 0.0
                    failed_backends.clear()
                    self._set(state=CaptureState.SEARCHING, attempts={})

                if self._paused.is_set():
                    if self._status.state != CaptureState.PAUSED:
                        self._set(state=CaptureState.PAUSED, capture_fps=0.0)
                    self._stop.wait(0.1)
                    continue
                if self._status.state == CaptureState.PAUSED:
                    self._set(state=CaptureState.CAPTURING if backend else CaptureState.SEARCHING)
                    self._freeze.reset()

                # ---- acquire a source ------------------------------------
                if backend is None:
                    if cfg.method == "test":
                        backend = BACKENDS["test"]()
                        backend.open(None)
                        window = None
                        self._set(state=CaptureState.CAPTURING, backend="test",
                                  backend_label=backend.label, window=None, test_source=True,
                                  error="")
                        self._start_db_session(backend, None, (0, 0))
                        log.warning("SOURCE DE TEST active : les images ne proviennent pas du jeu.")
                        continue
                    if now < next_search:
                        self._stop.wait(0.1)
                        continue
                    if self._status.state not in (CaptureState.WINDOW_CLOSED, CaptureState.MINIMIZED,
                                                  CaptureState.ERROR):
                        self._set(state=CaptureState.SEARCHING)
                    det = self.detector.detect(cfg.target_window)
                    self._set(detection=det, test_source=False)
                    self.bus.publish("capture.detection", result=det)
                    if not det.platform_supported:
                        self._set(state=CaptureState.ERROR,
                                  error="La capture de fenêtres nécessite Windows. "
                                        "Utilisez la source de test pour vérifier l'interface.")
                        next_search = now + 30
                        continue
                    if det.game_window is None:
                        if self._status.state != CaptureState.WINDOW_CLOSED:
                            self._set(state=CaptureState.SEARCHING)
                        next_search = now + cfg.reconnect_interval_s
                        continue
                    if window is None or det.game_window.hwnd != window.hwnd:
                        failed_backends.clear()
                    window = det.game_window
                    if window.title != last_window_title:
                        log.info("Fenêtre du jeu détectée : %s", window.describe())
                        last_window_title = window.title
                    if window.minimized:
                        self._set(state=CaptureState.MINIMIZED, window=window)
                        next_search = now + 1.0
                        continue
                    self._set(state=CaptureState.CONNECTING, window=window)
                    backend = self._open_backend(window, cfg, failed_backends)
                    if backend is None:
                        next_search = now + max(5.0, cfg.reconnect_interval_s * 2)
                        continue
                    last_client = window.client_size
                    consecutive_errors = 0
                    black_since = None
                    self._freeze.reset()
                    self._set(state=CaptureState.CAPTURING, backend=backend.name,
                              backend_label=backend.label, error="", resolution=last_client)
                    self._start_db_session(backend, window, last_client)
                    self.bus.publish("capture.connected", backend=backend.name,
                                     window=window.title, size=last_client)

                # ---- watch the window ------------------------------------
                if window is not None and now >= next_check:
                    next_check = now + self.WINDOW_CHECK_INTERVAL
                    st = self.provider.window_state(window.hwnd)
                    if not st.exists:
                        log.warning("La fenêtre « %s » a été fermée. Reconnexion automatique…",
                                    window.title)
                        close_backend("fenêtre fermée")
                        self.frames.clear()
                        self._set(state=CaptureState.WINDOW_CLOSED, capture_fps=0.0)
                        self.bus.publish("capture.window_closed", title=window.title)
                        window = None
                        next_search = now + cfg.reconnect_interval_s
                        continue
                    if st.minimized:
                        if self._status.state != CaptureState.MINIMIZED:
                            log.warning("Fenêtre du jeu minimisée : Windows ne fournit plus "
                                        "d'image. Restaurez-la (elle peut rester derrière "
                                        "d'autres fenêtres).")
                            self._set(state=CaptureState.MINIMIZED, capture_fps=0.0)
                        self._stop.wait(0.25)
                        continue
                    if self._status.state == CaptureState.MINIMIZED:
                        log.info("Fenêtre du jeu restaurée.")
                        self._set(state=CaptureState.CAPTURING)
                        self._freeze.reset()
                    if st.client_rect is not None:
                        size = (st.client_rect.width, st.client_rect.height)
                        if last_client and size != last_client:
                            log.info("Taille de la fenêtre modifiée : %d×%d → %d×%d",
                                     *last_client, *size)
                            backend.on_resize()
                            self.bus.publish("capture.resized", old=last_client, new=size)
                        last_client = size
                    fg = self.provider.foreground_hwnd()
                    self._set(game_foreground=(fg == window.hwnd) if fg is not None else None)

                # ---- grab ------------------------------------------------
                tick_start = time.monotonic()
                try:
                    frame = backend.grab()
                    consecutive_errors = 0
                except CaptureError as exc:
                    consecutive_errors += 1
                    frame = None
                    if consecutive_errors >= self.MAX_CONSECUTIVE_ERRORS:
                        log.error("Échecs de capture répétés (%s) : %s", backend.name, exc.message)
                        failed_backends.add(backend.name)
                        close_backend(f"erreur: {exc.message}")
                        self._set(state=CaptureState.ERROR, error=exc.message, capture_fps=0.0)
                        next_search = time.monotonic() + 1.0
                        continue

                if frame is not None:
                    self._on_frame(frame, cfg)
                    if is_black(frame):
                        black_since = black_since or time.monotonic()
                        if (cfg.method == "auto" and time.monotonic() - black_since > 4.0
                                and self._untried(failed_backends | {backend.name})):
                            log.warning("Images noires persistantes avec %s : essai d'une autre "
                                        "méthode de capture.", backend.label)
                            failed_backends.add(backend.name)
                            close_backend("images noires")
                            next_search = 0.0
                            continue
                    else:
                        black_since = None
                    self._set(black_frame=black_since is not None)

                self._update_rates()
                period = 1.0 / max(1, cfg.target_fps)
                remaining = period - (time.monotonic() - tick_start)
                if remaining > 0:
                    self._stop.wait(remaining)
        finally:
            close_backend("arrêt")
            self._set(state=CaptureState.STOPPED, capture_fps=0.0, frozen=False)

    def _untried(self, excluded: set[str]) -> bool:
        return any(n not in excluded and BACKENDS[n].available()[0] for n in AUTO_ORDER)

    def _open_backend(self, window: WindowInfo, cfg: CaptureConfig,
                      failed: set[str]) -> CaptureBackend | None:
        order = AUTO_ORDER if cfg.method == "auto" else (cfg.method,)
        attempts: dict[str, str] = {}
        black_candidate: str | None = None
        for name in order:
            if cfg.method == "auto" and name in failed:
                attempts[name] = "écarté (échec précédent)"
                continue
            ok, reason = BACKENDS[name].available()
            if not ok:
                attempts[name] = f"indisponible : {reason}"
                continue
            result, frame = self._try_backend(name, window, cfg)
            if isinstance(result, str):
                attempts[name] = result
                continue
            if is_black(frame) and cfg.method == "auto":
                attempts[name] = "image noire"
                black_candidate = black_candidate or name
                result.close()
                continue
            attempts[name] = "OK"
            self._set(attempts=attempts)
            log.info("Méthode de capture : %s", result.label)
            return result
        if black_candidate:
            result, _ = self._try_backend(black_candidate, window, cfg)
            if not isinstance(result, str):
                attempts[black_candidate] = "OK (images noires : écran de chargement ou méthode inadaptée)"
                self._set(attempts=attempts)
                log.warning("Seule la méthode %s fournit une image, entièrement noire pour "
                            "l'instant.", result.label)
                return result
        details = "; ".join(f"{k} → {v}" for k, v in attempts.items()) or "aucune méthode"
        msg = f"Aucune méthode de capture n'a fonctionné ({details})."
        log.error(msg)
        self._set(state=CaptureState.ERROR, error=msg, attempts=attempts)
        return None

    def _try_backend(self, name: str, window: WindowInfo, cfg: CaptureConfig):
        backend = make_backend(name, cfg)
        try:
            backend.open(window)
            deadline = time.monotonic() + self.FIRST_FRAME_TIMEOUT
            while time.monotonic() < deadline and not self._stop.is_set():
                frame = backend.grab()
                if frame is not None:
                    return backend, frame
                time.sleep(0.03)
            backend.close()
            return f"aucune image reçue en {self.FIRST_FRAME_TIMEOUT:.0f} s", None
        except CaptureError as exc:
            backend.close()
            return f"échec : {exc.message}", None
        except Exception as exc:
            backend.close()
            log.exception("Erreur inattendue avec la méthode %s", name)
            return f"échec : {exc}", None

    def _on_frame(self, frame: np.ndarray, cfg: CaptureConfig) -> None:
        self.frames.put(frame)
        now = time.monotonic()
        self._fps_window.append(now)
        self._session_frames += 1
        self._freeze.update(frame)
        with self._status_lock:
            s = self._status
            s.frames_total += 1
            if s.game_foreground is False:
                s.background_frames += 1
            s.last_frame_ts = time.time()
            s.resolution = (frame.shape[1], frame.shape[0])

    def _update_rates(self) -> None:
        cfg = self._config()
        now = time.monotonic()
        while self._fps_window and now - self._fps_window[0] > 1.0:
            self._fps_window.popleft()
        unchanged = self._freeze.unchanged_for()
        frozen = unchanged >= cfg.freeze_threshold_s
        was_frozen = self._status.frozen
        self._set(capture_fps=float(len(self._fps_window)), unchanged_s=unchanged, frozen=frozen)
        if frozen and not was_frozen:
            log.warning("Image inchangée depuis %.0f s : jeu figé, écran statique ou "
                        "capture interrompue.", unchanged)
            self.bus.publish("capture.frozen", seconds=unchanged)
        elif was_frozen and not frozen:
            log.info("L'image change de nouveau.")
            self.bus.publish("capture.unfrozen")

    def _start_db_session(self, backend: CaptureBackend, window: WindowInfo | None,
                          size: tuple[int, int]) -> None:
        self._session_frames = 0
        self._session_start = time.monotonic()
        if self.db is None:
            return
        try:
            self._capture_session = self.db.start_capture_session(
                self.game_id, backend.name, window.title if window else "(source de test)",
                window.process_name if window else "", size[0], size[1])
        except Exception as exc:
            log.warning("Impossible d'enregistrer la session de capture : %s", exc)

    def _end_db_session(self, reason: str) -> None:
        if self.db is None or self._capture_session is None:
            return
        duration = max(1e-6, time.monotonic() - self._session_start)
        try:
            self.db.end_capture_session(self._capture_session, self._session_frames,
                                        self._session_frames / duration, reason)
        except Exception as exc:
            log.warning("Impossible de clôturer la session de capture : %s", exc)
        self._capture_session = None
