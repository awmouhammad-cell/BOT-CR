"""Real initialisation steps shown by the launch animation.

Each step does actual work and reports what it did. A failing step carries a
user-facing solution; non-critical steps only produce a warning.
"""

from __future__ import annotations

import dataclasses
import importlib
import logging
import time
from dataclasses import dataclass
from typing import Callable

from .context import AppContext
from .errors import StartupError
from .logging import set_verbosity

log = logging.getLogger("axiom.core.startup")


@dataclass
class Step:
    key: str
    label: str
    fn: Callable[[AppContext], str]
    critical: bool = True
    timeout_s: float = 15.0
    ui_thread: bool = False
    solution: str = ""


@dataclass
class StepResult:
    step: Step
    ok: bool
    message: str
    duration_s: float
    solution: str = ""


def init_core(ctx: AppContext) -> str:
    set_verbosity(ctx.config.logging.level)
    probe = ctx.paths.data_dir / ".write_test"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise StartupError(f"Dossier de données non accessible en écriture : {ctx.paths.data_dir}",
                           "Vérifiez les droits du dossier ou lancez AXIOM en mode portable "
                           "depuis un dossier accessible.") from exc
    return f"Configuration : {ctx.paths.config_file}"


def open_database(ctx: AppContext) -> str:
    from ..memory.database import Database, DatabaseLogHandler
    from .. import __version__
    try:
        db = Database(ctx.paths.database_file)
        applied = db.migrate()
        db.start_app_session(__version__)
    except Exception as exc:
        raise StartupError(f"Base de données inutilisable : {exc}",
                           f"Fermez les autres instances d'AXIOM. Si le problème persiste, "
                           f"renommez {ctx.paths.database_file} (une nouvelle base sera créée ; "
                           f"l'ancienne est conservée).") from exc
    ctx.db = db
    if ctx.config.logging.persist_errors:
        logging.getLogger("axiom").addHandler(DatabaseLogHandler(db))
    suffix = f", migrations appliquées : {applied}" if applied else ""
    return f"Base SQLite v{db.version}{suffix}"


def init_vision(ctx: AppContext) -> str:
    try:
        importlib.import_module("numpy")
        cv2 = importlib.import_module("cv2")
    except Exception as exc:
        raise StartupError(f"Bibliothèques de vision manquantes : {exc}",
                           "Réinstallez les dépendances : pip install -r requirements.txt") from exc
    from ..capture.backends import backend_availability
    ctx.backend_availability = backend_availability()
    usable = [n for n, (ok, _) in ctx.backend_availability.items() if ok and n != "test"]
    if not usable:
        ctx.startup_warnings.append("Aucune méthode de capture de fenêtre disponible sur ce "
                                    "système (Windows requis). Source de test uniquement.")
    return f"OpenCV {cv2.__version__} ; capture : {', '.join(usable) or 'aucune (hors Windows)'}"


def check_modules(ctx: AppContext) -> str:
    from ..games import registry
    from ..vision.classifier import game_models_dir, load_default
    from ..vision.states import GameStateMachine
    ctx.profile = registry.chosen_profile(ctx.options.get("game") or ctx.config.game)
    ctx.state_machine = GameStateMachine()
    if "crown_farm" in ctx.profile.automations:
        from ..games.clash_royale.farm import templates
        templates()  # raises if the built-in button images are missing from the install
    if ctx.profile.id == "afk_arena":
        from ..games.afk_arena.routines import templates as afk_templates
        afk_templates()
    builtin = getattr(ctx.profile, "builtin_screen_model", None)
    ctx.classifier = load_default(game_models_dir(ctx.paths.models_dir, ctx.profile.id), builtin)
    if ctx.classifier is not None:
        model = (f"reconnaissance des écrans : {ctx.classifier.source}, {len(ctx.classifier.y)} exemples, "
                 f"précision mesurée {ctx.classifier.loo_accuracy:.0%}")
    else:
        model = "aucun modèle d'écrans pour ce jeu"
    return f"Jeu choisi : {ctx.profile.display_name} ; {model}"


def detect_play_games(ctx: AppContext) -> str:
    from ..capture.detector import GameDetector
    from ..capture.manager import CaptureManager
    from ..capture.windows import default_window_provider
    ctx.provider = ctx.provider or default_window_provider()
    ctx.detector = GameDetector(ctx.provider, ctx.profile)
    if ctx.options.get("test_source"):
        # Command-line override only: never written to the saved configuration.
        def capture_config():
            return dataclasses.replace(ctx.config.capture, method="test")
    else:
        def capture_config():
            return ctx.config.capture
    ctx.capture = CaptureManager(capture_config, ctx.provider, ctx.detector,
                                 ctx.bus, ctx.db, ctx.profile.id)
    result = ctx.detector.detect(ctx.config.capture.target_window)
    ctx.last_detection = result
    return result.summary()


def init_system_monitor(ctx: AppContext) -> str:
    from .sysmon import SystemMonitor
    ctx.sysmon = SystemMonitor()
    ctx.sysmon.init()
    return f"GPU : {ctx.sysmon.gpu_status}"


def default_steps() -> list[Step]:
    return [
        Step("core", "Initialisation d'AXIOM Core…", init_core,
             solution="Vérifiez que le dossier de données est accessible en écriture."),
        Step("database", "Chargement de la base de données…", open_database),
        Step("vision", "Initialisation du moteur de vision…", init_vision),
        Step("modules", "Vérification des modules…", check_modules),
        Step("detection", "Détection de Google Play Jeux…", detect_play_games, critical=False,
             timeout_s=10.0,
             solution="AXIOM continuera à chercher le jeu en arrière-plan une fois la capture démarrée."),
        Step("sysmon", "Initialisation de la surveillance système…", init_system_monitor,
             critical=False, timeout_s=8.0,
             solution="Les mesures CPU/GPU/RAM seront indisponibles."),
    ]


def run_step(step: Step, ctx: AppContext) -> StepResult:
    t0 = time.perf_counter()
    try:
        msg = step.fn(ctx) or ""
        dt = time.perf_counter() - t0
        log.debug("%s OK en %.0f ms — %s", step.key, dt * 1000, msg)
        return StepResult(step, True, msg, dt)
    except StartupError as exc:
        dt = time.perf_counter() - t0
        log.error("Échec de l'étape « %s » : %s", step.label, exc.message)
        return StepResult(step, False, exc.message, dt, exc.solution or step.solution)
    except Exception as exc:
        dt = time.perf_counter() - t0
        log.exception("Échec de l'étape « %s »", step.label)
        return StepResult(step, False, f"{type(exc).__name__}: {exc}", dt, step.solution)
