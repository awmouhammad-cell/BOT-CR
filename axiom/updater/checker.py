"""Checks GitHub Releases for a newer AXIOM version."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from .. import __repository__, __version__

# All of the list, not /releases/latest: that one ignores pre-releases, and every
# AXIOM test version is published as a pre-release.
API_URL = f"https://api.github.com/repos/{__repository__}/releases?per_page=20"


def parse_version(text: str) -> tuple[int, ...]:
    """'v0.10.2' -> (0, 10, 2). Non-numeric suffixes are ignored."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", text or "")
    if not m:
        raise ValueError(f"Version invalide : {text!r}")
    parts = [int(p) for p in m.group(1).split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer(candidate: str, current: str = __version__) -> bool:
    return parse_version(candidate) > parse_version(current)


@dataclass
class UpdateInfo:
    status: str           # "up_to_date" | "available" | "no_release" | "error"
    message: str
    latest: str = ""
    url: str = ""
    installer_url: str = ""
    sums_url: str = ""


def pick_latest(releases: list) -> dict | None:
    """Highest version among published (non-draft) releases, pre-releases included."""
    best, best_v = None, None
    for r in releases or []:
        if not isinstance(r, dict) or r.get("draft"):
            continue
        try:
            v = parse_version(str(r.get("tag_name") or ""))
        except ValueError:
            continue
        if best_v is None or v > best_v:
            best, best_v = r, v
    return best


def check_latest(timeout: float = 10.0) -> UpdateInfo:
    req = urllib.request.Request(API_URL, headers={
        "Accept": "application/vnd.github+json", "User-Agent": f"AXIOM/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return UpdateInfo("no_release", "Dépôt des versions introuvable sur GitHub.")
        if exc.code == 403:
            return UpdateInfo("error", "GitHub limite les vérifications (trop de demandes) : réessayez "
                                       "dans une heure.")
        return UpdateInfo("error", f"GitHub a répondu {exc.code}.")
    except Exception as exc:
        return UpdateInfo("error", f"Vérification impossible (connexion internet ?) : {exc}")
    data = pick_latest(data if isinstance(data, list) else [])
    if data is None:
        return UpdateInfo("no_release", "Aucune version publiée sur GitHub Releases pour le moment.")
    tag = str(data.get("tag_name") or "")
    url = str(data.get("html_url") or "")
    assets = {a.get("name"): a.get("browser_download_url", "") for a in data.get("assets") or []}
    if is_newer(tag):
        return UpdateInfo("available", f"Nouvelle version disponible : {tag} (vous avez {__version__}).",
                          tag, url, assets.get("AXIOM-Setup.exe", ""), assets.get("SHA256SUMS.txt", ""))
    return UpdateInfo("up_to_date", f"AXIOM {__version__} est à jour (dernière version : {tag}).", tag, url)
