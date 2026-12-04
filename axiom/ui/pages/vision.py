"""Vision: original vs analysed image, manual captures and dataset collection."""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QPushButton

from ...core.logging import VISION
from ...vision.classifier import LABELS_FR, train_from_database
from ...vision.dataset import save_png
from ..components.widgets import Banner, Card, Page, VideoView, label
from ..icons import icon
from ..themes import palette as P

log = logging.getLogger("axiom.vision.ui")


class VisionPage(Page):
    title = "Vision"
    subtitle = "Image capturée, image analysée et collecte d'images pour l'entraînement."
    icon_name = "vision"
    key = "vision"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self._last_frame = None

        self.body.addWidget(Banner(
            "Seule la reconnaissance des écrans (menu, boutique, combat…) existe, et uniquement après "
            "que vous l'avez entraînée sur vos propres captures étiquetées. La lecture des cartes, "
            "de l'élixir, des unités et du texte (OCR) n'est pas implémentée.", "info",
            "Reconnaissance : écrans uniquement"))

        views = QHBoxLayout()
        views.setSpacing(16)
        c1 = Card("Image originale", shadow=False)
        self.original = VideoView("Aucune capture en cours.\nDémarrez la capture depuis l'Accueil.")
        self.original.setMinimumHeight(380)
        c1.add(self.original, 1)
        views.addWidget(c1, 1)
        c2 = Card("Image analysée", shadow=False)
        self.analysed = VideoView(
            "Aucune image.\n\nL'écran reconnu et la confiance du modèle s'affichent ici "
            "une fois le modèle entraîné.")
        self.analysed.setMinimumHeight(380)
        c2.add(self.analysed, 1)
        self.chk_annot = QCheckBox("Afficher les annotations")
        self.chk_annot.setChecked(ctx.config.interface.show_annotations)
        self.chk_annot.toggled.connect(self._toggle_annotations)
        c2.add(self.chk_annot)
        views.addWidget(c2, 1)
        self.body.addLayout(views)

        tools = Card("Captures", "Les images sont enregistrées en PNG, à la résolution réelle, "
                     "dans votre dossier de données (jamais envoyées en ligne).")
        row = QHBoxLayout()
        self.btn_manual = QPushButton(icon("camera", P.TEXT), " Capture manuelle")
        self.btn_dataset = QPushButton(icon("save", P.TEXT), " Enregistrer pour le dataset")
        self.btn_dataset.setObjectName("Primary")
        self.btn_folder = QPushButton(icon("folder", P.TEXT), " Ouvrir le dossier")
        for b in (self.btn_manual, self.btn_dataset, self.btn_folder):
            row.addWidget(b)
        row.addStretch(1)
        tools.body.addLayout(row)
        self.info = label("", "Muted", wrap=True)
        tools.add(self.info)
        self.frame_info = label("", "Dim")
        tools.add(self.frame_info)
        self.body.addWidget(tools)

        learn = Card("Apprentissage des écrans", "1) Choisissez l'écran affiché par le jeu, 2) enregistrez "
                     "au moins 3 captures par écran pour au moins 2 écrans, 3) entraînez. Le modèle "
                     "ne reconnaît que ce que vous lui avez montré.")
        lrow = QHBoxLayout()
        lrow.addWidget(label("Écran affiché :", "Muted"))
        self.label_combo = QComboBox()
        for k, v in LABELS_FR.items():
            self.label_combo.addItem(v, k)
        lrow.addWidget(self.label_combo)
        self.btn_labelled = QPushButton(icon("save", P.TEXT), " Enregistrer avec cette étiquette")
        self.btn_train = QPushButton(icon("brain", P.TEXT), " Entraîner le modèle")
        self.btn_train.setObjectName("Primary")
        lrow.addWidget(self.btn_labelled)
        lrow.addWidget(self.btn_train)
        lrow.addStretch(1)
        learn.body.addLayout(lrow)
        self.counts_label = label("", "Dim", wrap=True)
        learn.add(self.counts_label)
        self.model_label = label("", "Muted", wrap=True)
        learn.add(self.model_label)
        self.body.addWidget(learn)

        self.body.addStretch(1)
        self._next_find = 0.0
        self.btn_labelled.clicked.connect(lambda: self._save("dataset", self.label_combo.currentData()))
        self.btn_train.clicked.connect(self._train)
        self._refresh_learning()

        self.btn_manual.clicked.connect(lambda: self._save("manual"))
        self.btn_dataset.clicked.connect(lambda: self._save("dataset"))
        self.btn_folder.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.ctx.paths.data_dir))))

    def _toggle_annotations(self, on: bool) -> None:
        self.ctx.config.interface.show_annotations = on
        self.ctx.save_config()
        self.analysed.overlays = []
        self.analysed.update()

    def _refresh_learning(self) -> None:
        db = self.ctx.db
        if db is not None:
            rows = db.query("SELECT label, COUNT(*) AS n FROM dataset_captures WHERE kind='dataset' "
                            "AND label IS NOT NULL GROUP BY label")
            txt = ", ".join(f"{LABELS_FR.get(r['label'], r['label'])} : {r['n']}" for r in rows)
            self.counts_label.setText("Captures étiquetées — " + (txt or "aucune"))
        clf = self.ctx.classifier
        if clf is not None and clf.ready:
            self.model_label.setText(f"Modèle actif : {clf.source} — {len(clf.y)} exemples, "
                                     f"{len(set(clf.y))} écrans, précision mesurée {clf.loo_accuracy:.0%}.")
        else:
            self.model_label.setText("Aucun modèle entraîné.")

    def _train(self) -> None:
        if self.ctx.db is None:
            self.model_label.setText("Base de données indisponible.")
            return
        try:
            from ...vision.classifier import load_default
            builtin = getattr(self.ctx.profile, "builtin_screen_model", None)
            base = load_default(self.ctx.paths.models_dir / "__none__", builtin)
            clf, msg = train_from_database(self.ctx.db, self.ctx.paths.models_dir, base)
            clf.source = "votre modèle (captures intégrées + les vôtres)"
        except ValueError as exc:
            self.model_label.setText(str(exc))
            self.model_label.setStyleSheet(f"color: {P.WARNING};")
            return
        except Exception as exc:  # noqa: BLE001
            log.exception("Entraînement impossible")
            self.model_label.setText(f"Entraînement impossible : {exc}")
            self.model_label.setStyleSheet(f"color: {P.ERROR};")
            return
        self.ctx.classifier = clf
        self.model_label.setStyleSheet("")
        log.log(VISION, msg)
        self._refresh_learning()
        self.model_label.setText(msg)

    def _save(self, kind: str, screen_label: str | None = None) -> None:
        frame = self._last_frame
        cap = self.ctx.capture
        if frame is None or cap is None:
            self.info.setText("Aucune image disponible : démarrez la capture d'abord.")
            return
        status = cap.status()
        if status.test_source and kind == "dataset":
            self.info.setText("Refusé : la source de test ne doit pas entrer dans le dataset.")
            return
        game = self.ctx.profile.id if self.ctx.profile else "unknown"
        folder = (self.ctx.paths.dataset_dir / game / "raw") if kind == "dataset" \
            else self.ctx.paths.captures_dir / "manual"
        try:
            path = save_png(frame, folder, game)
            if self.ctx.db is not None:
                cid = self.ctx.db.add_dataset_capture(game, str(path), frame.shape[1], frame.shape[0],
                                                      status.backend, kind)
                if screen_label:
                    self.ctx.db.set_capture_label(cid, screen_label)
        except Exception as exc:
            log.error("Enregistrement de la capture impossible : %s", exc)
            self.info.setText(f"Erreur : {exc}")
            return
        log.log(VISION, "Capture %s enregistrée : %s", "dataset" if kind == "dataset" else "manuelle",
                path)
        self.info.setText(f"Enregistrée : {path}"
                          + (f" — étiquette « {LABELS_FR[screen_label]} »" if screen_label else ""))
        if screen_label:
            self._refresh_learning()

    def on_frame(self, seq: int, frame) -> None:
        self._last_frame = frame
        self.original.set_frame(frame)
        self.analysed.set_frame(frame)
        now = time.monotonic()
        if self.chk_annot.isChecked() and now >= self._next_find:
            self._next_find = now + 0.4
            from ...games.clash_royale.shop import analyse
            v = analyse(frame)
            overlays = []
            if v.shop_tab:
                m = v.shop_tab
                overlays.append(((m.x, m.y, m.w, m.h), f"Magasin {m.score:.0%}", P.SUCCESS))
            if v.deals:
                m = v.deals
                overlays.append(((m.x, m.y, m.w, m.h), f"Affaires du jour {m.score:.0%}", P.SUCCESS))
            if v.slot and v.slot_visible:
                x0, y0, x1, y1 = v.slot
                state = "récupérée" if v.claimed else (f"payante ({v.priced})" if v.priced else "GRATUITE ?")
                overlays.append(((x0, y0, x1 - x0, y1 - y0), f"1re offre : {state}",
                                 P.WARNING if v.claimed or v.priced else P.SUCCESS))
            self.analysed.overlays = overlays
        pred = self.ctx.last_prediction
        if self.ctx.capture and self.ctx.capture.status().test_source:
            self.analysed.badge = "SOURCE DE TEST — non analysée"
            self.analysed.badge_color = P.WARNING
        elif pred is None:
            self.analysed.badge = "AUCUN MODÈLE ENTRAÎNÉ"
            self.analysed.badge_color = P.SECONDARY
        else:
            self.analysed.badge = f"{pred.label_fr.upper()} · {pred.confidence:.0%}"
            self.analysed.badge_color = P.SUCCESS if pred.label != "inconnu" else P.WARNING
        self.frame_info.setText(f"Image n° {seq} · {frame.shape[1]}×{frame.shape[0]} px")

    def on_tick(self) -> None:
        cap = self.ctx.capture
        running = bool(cap and cap.running)
        self.btn_manual.setEnabled(running and self._last_frame is not None)
        self.btn_dataset.setEnabled(running and self._last_frame is not None)
        self.btn_labelled.setEnabled(running and self._last_frame is not None)
        if not running and self.original.has_frame():
            self._last_frame = None
            self.original.clear("Capture arrêtée.")
            self.analysed.clear()

    def on_shown(self) -> None:
        self._refresh_learning()
