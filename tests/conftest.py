"""Kozos teszt-eszkozok.

A `pythonpath = ["."]` a pyproject.toml-ben van; ez a fajl NEM azert kell.
"""
from __future__ import annotations

from dataclasses import replace

import pytest


@pytest.fixture
def ops_engine_bekapcsolva(monkeypatch):
    """Az `ops_pain` es az `ops_lookalike` engine IDEIGLENES visszakapcsolasa.

    ⚠️ MIERT VAN ERRE SZUKSEG, ES MIERT NEM TOROLTUK AZ ERINTETT TESZTEKET.

    Felhasznaloi dontes (2026-09-14): mindket engine `enabled=False` -- tul
    nagy cegeket hoztak. A napi lanc azota a kikapcsolt engine lepeseit
    kihagyja (`schedule._ENGINE_LEPESEK`), tehat azok a SORREND-invariansok,
    amiket ezek a tesztek orizenek ("a magkeszites a `score` UTAN van", "a
    potlas az ingest utan"), ures listan futnanak.

    Az invariansok viszont NEM szuntek meg: a kod, a sablonok es a magok
    valtozatlanul megvannak, es a visszakapcsolas EGYETLEN sor. Ha ezeket a
    teszteket toroltuk volna, egy jovobeli `enabled=True` egy
    dokumentalatlan, ellenorizetlen lancba erkezne -- pont abba a hibaba,
    ami ellen ezek a tesztek keszultek.

    Ezert a fixture bekapcsolja oket a teszt idejere, es a teszt tovabbra is
    a TELJES lancot ellenorzi.
    """
    from leadgen import engines

    for kulcs in ("ops_pain", "ops_lookalike"):
        monkeypatch.setitem(engines.ALL_ENGINES, kulcs,
                            replace(engines.ALL_ENGINES[kulcs], enabled=True))
