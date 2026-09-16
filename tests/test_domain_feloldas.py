"""A domain-feloldas ot lepcsojenek tesztjei (2026-09-05).

MIERT VAN ITT TESZT (CLAUDE.md: "csak a nema hibakra irunk tesztet"):

Egy ROSSZ domain nem "hianyzo adat", hanem AKTIV KAR, es vegig nema:
lecrawloljuk egy IDEGEN ceg oldalat, az O cimeit vesszuk fel kapcsolatnak,
es vegul NEKIK kuldunk levelet a mi leadunk neveben. Semmi nem dob hibat --
a lead ugyanugy `ready` lesz, mint egy helyes.

Minden itteni eset VALODI, elesben megfigyelt tevedesbol szarmazik.
"""
from __future__ import annotations

import pytest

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
            "_domain_a_szovegbol", "_domain_a_dbbol",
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
        for fuggveny in (profession._domain_a_searchbol,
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

        from leadgen.sources import gyujtes

        # A hivas a kozos vazba kerult -- az invarianst ott kell orizni.
        forras = inspect.getsource(gyujtes.futtat)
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


class TestPotlas:
    """A ket tranzakcio kozott beragadt, MAR KIFIZETETT talalatok."""

    def test_a_potlas_nem_hiv_apifyt(self):
        """A potlas a `raw_signal`-bol dolgozik -- MAR KIFIZETETT adatbol.

        Ha valaha Apify-hivas kerulne bele, a "barmikor, kockazat nelkul
        ujrafuttathato" igeret hallgatolagosan penzt kolteni kezdene, es a
        napi lancban (ahol minden nap fut) ez eszrevetlen maradna.
        """
        import ast
        import inspect

        from leadgen.sources import maps

        # A KODOT nezzuk, nem a szoveget: a fuggveny docstringje epp azt
        # magyarazza, hogy NINCS benne Apify-hivas -- egy sima string-kereses
        # a sajat magyarazatunkon bukna el.
        fa = ast.parse(inspect.getsource(maps.potlas).lstrip())
        nevek = {n.id for n in ast.walk(fa) if isinstance(n, ast.Name)}
        nevek |= {n.attr for n in ast.walk(fa) if isinstance(n, ast.Attribute)}
        assert "apify" not in {n.lower() for n in nevek}, \
            "a potlas Apifyt hiv -- pedig mar kifizetett adatbol kell dolgoznia"

    def test_rekordonkent_kulon_tranzakcio(self):
        """Egy rossz rekord NEM viheti magaval a tobbit.

        Pontosan ez a hiba ejtette csapdaba az eredeti 24 talalatot: egyetlen
        kozos tranzakcioban egy megszakadt kapcsolat mind a 24-et elvitte.
        Ha a potlas ugyanezt a mintat hasznalna, a javitas ugyanugy bukna,
        mint amit javitani hivatott.
        """
        import inspect
        import re

        from leadgen.sources import gyujtes

        forras = inspect.getsource(gyujtes.potlas)
        # A tranzakcio a rekord-ciklus TORZSEBEN legyen, ne folotte.
        sorok = [s for s in forras.split("\n")
                 if s.strip() and not s.lstrip().startswith("#")]
        ciklus = next(i for i, s in enumerate(sorok)
                      if re.match(r"\s*for rekord in rekordok:", s))
        tranz = next(i for i, s in enumerate(sorok) if "db.tranzakcio(" in s)
        assert tranz > ciklus, \
            "a potlas egyetlen tranzakcioban dolgozza fel az osszes rekordot"

    def test_az_unmatched_rekordot_nem_probaljuk_ujra(self):
        """A `discovered` = "meg nem neztuk meg"; az `unmatched` = "megneztuk,
        es nincs stabil cegazonositoja". Utobbit ujraprobalni minden nap
        ugyanazt az eredmenyt adna, csak zajt csinalna a naploban."""
        import inspect

        from leadgen.sources import gyujtes

        forras = inspect.getsource(gyujtes.potlas)
        assert "processing_status = 'discovered'" in forras


def test_a_potlas_a_lancban_az_ingest_utan_van():
    """A sorrend load-bearing: a potlas azt szedi ossze, amit az AZNAPI
    `ingest` felig irt ki. Elotte futva egy nappal lemaradna."""
    from leadgen import schedule

    nevek = [l.nev for l in schedule.lepesek()]
    # A gyujto lepesek UTAN, de a feldolgozas ELOTT. (Kozvetlen szomszedsagot
    # nem koveteljuk meg: 2026-09-07 ota az `ingest-ops-pain` is a gyujto
    # blokkban van, es oda tovabbi forrasok is kerulhetnek.)
    assert nevek.index("potlas") > nevek.index("ingest")
    assert nevek.index("potlas") < nevek.index("enrich")


class TestFeloldasBackoff:
    """A feloldhatatlan ceg ne kerüljön minden nap ujra a fizetos listara."""

    def test_a_dry_soha_nem_ir(self):
        """ELES HIBA (2026-09-06): a `--retry-failed` nullazasa a `--dry`
        ellenorzese ELOTT futott, tehat egy `--retry-failed --dry` csendben
        visszaallitotta mind az ot ceg szamlalojat -- pont azt a hatast
        valtva ki, aminek a MEGNEZESE lett volna a cel.

        A `--dry` igerete az egesz rendszerben ugyanaz (CLAUDE.md
        Invariansok #1): megmutatja, mi tortenne, de nem tortenik meg.
        """
        import ast
        import inspect

        from leadgen.sources import profession

        forras = inspect.getsource(profession.resolve_pending).lstrip()
        fa = ast.parse(forras)

        # Minden `resolve_attempts = 0` nullazasnak `not dry` feltetel ALATT
        # kell lennie. Az `if`-eket jarjuk be, es azt nezzuk, hogy a nullazo
        # SQL melyik feltetel torzseben van.
        vedve = False
        for csomopont in ast.walk(fa):
            if not isinstance(csomopont, ast.If):
                continue
            torzs = "\n".join(
                ast.get_source_segment(forras, s) or "" for s in csomopont.body)
            if "resolve_attempts = 0" not in torzs:
                continue
            felt = ast.get_source_segment(forras, csomopont.test) or ""
            assert "dry" in felt, (
                "a --retry-failed nullazasa `--dry` alatt is lefut "
                f"(feltetel: {felt!r})")
            vedve = True
        assert vedve, "nem talaltam a szamlalo-nullazast"

    def test_van_felso_hatar_a_kiserletekre(self):
        """Hatar nelkul ugyanaz az ot ceg minden reggel ujra lekerdezodne --
        fizetos Maps-hivassal, orokre. A kar nem elsosorban a penz, hanem hogy
        a naplo minden nap ugyanazt az ot kudarcot irja ki, es ez elnyomja a
        valodi uj munkat."""
        from leadgen.sources import profession

        assert profession.MAX_FELOLDAS_KISERLET >= 1
        import inspect
        forras = inspect.getsource(profession.resolve_pending)
        assert "resolve_attempts < %s" in forras, \
            "a munkalista nem szuri a mar feladott cegeket"

    def test_a_feladas_visszafordithato(self):
        """A feloldas logikaja valtozik (1 lepcsorol 5-re bovult). Vegleges
        feladas eseten egy jovobeli javitas SOHA nem erne el ezeket a
        cegeket -- csendben, mert senki nem nezi ujra a `error` sorokat."""
        import inspect

        from leadgen import cli
        from leadgen.sources import profession

        assert "retry_failed" in inspect.signature(
            profession.resolve_pending).parameters
        # A kapcsolo a CLI-bol is elerheto legyen -- egy csak Pythonbol hivhato
        # parameter ugyanolyan elerhetetlen, mintha nem is lenne.
        assert "--retry-failed" in inspect.getsource(cli)


class TestKudarcFajtak:
    """A HAROMFELE kudarc nem egyforma, es nem is szabad egyformanak lennie.

    A szamlalo elso valtozata mind a harmat egybevette. Ez KET IRANYBA
    tevedett egyszerre:

      - egy Apify-kimaradas harom napon at vegleg kiejtett volna egy
        tokeletesen feloldhato ceget (tul szigoru),
      - kozben a `24/7 Hungary Zrt.` -- aminek a nevebol ELVILEG sem lehet
        domaint talalni -- harom FIZETOS lekerdezest kapott (tul engedekeny).
    """

    def test_a_nevbol_nem_azonosithato_ceget_fel_sem_kerdezzuk(self):
        """DETERMINISZTIKUS eset: ugyanaz a nev holnap is ugyanezt adja."""
        assert profession.azonosithato_a_nevbol("24/7 Hungary Zrt.") is False
        assert profession.azonosithato_a_nevbol("Hungary Group Kft.") is False
        # ...de egy valodi nev igen:
        assert profession.azonosithato_a_nevbol("Palla Autójavító Kft.") is True
        assert profession.azonosithato_a_nevbol("Melon HR Technology Kft.") is True

    def test_ez_a_dontes_a_fizetos_lepcsok_ELOTT_van(self):
        """Ha a nev-ellenorzes a Search/Maps UTAN futna, semmit nem sporolna --
        pont a fizetos reszt kellett volna megelegnie."""
        import inspect

        forras = inspect.getsource(profession.resolve_pending)
        assert forras.index("azonosithato_a_nevbol") < \
            forras.index("_domain_a_searchbol"), \
            "a nev-ellenorzes a fizetos lepcsok UTAN fut -- igy nem sporol semmit"

    def test_a_fizetos_lepcsok_kulon_jelzik_a_technikai_hibat(self):
        """ELES OK: mindket lepcso `except Exception: return None`-t hasznalt,
        tehat egy Apify-kimaradas MEGKULONBOZTETHETETLEN volt attol, hogy
        megkerestuk es nem talaltuk. Egy szamlalo, ami a kettot egybeveszi,
        csendben kiejt egy jo ceget."""
        import inspect

        for fuggveny in (profession._domain_a_searchbol,
                         profession._domain_a_mapsbol):
            forras = inspect.getsource(fuggveny)
            assert "raise TechnikaiHiba" in forras, (
                f"{fuggveny.__name__} a technikai hibat 'nincs talalat'-kent "
                f"jelenti -- ez veglegesen kiejtheti a ceget")

    def test_a_technikai_hiba_NEM_szamit_kiserletnek(self):
        """A szamlalo csak akkor nohet, ha tenylegesen KERESTUNK."""
        import ast
        import inspect

        forras = inspect.getsource(profession.resolve_pending).lstrip()
        fa = ast.parse(forras)

        # A `resolve_attempts + 1` novelesnek olyan agban kell lennie, ami
        # NEM a technikai hiba aga. A technikai ag `continue`-val zarul,
        # mielott a novelo ag egyaltalan elerheto lenne.
        technikai_ag = next(
            n for n in ast.walk(fa)
            if isinstance(n, ast.If)
            and "technikai is not None" in (
                ast.get_source_segment(forras, n.test) or ""))
        torzs = "\n".join(
            ast.get_source_segment(forras, s) or "" for s in technikai_ag.body)
        assert "resolve_attempts" not in torzs, \
            "a technikai hiba noveli a kiserlet-szamlalot"
        assert "continue" in torzs, \
            "a technikai hiba nem lep tovabb -- beleeshet a szamlalo-novelo agba"

    def test_az_ingestet_nem_tori_el_az_uj_kivetel(self):
        """A `_feloldas()` az INGEST utjan is fut, ahol nincs szamlalo. Ott a
        technikai hiba ugyanaz, mint a "nem talaltam" -- a ceg `error`-ba megy,
        es a `resolve-domains` kesobb utoleri. Ha a kivetel ott kiszivarogna,
        egyetlen Apify-zavar az EGESZ ingestet elvinne."""
        import inspect

        forras = inspect.getsource(profession._feloldas)
        assert forras.count("except TechnikaiHiba") == 2, \
            "a _feloldas nem fogja el mindket fizetos lepcso technikai hibajat"


class TestDatasetPotlas:
    """A potlas ELSO fazisa: ami meg AZ APIFY-NAL all, kifizetve."""

    def test_a_letoltes_a_ceghez_kapcsolas_ELOTT_fut(self):
        """A SORREND KOTOTT: az 1. fazis tolti fel a `sources` tablat, amibol
        a 2. dolgozik. Forditva a most letoltott adat egy teljes napot varna
        a kovetkezo lancra."""
        import inspect

        from leadgen.sources import gyujtes

        forras = inspect.getsource(gyujtes.potlas)
        assert forras.index("datasetek_behozasa") < \
            forras.index("processing_status = 'discovered'")

    def test_csak_a_be_nem_hozott_futasokat_toltjuk_le(self):
        """Az `imported_at is null` a munkalista. E nelkul minden nap minden
        korabbi datasetet ujra letoltenenk -- nem penzert, de feleslegesen,
        es a naplo hasznalhatatlanna valna."""
        import inspect

        from leadgen.sources import gyujtes

        forras = inspect.getsource(gyujtes.datasetek_behozasa)
        assert "imported_at is null" in forras

    def test_a_regi_actor_mezoterkepevel_olvassuk_a_nyerset(self):
        """A dataset ATTOL AZ ACTORTOL szarmazik, amelyik akkor futott -- nem
        feltetlenul attol, ami MOST van a `.env`-ben. Ha az aktualis actor
        mezoterkepevel olvasnank, egy actorvaltas utan minden potolt talalat
        ures mezoket kapna, es csendben `kulcs_nelkul` lenne belole."""
        import inspect

        from leadgen.sources import maps

        # A mezoterkep-valasztas a `_ceghez_kapcsol`-ba kerult: a letoltes
        # csak nyersen ment, a rekord actorat pedig a feldolgozas olvassa ki
        # az `_ingest_context`-bol.
        forras = inspect.getsource(maps._ceghez_kapcsol)
        assert 'ACTOROK.get(forras_actor' in forras, \
            "a potlas az AKTUALIS actor mezoterkepet hasznalja a regi adatra"


class TestNemFizetunkKetszer:
    """Ugyanazert a keresesert ne fizessunk ujra, ha az elozo elszallt."""

    def test_a_mar_kifizetett_kereses_is_keszne_szamit(self):
        """ELES KOLTSEG (merve 2026-09-07 az Apify-szamlan):

            08-29, 08-30, 08-31, 09-01, 09-03  ugyanaz a Debrecen-kereses
            09-05  ugyanaz @ Szeged -- HAROMSZOR egy napon
            09-06  ugyanaz @ Pecs   -- HAROMSZOR egy napon

        Mind kifizetve, nulla uj ceggel. Az ok: a `source_runs` sor a
        feldolgozas VEGEN keletkezik, tehat egy elszallt ingest utan a
        kovetkezo nap ugyanazt a keresest ujra megvette.

        Az `apify_runs` a fizetes pillanataban keletkezik -- ezert az is
        beleszamit a "mar lefutott" halmazba.
        """
        import inspect

        from leadgen.sources import gyujtes

        forras = inspect.getsource(gyujtes.mar_lefutott)
        assert "from apify_runs" in forras, \
            "egy elszallt ingest utan ujra megvesszuk ugyanazt a keresest"

    def test_a_ket_forras_uniója_a_munkalista(self):
        """A `source_runs` (sikeres feldolgozas) es az `apify_runs` (kifizetve)
        KET KULONBOZO halmaz, es mindketto kizar. Ha csak az egyiket neznenk,
        vagy ujra fizetnenk (csak source_runs), vagy a regi, apify_runs elotti
        futasokat felejtenenk el (csak apify_runs)."""
        import inspect

        from leadgen.sources import gyujtes

        forras = inspect.getsource(gyujtes.mar_lefutott)
        assert "from source_runs" in forras and "from apify_runs" in forras
        assert "kesz |=" in forras, "a ket halmaz nem egyesul"


@pytest.mark.usefixtures("ops_engine_bekapcsolva")
class TestHirdetesFrissesseg:
    """Az ops_pain lead erteke MAGA a hirdetes -- ha az nem el, az allitas
    alapja tunt el.

    Merve (2026-09-07, kozvetlenul a kampany elesitese elott): a 23 exportra
    varo leadbol 13 hirdetese mar nem elt. Elesites elott ez azt jelentette
    volna, hogy a leadek tobbsege nem letezo hirdetesre hivatkozik.
    """

    def test_a_lejaratot_a_VEGSO_URL_donti_el(self):
        """A profession.hu a lejart hirdetesrol a KATEGORIA-LISTAra iranyit at,
        es 200-at ad. A statuszkod tehat hasznalhatatlan jel:

            /allas/tavfelugyeleti-diszpecser-objekt-or-kft-...   (kert)
            /allasok/diszpecser/1,18,0,0,277                     (kapott, 200)
        """
        import inspect

        forras = inspect.getsource(profession.hirdetes_el)
        assert "_ELO_HIRDETES_UT in str(r.url)" in forras, \
            "a lejaratot nem a vegso URL utja donti el"
        assert profession._ELO_HIRDETES_UT == "/allas/"

    def test_a_halozati_hiba_NEM_lejart_hirdetes(self):
        """Harmadszor ugyanaz a lecke ebben a repoban (`TechnikaiHiba`,
        `NemTudjuk`): a "nem tudom" sosem egyenlo a "nem"-mel. Egy
        profession.hu-kimaradas nem bizonyitja, hogy a hirdetes megszunt --
        es ha `False`-nak vennenk, egy rossz perc az osszes leadet `hold`-ba
        tenne."""
        assert profession.hirdetes_el("") is None
        assert profession.hirdetes_el("https://pelda.hu/valami") is None

        import inspect
        forras = inspect.getsource(profession.hirdetes_el)
        assert "return None" in forras.split("except Exception")[1][:60], \
            "halozati hibanal nem `None`-t adunk vissza"

    def test_a_lejart_hirdetes_HOLD_es_nem_suppressed(self):
        """A ceg letezik, a fajdalma valoszinuleg megvan -- csak EZ a konkret
        hivatkozasi alapunk szunt meg. A `suppressed` veglegesen kizarna egy
        masik kampanybol is (`dead_dev`, `webshop_growth`), pedig azoknak
        semmi kozuk a hirdeteshez. (CLAUDE.md: megorzo leadmodell.)"""
        import ast
        import inspect

        # A KODOT nezzuk, ne a szoveget: a docstring epp azt magyarazza,
        # MIERT nem `suppressed` -- egy sima string-kereses azon bukna el.
        forras = inspect.getsource(profession.frissesseg_ellenorzes).lstrip()
        fa = ast.parse(forras).body[0]
        torzs = "\n".join(
            ast.get_source_segment(forras, s) or ""
            for s in fa.body
            if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)))
        assert "status = 'hold'" in torzs
        assert "suppress" not in torzs.lower(), \
            "a lejart hirdetes suppressionbe visz -- pedig az visszafordithatatlan"

    def test_az_ellenorzes_az_EXPORT_ELE_van_a_lancban(self):
        """Utana futva a mar exportalt (`queued`) lead hirdetesenek lejarata
        egy teljes napot keslekedne -- addigra a level kiment."""
        from leadgen import schedule

        nevek = [l.nev for l in schedule.lepesek()]
        assert nevek.index("check-ads") < nevek.index("export")

    def test_az_ellenorzes_nem_kotelezo_lepes(self):
        """Ha a profession.hu epp nem elerheto, az ne allitsa meg az egesz
        lancot: a `hirdetes_el()` ilyenkor "nem derult ki"-t ad, es a lead
        marad `ready`. Semmi nem romlik el."""
        from leadgen import schedule

        lepes = next(l for l in schedule.lepesek() if l.nev == "check-ads")
        assert lepes.kotelezo is False


