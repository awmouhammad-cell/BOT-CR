"""Registry of available game profiles."""

from __future__ import annotations

from .base import GameProfile
from .clash_royale.profile import CLASH_ROYALE

_PROFILES: dict[str, GameProfile] = {CLASH_ROYALE.id: CLASH_ROYALE}


def register(profile: GameProfile) -> None:
    _PROFILES[profile.id] = profile


def get(profile_id: str) -> GameProfile:
    return _PROFILES[profile_id]


def all_profiles() -> list[GameProfile]:
    return list(_PROFILES.values())


def default_profile() -> GameProfile:
    return CLASH_ROYALE
