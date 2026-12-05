"""AFK Arena profile.

Window detection only for now. Screens and buttons will be learnt from the
user's captures before any automation is added.
"""

from __future__ import annotations

from ..base import GameProfile
from ..hosts import GOOGLE_PLAY_GAMES

AFK_ARENA = GameProfile(
    id="afk_arena",
    display_name="AFK Arena",
    host=GOOGLE_PLAY_GAMES,
    title_keywords=("afk arena",),
    portrait=True,
    automations=(),
)
