"""Chasse (Monster Hunter: World).

Reads the screen (health, stamina, poison, combat ring, sharpness) with confidence
scores, and — only after explicit authorisation — runs the survival AI (potion,
antidote) and lets the user test keys and Sword & Shield combos in the game.
No navigation or automatic fighting yet: the table says what is missing.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import asdict

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout,
                               QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget)

from ...capture.manager import CaptureState
from ...games.mhw import knowledge
from ...games.mhw.brain import HuntBrain
from ...games.mhw.combat.sword_and_shield import COMBOS, run_combo
from ...games.mhw.control.bindings import ACTION_IDS
from ...games.mhw.control.input import Controller, DryRunBackend, Stopped, WinBackend
from ...games.mhw.perception.hud import BAR_FR, BARS, MIN_CONFIDENCE, HudCalibration, HudTracker
from ...games.mhw.perception.minimap import MinimapReader
from ...games.mhw.perception.sharpness import LEVEL_FR
from ...games.mhw.perception.status import IMPLEMENTED, INFO_ITEMS, PREPARED
from ...games.mhw.survival import SurvivalPolicy, SurvivalSettings
from ...games.mhw.world import Perception, WorldState
from ..components.key_bindings import shared_bindings
from ..components.widgets import Banner, Card, Page, StatTile, VideoView, label
from ..icons import icon
from ..themes import palette as P
from .automation import fill_table, make_table

log = logging.getLogger("axiom.ui.hunt")

READ_HZ = 10.0
SLOTS = [f"slot{i}" for i in range(1, 9)] + [f"radial{i}" for i in range(1, 5)] + ["use_item"]
TESTS = [("combo:" + c.id, f"Combo : {c.label}") for c in COMBOS.values()] + [
    (f"key:{a}", f"Touche : {ACTION_IDS[a].label}") for a in
    ("attack", "special", "guard", "dodge", "move_forward", "use_item", "slot1")]


class HuntPage(Page):
    title = "Chasse"
    subtitle = "Monster Hunter: World — lecture de l'écran et survie automatique (clavier et souris)."
    icon_name = "hunt"
    key = "hunt"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        data = ctx.paths.data_dir / "mhw"
        self.calibration_path = data / "hud_calibration.json"
        self.refs_path = data / "hud_references.json"
        self.survival_path = data / "survival.json"
        self.tracker = HudTracker(HudCalibration.load(self.calibration_path), self.refs_path)
        self.perception = Perception(self.tracker, MinimapReader())
        self.world: WorldState | None = None
        self.bindings = shared_bindings(ctx)
        self.settings = self._load_settings()
        self.brain: HuntBrain | None = None
        self._test_thread: threading.Thread | None = None
        self._test_ctl: Controller | None = None
        self._test_msg = ""
        self._next_read = 0.0
        self._reads = 0
        self._read_ms = 0.0

        self.body.addWidget(Banner(
            "Ce que l'IA fait déjà : lire la vie, l'endurance, le poison et l'état de combat, boire une "
            "potion ou un antidote quand il le faut (et vérifier que ça a marché), jouer les combos de "
            "l'épée et bouclier à la demande. Pas encore : se déplacer, trouver le monstre, combattre "
            "seule. Elle ne lit ni ne modifie la mémoire du jeu. Touche Fin : arrêt immédiat.",
            "info", "Version 0.2 de l'IA de chasse"))

        top = QHBoxLayout()
        top.setSpacing(16)
        vc = Card("Aperçu en direct", shadow=False)
        self.video = VideoView("Capture arrêtée.\nLancez Monster Hunter: World (fenêtré sans bordure "
                               "conseillé), puis cliquez sur « Démarrer ».")
        self.video.setMinimumHeight(380)
        vc.add(self.video, 1)
        self.video_info = label("", "Dim")
        vc.add(self.video_info)
        top.addWidget(vc, 3)

        right = QVBoxLayout()
        right.setSpacing(16)
        ctl = Card("Contrôle")
        row = QHBoxLayout()
        self.btn_start = QPushButton(icon("play", P.TEXT), " Démarrer")
        self.btn_start.setObjectName("Primary")
        self.btn_stop = QPushButton(icon("stop", P.TEXT), " Arrêter")
        self.btn_stop.setObjectName("Danger")
        self.btn_reset = QPushButton(icon("refresh", P.TEXT), " Réapprendre les jauges")
        self.btn_reset.setToolTip("Oublie la longueur maximale apprise pour chaque jauge "
                                  "(à faire si le HUD ou la résolution a changé).")
        for b in (self.btn_start, self.btn_stop):
            row.addWidget(b)
        ctl.body.addLayout(row)
        ctl.add(self.btn_reset)
        self.state = label("Capture arrêtée", wrap=True)
        ctl.add(self.state)
        right.addWidget(ctl)

        tiles = QGridLayout()
        tiles.setSpacing(12)
        self.tiles = {b: StatTile(BAR_FR[b], "—", "") for b in BARS}
        self.t_alert = StatTile("Combat", "—", "anneau de la mini-carte")
        self.t_sharp = StatTile("Tranchant", "—", "incertain")
        self.t_speed = StatTile("Lecture", "—", f"max {READ_HZ:.0f} lectures/s")
        for i, t in enumerate((*self.tiles.values(), self.t_alert)):
            tiles.addWidget(t, 0, i)
        tiles.addWidget(self.t_sharp, 1, 0)
        tiles.addWidget(self.t_speed, 1, 1)
        tw = QWidget()
        tw.setLayout(tiles)
        right.addWidget(tw)
        self.bar_notes = label("", "Dim", wrap=True)
        right.addWidget(self.bar_notes)
        right.addStretch(1)
        rw = QWidget()
        rw.setLayout(right)
        top.addWidget(rw, 2)
        self.body.addLayout(top)

        self._build_ai_card()
        self._build_test_card()

        info = Card("Ce que l'IA lit à l'écran",
                    "« lu » = mesuré sur l'image dans cette version. « pas encore » = rien n'est "
                    "affiché ni deviné ; la colonne de droite dit ce qu'il faut pour le construire.")
        self.info_table = make_table(["Information", "État", "Valeur", "Méthode", "Il faut"])
        info.add(self.info_table)
        self.body.addWidget(info)

        kb = knowledge.load()
        kcard = Card("Base de connaissances (sources publiques)")
        mons = kb.monsters["monsters"]
        ice = sum(m["expansion"] == "iceborne" for m in mons)
        kcard.add(label(
            f"{len(kb.weapons['weapons'])} catégories d'armes · {len(mons)} grands monstres "
            f"({len(mons) - ice} du jeu de base, {ice} d'Iceborne) · fiches détaillées : "
            + ", ".join(m["name_en"] for m in kb.documented_monsters())
            + " · déplacements détaillés : " + ", ".join(kb.movesets) + ".", wrap=True))
        kcard.add(label("Combat automatique : aucune arme pour l'instant (l'IA ne voit pas encore le "
                        "monstre). Épée et bouclier : combos jouables à la demande (carte ci-dessus). "
                        "Autres armes : non prises en charge.", "Muted", wrap=True))
        unv = kb.unverified_points()
        kcard.add(label(f"Points non vérifiés ({len(unv)}) :", "Muted"))
        kcard.add(label("\n".join(f"• {u}" for u in unv), "Dim", wrap=True))
        self.body.addWidget(kcard)
        self.body.addStretch(1)

        self.btn_start.clicked.connect(self._start)
        self.btn_stop.clicked.connect(self._stop)
        self.btn_reset.clicked.connect(self._reset)
        self._fill_info()

    # -- building --------------------------------------------------------------
    def _build_ai_card(self) -> None:
        c = Card("IA — survie automatique",
                 "Boit une potion sous le seuil de vie, prend un antidote si la jauge devient "
                 "violette, puis vérifie à l'écran que ça a marché (2 échecs → arrêt de ce soin, "
                 "avec la raison). Mettez une potion et un antidote dans vos raccourcis du jeu.")
        self.chk_allow = QCheckBox("J'autorise AXIOM à envoyer des touches au jeu (risque assumé ; "
                                   "solo hors ligne uniquement)")
        c.add(self.chk_allow)
        form = QFormLayout()
        self.sp_heal = QDoubleSpinBox()
        self.sp_heal.setRange(10, 90)
        self.sp_heal.setSuffix(" %")
        self.sp_heal.setValue(self.settings.heal_below)
        self.cb_heal = QComboBox()
        self.cb_anti = QComboBox()
        for cb, cur in ((self.cb_heal, self.settings.heal_action), (self.cb_anti, self.settings.antidote_action)):
            for sid in SLOTS:
                cb.addItem(ACTION_IDS[sid].label, sid)
            cb.setCurrentIndex(max(0, cb.findData(cur)))
        self.chk_poison = QCheckBox("Soigner le poison")
        self.chk_poison.setChecked(self.settings.cure_poison)
        self.sp_verify = QDoubleSpinBox()
        self.sp_verify.setRange(1.0, 15.0)
        self.sp_verify.setSuffix(" s")
        self.sp_verify.setValue(self.settings.verify_s)
        form.addRow("Boire une potion sous", self.sp_heal)
        form.addRow("Potion dans", self.cb_heal)
        form.addRow("Antidote dans", self.cb_anti)
        form.addRow("", self.chk_poison)
        form.addRow("Délai de vérification", self.sp_verify)
        c.body.addLayout(form)
        for w in (self.sp_heal, self.sp_verify):
            w.valueChanged.connect(self._settings_changed)
        for w in (self.cb_heal, self.cb_anti):
            w.currentIndexChanged.connect(self._settings_changed)
        self.chk_poison.toggled.connect(self._settings_changed)
        row = QHBoxLayout()
        self.btn_ai = QPushButton(icon("play", P.TEXT), " Démarrer l'IA")
        self.btn_ai.setObjectName("Primary")
        self.btn_ai_stop = QPushButton(icon("stop", P.TEXT), " Arrêter l'IA (Fin)")
        self.btn_ai_stop.setObjectName("Danger")
        row.addWidget(self.btn_ai)
        row.addWidget(self.btn_ai_stop)
        row.addStretch(1)
        c.body.addLayout(row)
        self.ai_state = label("IA arrêtée.", wrap=True)
        self.ai_history = label("", "Dim", wrap=True)
        c.add(self.ai_state)
        c.add(self.ai_history)
        self.btn_ai.clicked.connect(self.start_ai)
        self.btn_ai_stop.clicked.connect(lambda: self.stop_real("bouton Arrêter"))
        self.body.addWidget(c)

    def _build_test_card(self) -> None:
        c = Card("Tester les commandes",
                 "Pour vérifier vos touches et régler les combos (à faire dans la zone "
                 "d'entraînement). « Envoyer au jeu » attend 3 secondes : cliquez dans le jeu "
                 "pendant ce temps. Les durées entre les coups ne sont pas encore mesurées.")
        row = QHBoxLayout()
        self.cb_test = QComboBox()
        for key, text in TESTS:
            self.cb_test.addItem(text, key)
        row.addWidget(self.cb_test, 1)
        self.btn_dry = QPushButton("Essai à blanc")
        self.btn_send = QPushButton("Envoyer au jeu dans 3 s")
        row.addWidget(self.btn_dry)
        row.addWidget(self.btn_send)
        c.body.addLayout(row)
        self.test_state = label("", "Dim", wrap=True)
        c.add(self.test_state)
        self.btn_dry.clicked.connect(lambda: self.run_test(dry=True))
        self.btn_send.clicked.connect(lambda: self.run_test(dry=False))
        self.body.addWidget(c)

    # -- settings ------------------------------------------------------------
    def _load_settings(self) -> SurvivalSettings:
        s = SurvivalSettings()
        try:
            if self.survival_path.exists():
                data = json.loads(self.survival_path.read_text(encoding="utf-8"))
                for k, v in data.items():
                    if hasattr(s, k):
                        setattr(s, k, type(getattr(s, k))(v))
        except (OSError, ValueError, TypeError) as exc:
            log.error("Réglages de survie illisibles : %s — valeurs par défaut.", exc)
            s = SurvivalSettings()
        return s

    def _settings_changed(self, *_a) -> None:
        s = self.settings
        s.heal_below = self.sp_heal.value()
        s.heal_action = self.cb_heal.currentData()
        s.antidote_action = self.cb_anti.currentData()
        s.cure_poison = self.chk_poison.isChecked()
        s.verify_s = self.sp_verify.value()
        try:
            self.survival_path.parent.mkdir(parents=True, exist_ok=True)
            self.survival_path.write_text(json.dumps(asdict(s), indent=1), encoding="utf-8")
        except OSError as exc:
            log.error("Réglages de survie non enregistrés : %s", exc)

    # -- control helpers ---------------------------------------------------------
    def _game_in_front(self) -> bool:
        cap, prov = self.ctx.capture, self.ctx.provider
        if cap is None or prov is None:
            return False
        s = cap.status()
        det = s.detection or self.ctx.last_detection
        win = det.game_window if det is not None else None
        try:
            return win is not None and prov.foreground_hwnd() == win.hwnd
        except Exception:  # noqa: BLE001 - treated as "not in front": nothing is sent
            return False

    def _real_controller(self) -> Controller | None:
        if not self.chk_allow.isChecked():
            self._refuse("Cochez d'abord l'autorisation d'envoyer des touches au jeu.")
            return None
        if WinBackend is None:
            self._refuse("L'envoi de touches nécessite Windows.")
            return None
        cap = self.ctx.capture
        if cap is None or not cap.running or cap.status().test_source:
            self._refuse("Démarrez d'abord la capture du jeu (pas la source de test).")
            return None
        return Controller(WinBackend(), self.bindings, self._game_in_front)

    def _refuse(self, msg: str) -> None:
        self._test_msg = msg
        self.ai_state.setText(msg)
        self.test_state.setText(msg)
        log.warning("MHW : %s", msg)

    # -- AI ----------------------------------------------------------------------
    def start_ai(self) -> None:
        if self.brain is not None and self.brain.running:
            return
        ctl = self._real_controller()
        if ctl is None:
            return
        policy = SurvivalPolicy(self.settings)
        brain_hud = HudTracker(HudCalibration.load(self.calibration_path), self.refs_path)
        self.brain = HuntBrain(self.ctx.capture.latest, Perception(brain_hud, MinimapReader()),
                               policy, ctl, on_event=lambda t: None)
        self.brain.start()
        if self.ctx.db is not None:
            self.ctx.db.add_task_event("mhw_survival", "real", "démarré",
                                       f"seuil={self.settings.heal_below:.0f} potion={self.settings.heal_action}")

    def stop_real(self, reason: str = "arrêt d'urgence") -> None:
        """Stops the AI and any key test; every key is released."""
        if self.brain is not None:
            was = self.brain.running
            self.brain.stop(reason)
            if was and self.ctx.db is not None:
                st = self.brain.policy.stats
                self.ctx.db.add_task_event(
                    "mhw_survival", "real", "arrêté",
                    f"potions={st['heal']} (confirmées {st['heal_ok']}) antidotes={st['antidote']} "
                    f"(confirmés {st['antidote_ok']}) touches={self.brain.status.inputs} | {reason}")
        if self._test_ctl is not None:
            self._test_ctl.stop()

    # -- key tests -----------------------------------------------------------------
    def run_test(self, dry: bool) -> None:
        if self._test_thread is not None and self._test_thread.is_alive():
            return
        key = self.cb_test.currentData()
        if dry:
            backend = DryRunBackend()
            ctl = Controller(backend, self.bindings, stop_key=lambda: False)
            try:
                n = self._play(ctl, key)
            except Stopped as exc:
                self.test_state.setText(str(exc))
                return
            seq = " → ".join(f"{'↓' if k == 'down' else '↑'}{lab}" for k, lab in backend.events)
            self.test_state.setText(f"Essai à blanc, {n} entrée(s), rien envoyé : {seq}")
            return
        ctl = self._real_controller()
        if ctl is None:
            return
        self._test_ctl = ctl
        self._test_msg = "Cliquez dans le jeu : envoi dans 3 s…"

        def work():
            try:
                end = time.monotonic() + 3.0
                while time.monotonic() < end:
                    if ctl.cancel.is_set():
                        raise Stopped("annulé")
                    time.sleep(0.05)
                n = self._play(ctl, key)
                self._test_msg = f"Envoyé au jeu : {n} entrée(s)."
            except Stopped as exc:
                self._test_msg = f"Test arrêté : {exc}"
            except OSError as exc:
                self._test_msg = f"Erreur d'envoi : {exc}"
                log.error("Test de touches MHW : %s", exc)
            finally:
                ctl.release_all()

        self._test_thread = threading.Thread(target=work, name="axiom-mhw-keytest", daemon=True)
        self._test_thread.start()

    @staticmethod
    def _play(ctl: Controller, key: str) -> int:
        kind, ident = key.split(":", 1)
        if kind == "combo":
            return run_combo(ctl, ident)
        ctl.press(ident, 0.12)
        return 1

    # -- actions -------------------------------------------------------------
    def _start(self) -> None:
        if self.ctx.capture:
            self.ctx.capture.start()
            self.video.clear("Recherche de la fenêtre de Monster Hunter: World…")

    def _stop(self) -> None:
        if self.ctx.capture:
            self.ctx.capture.stop()
            self.video.clear("Capture arrêtée.")

    def _reset(self) -> None:
        self.tracker.reset()
        self.world = None
        log.info("Jauges MHW : références oubliées, réapprentissage.")
        self._fill_info()

    # -- updates -------------------------------------------------------------
    def on_frame(self, seq: int, frame) -> None:
        now = time.monotonic()
        if self.brain is not None and self.brain.running:
            if self.brain.world is not None and self.brain.world is not self.world:
                self.world = self.brain.world
                self._show_world()
        elif now >= self._next_read:
            self._next_read = now + 1.0 / READ_HZ
            t0 = time.perf_counter()
            try:
                self.world = self.perception.perceive(frame)
            except Exception as exc:  # noqa: BLE001 - logged, shown, never hidden
                log.error("Lecture du HUD impossible : %s", exc)
            self._read_ms = (time.perf_counter() - t0) * 1000
            self._reads += 1
            self._show_world()
        overlays = []
        w = self.world
        if w is not None:
            for st in (w.health, w.stamina):
                if st is not None and st.rect:
                    color = P.SUCCESS if st.certain else P.WARNING
                    overlays.append((st.rect, f"{BAR_FR['poison' if st.poisoned else st.name]} "
                                              f"{st.confidence:.0%}", color))
            if w.alert is not None:
                (cx, cy), r = w.alert.center_px, w.alert.radius_px
                overlays.append(((cx - r, cy - r, 2 * r, 2 * r), f"mini-carte : {w.alert.label}",
                                 P.SECONDARY))
            if w.sharpness is not None and w.sharpness.rect and w.sharpness.level:
                overlays.append((w.sharpness.rect, f"tranchant ? {LEVEL_FR[w.sharpness.level]}", P.WARNING))
        self.video.overlays = overlays
        self.video.set_frame(frame)

    def _bar(self, name: str):
        w = self.world
        return None if w is None else (w.health if name == "health" else w.stamina)

    def _show_world(self) -> None:
        notes = []
        w = self.world
        for name in BARS:
            st = self._bar(name)
            t = self.tiles[name]
            if st is None or not st.found:
                t.set("—", "non trouvée", P.TEXT_DIM)
            elif st.percent is None:
                t.set("?", f"{st.length_px} px · confiance {st.confidence:.0%}", P.WARNING)
            else:
                t.set(f"{st.percent:.0f} %", f"confiance {st.confidence:.0%}"
                      + (" · EMPOISONNÉ" if st.poisoned else ""),
                      P.ERROR if st.poisoned else None if st.certain else P.WARNING)
            if st is not None and st.note:
                notes.append(f"{BAR_FR[name]} : {st.note}")
        notes.append("Le pourcentage est relatif à la plus longue jauge vue (ex. vie max après repas), "
                     "pas une valeur exacte de points de vie.")
        self.bar_notes.setText("\n".join(notes))
        if w is not None and w.alert is not None:
            a = w.alert
            self.t_alert.set(a.label, f"confiance {a.confidence:.0%}",
                             {"red": P.ERROR, "yellow": P.WARNING}.get(a.level))
        if w is not None and w.sharpness is not None and w.sharpness.level:
            self.t_sharp.set(LEVEL_FR[w.sharpness.level], "incertain (position à confirmer)", P.WARNING)
        else:
            self.t_sharp.set("—", "non trouvé (arme à distance ?)")
        if self.brain is None or not self.brain.running:
            self.t_speed.set(f"{self._read_ms:.0f} ms", f"{self._reads} lectures")
        self._fill_info()

    def _fill_info(self) -> None:
        rows = []
        w = self.world
        for it in INFO_ITEMS:
            value = "—"
            st = self._bar(it.key) if it.key in BARS else None
            if w is not None and it.key == "ailment" and w.health is not None:
                p = w.poisoned()
                value = "incertain" if p is None else "oui" if p else "non"
            elif w is not None and it.key == "combat" and w.alert is not None:
                value = f"{w.alert.label} · confiance {w.alert.confidence:.0%}"
            elif w is not None and it.key == "sharpness" and it.status == PREPARED:
                sh = w.sharpness
                value = f"{LEVEL_FR[sh.level]} (incertain)" if sh and sh.level else "non trouvé"
            if it.status == IMPLEMENTED and st is not None:
                if not st.found:
                    value = "non trouvée"
                elif st.percent is None:
                    value = f"{st.length_px} px (référence en apprentissage)"
                else:
                    value = (f"{st.percent:.0f} % · confiance {st.confidence:.0%}"
                             + ("" if st.confidence >= MIN_CONFIDENCE else " (incertain)"))
            rows.append([it.label, it.status, value, it.method, it.needs])
        fill_table(self.info_table, rows)

    def on_tick(self) -> None:
        self._tick_ai()
        cap = self.ctx.capture
        s = cap.status() if cap else None
        running = bool(cap and cap.running)
        self.btn_start.setEnabled(cap is not None and not running)
        self.btn_stop.setEnabled(running)
        if s is None:
            return
        text = s.state_label + (f"\n{s.error}" if s.error and s.state == CaptureState.ERROR else "")
        self.state.setText(text)
        if s.test_source:
            self.video.badge, self.video.badge_color = "SOURCE DE TEST — pas le jeu", P.WARNING
        else:
            self.video.badge = ""
        if not running and self.video.has_frame():
            self.video.clear("Capture arrêtée.")
        w, h = s.resolution
        if w and (w, h) != (1920, 1080):
            self.video_info.setText(f"Résolution {w} × {h} : la lecture est prévue pour 1920 × 1080 "
                                    "(les proportions sont utilisées, mais non vérifiées ailleurs).")
        elif w:
            self.video_info.setText(f"{s.frames_total} images · {s.capture_fps:.0f} FPS")

    def _tick_ai(self) -> None:
        b = self.brain
        running = b is not None and b.running
        self.btn_ai.setEnabled(not running)
        self.btn_ai_stop.setEnabled(running or (self._test_thread is not None and self._test_thread.is_alive()))
        if self._test_msg:
            self.test_state.setText(self._test_msg)
        if b is None:
            return
        st = b.status
        if running:
            pol = b.policy
            dis = "".join(f"\n⚠ {v}" for v in pol.disabled.values())
            self.ai_state.setText(
                f"IA en marche · action : {st.action} — {st.reason}\n"
                f"Potions : {pol.stats['heal']} (confirmées {pol.stats['heal_ok']}) · antidotes : "
                f"{pol.stats['antidote']} (confirmés {pol.stats['antidote_ok']}) · touches envoyées : "
                f"{st.inputs}" + dis)
            self.ai_state.setStyleSheet(f"color: {P.WARNING};" if st.waiting_for_game else "")
            self.t_speed.set("IA", f"{st.ticks} cycles")
        else:
            self.ai_state.setText(f"IA arrêtée ({st.stopped_reason or '—'}). Touches relâchées.")
            self.ai_state.setStyleSheet("")
        self.ai_history.setText("\n".join(f"{time.strftime('%H:%M:%S', time.localtime(t))} — {x}"
                                          for t, x in list(st.history)[:8]))
