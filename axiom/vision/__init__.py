"""AXIOM Vision.

- ``states``: game-state model and a hysteresis state machine;
- ``classifier``: screen recogniser learned locally from captures the user
  labelled (k-nearest neighbours, accuracy measured by leave-one-out);
- ``dataset``: saving captures.

Not implemented: card, elixir, unit and text (OCR) recognition.
"""
