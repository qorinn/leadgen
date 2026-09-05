"""A domain-feloldas ot lepcsojenek tesztjei (2026-09-05).

MIERT VAN ITT TESZT (CLAUDE.md: "csak a nema hibakra irunk tesztet"):

Egy ROSSZ domain nem "hianyzo adat", hanem AKTIV KAR, es vegig nema:
lecrawloljuk egy IDEGEN ceg oldalat, az O cimeit vesszuk fel kapcsolatnak,
es vegul NEKIK kuldunk levelet a mi leadunk neveben. Semmi nem dob hibat --
a lead ugyanugy `ready` lesz, mint egy helyes.

Minden itteni eset VALODI, elesben megfigyelt tevedesbol szarmazik.
"""
from __future__ import annotations

from leadgen import blocklist
from leadgen.sources import profession


class TestEllenorzes:
    """A `_ceg_e_az_oldal()` szabalya -- ez a kozos kapu MIND AZ OT lepcso ele."""

    def test_a_kulcsszavak_toltelek_nelkul_szamitanak(self):
        """A ceges/foldrajzi toltelek NEM lehet kotelezo.

        ELES BUKAS: egy korabbi valtozat MINDEN szot megkovetelt, es ezert
        elutasitotta a HELYES `melonapp.hu`-t ("Melon HR Technology Kft." --
        a "technology" szo nincs az oldalon), illetve a
        `menziesaviation.hu`-t (a "hungary"-n).
        """
        for szo in ("hungary", "technology", "services", "group", "budapest"):
            assert szo in profession._ALTALANOS_NEVRESZ, szo

    def test_az_iparagi_szo_NEM_toltelek(self):
        """Ez a legfontosabb sor ebben a fajlban.

        ELES BUKAS: egy "legalabb a fele egyezzen" valtozat elfogadta a
        "Palla Autojavito Kft."-hez a `greenpowergarage.hu`-t, mert az
        "autojavito" szo egy MASIK autoszerviz oldalan is ott van. Ha az
        iparagi szavak toltelekke valnanak, minden VERSENYTARS oldala
        atmenne az ellenorzesen.
        """
        for szo in ("autojavito", "szerviz", "marketing", "vizmuvek",
                    "aviation", "recruitment"):
            assert szo not in profession._ALTALANOS_NEVRESZ, szo

    def test_a_csak_toltelekbol_allo_nevet_nem_talalgatjuk(self):
        """"24/7 Hungary Zrt." -> a "hungary" toltelek, a "24" es a "7" rovid.

        Nem marad megkulonbozteto resz, tehat a nevbol NEM azonosithato a
        ceg. Ilyenkor a helyes valasz a "nem tudom", nem egy talalgatas --
        ellenorzes nelkul ez a ceg a `24.hu` hirportalt kapta volna.
        """
        assert profession._ceg_e_az_oldal("barmi.hu", "24/7 Hungary Zrt.") is False
        assert profession._ceg_e_az_oldal("barmi.hu", "BP BSC") is False


class TestLepcsosor:
    """A sorrend OLCSOTOL A DRAGAIG, es MINDEN talalgato lepcso ellenorzott."""

    def test_a_sorrend_olcsotol_a_dragaig_megy(self):
        """A sorrend nem kozmetika: a 3. lepcso INGYENES, a 4. tizedannyiba
        kerul, mint az 5. Ha a sorrend felcserelodne, ugyanazert az
        eredmenyert tizszer annyit fizetnenk."""
        import inspect
        forras = inspect.getsource(profession._feloldas)
        sorrend = [forras.index(nev) for nev in (
            "_domain_a_szovegbol", "_domain_a_dbbol", "_domain_talalgatas",
            "_domain_a_searchbol", "_domain_a_mapsbol")]
        assert sorrend == sorted(sorrend), \
            "a domain-feloldas lepcsoi nem olcsotol a dragaig futnak"

    def test_MINDEN_talalgato_lepcso_ellenorzott(self):
        """A 3-4-5. lepcso mind TALALGAT -- ezert mindnek at kell mennie a
        `_ceg_e_az_oldal()` kapun.

        ELES BUKAS: a Maps lepcso sokaig NEM ellenorzott, mert azt hittuk, a
        Google Cegprofil hiteles. Elesben a negy Maps-talalatbol NEGY bukott
        meg: `BSJI 23 Kft.` -> budapest.hu (Budapest fovaros oldala),
        `Profession Services` -> profession.hu (a sajat forrasunk).
        """
        import inspect
        for fuggveny in (profession._domain_talalgatas,
                         profession._domain_a_searchbol,
                         profession._domain_a_mapsbol):
            forras = inspect.getsource(fuggveny)
            assert "_ceg_e_az_oldal(" in forras, (
                f"{fuggveny.__name__} talalgat, de NEM ellenorzi a talalatot")

    def test_az_olcso_search_actort_hasznaljuk(self):
        """A hivatalos `apify/google-search-scraper` ugyanezt adja, de
        $4.50/1000 kereses helyett $0.50/1000 -- kilencszer draggabb, es
        merve negyszer lassabb (43 mp vs 10 mp)."""
        assert profession.SEARCH_ACTOR == \
            "scraperlink/google-search-results-serp-scraper"


class TestBlocklist:
    """A talalati lista NAGY RESZE katalogus -- merve 6 cegen: 24 talalatbol
    15 volt katalogus, allasportal vagy kozossegi oldal."""

    def test_a_sajat_forrasunk_blokkolt(self):
        """A `profession.hu` GARANTALTAN ott van minden ops_pain ceg
        talalati listajaban -- onnan szedtuk a hirdetest. Elesben be is
        kerult: a "Profession Services" ceg domainje `profession.hu` lett."""
        assert blocklist.is_platform("profession.hu")

    def test_a_tipikus_katalogusok_blokkoltak(self):
        for d in ("nemzeticegtar.hu", "ceginformacio.hu", "opten.hu",
                  "wikipedia.org", "hu.wikipedia.org", "cvonline.hu",
                  "jobline.hu", "arukereso.hu"):
            assert blocklist.is_platform(d), d
