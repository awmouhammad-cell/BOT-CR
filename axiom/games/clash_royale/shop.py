"""Clash Royale: recognise the shop and claim the free daily offer.

Recognition uses built-in templates cut from real screenshots (shop button,
"Affaires du jour" banner, "Récupéré !" mark, gold coin, gem). Nothing has to
be selected by the user. Positions are derived from what is found in the
current frame (the first daily deal is located relative to the banner).

Safety:
- the first deal is tapped only if it is not already claimed AND no gold coin
  or gem price is visible on it;
- in the window that may open, only a green button with no coin/gem on or
  next to it is tapped;
- success is reported only when "Récupéré !" is seen afterwards.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Callable

import numpy as np

from ...actions.input import ActionError, DryRunInput, UserInterrupt, frame_to_screen
from ...actions.targets import Match, Target, find

log = logging.getLogger("axiom.games.clash_royale.shop")
TASK = 23
VISION_DIR = Path(__file__).with_name("vision")

# Geometry of the first daily deal, in units of the banner width W, relative to
# the banner's left edge (x) and bottom edge (y). Measured on a real screenshot.
SLOT = (-0.414, 0.172, 0.172, 1.31)        # x0, y0, x1, y1
PRICE = (-0.414, 1.03, 0.172, 1.30)         # price / status strip of the first deal
NAV_TOP = 0.89                              # bottom navigation bar starts at ~89 % of the height


@lru_cache(maxsize=1)
def templates() -> dict[str, Target]:
    import cv2
    meta = json.loads((VISION_DIR / "templates.json").read_text(encoding="utf-8"))["templates"]
    out = {}
    for key, m in meta.items():
        img = cv2.imdecode(np.frombuffer((VISION_DIR / f"{key}.png").read_bytes(), np.uint8),
                           cv2.IMREAD_COLOR)
        if img is None:
            raise RuntimeError(f"Modèle d'image manquant : {key}.png")
        out[key] = Target(key, img, int(m["frame_w"]), int(m["frame_h"]), 0.0)
    return out


@dataclass
class ShopView:
    """What is recognised on one frame."""
    shop_tab: Match | None = None
    deals: Match | None = None
    slot: tuple[int, int, int, int] | None = None
    slot_visible: bool = False
    claimed: Match | None = None
    priced: str = ""          # "or" | "gemmes" | ""


def _rect(header: Match, rel: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    w = header.w
    x0 = header.x + rel[0] * w
    x1 = header.x + rel[2] * w
    y0 = header.y + header.h + rel[1] * w
    y1 = header.y + header.h + rel[3] * w
    return int(x0), int(y0), int(x1), int(y1)


def analyse(frame: np.ndarray) -> ShopView:
    t = templates()
    v = ShopView()
    h = frame.shape[0]
    nav = (0, int(h * 0.82), frame.shape[1] // 2, h)
    cands = [m for m in (find(frame, t["shop_tab"], 0.82, nav), find(frame, t["shop_tab_selected"], 0.85, nav))
             if m is not None]
    v.shop_tab = max(cands, key=lambda m: m.score) if cands else None
    v.deals = find(frame, t["deals_header"], 0.80)
    if v.deals is not None:
        v.slot = _rect(v.deals, SLOT)
        v.slot_visible = v.slot[3] < h * NAV_TOP and v.slot[1] > 0
        if v.slot_visible:
            pad = int(v.deals.w * 0.05)
            x0, y0, x1, y1 = v.slot
            v.claimed = find(frame, t["claimed"], 0.75, (x0 - pad, y0, x1 + pad, y1 + pad))
            px0, py0, px1, py1 = _rect(v.deals, PRICE)
            region = (px0 - pad, py0, px1 + pad, py1)
            if find(frame, t["gold_coin"], 0.80, region):
                v.priced = "or"
            elif find(frame, t["gem"], 0.80, region):
                v.priced = "gemmes"
    return v


def green_button(frame: np.ndarray) -> tuple[int, int, int, int] | None:
    """Largest saturated green button (the usual 'free / claim' button), or None."""
    import cv2
    hsv = cv2.cvtColor(frame[:, :, :3], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (40, 130, 120), (85, 255, 255))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    fh, fw = mask.shape
    best = None
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < fw * fh * 0.008 or not (1.4 <= w / max(1, h) <= 5.5):
            continue
        if area / (w * h) < 0.55 or y > fh * NAV_TOP:
            continue
        if best is None or area > best[4]:
            best = (x, y, w, h, area)
    return None if best is None else tuple(int(v) for v in best[:4])


def _has_price(frame: np.ndarray, box: tuple[int, int, int, int]) -> bool:
    t = templates()
    x, y, w, h = box
    region = (x - w // 3, y - h, x + w + w // 3, y + 2 * h)
    return bool(find(frame, t["gold_coin"], 0.78, region) or find(frame, t["gem"], 0.78, region))


@dataclass
class RunReport:
    dry_run: bool
    outcome: str = "en cours"     # récupéré | rien à faire | échec | arrêté | incertain
    steps: list[str] = field(default_factory=list)
    clicks: list[tuple[str, int, int]] = field(default_factory=list)
    error: str = ""
    duration_s: float = 0.0


class FreeOfferRunner:
    MAX_ACTIONS = 16
    MAX_DURATION_S = 75.0
    MAX_SCROLLS = 10

    def __init__(self, frames: Callable[[], tuple[np.ndarray | None, object]], input_backend,
                 rects: Callable[[object], tuple] | None = None,
                 on_event: Callable[[str], None] | None = None, scroll_method: str = "drag",
                 settle_s: float = 1.0):
        self.frames = frames
        self.input = input_backend
        self.rects = rects or (lambda w: (getattr(w, "client_rect", None), getattr(w, "rect", None)))
        self.on_event = on_event or (lambda s: None)
        self.scroll_method = scroll_method
        self.settle_s = settle_s
        self.cancel = threading.Event()
        self.dry_run = isinstance(input_backend, DryRunInput)
        self._actions = 0
        self._t0 = 0.0

    # -- helpers ---------------------------------------------------------------------
    def _say(self, rep: RunReport, text: str) -> None:
        rep.steps.append(text)
        log.log(TASK, "[%s] %s", "test" if self.dry_run else "jeu réel", text)
        self.on_event(text)

    def _frame(self):
        if self.cancel.is_set():
            raise UserInterrupt("Arrêt demandé.")
        if time.monotonic() - self._t0 > self.MAX_DURATION_S:
            raise ActionError("Durée maximale dépassée.")
        self.input.check()
        frame, window = self.frames()
        if frame is None or window is None:
            raise ActionError("Plus d'image du jeu (capture arrêtée ?).")
        return frame, window

    def _wait(self) -> None:
        end = time.monotonic() + self.settle_s
        while time.monotonic() < end:
            if self.cancel.is_set():
                raise UserInterrupt("Arrêt demandé.")
            time.sleep(0.05)

    def _count(self) -> None:
        self._actions += 1
        if self._actions > self.MAX_ACTIONS:
            raise ActionError("Nombre maximal d'actions atteint.")

    def _tap(self, rep, frame, window, what: str, cx: float, cy: float) -> None:
        self._count()
        client, rect = self.rects(window)
        x, y = frame_to_screen(frame.shape[1], frame.shape[0], cx, cy, client, rect)
        self.input.click(x, y)
        rep.clicks.append((what, x, y))
        self._say(rep, f"{'Clic simulé' if self.dry_run else 'Clic'} : {what}")

    def _scroll(self, rep, frame, window, fraction: float) -> None:
        self._count()
        client, rect = self.rects(window)
        h, w = frame.shape[:2]
        x, y = frame_to_screen(w, h, w * 0.5, h * 0.62, client, rect)
        self.input.scroll(x, y, 1, self.scroll_method, distance=int(h * fraction))

    # -- routine ---------------------------------------------------------------------
    def run(self) -> RunReport:
        rep = RunReport(self.dry_run)
        self._t0 = time.monotonic()
        try:
            templates()
            frame, window = self._frame()
            self.input.focus(getattr(window, "hwnd", 0))
            v = analyse(frame)

            # 1. open the shop
            if v.deals is None:
                if v.shop_tab is None:
                    raise ActionError("Bouton Magasin introuvable : affichez le menu principal du jeu.")
                cx, cy = v.shop_tab.center
                self._tap(rep, frame, window, "bouton Magasin", cx, cy)
                if self.dry_run:
                    self._say(rep, "Mode test : sans vrai clic, le Magasin ne s'ouvre pas. Affichez "
                                   "vous-même « Affaires du jour » pour tester la suite.")
                    rep.outcome = "terminé (test)"
                    return rep
                self._wait()
            else:
                self._say(rep, "Magasin déjà ouvert")

            # 2. scroll down to "Affaires du jour" with the first deal fully visible
            for i in range(self.MAX_SCROLLS + 1):
                frame, window = self._frame()
                v = analyse(frame)
                if v.deals is not None and v.slot_visible:
                    self._say(rep, f"« Affaires du jour » trouvé (ressemblance {v.deals.score:.0%})")
                    break
                if i == self.MAX_SCROLLS:
                    raise ActionError("« Affaires du jour » introuvable après défilement.")
                if self.dry_run:
                    raise ActionError("Mode test : « Affaires du jour » n'est pas affiché, et le test "
                                      "ne fait pas défiler. Descendez-y vous-même puis relancez le test.")
                frac = 0.15 if v.deals is not None else 0.35
                self._scroll(rep, frame, window, frac)
                self._say(rep, f"Défilement vers le bas ({i + 1})")
                self._wait()

            # 3. inspect the first deal
            if v.claimed is not None:
                rep.outcome = "rien à faire"
                self._say(rep, "L'offre gratuite du jour est déjà récupérée (« Récupéré ! »).")
                return rep
            if v.priced:
                rep.outcome = "rien à faire"
                self._say(rep, f"La première offre a un prix en {v.priced} : ce n'est pas une offre "
                               "gratuite, aucun clic.")
                return rep
            x0, y0, x1, y1 = v.slot
            self._tap(rep, frame, window, "offre gratuite (1re case des Affaires du jour)",
                      (x0 + x1) / 2, y0 + (y1 - y0) * 0.45)
            if self.dry_run:
                rep.outcome = "terminé (test)"
                self._say(rep, "Mode test : l'offre gratuite a été repérée, rien n'a été cliqué.")
                return rep
            self._wait()

            # 4. confirm if a window opened, then verify
            for _ in range(5):
                frame, window = self._frame()
                v = analyse(frame)
                if v.deals is not None and v.claimed is not None:
                    rep.outcome = "récupéré"
                    self._say(rep, "Offre gratuite récupérée ✓ (« Récupéré ! » visible).")
                    return rep
                btn = green_button(frame)
                if btn is not None:
                    if _has_price(frame, btn):
                        raise ActionError("La fenêtre affiche un prix (or ou gemmes) : rien n'a été "
                                          "acheté. Fermez-la manuellement.")
                    bx, by, bw, bh = btn
                    self._tap(rep, frame, window, "bouton vert de la fenêtre (récupérer)",
                              bx + bw / 2, by + bh / 2)
                    self._wait()
                    continue
                if v.deals is not None:
                    self._wait()   # shop still shown, claim animation in progress
                    continue
                # reward animation: tap the middle of the screen to continue (never a button)
                h, w = frame.shape[:2]
                self._tap(rep, frame, window, "écran de récompense (continuer)", w * 0.5, h * 0.3)
                self._wait()
            rep.outcome = "incertain"
            self._say(rep, "Impossible de confirmer la récupération. Envoyez une capture de l'écran "
                           "affiché pour que je l'ajoute.")
            return rep
        except UserInterrupt as exc:
            rep.outcome, rep.error = "arrêté", str(exc)
            self._say(rep, str(exc))
            return rep
        except (ActionError, RuntimeError) as exc:
            rep.outcome, rep.error = "échec", str(exc)
            self._say(rep, f"Échec : {exc}")
            return rep
        finally:
            rep.duration_s = time.monotonic() - self._t0
            try:
                self.input.release()
            except Exception:  # noqa: BLE001
                pass
