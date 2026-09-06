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


class TestMapsUpsert:
    """A `companies` tablan KET egyedi megszoritas van, es az `on conflict`
    csak EGYET tud kezelni."""

    def test_mindket_egyedi_kulcs_szerint_keresunk_meglevo_ceget(self):
        """ELES HIBA (2026-09-05): a "Zento Marketing / Szeged" ceg mar
        letezett DOMAIN NELKUL (`error` allapotban). A Maps domainnel hozta
        vissza -- az `on conflict (normalized_domain)` ezt nem fogta, mert a
        domain uj volt, es a (name_key, city) utkozes `UniqueViolation`-t
        dobott.

        A kar NEM egy kimaradt ceg volt: a kivetel az EGESZ batch
        tranzakciojat elvitte, tehat a tobbi 14 ceg sem kerult be -- pedig a
        talalatokat MAR KIFIZETTUK ($0.09).
        """
        import inspect

        from leadgen.sources import maps

        forras = inspect.getsource(maps._upsert_company)
        assert "name_key = %(nev)s" in forras, \
            "az upsert nem keres (name_key, city) szerint -> UniqueViolation"
        assert "normalized_domain = %(domain)s" in forras, \
            "az upsert nem keres domain szerint"

    def test_a_meglevo_ceg_adatait_nem_irjuk_felul_vakon(self):
        """A `coalesce` iranya szamit: a MEGLEVO ertek nyer.

        Egy kesobbi, pontosabb forras (pl. a `resolve-domains` altal
        ellenorzott domain) eredmenyet nem irhatja felul egy ujabb
        Maps-talalat, ami ugyanarra a cegre mas domaint ad.
        """
        import inspect
        import re

        from leadgen.sources import maps

        # A szokozoket normalizaljuk: a teszt a LOGIKAT vedje, ne a
        # SQL-formazast -- kulonben egy ujraigazitas buktatna el.
        forras = re.sub(r"\s+", " ", inspect.getsource(maps._upsert_company))
        for mezo in ("domain", "normalized_domain", "phone", "city"):
            assert f"{mezo} = coalesce({mezo}, %s)" in forras, (
                f"a `{mezo}` mezot vakon felulirja egy ujabb Maps-talalat")


class TestIngestKapcsolatkezeles:
    """A DB-kapcsolat nem lehet nyitva egy lassu kulso hivas alatt."""

    def test_a_db_kapcsolat_nem_fogja_kozre_az_apify_hivast(self):
        """ELES HIBA (2026-09-04 es 09-06): egyetlen `with db.connect()` fogta
        kozre az EGESZ ciklust, tehat a kapcsolat tetlenul allt minden
        Apify-hivas alatt (6-46 masodperc). A Supabase poolere a tetlen
        kapcsolatot lezarja, es a kovetkezo iras elszall:
        `psycopg.OperationalError: server closed the connection unexpectedly`.

        A kar nem "nem gyujtottunk" volt, hanem "gyujtottunk, KIFIZETTUK
        (31 + 21 talalat, $0.19 + $0.13), es eldobtuk".

        A teszt azt orzi, hogy az `apify.run_actor` hivas NE legyen egyetlen
        atfogo `db.connect()` blokkon belul.
        """
        import inspect
        import re

        from leadgen.sources import maps

        forras = inspect.getsource(maps.ingest)
        sorok = forras.split("\n")

        # Az `apify.run_actor` sorat keressuk, es megnezzuk, hogy folotte
        # nyitva van-e egy `with db.connect()` KISEBB behuzassal (tehat
        # korbeoleli).
        apify_sor = next(i for i, s in enumerate(sorok) if "apify.run_actor" in s)
        apify_behuzas = len(sorok[apify_sor]) - len(sorok[apify_sor].lstrip())

        for i in range(apify_sor - 1, -1, -1):
            sor = sorok[i]
            # A KOMMENTEKET kihagyjuk: a fuggveny fejleceben epp az van
            # leirva, MIERT nem szabad korbeolelni a hivast -- a sajat
            # magyarazatunk nem buktathatja el a tesztet.
            if not sor.strip() or sor.lstrip().startswith("#"):
                continue
            behuzas = len(sor) - len(sor.lstrip())
            if behuzas < apify_behuzas and "with db.connect()" in sor:
                raise AssertionError(
                    "a db.connect() korbeoleli az apify.run_actor hivast -- "
                    "a kapcsolat tetlenul all a hivas alatt, es a pooler lezarja")
            if behuzas == 0 and sor.strip().startswith("def "):
                break
