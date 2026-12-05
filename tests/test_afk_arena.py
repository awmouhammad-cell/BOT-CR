"""AFK Arena routines driven against a fake game built from the built-in templates."""
import numpy as np

from axiom.actions.input import DryRunInput
from axiom.capture.win32 import Rect
from axiom.games.afk_arena.routines import (CampaignRunner, DailyRewardsRunner, campaign_screen, look,
                                            paid_near, templates)

W, H = 574, 1032
# where each template was cut (x, y) in the original frames
POS = {"debuter": (240, 872), "fast_icon": (462, 855), "email_icon": (492, 300), "amis_icon": (492, 385),
       "afk_title": (215, 312), "afk_recuperer": (320, 716), "fast_title": (160, 370),
       "fast_recuperer": (325, 665), "fermer": (150, 665), "combat": (205, 960), "victoire": (145, 425),
       "niveau_suivant": (225, 905), "defaite": (135, 415), "reessayer": (230, 905), "levelup": (148, 315),
       "pause": (24, 768), "mail_title": (240, 95), "tout_recuperer": (345, 838), "amis_title": (250, 25),
       "envoyer_recevoir": (410, 852), "back": (5, 950), "diamond": (318, 655),
       "remarque": (228, 352), "annuler": (148, 680), "confirmer": (338, 682)}


class Win:
    hwnd = 1
    client_rect = Rect(0, 0, W, H)
    rect = Rect(-8, -30, W + 8, H + 8)


def frame(*keys, auto_on=True, seed=0):
    rng = np.random.default_rng(seed)
    f = np.clip(np.full((H, W, 3), (90, 80, 70), int) + rng.integers(-12, 12, (H, W, 3)), 0, 255).astype(np.uint8)
    for k in keys:
        t = templates()[k].image
        x, y = POS[k]
        f[y:y + t.shape[0], x:x + t.shape[1]] = t
    if "pause" in keys:     # AUTO button: orange when on, grey when off
        f[767:803, 385:421] = (40, 120, 230) if auto_on else (70, 70, 70)
    return f


def inside(k, x, y):
    t = templates()[k].image
    x0, y0 = POS[k]
    return x0 <= x <= x0 + t.shape[1] and y0 <= y <= y0 + t.shape[0]


SCREENS = {
    "campaign": ("debuter", "fast_icon", "email_icon", "amis_icon"),
    "prepare": ("combat", "back"),
    "battle": ("pause",),
    "victory": ("victoire", "niveau_suivant"),
    "defeat": ("defaite", "reessayer"),
    "afk": ("afk_title", "afk_recuperer", "fermer"),
    "fast_free": ("fast_title", "fast_recuperer", "fermer"),
    "fast_paid": ("fast_title", "fermer", "diamond"),
    "rewards": (),
    "mail": ("mail_title", "tout_recuperer", "back"),
    "friends": ("amis_title", "envoyer_recevoir", "back"),
    "remarque": ("remarque", "annuler", "confirmer"),
    "story": (),          # a screen AXIOM has never seen (new chapter, story...)
}


class FakeAfk:
    def __init__(self, start="campaign", results=("win",) * 10, battle_frames=3, auto_on=False):
        self.state = start
        self.results = list(results)
        self.battle_left = 0
        self.battle_frames = battle_frames
        self.auto_on = auto_on
        self.taps = []
        self.after_rewards = "campaign"
        self.after_victory = "campaign"

    def frames(self):
        if self.state == "battle":
            self.battle_left -= 1
            if self.battle_left <= 0:
                self.state = "victory" if self.results.pop(0) == "win" else "defeat"
        return frame(*SCREENS[self.state], auto_on=self.auto_on), Win()

    def focus(self, hwnd): pass
    def check(self): pass
    def release(self): pass
    def scroll(self, *a, **k): pass

    def _battle(self):
        self.state, self.battle_left = "battle", self.battle_frames

    def click(self, x, y):
        s = self.state
        self.taps.append((s, x, y))
        if s == "campaign":
            if inside("debuter", x, y):
                self.state = "prepare"
            elif 250 < x < 330 and 760 < y < 820:      # AFK chest above "Débuter"
                self.state = "afk"
            elif inside("fast_icon", x, y):
                self.state = "fast_free" if not getattr(self, "fast_used", False) else "fast_paid"
            elif inside("email_icon", x, y):
                self.state = "mail"
            elif inside("amis_icon", x, y):
                self.state = "friends"
        elif s == "prepare" and inside("combat", x, y):
            self._battle()
        elif s == "battle" and 380 < x < 425 and 765 < y < 805:
            self.auto_on = True
        elif s == "victory":
            if inside("niveau_suivant", x, y):
                self.state = "prepare"
            else:
                self.state = self.after_victory
        elif s == "story":
            if y > 950:                                   # "touch to continue" at the bottom
                self.story_taps = getattr(self, "story_taps", 0) + 1
                if self.story_taps >= 2:
                    self.state = "campaign"
        elif s == "remarque":
            if inside("annuler", x, y):
                self.state = "prepare"
            elif inside("confirmer", x, y):
                self.confirmed = True
        elif s == "defeat":
            if inside("reessayer", x, y):
                self._battle()
            else:
                self.state = "campaign"
        elif s == "afk":
            self.state = "campaign"
            if inside("afk_recuperer", x, y):
                self.afk_claimed = True
        elif s == "fast_free" and inside("fast_recuperer", x, y):
            self.fast_used = True
            self.state, self.after_rewards = "rewards", "fast_paid"
        elif s == "fast_paid":
            if inside("fermer", x, y):
                self.state = "campaign"
            elif 300 < x < 460 and 650 < y < 700:
                self.diamonds_spent = True
        elif s == "rewards":
            self.state = self.after_rewards
        elif s == "mail":
            if inside("tout_recuperer", x, y):
                self.mail = True
            elif inside("back", x, y):
                self.state = "campaign"
        elif s == "friends":
            if inside("envoyer_recevoir", x, y):
                self.hearts = True
            elif inside("back", x, y):
                self.state = "campaign"


