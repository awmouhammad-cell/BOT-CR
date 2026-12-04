"""Checks GitHub Releases for a newer AXIOM version."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from .. import __repository__, __version__

API_URL = f"https://api.github.com/repos/{__repository__}/releases/latest"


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


def check_latest(timeout: float = 8.0) -> UpdateInfo:
    req = urllib.request.Request(API_URL, headers={
        "Accept": "application/vnd.github+json", "User-Agent": f"AXIOM/{__version__}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return UpdateInfo("no_release", "Aucune version publiée sur GitHub Releases pour le moment.")
        return UpdateInfo("error", f"GitHub a répondu {exc.code}.")
    except Exception as exc:
        return UpdateInfo("error", f"Vérification impossible : {exc}")
    tag = str(data.get("tag_name") or "")
    url = str(data.get("html_url") or "")
    try:
        newer = is_newer(tag)
    except ValueError:
        return UpdateInfo("error", f"Version publiée illisible : {tag!r}", tag, url)
    assets = {a.get("name"): a.get("browser_download_url", "") for a in data.get("assets") or []}
    if newer:
        return UpdateInfo("available", f"Nouvelle version disponible : {tag}", tag, url,
                          assets.get("AXIOM-Setup.exe", ""), assets.get("SHA256SUMS.txt", ""))
    return UpdateInfo("up_to_date", f"AXIOM {__version__} est à jour.", tag, url)
