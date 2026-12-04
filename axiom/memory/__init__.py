"""AXIOM Memory: persistent history, statistics and dataset bookkeeping (SQLite).

V0.1 stores application sessions, capture sessions, warnings/errors and saved
captures. Observations, decks, decisions and match results arrive with the
modules that produce them (V0.2+), each through a new schema migration.
"""
