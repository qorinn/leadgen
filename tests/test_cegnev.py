"""A cegnev kinyerese a letoltott oldalbol.

MIERT VAN ITT TESZT (CLAUDE.md: "csak a nema hibakra irunk tesztet"):

A rossz cegnev NEM dob hibat. Vegigmegy az egesz pipeline-on, es a
kikuldott level elso soraban jelenik meg:

    "Tisztelt Rolunk Csapata!"

A `serp.py` a Google TALALAT CIMEBOL veszi a nevet, mert az ingest
pillanataban nincs mas -- es az gyakran oldalcim. Ez a modul javitja a
letoltott oldalbol.
"""
from __future__ import annotations

import pytest

from leadgen.enrich import cegnev_a_crawlbol, gyanus_cegnev


class TestGyanusNev:
    @pytest.mark.parametrize("nev", [
        "", "Rólunk", "Szerviz", "Kezdőlap", "Kapcsolat", "Impresszum",
        "Megbízható partner a mezőgazdasági gépek világában",   # szlogen
        "Kecskeméti Területi Központ",                          # telephely
    ])
    def test_gyanus(self, nev):
        assert gyanus_cegnev(nev), f"nem ismertuk fel oldalcimkent: {nev!r}"

    @pytest.mark.parametrize("nev", [
        "Auditker Kft.", "Cezár Tours", "Kocsis Fivérek Mezőgazdasági Gépszerviz",
        # ⚠️ EZEK MAPSROL JONNEK, ES HELYESEK. Az elso valtozat a 4 szonal
        # hosszabb nevet gyanusnak vette, es ezeket lecserelte volna egy
        # `<title>`-darabra -- rosszabbra.
        "Kontraszt Web és Videó Stúdió",
        "Online Marketing Wings Digitális Ügynökség",
        "PPC Média Google Ads ügynökség",
        "Hi!Agency Online marketing ügynökség",   # a "!" markanev kozepen
    ])
    def test_nem_gyanus(self, nev):
        assert not gyanus_cegnev(nev), f"tevesen gyanusnak vettuk: {nev!r}"


class TestNevKinyeres:
    @pytest.mark.parametrize("title,domain,vart", [
        # A DOMAIN-EGYEZES dont, nem a sorrend: hol az elso, hol a masodik
        # darab a ceg.
        ("Buszbérlés Debrecen | Jámbor Busz", "jamborbusz.hu", "Jámbor Busz"),
        ("Kecskeméti Területi Központ - AGROTEC Magyarország", "agrotec.hu",
         "AGROTEC"),
        ("Cezár Tours - Autóbuszos személyszállítás", "cezartours.hu",
         "Cezár Tours"),
        # Elvalaszto NELKUL osszefuzott markanev + szolgaltatas.
        ("JámborBusz Buszbérlés Buszrendelés Debrecen", "jamborbusz.hu",
         "JámborBusz"),
        # Jogi forma, ha a domain nem segit.
        ("Szerviz - Auditker Kft.", "auditker.hu", "Auditker"),
        # Vegso tartalek: a domain torzse. MINDIG jobb, mint a "Rolunk".
        ("Rólunk - Megbízható partner a gépek világában", "agrider.co",
         "Agrider"),
        ("Kezdőlap", "tihibusz.com", "Tihibusz"),
    ])
    def test_a_valodi_nevet_talaljuk_meg(self, title, domain, vart):
        assert cegnev_a_crawlbol("", title, domain) == vart

    def test_az_og_site_name_eloz(self):
        """Az `og:site_name` literalisan erre valo meta-tag."""
        assert cegnev_a_crawlbol(
            "Cezár Tours", "Buszbérlés Debrecen és környéke",
            "cezartours.hu") == "Cezár Tours"

    def test_a_gyanus_og_site_name_NEM_eloz(self):
        """Ha az `og:site_name` maga is oldalcim, ne fogadjuk el."""
        assert cegnev_a_crawlbol(
            "Kezdőlap", "Kocsis Fivérek Gépszerviz",
            "kocsisfiverek.hu") == "Kocsis Fivérek"

    def test_soha_nem_ad_ures_nevet(self):
        """A megszolitas nem maradhat ures: a `_greeting()` ilyenkor
        "Udvozlet!"-re esne vissza, ami egy hideg levelben gyenge."""
        assert cegnev_a_crawlbol("", "", "valamicег.hu")


class TestBiztonsag:
    def test_a_MAPS_nevet_nem_irjuk_felul(self):
        """⚠️ ELES PROBA (2026-09-08): a "gyanus-e a nev" heurisztikara
        inditva 42 ceg jott vissza, es a tobbsegnek MAPSROL szarmazo, HELYES
        neve volt. A csere rosszabbat adott volna:

            "Kontraszt Web es Video Studio" -> "videofelvetel keszites"
            "Dog and Pony online marketing" -> "Marketingtanacsado"

        Ezert a javitas CSAK a `provisional_name` cimkere indul, amit a
        SERP-forras tesz ra -- ott biztosan tudjuk, hogy oldalcimbol jott.
        """
        import inspect
        from leadgen import pipeline

        forras = inspect.getsource(pipeline.run_enrich)
        blokk = forras.split("ideiglenes = ")[1].split("for email")[0]
        assert "if ideiglenes:" in blokk, \
            "a nevjavitas heurisztikara is indul -- a Maps-neveket rontana"

        munkalista = inspect.getsource(pipeline.nevek_javitasa)
        assert "provisional_name" in munkalista, \
            "a visszatoltes nem a cimkere szur -- a Maps-neveket rontana"
        # ⚠️ A SZURES AZ SQL-BEN LEGYEN, NE A CIKLUSBAN. Elobb Pythonban
        # szurtunk, a `limit` UTAN -- mivel a rendezes a legregebbi ceggel
        # kezd, a frissen bekerult (es eppen javitando) cegek a limiten kivul
        # estek, es a parancs "0 javitva"-t jelentett.
        assert "where exists" in munkalista.lower(), (
            "a cimke-szures a ciklusban van, a limit utan -- a legujabb "
            "cegek igy kimaradnak")

    def test_a_serp_megjeloli_az_ideiglenes_nevet(self):
        """A cimke nelkul a javitas sosem indulna el ezekre a cegekre."""
        import inspect
        from leadgen.sources import serp

        forras = inspect.getsource(serp._ceghez_kapcsol)
        assert "provisional_name" in forras