def test_screens_recognised():
    for state, expected in (("campaign", "campaign"), ("prepare", "prepare"), ("battle", "battle"),
                            ("victory", "victory"), ("defeat", "defeat"), ("afk", "popup"),
                            ("fast_free", "popup"), ("rewards", "unknown")):
        assert campaign_screen(frame(*SCREENS[state])) == expected, state


def test_diamond_button_is_paid():
    f = frame(*SCREENS["fast_free"])
    assert not paid_near(f, look(f, "fast_recuperer")["fast_recuperer"])
    f2 = frame("fast_title", "fermer", "fast_recuperer")
    d = templates()["diamond"].image
    f2[668:668 + d.shape[0], 290:290 + d.shape[1]] = d      # diamond right next to the button
    assert paid_near(f2, look(f2, "fast_recuperer")["fast_recuperer"])


def test_campaign_three_stages_turns_auto_on():
    g = FakeAfk()
    rep = CampaignRunner(g.frames, g, stages=3, settle_s=0.001).run()
    assert rep.outcome == "terminé", rep.steps
    assert rep.count == 3 and g.state == "campaign"
    assert any("AUTO" in c[0] for c in rep.clicks)
    assert [c[0] for c in rep.clicks].count("Niveau suivant") == 2


def test_campaign_stops_after_chosen_defeats_in_a_row():
    g = FakeAfk(results=("win", "loss", "loss", "win"), auto_on=True)
    rep = CampaignRunner(g.frames, g, stages=5, retries=2, settle_s=0.001).run()
    assert rep.outcome == "terminé" and rep.count == 1
    assert [c[0] for c in rep.clicks].count("Réessayer") == 1
    assert "2 défaite(s) de suite" in " ".join(rep.steps)


def test_campaign_keeps_retrying_by_default():
    g = FakeAfk(results=("win", "loss", "loss", "loss", "win", "win"), auto_on=True)
    rep = CampaignRunner(g.frames, g, stages=3, settle_s=0.001).run()
    assert rep.outcome == "terminé" and rep.count == 3
    assert [c[0] for c in rep.clicks].count("Réessayer") == 3


def test_campaign_goes_through_unknown_screens_and_remarque(tmp_path):
    # last stage of a chapter: no "Niveau suivant", then a story screen never seen before
    g = FakeAfk(start="story", auto_on=True)
    g.after_victory = "story"
    rep = CampaignRunner(g.frames, g, stages=2, settle_s=0.001, unknown_dir=tmp_path).run()
    assert rep.outcome == "terminé", rep.steps
    assert rep.count == 2
    assert list(tmp_path.glob("inconnu-*.png"))          # unknown screen kept for learning
    g = FakeAfk(start="remarque", auto_on=True)
    rep = CampaignRunner(g.frames, g, stages=1, settle_s=0.001).run()
    assert rep.outcome == "terminé" and not getattr(g, "confirmed", False)


def test_campaign_dry_run_clicks_nothing():
    g = FakeAfk()
    rep = CampaignRunner(g.frames, DryRunInput(), settle_s=0.001).run()
    assert rep.outcome == "terminé (test)" and g.taps == []


def test_daily_rewards_never_pays():
    g = FakeAfk()
    rep = DailyRewardsRunner(g.frames, g, settle_s=0.001).run()
    assert rep.outcome == "terminé", rep.steps
    assert getattr(g, "afk_claimed", False) and g.fast_used and g.mail and g.hearts
    assert not getattr(g, "diamonds_spent", False)
    assert g.state == "campaign"
    assert rep.count == 4


def test_daily_rewards_second_run_skips_paid_fast_reward():
    g = FakeAfk()
    g.fast_used = True
    rep = DailyRewardsRunner(g.frames, g, steps=("fast",), settle_s=0.001).run()
    assert rep.outcome == "terminé" and rep.count == 0
    assert not getattr(g, "diamonds_spent", False)
    assert "déjà utilisée" in " ".join(rep.steps)
