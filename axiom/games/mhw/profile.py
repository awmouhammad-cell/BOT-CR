"""Monster Hunter: World profile (landscape, 1920x1080 targeted)."""

from __future__ import annotations

from ..base import GameProfile
from ..hosts import STEAM_MHW

MHW = GameProfile(
    id="mhw",
    display_name="Monster Hunter: World",
    host=STEAM_MHW,
    # Exact window title not verified: "monster hunter" + the game's own process.
    title_keywords=("monster hunter",),
    portrait=False,
    automations=(),
)
