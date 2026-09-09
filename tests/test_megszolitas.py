"""A megszolitas irasjel-kezelese (`templates._greeting`).

MIERT VAN ITT TESZT (CLAUDE.md: "csak a nema hibakra irunk tesztet"):

A rossz megszolitas NEM dob hibat. Vegigmegy az egesz pipeline-on, es a
kikuldott level ELSO SORABAN jelenik meg -- ott, ahol a cimzett eloszor
nez oda:

    "Tisztelt Illés Holding Zrt.!"

A magyar cegnevek tulnyomo tobbsege jogi formaval, tehat PONTTAL vegzodik
("Kft.", "Zrt.", "Bt."), a megszolitas vegere pedig felkialtojel kerul.
A ketto egymas mellett ".!" -- es ez MINDEN EGYES levelben ott lenne.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_GYOKER = Path(__file__).resolve().parent.parent / "cold-email-starter"
if str(_GYOKER) not in sys.path:
    sys.path.insert(0, str(_GYOKER))

import templates  # noqa: E402


class TestZaroIrasjel:
    @pytest.mark.parametrize("cegnev,vart", [
        ("Illés Holding Zrt.", "Tisztelt Illés Holding Zrt!"),
        ("Auditker Kft.", "Tisztelt Auditker Kft!"),
        ("Kocsis Fivérek", "Tisztelt Kocsis Fivérek!"),
        # Tobb irasjel egymas utan.
        ("Valami Bt.,", "Tisztelt Valami Bt!"),
        # ⚠️ SZOKOZ AZ IRASJELEK KOZOTT. Egyetlen `rstrip(irasjelek)` itt
        # megallna a szokoznel, es a pont bent maradna.
        ("Cég Kft. – ", "Tisztelt Cég Kft!"),
        ("Nagy Cég Zrt . ", "Tisztelt Nagy Cég Zrt!"),
    ])
    def test_a_zaro_irasjelet_levagjuk(self, cegnev, vart):
        assert templates._greeting({"company": cegnev}) == vart

    @pytest.mark.parametrize("cegnev", ["e.on", "H.M. Kft", "A.B.C. Group"])
    def test_a_nev_BELSEJEBEN_allo_pont_megmarad(self, cegnev):
        """A pont ott a nev resze -- a levagasa elrontana a cegnevet."""
        assert cegnev in templates._greeting({"company": cegnev})

    @pytest.mark.parametrize("cegnev", ["...", "  ", "", ".,!"])
    def test_a_csak_irasjelbol_allo_nev_semleges_megszolitast_ad(self, cegnev):
        """Sosem mehet ki "Tisztelt !" -- ures nevnel a semleges alak jon."""
        assert templates._greeting({"company": cegnev}) == "Tisztelt címzett!"

    def test_a_kapcsolattarto_nevere_is_all(self):
        assert templates._greeting(
            {"contact_name": "Nagy Péter."}) == "Kedves Nagy Péter!"

    def test_a_tegezo_megszolitasra_is_all(self):
        assert templates._greeting_informal(
            {"contact_name": "Nagy Péter."}) == "Szia Péter!"
        assert templates._greeting_informal({"contact_name": "."}) == "Sziasztok!"


class TestNincsDuplaIrasjel:
    def test_egyetlen_megszolitas_sem_tartalmaz_dupla_irasjelet(self):
        """A teljes keresztszorzat: MINDEN kampany MINDEN levele, olyan
        cegnevekkel, amik a DB-ben tipikusan elofordulnak.

        Igy egy jovobeli uj kampany is automatikusan le van fedve -- nem kell
        ide felvenni semmit.
        """
        nevek = ["Illés Holding Zrt.", "Auditker Kft.", "Valami Bt.,",
                 "Kocsis Fivérek", ""]
        rosszak = (".!", ",!", "!!", " !", ".?", "..")
        for kampany, sablonok in templates.CAMPAIGNS.items():
            for sablon in sablonok:
                for nev in nevek:
                    elso_sor = sablon({"company": nev})["body"].split("\n")[0]
                    for minta in rosszak:
                        assert minta not in elso_sor, (
                            f"{kampany}/{sablon.__name__} + {nev!r} -> "
                            f"{elso_sor!r} ({minta!r})")
