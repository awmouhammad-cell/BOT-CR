"""AFK Arena profile.

Campaign progression and free daily rewards, recognised with buttons cut
from the user's videos (see ``routines.py``).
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
    automations=("afk_campaign", "afk_daily"),
)
