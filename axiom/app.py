"""AXIOM entry point: command line, launch animation, main window, shutdown."""

from __future__ import annotations

import argparse
import logging
import os
import sys

from . import __app_name__, __slogan__, __version__
from .core.config import ConfigStore
from .core.context import AppContext
from .core.events import EventBus
from .core.logging import get_logger, install_exception_hooks, log_success, setup_logging
from .core.paths import resolve_paths

log = get_logger("core.app")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="AXIOM", description=f"AXIOM {__version__} — {__slogan__}")
    p.add_argument("--no-splash", action="store_true", help="démarrer sans l'animation d'ouverture")
    p.add_argument("--test-source", action="store_true",
                   help="utiliser la source d'images synthétique (développement, pas le jeu)")
    p.add_argument("--game", choices=("clash_royale", "afk_arena", "mhw"),
                   help="jeu à utiliser (sans fenêtre de choix)")
    p.add_argument("--debug", action="store_true", help="journaux détaillés (DEBUG) et console")
    p.add_argument("--home", help="dossier de données (mode portable)")
    p.add_argument("--diagnose", action="store_true",
                   help="écrire un rapport de détection des fenêtres puis quitter")
    p.add_argument("--capture-test", type=float, metavar="SECONDES", nargs="?", const=10.0,
                   help="tester chaque méthode de capture sur le jeu puis quitter (défaut 10 s)")
    p.add_argument("--version", action="version", version=f"AXIOM {__version__}")
    return p.parse_args(argv)


def build_context(args: argparse.Namespace) -> AppContext:
    paths = resolve_paths(args.home).ensure()
    store = ConfigStore(paths.config_file)
    buffer = setup_logging(paths.log_file, "DEBUG" if args.debug else "INFO",
                           console=args.debug or bool(args.diagnose or args.capture_test is not None))
    install_exception_hooks()
    store.load()
    if args.debug:
        store.config.logging.level = "DEBUG"
    ctx = AppContext(paths=paths, config_store=store, bus=EventBus(), log_buffer=buffer,
                     options={"test_source": args.test_source, "game": args.game})
    log.info("AXIOM %s — démarrage (Python %s, %s)", __version__, sys.version.split()[0], sys.platform)
    log.info("Données : %s%s", paths.data_dir, " (mode portable)" if paths.portable else "")
    return ctx


def run_cli_tool(ctx: AppContext, args: argparse.Namespace) -> int:
    for stream in (sys.stdout, sys.stderr):  # accents in the Windows console
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    from .core import startup
    for step in startup.default_steps():
        if step.key == "sysmon":
            continue
        res = startup.run_step(step, ctx)
        print(f"[{'OK' if res.ok else 'ÉCHEC'}] {step.label} {res.message}")
        if not res.ok and step.critical:
            print(f"Solution : {res.solution}")
            return 2
    from .tools.diagnostics import capture_test, write_diagnose
    if args.diagnose:
        path = write_diagnose(ctx)
        print(f"\nRapport écrit : {path}")
    if args.capture_test is not None:
        path = capture_test(ctx, args.capture_test)
        print(f"\nRapport de capture écrit : {path}")
    if ctx.db:
        ctx.db.end_app_session("outil de diagnostic")
        ctx.db.close()
    return 0