class TestKitalalasKikapcsolva:
    """A domain-KITALALAS ki van veve a folyamatbol (2026-09-07)."""

    def test_a_kitalalas_nem_fut(self):
        """ELES OK: a talalgatas nem MEGKERESTE a ceget, hanem ELOALLITOTT
        egy domaint a nevbol. Ha az veletlenul letezett es a cegnev szavai
        szerepeltek rajta, atment a `_ceg_e_az_oldal()` ellenorzesen.

        A "Profession Services" igy kapta a `professionservices.hu`-t, es a
        kontakt vegul `ugyfelszolgalat@profession.hu` lett -- vagyis a SAJAT
        leadforrasunk ugyfelszolgalatanak kuldtunk volna hideg levelet.

        A masik ket lepcso ezt nem tudja elkovetni: azok LETEZO talalati
        listabol valasztanak, nem allitanak elo domaint.
        """
        assert profession.KITALALAS_AKTIV is False
        assert profession._domain_talalgatas("Profession Services") is None
        assert profession._domain_talalgatas("Kaptás Autószervíz Kft") is None

    def test_a_kod_MEGMARADT(self):
        """Felhasznaloi dontes: kivenni a folyamatbol, nem torolni. A merese
        (28% talalat, nulla koltseggel) ervenyes marad -- egy szigorubb
        ellenorzessel visszakapcsolhato."""
        import inspect

        forras = inspect.getsource(profession._domain_talalgatas)
        assert "jeloltek" in forras, \
            "a kitalalas logikaja torolve lett -- csak kikapcsolni kellett"
