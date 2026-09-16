"""A hirdetes-cim levelbe illesztheto alakja (`leadgen/pozicio.py`).

MIERT VAN ITT TESZT (CLAUDE.md: "csak a nema hibakra irunk tesztet"):

A cim SZO SZERINT kerul a levelbe -- "A profession.hu-n lattam a {cim}
poziciora kiirt hirdetesuket." Ez ALLITAS a cimzettrol. Ha a modell mas
poziciot ad vissza, a level egy nem letezo hirdetesre hivatkozik, es ezt
SEMMI nem jelezne: a level kimegy, a szoveg nyelvtanilag helyes.
"""
from __future__ import annotations

import pytest

from leadgen import pozicio


class TestErvenyesseg:
    """⚠️ EZ A TESZT HAMIS ALLITAST ELOZ MEG."""

    @pytest.mark.parametrize("eredeti,kapott", [
        ("Szerviz Munkafelvevő", "szerviz munkafelvevő"),
        ("Diszpécser diákmunka Újpesten", "diszpécser"),
        ("Biztonsági őr (Diszpécser)", "biztonsági őr"),
        ("Fuvarozási csoportvezető / Senior diszpécser", "fuvarozási csoportvezető"),
    ])
    def test_a_bemenetbol_szarmazo_rovidites_atmegy(self, eredeti, kapott):
        assert pozicio._ervenyes(eredeti, kapott)

    @pytest.mark.parametrize("eredeti,kapott", [
        # ⚠️ MAS POZICIO -- ez lenne a hamis allitas.
        ("Szervizkoordinátor", "fuvarszervező"),
        ("Diszpécser", "logisztikai vezető"),
        # A modell tulirt: mondat lett a cimbol.
        ("Diszpécser", "diszpécser munkatárs és még sok minden más itt"),
        ("Diszpécser", ""),
    ])
    def test_a_kitalalt_vagy_tulirt_valaszt_elvetjuk(self, eredeti, kapott):
        assert not pozicio._ervenyes(eredeti, kapott)

    def test_bukas_eseten_a_SZABALY_alak_megy(self):
        """A tartalek legfeljebb csunya, de sosem hamis."""
        assert pozicio.determinisztikus(
            "Biztonsági őr (Diszpécser)") == "Biztonsági őr"
        assert pozicio.determinisztikus(
            "Fuvarozási csoportvezető / Senior diszpécser") == "Fuvarozási csoportvezető"


class TestKisbetusites:
    """A kezdo nagybetu javitasa AI-hivas nelkul.

    Merve 66 valodi cimen (2026-09-09): 7 maradt nagybetus, ebbol 5
    HELYESEN. A szabalynak mind a 7-et jol kell kezelnie.
    """

    @pytest.mark.parametrize("cim,vart", [
        # HELYESEN nagybetus -- nem nyulunk hozza
        ("BULK logisztikai koordinátor", "BULK logisztikai koordinátor"),
        ("IT diszpécser", "IT diszpécser"),
        ("IT Help Desk munkatárs", "IT Help Desk munkatárs"),
        ("Customer Service Representative", "Customer Service Representative"),
        ("Norwegian Speaking Customer Service", "Norwegian Speaking Customer Service"),
        # HIBASAN nagybetus -- javitjuk
        ("Elszámoltató", "elszámoltató"),
        ("Ügyfélszolgálati specialista", "ügyfélszolgálati specialista"),
        # Mar kisbetus
        ("szerviz munkafelvevő", "szerviz munkafelvevő"),
        ("", ""),
    ])
    def test_a_het_valodi_eset(self, cim, vart):
        assert pozicio.kisbetusit(cim) == vart


@pytest.mark.usefixtures("ops_engine_bekapcsolva")
class TestLancIntegracio:
    def test_a_lepes_az_EXPORT_ELE_kerul(self):
        """⚠️ Az export a `title_clean`-bol veszi a cimet, ha van. Ha ez a
        lepes utana futna, a mai uj hirdetesek NYERS cimmel kerulnenek a
        leads.csv-be -- es a level mondat kozepen nagybetus, helynevet
        tartalmazo cimet hasznalna."""
        from leadgen import schedule

        nevek = [l.nev for l in schedule.lepesek()]
        assert nevek.index("pozicio-cimek") < nevek.index("export")

    def test_az_export_a_TISZTITOTT_cimet_reszesiti_elonyben(self):
        import inspect

        from leadgen import export

        forras = inspect.getsource(export)
        assert "title_clean" in forras
        assert "coalesce(nullif(s.raw_signal->>'title_clean'" in forras, \
            "az export nem a tisztitott cimet hasznalja"


class TestKoltseg:
    def test_a_gyorsitotar_a_CIMRE_szur_nem_a_cegre(self):
        """⚠️ EZ A TESZT PENZT OR. Ugyanaz a cim tobb hirdetesben is
        elofordul ("Diszpecser" tizszer) -- cegenkenti gyorsitotarral minden
        alkalommal ujra fizetnenk ugyanazert az atalakitasert."""
        import inspect

        forras = inspect.getsource(pozicio.normalizal)
        assert "raw_signal->>'title' = %s" in forras, \
            "a gyorsitotar nem a CIM szovegere kulcsol"
        assert "company_id" not in forras

    def test_a_token_konyveles_lefut(self):
        """CLAUDE.md: "Minden LLM-hivas tokenjeit MI szamoljuk" -- a
        szolgaltato dashboardja lassan frissul es OSSZEVONJA a modelleket,
        tehat egy kesobbi modellvaltas merese ertelmetlen lenne nelkule."""
        import inspect

        forras = inspect.getsource(pozicio.feldolgoz)
        assert "pricing.Konyveles()" in forras
        assert "konyv.riport" in forras
        assert "konyv=konyv" in forras, "a hivas nem adja at a konyvelest"
