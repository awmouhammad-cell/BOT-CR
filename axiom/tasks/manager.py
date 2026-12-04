"""Daily task manager.

Tasks are executed **only** in an environment that declares itself as a
simulation (``environment == "simulation"``). For the real game AXIOM only
produces a checklist the user follows by hand: it never clicks in the game.

Safety rules enforced here, whatever the configuration says:
- gems are never spent and real-money purchases do not exist in the model;
- any gold spending needs a confirmation callback that returns True and must
  fit the configured gold budget;
- every task has a step limit, a retry limit and a timeout: no infinite loop.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Protocol

from .upgrades import prioritize

log = logging.getLogger("axiom.tasks")

FORBIDDEN_ACTIONS = {"buy_with_gems", "buy_with_money"}

STATE_LABELS = {
    "pending": "En attente", "running": "En cours", "done": "Terminée", "nothing": "Rien à faire",
    "failed": "Échec", "skipped": "Ignorée", "blocked": "Bloquée (sécurité)",
}


class TaskEnvironment(Protocol):
    environment: str

    def screen(self) -> str: ...
    def act(self, action: str, arg: str = "") -> str | None: ...
    def claimable(self) -> dict[str, int]: ...


@dataclass
class Task:
    id: str
    name: str
    category: str
    priority: int
    conditions: list[str]
    manual_steps: list[str]
    state: str = "pending"
    last_check: float | None = None
    last_done: float | None = None
    attempts: int = 0
    max_attempts: int = 3
    timeout_s: float = 10.0
    max_steps: int = 30
    errors: list[str] = field(default_factory=list)

    @property
    def state_label(self) -> str:
        return STATE_LABELS.get(self.state, self.state)


def default_tasks() -> list[Task]:
    return [
        Task("daily_gift", "Cadeau quotidien de la boutique", "daily_gift", 1,
             ["Le cadeau gratuit du jour est disponible"],
             ["Ouvrez la Boutique.", "Récupérez l'offre gratuite du jour (coût affiché : GRATUIT).",
              "Ne touchez à aucune offre payante ou en gemmes."]),
        Task("chests", "Coffres gratuits prêts", "chests", 2,
             ["Au moins un coffre est prêt à être ouvert"],
             ["Ouvrez l'écran des coffres.", "Ouvrez uniquement les coffres affichés « Ouvrir ».",
              "N'accélérez jamais un coffre avec des gemmes."]),
        Task("missions", "Missions terminées", "missions", 3,
             ["Une mission terminée attend sa récompense"],
             ["Ouvrez les missions / quêtes.", "Récupérez les récompenses des missions terminées."]),
        Task("events", "Récompenses d'événement", "events", 4,
             ["Une récompense d'événement gratuite est disponible"],
             ["Ouvrez l'onglet des événements.", "Récupérez les récompenses gratuites uniquement."]),
        Task("pass", "Récompenses du pass", "pass", 5,
             ["Une récompense gratuite du pass est débloquée"],
             ["Ouvrez le pass.", "Récupérez les paliers gratuits débloqués.",
              "N'achetez pas le pass payant."]),
        Task("upgrades", "Améliorations prioritaires", "upgrades", 6,
             ["Des cartes ont assez d'exemplaires", "Le coût tient dans le budget d'or configuré",
              "Vous avez confirmé la dépense"],
             ["Ouvrez l'écran des cartes.", "Améliorez les cartes proposées par AXIOM, dans l'ordre, "
              "tant que le budget d'or le permet.", "N'utilisez pas de gemmes."]),
    ]


CLAIM_SCREEN = {"daily_gift": "shop", "chests": "chests", "missions": "missions", "events": "events",
                "pass": "pass"}


class SafetyError(RuntimeError):
    pass


class TaskManager:
    def __init__(self, enabled: dict[str, bool] | None = None, gold_budget: int = 0,
                 confirm: Callable[[str], bool] | None = None, deck: list[str] | None = None,
                 db=None, clock: Callable[[], float] = time.monotonic):
        self.tasks = default_tasks()
        self.enabled = enabled or {}
        self.gold_budget = max(0, int(gold_budget))
        self.confirm = confirm
        self.deck = deck or []
        self.db = db
        self.clock = clock
        self.gold_spent = 0
        self.history: list[tuple[str, str, str]] = []

    def task(self, task_id: str) -> Task:
        return next(t for t in self.tasks if t.id == task_id)

    # -- real game: checklist only ---------------------------------------------
    def manual_checklist(self) -> list[tuple[Task, list[str]]]:
        return [(t, t.manual_steps) for t in sorted(self.tasks, key=lambda t: t.priority)
                if self.enabled.get(t.category, True)]

    # -- simulation ------------------------------------------------------------
    def _event(self, t: Task, env: TaskEnvironment, detail: str) -> None:
        self.history.append((t.id, t.state, detail))
        log.log(23, "[%s] %s : %s — %s", env.environment, t.name, t.state_label, detail)
        if self.db is not None:
            try:
                self.db.add_task_event(t.id, env.environment, t.state, detail)
            except Exception:  # noqa: BLE001 - never break tasks on a logging failure
                log.exception("Événement de tâche non enregistré")

    def _do(self, env: TaskEnvironment, t: Task, steps: list[int], action: str, arg: str = "",
            deadline: float = 0.0) -> None:
        if action in FORBIDDEN_ACTIONS:
            raise SafetyError(f"action interdite : {action}")
        for _ in range(4):  # retry through loading screens
            steps[0] += 1
            if steps[0] > t.max_steps:
                raise TimeoutError(f"limite de {t.max_steps} actions atteinte")
            if self.clock() > deadline:
                raise TimeoutError(f"délai de {t.timeout_s:.0f} s dépassé")
            err = env.act(action, arg)
            if err is None:
                return
            if "chargement" in err:
                env.screen()
                continue
            raise RuntimeError(err)
        raise RuntimeError("le jeu reste en chargement")

    def run_task(self, env: TaskEnvironment, t: Task) -> str:
        if getattr(env, "environment", "") != "simulation":
            t.state = "blocked"
            self._event(t, env, "exécution refusée hors simulation : suivez la liste manuelle")
            return t.state
        if not self.enabled.get(t.category, True):
            t.state = "skipped"
            self._event(t, env, "catégorie désactivée dans les paramètres")
            return t.state
        t.last_check = time.time()
        t.state, t.attempts = "running", 0
        while t.attempts < t.max_attempts:
            t.attempts += 1
            steps = [0]
            deadline = self.clock() + t.timeout_s
            try:
                detail = self._execute(env, t, steps, deadline)
                t.state = "done" if detail[0] else "nothing"
                if detail[0]:
                    t.last_done = time.time()
                self._event(t, env, detail[1])
                return t.state
            except SafetyError as exc:
                t.state = "blocked"
                t.errors.append(str(exc))
                self._event(t, env, str(exc))
                return t.state
            except (RuntimeError, TimeoutError) as exc:
                t.errors.append(f"tentative {t.attempts} : {exc}")
                log.warning("Tâche %s, tentative %d échouée : %s", t.id, t.attempts, exc)
                try:
                    if env.screen().startswith("popup"):
                        env.act("close_popup")
                    env.act("back")
                except Exception:  # noqa: BLE001
                    pass
        t.state = "failed"
        self._event(t, env, f"échec après {t.max_attempts} tentatives : {t.errors[-1]}")
        return t.state

    def _execute(self, env: TaskEnvironment, t: Task, steps: list[int],
                 deadline: float) -> tuple[bool, str]:
        if t.id == "upgrades":
            return self._upgrades(env, t, steps, deadline)
        n = env.claimable().get(t.id, 0)
        if n <= 0:
            return False, "condition non remplie : rien à récupérer"
        self._do(env, t, steps, "open", CLAIM_SCREEN[t.id], deadline)
        got = 0
        while env.claimable().get(t.id, 0) > 0:
            self._do(env, t, steps, "claim", t.id, deadline)
            self._do(env, t, steps, "close_popup", "", deadline)
            got += 1
        self._do(env, t, steps, "back", "", deadline)
        return True, f"{got} récompense(s) récupérée(s)"

    def _upgrades(self, env, t: Task, steps: list[int], deadline: float) -> tuple[bool, str]:
        state = getattr(env, "state", None)
        if state is None:
            return False, "l'environnement ne décrit pas les cartes"
        budget_left = self.gold_budget - self.gold_spent
        if budget_left <= 0:
            return False, "budget d'or nul : aucune amélioration (modifiable dans Paramètres)"
        plan = [o for o in prioritize(state.cards, self.deck, state.gold, budget_left) if o.affordable]
        if not plan:
            return False, "aucune amélioration possible dans le budget"
        total = sum(o.gold_cost for o in plan)
        text = (f"Dépenser {total} or pour améliorer : "
                + ", ".join(f"{o.card_id} (niv. {o.level}, {o.gold_cost} or)" for o in plan)
                + ". Aucune gemme ne sera utilisée.")
        if self.confirm is None or not self.confirm(text):
            return False, "dépense non confirmée par l'utilisateur : rien n'a été dépensé"
        self._do(env, t, steps, "open", "cards", deadline)
        done = []
        for o in plan:
            before = state.gold
            self._do(env, t, steps, "request_upgrade", o.card_id, deadline)
            self._do(env, t, steps, "confirm", "", deadline)
            spent = before - state.gold
            if self.gold_spent + spent > self.gold_budget:
                raise SafetyError("budget d'or dépassé")
            self.gold_spent += spent
            done.append(o.card_id)
        self._do(env, t, steps, "back", "", deadline)
        return True, f"{len(done)} carte(s) améliorée(s) pour {total} or : {', '.join(done)}"

    def run_all(self, env: TaskEnvironment) -> dict[str, str]:
        out = {}
        for t in sorted(self.tasks, key=lambda t: t.priority):
            out[t.id] = self.run_task(env, t)
        return out
