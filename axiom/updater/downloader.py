"""Download and verify an AXIOM update, then start the installer on request.

The installer is only run after the user confirms in the interface. Its
SHA-256 must match the ``SHA256SUMS.txt`` published with the release; a
mismatch or a missing checksum aborts the update.
"""

from __future__ import annotations

import hashlib
import logging
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Callable

from .. import __version__

log = logging.getLogger("axiom.updater")

INSTALLER_NAME = "AXIOM-Setup.exe"
ALLOWED_PREFIX = "https://github.com/"


class UpdateError(RuntimeError):
    pass


def parse_sums(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        parts = line.strip().lstrip("﻿").split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            out[parts[-1].lstrip("*")] = parts[0].lower()
    return out


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _open(url: str, timeout: float):
    if not url.startswith(ALLOWED_PREFIX):
        raise UpdateError(f"Adresse de téléchargement refusée : {url}")
    req = urllib.request.Request(url, headers={"User-Agent": f"AXIOM/{__version__}"})
    return urllib.request.urlopen(req, timeout=timeout)


def download_update(installer_url: str, sums_url: str, folder: Path,
                    progress: Callable[[int, int], None] | None = None,
                    cancel: Callable[[], bool] | None = None, timeout: float = 30.0) -> Path:
    if not installer_url or not sums_url:
        raise UpdateError("La version publiée ne contient pas l'installateur ou ses sommes de contrôle.")
    for url in (installer_url, sums_url):
        if not url.startswith(ALLOWED_PREFIX):
            raise UpdateError(f"Adresse de téléchargement refusée : {url}")
    with _open(sums_url, timeout) as resp:
        sums = parse_sums(resp.read().decode("utf-8", "replace"))
    expected = sums.get(INSTALLER_NAME)
    if not expected:
        raise UpdateError("Somme de contrôle de l'installateur absente : mise à jour annulée.")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / INSTALLER_NAME
    part = target.with_suffix(".part")
    h = hashlib.sha256()
    with _open(installer_url, timeout) as resp, open(part, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            if cancel and cancel():
                out.close()
                part.unlink(missing_ok=True)
                raise UpdateError("Téléchargement annulé.")
            chunk = resp.read(1 << 16)
            if not chunk:
                break
            out.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if h.hexdigest() != expected:
        part.unlink(missing_ok=True)
        raise UpdateError("Le fichier téléchargé ne correspond pas à la somme de contrôle publiée : "
                          "il a été supprimé.")
    part.replace(target)
    log.info("Mise à jour téléchargée et vérifiée (SHA-256 %s) : %s", expected, target)
    return target


def launch_installer(path: Path) -> None:
    """Start the verified installer. Only called after explicit user confirmation."""
    if sys.platform != "win32":
        raise UpdateError("L'installateur ne peut être lancé que sous Windows.")
    if not path.is_file():
        raise UpdateError("Installateur introuvable.")
    # The installer closes AXIOM if it is still running, then restarts it at the end.
    subprocess.Popen([str(path), "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"], close_fds=True)
