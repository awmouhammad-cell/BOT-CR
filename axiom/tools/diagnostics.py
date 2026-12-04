"""Command-line diagnostics (``main.py --diagnose`` / ``--capture-test``).

They produce text reports and sample images in the user's diagnostics folder
so capture behaviour can be measured on the real PC, including with the game
in the background.
"""

from __future__ import annotations

import time
from pathlib import Path

from .. import __version__
from ..capture.backends import AUTO_ORDER, BACKENDS, is_black
from ..capture.manager import make_backend
from ..capture.win32 import IS_WINDOWS
from ..core.config import CaptureConfig
from ..vision.dataset import save_png


def diagnostic_report(ctx) -> str:
    """Plain-text report the user can paste back to the developers."""
    lines = [f"AXIOM {__version__} — diagnostic des fenêtres", ""]
    lines.append("Méthodes de capture :")
    for name, (ok, why) in (ctx.backend_availability or {}).items():
        lines.append(f"  - {name}: {'disponible' if ok else 'indisponible'} {why}")
    if ctx.detector is None:
        lines.append("Détecteur non initialisé.")
        return "\n".join(lines)
    det = ctx.detector.detect(ctx.config.capture.target_window)
    lines += ["", det.summary(), "", "Processus Google Play Jeux :"]
    for p in det.host_processes:
        lines.append(f"  - {p.name} (PID {p.pid}) {p.exe_path}")
    if not det.host_processes:
        lines.append("  (aucun)")
    lines += ["", "Fenêtres de Google Play Jeux :"]
    for w in det.host_windows:
        lines.append(f"  - {w.describe()}")
    if not det.host_windows:
        lines.append("  (aucune)")
    lines += ["", "Meilleurs candidats (score) :"]
    for s in det.candidates:
        lines.append(f"  - {s.score:4d}  {s.window.describe()}  [{', '.join(s.reasons)}]")
    lines += ["", "Toutes les fenêtres visibles :"]
    try:
        for w in ctx.provider.list_windows():
            lines.append(f"  - {w.describe()}")
    except Exception as exc:
        lines.append(f"  erreur : {exc}")
    return "\n".join(lines)


def _out_dir(ctx) -> Path:
    d = ctx.paths.diagnostics_dir / time.strftime("%Y%m%d-%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_diagnose(ctx) -> Path:
    out = _out_dir(ctx) / "diagnostic-fenetres.txt"
    report = diagnostic_report(ctx)
    out.write_text(report, encoding="utf-8")
    print(report)
    return out


def capture_test(ctx, seconds: float) -> Path:
    out_dir = _out_dir(ctx)
    lines = [f"Test de capture — {time.strftime('%d/%m/%Y %H:%M:%S')}", ""]

    def emit(text: str = "") -> None:
        print(text, flush=True)
        lines.append(text)

    if not IS_WINDOWS:
        emit("Windows requis : aucun test possible sur ce système.")
        (out_dir / "test-capture.txt").write_text("\n".join(lines), encoding="utf-8")
        return out_dir / "test-capture.txt"

    det = ctx.detector.detect(ctx.config.capture.target_window)
    emit(det.summary())
    if det.game_window is None:
        emit("Lancez Clash Royale dans Google Play Jeux puis relancez le test.")
        (out_dir / "test-capture.txt").write_text("\n".join(lines), encoding="utf-8")
        return out_dir / "test-capture.txt"
    window = det.game_window
    emit(f"Fenêtre testée : {window.describe()}")
    emit("")
    emit(f"Chaque méthode est testée pendant {seconds:.0f} s. PENDANT LE TEST : mettez une autre "
         f"fenêtre au premier plan (Alt+Tab) par-dessus le jeu, sans le minimiser.")
    emit("")
    cfg = CaptureConfig()
    for name in AUTO_ORDER:
        ok, why = BACKENDS[name].available()
        if not ok:
            emit(f"[{name}] indisponible : {why}")
            continue
        backend = make_backend(name, cfg)
        frames = distinct = black = bg_frames = errors = 0
        grab_ms: list[float] = []
        first = last = None
        prev_sig = None
        err_text = ""
        try:
            backend.open(window)
            emit(f"[{name}] test en cours… (3 s pour faire Alt+Tab)")
            time.sleep(3)
            t_end = time.monotonic() + seconds
            while time.monotonic() < t_end:
                t0 = time.perf_counter()
                try:
                    f = backend.grab()
                except Exception as exc:
                    errors += 1
                    err_text = str(exc)
                    time.sleep(0.05)
                    continue
                grab_ms.append((time.perf_counter() - t0) * 1000)
                if f is not None:
                    frames += 1
                    fg = ctx.provider.foreground_hwnd()
                    if fg != window.hwnd:
                        bg_frames += 1
                    if is_black(f):
                        black += 1
                    sig = f[::16, ::16].astype("int16")
                    if prev_sig is None or prev_sig.shape != sig.shape or abs(sig - prev_sig).mean() > 0.8:
                        distinct += 1
                    prev_sig = sig
                    first = f if first is None else first
                    last = f
                time.sleep(1 / 30)
        except Exception as exc:
            err_text = str(exc)
            errors += 1
        finally:
            backend.close()
        avg = sum(grab_ms) / len(grab_ms) if grab_ms else 0.0
        emit(f"[{name}] images : {frames} ({frames / seconds:.1f}/s), différentes : {distinct}, "
             f"noires : {black}, reçues jeu en arrière-plan : {bg_frames}, erreurs : {errors}, "
             f"temps moyen d'appel : {avg:.1f} ms" + (f", dernière erreur : {err_text}" if err_text else ""))
        if first is not None:
            emit(f"         résolution : {first.shape[1]}×{first.shape[0]}")
            save_png(first, out_dir, f"{name}-premiere")
            save_png(last, out_dir, f"{name}-derniere")
        verdict = ("FONCTIONNE en arrière-plan" if bg_frames and distinct > 1 and black < frames
                   else "fonctionne (non vérifié en arrière-plan : aucun Alt+Tab détecté)"
                   if frames and black < frames else "NE FONCTIONNE PAS")
        emit(f"         verdict : {verdict}")
        emit("")
    emit(f"Images d'exemple enregistrées dans : {out_dir}")
    path = out_dir / "test-capture.txt"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
