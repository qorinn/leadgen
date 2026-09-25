"""Kozos teszt-eszkozok.

A `pythonpath = ["."]` a pyproject.toml-ben van; ez a fajl NEM azert kell.
"""
from __future__ import annotations

from dataclasses import replace

import pytest


@pytest.fixture
def ops_engine_bekapcsolva(monkeypatch):
    """A lancsorrend-tesztek akkor is aktiv engine-ekkel fussanak, ha egy
    kesobbi uzemeltetesi dontes ideiglenesen ujra leallitana oket."""
    from leadgen import engines

    for kulcs in ("ops_pain", "ops_lookalike"):
        monkeypatch.setitem(engines.ALL_ENGINES, kulcs,
                            replace(engines.ALL_ENGINES[kulcs], enabled=True))
