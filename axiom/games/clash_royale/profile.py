"""Clash Royale profile: only the crown farm (voluntary defeats) is automated."""

from __future__ import annotations

from pathlib import Path

from ..base import GameProfile
from ..hosts import GOOGLE_PLAY_GAMES

CLASH_ROYALE = GameProfile(
    id="clash_royale",
    display_name="Clash Royale",
    host=GOOGLE_PLAY_GAMES,
    title_keywords=("clash royale",),
    portrait=True,
    builtin_screen_model=Path(__file__).with_name("vision") / "screens_builtin.npz",
    automations=("crown_farm",),
)
