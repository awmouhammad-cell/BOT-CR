"""AXIOM Vision.

V0.1 contains the game-state model and a robust state machine. It is fed only
with facts the capture layer actually knows (window closed, image frozen);
screen recognition (menus, battle, cards, elixir) arrives in V0.2, so until
then the reported game state is "Inconnu" with an explicit reason.
"""