class StartupController:
    """Runs the startup steps, drives the splash and opens the main window."""

    def __init__(self, app, ctx: AppContext, use_splash: bool):
        from .core.startup import Step, default_steps
        from .ui.startup_runner import StartupRunner

        self.app = app
        self.ctx = ctx
        self.window = None
        self.splash = None
        steps = default_steps() + [Step("ui", "Chargement de l'interface…", self._build_ui,
                                        ui_thread=True,
                                        solution="Consultez le journal ; relancez AXIOM avec --debug.")]
        self.runner = StartupRunner(ctx, steps)
        self.runner.step_started.connect(self._on_step_started)
        self.runner.step_finished.connect(self._on_step_finished)
        self.runner.failed.connect(self._on_failed)
        self.runner.finished.connect(self._on_finished)
        if use_splash:
            from .ui.animations.splash import SplashScreen
            self.splash = SplashScreen()
            self.splash.retry_requested.connect(self._retry)
            self.splash.quit_requested.connect(app.quit)
            self.splash.logs_requested.connect(self._open_logs)
            self.splash.show()

    def start(self) -> None:
        self.runner.start()

    def _build_ui(self, ctx: AppContext) -> str:
        from .ui.main_window import MainWindow
        self.window = MainWindow(ctx)
        return f"{len(self.window.pages)} pages chargées"

    def _on_step_started(self, index: int, total: int, label: str) -> None:
        if self.splash:
            self.splash.set_progress(index / total, label)

    def _on_step_finished(self, res) -> None:
        if self.splash:
            done = (self.runner._index + (1 if res.ok or not res.step.critical else 0))
            self.splash.set_progress(done / len(self.runner.steps), res.step.label)
            if not res.ok and not res.step.critical:
                self.splash.set_detail(f"⚠ {res.message} — {res.solution}", warning=True)
            else:
                self.splash.set_detail(res.message)

    def _on_failed(self, res) -> None:
        log.error("Démarrage interrompu à l'étape « %s » : %s", res.step.label, res.message)
        if self.splash:
            self.splash.show_error(f"Échec : {res.step.label.rstrip('…')}", res.message,
                                   res.solution or "Consultez le journal.")
        else:
            from PySide6.QtWidgets import QMessageBox
            box = QMessageBox(QMessageBox.Icon.Critical, "AXIOM — échec du démarrage",
                              f"{res.step.label}\n\n{res.message}\n\nSolution proposée : {res.solution}")
            retry = box.addButton("Réessayer", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("Quitter", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is retry:
                self._retry()
            else:
                self.app.quit()

    def _retry(self) -> None:
        if self.splash:
            self.splash.clear_error()
        self.runner.retry()

    def _open_logs(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ctx.paths.logs_dir)))

    def _on_finished(self, results) -> None:
        total = sum(r.duration_s for r in results)
        log_success(log, "AXIOM est prêt (initialisation : %.2f s).", total)
        for w in self.ctx.startup_warnings:
            log.warning("Démarrage : %s", w)
        if self.ctx.options.get("test_source"):
            log.warning("Lancé avec --test-source : les images affichées sont synthétiques.")
        if self.splash:
            self.splash.finish(self.window.fade_in)
        else:
            self.window.fade_in()
        if self.ctx.config.updates.check_on_startup:
            self.window.pages["settings"].check_updates_now(ask=True)


def shutdown(ctx: AppContext, status: str = "normale") -> None:
    try:
        if ctx.capture:
            ctx.capture.stop()
        if ctx.sysmon:
            ctx.sysmon.shutdown()
        ctx.config_store.save()
    except Exception:
        log.exception("Erreur pendant l'arrêt")
    finally:
        log.info("AXIOM fermé.")
        if ctx.db:
            ctx.db.end_app_session(status)
            ctx.db.close()
        logging.shutdown()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    from .capture.win32 import enable_dpi_awareness
    enable_dpi_awareness()
    ctx = build_context(args)

    if args.diagnose or args.capture_test is not None:
        try:
            return run_cli_tool(ctx, args)
        finally:
            logging.shutdown()

    from PySide6.QtCore import QLockFile
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication, QMessageBox

    from .ui.logo import app_icon
    from .ui.themes.palette import FONT_FAMILIES
    from .ui.themes.stylesheet import STYLESHEET

    if sys.platform == "win32":
        try:  # own taskbar identity (icon grouping) instead of python.exe's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Axiom.Axiom")
        except Exception:
            pass

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(__app_name__)
    app.setWindowIcon(app_icon())
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPointSizeF(10)
    app.setFont(font)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)

    lock = QLockFile(str(ctx.paths.lock_file))
    lock.setStaleLockTime(0)
    if not lock.tryLock(200):
        log.warning("Une autre instance d'AXIOM est déjà ouverte.")
        QMessageBox.information(None, "AXIOM", "AXIOM est déjà ouvert.\n"
                                "Utilisez la fenêtre existante (barre des tâches).")
        return 1

    from .ui.game_chooser import choose_game
    if not choose_game(ctx):
        log.info("Aucun jeu choisi : fermeture.")
        lock.unlock()
        return 0
    use_splash = ctx.config.interface.splash_enabled and not args.no_splash
    controller = StartupController(app, ctx, use_splash)
    controller.start()
    status = "normale"
    try:
        code = app.exec()
    except Exception:
        status = "erreur"
        code = 1
        log.exception("Erreur fatale de la boucle principale")
    shutdown(ctx, status)
    lock.unlock()
    if ctx.options.get("restart"):
        restart_app(args)
    return code


def restart_app(args: argparse.Namespace) -> None:
    """Start a new AXIOM process (used to change game); the game chooser opens again."""
    import subprocess
    if getattr(sys, "frozen", False):
        cmd = [sys.executable]
    else:
        from pathlib import Path
        cmd = [sys.executable, str(Path(__file__).resolve().parent.parent / "main.py")]
    if args.home:
        cmd += ["--home", args.home]
    if args.test_source:
        cmd.append("--test-source")
    if args.debug:
        cmd.append("--debug")
    try:
        subprocess.Popen(cmd, close_fds=True)
    except OSError as exc:
        log.error("Redémarrage impossible : %s", exc)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    sys.exit(main())
