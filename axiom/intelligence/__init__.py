"""AXIOM Intelligence.

- ``situation``: observations (what is seen) kept apart from estimates
  (opponent elixir and cycle);
- ``engine``: rule/score based strategy engine with French explanations and
  confidence levels, six styles;
- ``deck``: rule-based deck analysis.

The engine only proposes plays. They are executed in the simulator, never in
the real game. Nothing here is a trained model.
"""
