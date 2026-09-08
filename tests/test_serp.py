"""A Google keresesi forras (`sources/serp.py`) tesztjei.

MIERT VAN ITT TESZT (CLAUDE.md: "csak a nema hibakra irunk tesztet"):

Ket nema hiba fenyeget ebben a modulban.

1. AZ ACTOR MINDENT KETSZER AD VISSZA. Merve (2026-09-08): harom dataset
   item jott vissza -- ket Google-oldal, majd egy OSSZESITO, ami ugyanazt a
   20 talalatot megismetli. Kibontas nelkul minden ceg ketszer kerulne
   feldolgozasra, es a riport duplan szamolna. Semmi nem dobna hibat.

2. A FELTETELEZES ALLITASSA VALHAT. Ez a forras az EGYETLEN, ami nem
   bizonyitekbol indul: a fajdalom egy MASIK ceg hirdetesebol szarmazik.
   Ha ez a kampany jovahagyas nelkul kimehetne, olyan levelet kuldenenk,
   ami tenykent allit egy tippet.
"""
from __future__ import annotations

import ast
import inspect

import pytest

from leadgen import contract, engines
from leadgen.sources import serp


class TestKibontas:
    """⚠️ EZ A TESZT ADATOT ES PENZT OR."""

    def test_az_osszesito_item_nem_duplaz(self):
        """A harmadik dataset item ugyanazt a 20 talalatot megismetli."""
        items = [
            {"page_number": 1, "results": [
                {"position": 1, "url": "https://a.hu", "title": "A"},
                {"position": 2, "url": "https://b.hu", "title": "B"}]},
            {"page_number": 2, "results": [
                {"position": 1, "url": "https://c.hu", "title": "C"}]},
            # AZ OSSZESITO: mindent megismetel.
            {"page_number": 1, "results": [
                {"position": 1, "url": "https://a.hu", "title": "A"},
                {"position": 2, "url": "https://b.hu", "title": "B"},
                {"position": 3, "url": "https://c.hu", "title": "C"}]},
        ]
        ki = serp._kibont(items)
        assert len(ki) == 3, f"a talalatok duplazodtak: {[r['url'] for r in ki]}"
        assert [r["url"] for r in ki] == ["https://a.hu", "https://b.hu",
                                          "https://c.hu"]

    def test_a_rangsor_atmegy_a_lapok_kozott(self):
        """A `position` LAPONKENT ujraindul -- a 2. oldal 1. talalata a
        11. helyezett, nem az 1. Ha ezt elrontjuk, egy 2. oldali (gyenge)
        talalatot elso helyezettnek hinnenk."""
        items = [
            {"page_number": 1, "results": [{"position": 1, "url": "https://a.hu"}]},
            {"page_number": 2, "results": [{"position": 1, "url": "https://b.hu"}]},
        ]
        ki = serp._kibont(items)
        rangok = {r["url"]: r["_rang"] for r in ki}
        assert rangok["https://a.hu"] == 1
        assert rangok["https://b.hu"] == 11, \
            "a 2. oldal elso talalata nem a 11. helyezettkent jelenik meg"

    def test_a_jobb_helyezes_nyer(self):
        """Ha ugyanaz az URL tobb itemben is szerepel, a valodi Google-rangsor
        a legjobb helyezes."""
        items = [
            {"page_number": 2, "results": [{"position": 5, "url": "https://a.hu"}]},
            {"page_number": 1, "results": [{"position": 3, "url": "https://a.hu"}]},
        ]
        ki = serp._kibont(items)
        assert len(ki) == 1 and ki[0]["_rang"] == 3


class TestEloszures:
    """A talalati lista nagy resze katalogus vagy cikk -- ingyen kidobhato."""

    @pytest.mark.parametrize("url,varhato", [
        ("https://kocsisfiverek.hu/", True),
        ("https://cezartours.hu/szolgaltatasok", True),
        ("https://cylex.hu/valami", False),          # katalogus (blocklist)
        ("https://jofogas.hu/kereses", False),       # 2026-09-08-i bovites
        ("https://facebook.com/cegoldal", False),
        ("https://hvg.hu/cikk/2026/01/01/valami", False),
        ("https://valami.hu/blog/2026/01/cikk-cime", False),  # melyen linkelt
    ])
    def test_mit_tartunk_meg(self, url, varhato):
        ok, _ = serp._ceg_e({"url": url})
        assert ok is varhato, f"{url} -> {ok}, vartuk: {varhato}"


class TestBiztonsag:
    """A feltetelezes celoz, NEM allit."""

    def test_a_lookalike_kampany_NINCS_jovahagyva(self):
        """⚠️ Ez a forras nem bizonyitekbol indul: a fajdalom egy MASIK ceg
        hirdetesebol szarmazo feltetelezes. Amig a felhasznalo nem irta meg
        es nem hagyta jova a sablont, level NEM mehet ki."""
        assert "ops_lookalike" not in contract.APPROVED_CAMPAIGNS

    def test_az_engine_minositese_ki_van_kapcsolva(self):
        e = engines.ALL_ENGINES["ops_lookalike"]
        assert e.enabled is False, \
            "a lookalike engine be van kapcsolva, de meg nincs jovahagyott sablonja"
        assert e.campaign == "ops_lookalike", (
            "a lookalike NEM hasznalhatja az ops_pain kampanyt: annak a "
            "sablonjai az allashirdetesre hivatkoznak, ami itt nem letezik")

    def test_gyengebb_jel_mint_az_ops_pain(self):
        """Egy feltetelezes nem er annyit, mint egy idezet."""
        assert (engines.ALL_ENGINES["ops_lookalike"].base_score
                < engines.ALL_ENGINES["ops_pain"].base_score)

    def test_a_vazlat_personalization_nem_allit_semmit(self):
        """A fajdalomrol allitast tenni pontosan az a hiba, ami ellen a
        grounding keszult. A vazlat ures sztringet ad -- a valodi mondatot
        AI irja majd, a ceg SAJAT weboldalabol."""
        from leadgen.engines import _lookalike_personalization
        assert _lookalike_personalization(None, {}) == ""

    def test_a_feldolgozo_visszahivas_nem_hiv_halozatot(self):
        fa = ast.parse(inspect.getsource(serp._ceghez_kapcsol).lstrip())
        nevek = {n.id for n in ast.walk(fa) if isinstance(n, ast.Name)}
        nevek |= {n.attr for n in ast.walk(fa) if isinstance(n, ast.Attribute)}
        assert not ({"apify", "run_actor", "httpx"} & {n.lower() for n in nevek})

    def test_a_meglevo_kampanyt_nem_irjuk_felul(self):
        """DOMAIN LOCK: egy ceg egy kampanyba tartozik. Ha egy ceg mar
        `agency_partner` vagy `ops_pain`, ez a kereses megtalalhatja -- de
        nem kaphat masodik sequence-t."""
        forras = inspect.getsource(serp._ceghez_kapcsol)
        meglevo = forras.split("if meglevo:")[1].split("_szamlal")[0]
        assert "campaign" not in meglevo, \
            "a mar ismert ceg kampanya felulirodik -- ez ket sequence-t adna"
