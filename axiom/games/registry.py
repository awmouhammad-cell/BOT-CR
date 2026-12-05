"""Registry of available game profiles (the game is chosen when AXIOM starts)."""

from __future__ import annotations

from .afk_arena.profile import AFK_ARENA
from .base import GameProfile
from .clash_royale.profile import CLASH_ROYALE
from .mhw.profile import MHW

_PROFILES: dict[str, GameProfile] = {p.id: p for p in (CLASH_ROYALE, AFK_ARENA, MHW)}


def register(profile: GameProfile) -> None:
    _PROFILES[profile.id] = profile


def get(profile_id: str) -> GameProfile:
    return _PROFILES[profile_id]


def all_profiles() -> list[GameProfile]:
    return list(_PROFILES.values())


def default_profile() -> GameProfile:
    return CLASH_ROYALE


def chosen_profile(game_id: str) -> GameProfile:
    return _PROFILES.get(game_id) or default_profile()
