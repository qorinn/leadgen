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
        """A scraperlink harmadik dataset itemje ugyanazt megismetli."""
        ki = serp._rangsorol([
            {"url": "https://a.hu", "position": 1, "_lap": 1},
            {"url": "https://b.hu", "position": 2, "_lap": 1},
            {"url": "https://c.hu", "position": 1, "_lap": 2},
            # AZ OSSZESITO: mindent megismetel.
            {"url": "https://a.hu", "position": 1, "_lap": 1},
            {"url": "https://b.hu", "position": 2, "_lap": 1},
            {"url": "https://c.hu", "position": 3, "_lap": 1},
        ])
        assert len(ki) == 3, f"a talalatok duplazodtak: {[r['url'] for r in ki]}"

    def test_a_rangsor_atmegy_a_lapok_kozott(self):
        """A `position` LAPONKENT ujraindul -- a 2. oldal 1. talalata a
        11. helyezett, nem az 1. Ha ezt elrontjuk, egy 2. oldali (gyenge)
        talalatot elso helyezettnek hinnenk."""
        ki = serp._rangsorol([
            {"url": "https://a.hu", "position": 1, "_lap": 1},
            {"url": "https://b.hu", "position": 1, "_lap": 2},
        ])
        rangok = {r["url"]: r["_rang"] for r in ki}
        assert rangok["https://a.hu"] == 1
        assert rangok["https://b.hu"] == 11, \
            "a 2. oldal elso talalata nem a 11. helyezettkent jelenik meg"

    def test_a_jobb_helyezes_nyer(self):
        """Ha ugyanaz az URL tobb itemben is szerepel, a valodi Google-rangsor
        a legjobb helyezes."""
        ki = serp._rangsorol([
            {"url": "https://a.hu", "position": 5, "_lap": 2},
            {"url": "https://a.hu", "position": 3, "_lap": 1},
        ])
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

    def test_szemelyre_szabas_NELKUL_nem_megy_ki_level(self):
        """⚠️ EZ A KAMPANY LEGFONTOSABB VEDELME AZ ELESITES OTA.

        Ez a forras nem bizonyitekbol indul: a fajdalom egy MASIK ceg
        hirdetesebol szarmazo feltetelezes. Az IPARAGI MONDAT az EGYETLEN
        relevancia-jel -- nelkule a level teljesen generikus hideg email.

        Merve az elesites napjan (2026-09-10): 33 `ready` leadbol 13 igy
        allt. A felhasznalo dontese, hogy azok emberi atnezesre varjanak.
        """
        assert engines.ALL_ENGINES["ops_lookalike"].personalization_kotelezo

    def test_a_szabaly_a_qualify_ban_ervenyesul(self):
        import inspect

        from leadgen import pipeline

        forras = inspect.getsource(pipeline.run_qualify)
        assert "personalization_kotelezo" in forras
        assert "'review'" in forras.split("personalization_kotelezo")[1][:600], \
            "a mondat nelkuli lead nem `review`-ba kerul"

    def test_az_enabled_NEM_a_kuldes_kapuja(self):
        """⚠️ A LEGKONNYEBB FELREERTES EBBEN A MODULBAN.

        Az engine 2026-09-08 ota `enabled=True` -- de az `enabled` CSAK az
        `engines.get()`-et nyitja meg (CLI-parancsok). A kuldest kizarolag a
        `contract.APPROVED_CAMPAIGNS` zarja.

        Ha valaki egyszer az `enabled`-et hiszi a kapunak, es a kampanyt
        "amugy is aktiv" alapon beteszi a jovahagyottak koze, akkor egy
        FELTETELEZESRE epulo levél menne ki tenykent. Ezert ellenorizzuk
        kulon a ketto FUGGETLENSEGET.
        """
        e = engines.ALL_ENGINES["ops_lookalike"]
        assert e.enabled is True
        assert "ops_lookalike" in contract.APPROVED_CAMPAIGNS, \
            "az aktiv kampany nem exportalodna"
        # A kapu HELYET rogzitjuk: a kuldest az APPROVED_CAMPAIGNS dönti el,
        # nem az `enabled`.
        import inspect

        from leadgen import export

        forras = inspect.getsource(export)
        assert "APPROVED_CAMPAIGNS" in forras, \
            "az export nem a jovahagyott kampanyokra szur"
        assert "enabled" not in forras, \
            "az export az `enabled`-et hasznalja kapukent -- az NEM az"

    def test_a_lookalike_nem_hasznalja_az_ops_pain_kampanyt(self):
        """Az ops_pain sablonjai az ALLASHIRDETESRE hivatkoznak. Ezeknek a
        cegeknek nincs hirdetesuk -- a levél ervenytelen dologra utalna."""
        assert engines.ALL_ENGINES["ops_lookalike"].campaign == "ops_lookalike"

    def test_van_sajat_sablon_es_NEM_esik_vissza_az_alapertelmezettre(self):
        """A sablon 2026-09-08-tol letezik (vazlat).

        ⚠️ MIERT KELL ERRE TESZT: a `templates.for_campaign` ismeretlen
        kampanynevre CSENDBEN az `agency_partner`-re esik vissza -- nem dob
        hibat. Egy elgepelt kulcs eseten tehat az UGYNOKSEGI, TEGEZO level
        menne ki egy KKV cegvezetonek.
        """
        import sys
        from pathlib import Path
        gyoker = Path(__file__).resolve().parent.parent / "cold-email-starter"
        sys.path.insert(0, str(gyoker))
        try:
            import templates
        finally:
            sys.path.remove(str(gyoker))

        sajat = templates.CAMPAIGNS["ops_lookalike"]
        assert sajat is not templates.CAMPAIGNS[templates.DEFAULT_CAMPAIGN]
        assert templates.for_campaign("ops_lookalike") == sajat

    def test_a_sablon_nem_allit_semmit_a_cimzettrol(self):
        """⚠️ EZ A KAMPANY LEGFONTOSABB SZABALYA, SABLON-SZINTEN.

        Errol a cegrol semmit nem tudunk: a fajdalom egy MASIK ceg
        hirdetesebol szarmazo feltetelezes. A tartalek-mondat (ami
        `personalization` nelkul megy ki) ezert csak ALTALANOS ervenyu
        allitast tartalmazhat.

        A tiltott alakok mind ugyanazt csinaljak: tenykent adnak el egy
        tippet. Ha nem talal, a hatas nem semleges, hanem negativ.
        """
        import sys
        from pathlib import Path
        gyoker = Path(__file__).resolve().parent.parent / "cold-email-starter"
        sys.path.insert(0, str(gyoker))
        try:
            import templates
        finally:
            sys.path.remove(str(gyoker))

        lead = {"company": "Teszt Kft.", "personalization": ""}
        tiltott = ("önöknél biztosan", "önöknél is kézzel", "látom, hogy önök",
                   "tudom, hogy önöknél", "az önök cégénél jelenleg",
                   "hirdetés", "álláshirdet")
        for fv in templates.CAMPAIGNS["ops_lookalike"]:
            szoveg = fv(lead)["body"].lower()
            for minta in tiltott:
                assert minta not in szoveg, (
                    f"a {fv.__name__} allitast tesz a cimzettrol ({minta!r}) -- "
                    "errol a cegrol semmit nem tudunk")

    def test_a_kampany_jovahagyva_ES_van_sajat_sablonja(self):
        """A ketto EGYUTT kell. Jovahagyott kampany sablon nelkul csendben
        az `agency_partner` TEGEZO levelere esne vissza."""
        from pathlib import Path

        assert "ops_lookalike" in contract.APPROVED_CAMPAIGNS
        src = (Path(__file__).resolve().parent.parent / "cold-email-starter"
               / "templates.py").read_text(encoding="utf-8")
        assert '"ops_lookalike"' in src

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


@pytest.mark.usefixtures("ops_engine_bekapcsolva")
class TestLancIntegracio:
    """A gyujtes a lancban van, a kuldes nem."""

    def test_a_lookalike_lepesek_a_lancban_vannak(self):
        from leadgen import schedule
        nevek = [l.nev for l in schedule.lepesek()]
        for lepes in ("ingest-lookalike", "potlas-lookalike", "lookalike-seeds"):
            assert lepes in nevek, f"hianyzik a lancbol: {lepes}"

    def test_a_magkeszites_a_score_UTAN_van(self):
        """A `score` termeli a fajdalmakat, amikbol a magok szarmaznak.
        Elotte futva mindig a tegnapi fajdalmakat latna."""
        from leadgen import schedule
        nevek = [l.nev for l in schedule.lepesek()]
        assert nevek.index("score") < nevek.index("lookalike-seeds")

    def test_a_kereses_a_magkeszites_ELOTT_van(self):
        """SZANDEKOS: a kereses a TEGNAPI magokkal dolgozik, hogy a ma
        behozott cegek meg ma atmenjenek az enrichen -- ne varjanak egy
        napot a kovetkezo lancra."""
        from leadgen import schedule
        nevek = [l.nev for l in schedule.lepesek()]
        assert nevek.index("ingest-lookalike") < nevek.index("enrich")


class TestMagok:
    """A keresokifejezesek szarmaztatasa."""

    def test_a_szoftveres_iparagot_kiszurjuk(self):
        """⚠️ EZ A TESZT PENZT OR, ES VERSENYTARSNAK KULDOTT LEVELET ELOZ MEG.

        Eles eset (2026-09-08, az elso mag-keszites): a "Melon HR Technology"
        fajdalmabol az AI a "HR szoftver fejleszto cegek" es a "toborzasi
        platform" kereseseket adta -- vagyis a SAJAT VERSENYTARSAINKAT. Az
        engine `exclude_hard`-ja ezt elkapna, de csak MIUTAN mar fizettunk a
        keresesert, a crawlert es az AI-hivasert.
        """
        from leadgen import lookalike
        for iparag in ("HR-technológia és digitális toborzási platformok",
                       "egyedi szoftverfejlesztés", "webfejlesztő stúdió",
                       "digitális ügynökség", "SaaS megoldások"):
            assert lookalike._tiltott_iparag(iparag), \
                f"atengedtuk: {iparag}"

    def test_a_valodi_celiparagokat_atengedjuk(self):
        from leadgen import lookalike
        for iparag in ("gépjárműjavítás és autószerviz",
                       "cukrászda, kávéház és vendéglátás",
                       "fogászati klinika és fogászati szolgáltatások"):
            assert not lookalike._tiltott_iparag(iparag), \
                f"tevesen kiszurtuk: {iparag}"

    def test_a_KULSO_ESZKOZT_igenylo_iparagot_kiszurjuk(self):
        """⚠️ EZ A SZABALY 2026-09-16-AN VALTOZOTT MEG (felhasznaloi dontes).

        A "mezogazdasagi gepek" es a "tavfelugyelet" KORABBAN celiparag volt,
        es ezt a tesztsor rogzitette is. A felhasznalo szo szerinti indoka a
        valtoztatasra: "itt kulso eszkozok bevonasara is szukseg lehet az
        egyszeru szoftverfejlesztesen kivul, mint peldaul nyomkovetes... Az
        ilyen dolgok amelyek kulso eszkozoket is igenyelnek nem az en ligam".

        A hatar nem a ceg merete, hanem a PROJEKT termeszete: ahol hardver
        (nyomkoveto, riaszto, RFID) is kell, ott a szoftver csak a feladat
        egy resze. Merve: a lookalike 29 megkeresett cegebol 9 buszos vagy
        fuvarozo volt.
        """
        from leadgen import lookalike
        for iparag in ("mezőgazdasági gépek gyártása és szervizelése",
                       "távfelügyeleti és biztonságtechnikai szolgáltatás",
                       "fuvarozás és szállítmányozás",
                       "autóbuszos személyszállítás"):
            assert lookalike._tiltott_iparag(iparag), \
                f"atengedtuk: {iparag}"

    def test_az_ALLAMI_intezmenyt_kiszurjuk(self):
        """Valos talalat (2026-09-15): a kampany megkereste a Budapesti
        Muszaki es Gazdasagtudomanyi Egyetemet."""
        from leadgen import lookalike
        for iparag in ("felsőoktatási intézmény",
                       "város- és településüzemeltetés"):
            assert lookalike._tiltott_iparag(iparag), f"atengedtuk: {iparag}"

    def test_az_ELUTASITAST_is_rogzitjuk(self):
        """⚠️ EZ A TESZT PENZT OR, ES A LANC SEBESSEGET.

        Eles meres (2026-09-08, az elso ket futas): az elso kor 8 fajdalmat
        utasitott el, a masodik UGYANAZT A 8-AT ujra feldolgozta -- mert
        csak a SIKERES magok hagytak nyomot. Igy minden napi lanc ujra
        kifizetne ugyanazokat az AI-hivasokat, es a lepes egyre lassabb lenne
        (merve: 20 hivas tobb mint 2 perc).

        Ugyanaz a minta, mint a `source_runs`-nal: amit egyszer eldontottunk,
        azt ne dontsuk el megegyszer penzert.
        """
        import inspect
        from leadgen import lookalike

        forras = inspect.getsource(lookalike.magok_keszitese)
        elutasito_ag = forras.split("if indok:")[1].split("continue")[0]
        assert "_elutasitas_rogzitese" in elutasito_ag, \
            "az elutasitas nem hagy nyomot -- holnap ujra kifizetjuk"

        # A munkalista-lekerdezes MINDEN mar meglevo sort zar ki, nem csak az
        # aktivakat -- kulonben a rogzitett elutasitas mit sem erne.
        munkalista = inspect.getsource(lookalike._magok_kellenek)
        assert "aktiv" not in munkalista, \
            "a munkalista csak az aktiv magokat zarja ki -- az elutasitottak " \
            "igy ujra bekerulnenek"


@pytest.mark.usefixtures("ops_engine_bekapcsolva")
class TestMinosites:
    """Az `ops_lookalike` cegek minositese es az iparagi mondat."""

    def test_a_lookalike_kap_sajat_qualify_lepest(self):
        """⚠️ A `qualify` KAMPANYRA SZUR (`where c.campaign = %s`), es az
        `--engine` alapertelmezese az `agency_partner`. Sajat lepes nelkul
        ezek a cegek OROKRE `enriched` allapotban allnanak, es senki nem
        tudna, miert nem lesz beloluk lead."""
        from leadgen import schedule

        argvk = [l.argv for l in schedule.lepesek()]
        assert ["qualify", "--engine", "ops_lookalike", "--limit", "0"] in argvk

    def test_a_minosites_az_enrich_UTAN_van(self):
        from leadgen import schedule
        nevek = [l.nev for l in schedule.lepesek()]
        assert nevek.index("enrich") < nevek.index("qualify-lookalike")

    def test_az_iparagi_mondat_a_lekerdezesbol_jon(self):
        """A mondat a `lookalike_seeds.problema`-bol jon, es a ceg -> mag
        kapcsolat a KERESOKIFEJEZESEN keresztul all ossze -- nem uj oszlopon.
        """
        import inspect
        from leadgen import pipeline

        forras = inspect.getsource(pipeline.run_qualify)
        assert "lookalike_seeds" in forras and "_ingest_context" in forras
        assert "_lookalike_problema" in forras, \
            "a mondat nem jut el az engine personalization-fuggvenyeig"

    def test_a_personalization_az_injektalt_erteket_adja(self):
        from leadgen.engines import _lookalike_personalization
        assert _lookalike_personalization(
            None, {"_lookalike_problema": "  A szervizeknel gyakran...  "}
        ) == "A szervizeknel gyakran..."

    def test_mag_nelkul_URES_mondat(self):
        """Ha nincs parositott mag, a sablon a sajat tartalek-mondatara esik
        vissza. A level gyengebb lesz, de SOSEM teves."""
        from leadgen.engines import _lookalike_personalization
        assert _lookalike_personalization(None, {}) == ""

    def test_a_szemelyre_szabas_nelkuli_READY_lead_LATSZIK(self):
        """⚠️ EZ A TESZT EGY CSENDES CSAPDAT ELOZ MEG.

        A `ready` lead szemelyre szabas nelkul is kimegy -- a sablon a sajat,
        altalanos tartalek-mondatara esik vissza. Az `ops_lookalike`-nal ez
        kulonosen szamit, mert ott az IPARAGI MONDAT az EGYETLEN
        relevancia-jel: nelkule a level teljesen generikus hideg email.

        Merve (2026-09-08): 15 `ready` leadbol 13 igy allt (kezi
        tesztkeresesbol szarmaztak, amihez nincs mag). Cimke es figyelmeztetes
        nelkul ez a kikuldesig lathatatlan maradt volna.
        """
        import inspect
        from leadgen import pipeline

        forras = inspect.getsource(pipeline.run_qualify)
        assert 'if mondat.strip():' in forras, \
            "a ready-ag nem nezi, van-e egyaltalan szemelyre szabas"
        assert "personalization_missing" in forras.split("if mondat.strip():")[1]

    def test_a_portalok_es_cikkek_kizarva(self):
        """A Google talalati lista nem csak cegeket ad. Az olcso eloszures a
        tiltolistat fogja meg, de egy hircikk a sajat domainjen atmegy rajta.
        """
        from leadgen import engines
        q = engines.ALL_ENGINES["ops_lookalike"].qualifier
        for minta in ("cegkereso", "aprohirdetes", "mediaajanlat",
                      "szerkesztoseg"):
            assert minta in q.exclude_hard, f"nincs kizarva: {minta}"

    def test_a_kizaras_NEM_versenytars(self):
        """A portal/cikk nem versenytars: `scored` allapotba kerul (polcra),
        nem suppressionbe -- onnan visszahozhato."""
        from leadgen import engines
        assert engines.ALL_ENGINES["ops_lookalike"].qualifier \
            .exclude_means_competitor is False


class TestLimitErtek:
    """⚠️ EZ A TESZT EGY ELES LANCBUKAST OROZ (2026-09-09).

    A payload `str(min(maradek, 20))`-at kuldott, ahol a `maradek` a meg
    hatralevo keret -- tetszoleges szam. Az actor viszont csak fix ertekeket
    fogad el, es HTTP 400-zal elutasit mindent mast.

    A hiba a KEZI TESZTEN NEM JOTT ELO: ott a keret veletlenul pont a
    megengedett ertekekre esett (40, majd 20). Csak az elso eles lancfutason
    bukott ki, a harmadik keresesnel.
    """

    def test_minden_keret_ertekre_ENGEDETT_limitet_adunk(self):
        from leadgen.sources.serp import _ENGEDETT_LIMIT, _limit_ertek
        engedett = {str(e) for e in _ENGEDETT_LIMIT} | {"all"}
        for maradek in range(0, 121):
            assert _limit_ertek(maradek) in engedett, \
                f"maradek={maradek} -> {_limit_ertek(maradek)!r} (nem engedett)"

    def test_a_keretbe_belefero_LEGNAGYOBBAT_kerjuk(self):
        from leadgen.sources.serp import _limit_ertek
        assert _limit_ertek(40) == "40"
        assert _limit_ertek(39) == "30"
        assert _limit_ertek(20) == "20"
        assert _limit_ertek(19) == "10"

    def test_a_keret_alja_alatt_is_ervenyes_erteket_adunk(self):
        """A keret tullepese legfeljebb nehany talalat -- egy HTTP 400 viszont
        az EGESZ lanclepest elviszi."""
        from leadgen.sources.serp import _limit_ertek
        assert _limit_ertek(0) == "10"
        assert _limit_ertek(3) == "10"

    def test_a_payload_is_engedett_erteket_ad(self):
        """A `_limit_ertek` onmagaban keves: a payload tenylegesen hasznalja is."""
        from leadgen import engines
        from leadgen.sources import serp
        from leadgen.sources.gyujtes import Lekerdezes

        engedett = {str(e) for e in serp._ENGEDETT_LIMIT} | {"all"}
        sl = serp.SERP_ACTOROK["scraperlink/google-search-results-serp-scraper"]
        for darab in (40, 37, 19, 13, 3, 0):
            assert sl.payload(["teszt"], darab)["limit"] in engedett


@pytest.mark.usefixtures("ops_engine_bekapcsolva")
class TestNyitomondat:
    """A nyitomondat SZO SZERINT a level elso bekezdese lesz."""

    @pytest.mark.parametrize("mondat", [
        "Több autószerviznél láttam már, hogy a munkafelvétel több csatornán zajlik.",
        "Több fuvarozó cégnél láttam már, hogy a sofőrök elérése nehézkes.",
    ])
    def test_a_kert_szerkezetet_elfogadjuk(self, mondat):
        from leadgen import lookalike
        assert lookalike._ervenyes_mondat(mondat)

    @pytest.mark.parametrize("mondat", [
        # ⚠️ ALLITAS A CIMZETTROL -- pontosan az, amit ez a kampany nem tehet
        # meg, mert semmit nem tud rola.
        "Önöknél gyakran táblázatban megy a koordináció.",
        "Az Ön cégénél a munkalapok kezelése kézi.",
        "A cégüknél több rendszerben zajlik az adminisztráció.",
        # Rossz szerkezet
        "A fuvarozó cégeknél gyakran táblázatban megy a koordináció.",
        "Több autószerviz. Nincs benne a kotelezo fordulat.",
        "",
    ])
    def test_a_rossz_szerkezetet_elvetjuk(self, mondat):
        from leadgen import lookalike
        assert not lookalike._ervenyes_mondat(mondat)

    def test_a_mondat_frissites_NEM_nyul_a_keresesekhez(self):
        """⚠️ EZ A TESZT PENZT OR. A `source_runs` dedup a KIFEJEZES
        SZOVEGERE kulcsol -- egy elmozdult kifejezes uj keresesnek latszana,
        es ujra kifizetnenk gyakorlatilag ugyanazokat a cegeket. Ezert van
        kulon fuggveny a mondatra, es nem a teljes mag ujraszamolasa."""
        import inspect

        from leadgen import lookalike

        forras = inspect.getsource(lookalike.mondatok_frissitese)
        # A fuggveny EGYETLEN irasa a `problema` mezot allitja.
        irasok = [sor for sor in forras.splitlines()
                  if "db.execute" in sor or "update lookalike_seeds" in sor]
        assert any("update lookalike_seeds set problema" in sor for sor in irasok)
        assert not any("keresesek" in sor for sor in irasok), \
            "a mondat-frissites a keresokifejezeseket is atirja"

    def test_a_lancban_a_magkeszites_UTAN_van(self):
        from leadgen import schedule

        nevek = [l.nev for l in schedule.lepesek()]
        assert nevek.index("lookalike-seeds") < nevek.index("lookalike-mondatok")


@pytest.mark.usefixtures("ops_engine_bekapcsolva")
class TestAznapiKor:
    """A mai fajdalombol MEG MA legyen lead (felhasznaloi keres, 2026-09-11)."""

    def test_a_masodik_kereses_a_MAGKESZITES_UTAN_van(self):
        """A lanc eleje meg a TEGNAPI magokkal keres. A `score` viszont MA
        talal uj fajdalmakat, a `lookalike-seeds` MA csinal beloluk
        kereseseket -- azok kereses nelkul egy napot varnanak."""
        from leadgen import schedule

        nevek = [l.nev for l in schedule.lepesek()]
        assert nevek.index("lookalike-seeds") < nevek.index("ingest-lookalike-2")

    def test_a_masodik_kor_ENRICHELI_is_a_mai_cegeket(self):
        """⚠️ AZ ELSO `enrich` AKKOR FUTOTT, AMIKOR EZEK A CEGEK MEG NEM
        LETEZTEK. Nelkule a mai talalatok `new` allapotban allnanak masnapig
        -- pont az a feltorlodas, ami ellen ez keszult."""
        from leadgen import schedule

        nevek = [l.nev for l in schedule.lepesek()]
        assert nevek.index("ingest-lookalike-2") < nevek.index("enrich-2")
        assert nevek.index("enrich-2") < nevek.index("qualify-lookalike-2")
        assert nevek.index("qualify-lookalike-2") < nevek.index("export")

    def test_a_lanc_NEM_adagol_tobbe(self):
        """A napi adagolas (`--max-results 40`, `--limit 50`) feltorlodast
        okozott: ami aznap bejott, az napokig varhatott. Az enrich es a
        minosites INGYENES (nincs bennuk AI-hivas), a kereses pedig
        ~$0.001 -- nincs ok adagolni."""
        from leadgen import schedule

        argvk = {l.nev: l.argv for l in schedule.lepesek()}
        for nev in ("enrich", "enrich-2"):
            assert "0" == argvk[nev][argvk[nev].index("--limit") + 1], \
                f"a(z) {nev} lepes meg mindig adagol"
        for nev in ("ingest-lookalike", "ingest-lookalike-2"):
            argv = argvk[nev]
            assert "0" == argv[argv.index("--max-results") + 1], \
                f"a(z) {nev} lepes meg mindig adagol"

    def test_a_nulla_limit_MINDET_jelenti_nem_semmit(self):
        """⚠️ A `limit 0` SQL-ben nulla sort adna vissza. A fuggvenyeknek
        ki kell hagyniuk a LIMIT zaradekot, nem nullat atadni."""
        import inspect

        from leadgen import pipeline

        for fv in (pipeline.run_enrich, pipeline.run_qualify):
            forras = inspect.getsource(fv)
            assert '"limit %s" if limit else ""' in forras, \
                f"a(z) {fv.__name__} `limit=0` eseten NULLA sort dolgozna fel"


class TestKeresesRotacio:
    def test_a_napi_limit_a_mar_lefutottak_kiszurese_UTAN_vag(self, monkeypatch):
        """Ha elobb vagjuk le a lista elejet, a napi lanc orokre ugyanazokat
        a friss kereseket latja, es sosem jut el a kovetkezokig."""
        from leadgen.sources import gyujtes, serp

        monkeypatch.setattr(gyujtes, "mar_lefutott",
                            lambda *a, **k: {("elso", ""), ("masodik", "")})
        kapott = {}

        def futtat(forras, engine, lekerdezesek, max_results, stats, **kwargs):
            kapott["terms"] = [l.term for l in lekerdezesek]

        monkeypatch.setattr(gyujtes, "futtat", futtat)
        serp.ingest(
            engines.ALL_ENGINES["web_audit"],
            keresesek=("elso", "masodik", "harmadik", "negyedik", "otodik"),
            max_searches=2,
            verbose=False,
        )

        assert kapott["terms"] == ["harmadik", "negyedik"]

    def test_a_napi_lanc_a_kuldesi_kerethez_igazitja_a_scrapet(self, monkeypatch):
        from leadgen import schedule

        # 170 leveles napi limithez 15% tartalekkal 196 feldolgozhato leadet
        # celzunk. A forrasok csak felső korlatot kapnak, igy a dedup miatt
        # ures napon nem koltunk tobbet.
        monkeypatch.setattr(schedule.config, "daily_lead_target", lambda: 196)
        argvk = {l.nev: l.argv for l in schedule.lepesek()}
        assert argvk["ingest"][-1] == "196"
        assert argvk["ingest-ops-pain"][-1] == "98"
        assert argvk["ingest-webaudit"][-1] == "40"
        assert argvk["resolve-domains"][-1] == "98"


class TestHibasValasz:
    """⚠️ AZ ACTOR A HIBAT IS "SIKERES" FUTASKENT ADJA VISSZA.

    ELES ESET (2026-09-11): az actor ingyenes kerete (100 kereses) elfogyott,
    es ettol kezdve MINDEN futas `SUCCEEDED` statusszal ert veget -- a
    dataset viszont hibauzenetet tartalmazott, nem talalatokat.

    A kod ezt "nulla talalat"-kent ertelmezte, tehat a kereses SIKERESKENT
    konyvelodott (`source_runs`) -- 20 keresokifejezes igy veszett volna el
    veglegesen --, es kozben minden ures futasert FIZETTUNK.

    A "nem tudom" SOHA nem lehet egyenlo a "nincs"-csel.
    """

    @pytest.mark.parametrize("nev", sorted(__import__(
        "leadgen.sources.serp", fromlist=["x"]).SERP_ACTOROK))
    def test_MINDEN_actor_szetosztoja_dob_a_hibara(self, nev):
        """⚠️ ACTORONKENT ELLENORIZVE. Egy uj actor felvetelekor konnyu
        elfelejteni a hiba-agat -- es akkor a kvota elfogyasa megint
        "nulla talalat"-nak latszana."""
        from leadgen.sources import apify, serp

        with pytest.raises(apify.ApifyError):
            serp.SERP_ACTOROK[nev].szetoszt(
                [{"error": "Free tier limit reached (100 searches)."}])

    def test_a_hiba_akkor_is_szamit_ha_masik_item_jo(self):
        """Reszleges hiba eseten sem konyvelhetjuk sikeresnek a kereset."""
        from leadgen.sources import apify, serp

        with pytest.raises(apify.ApifyError):
            serp.SERP_ACTOROK["apify/google-search-scraper"].szetoszt([
                {"searchQuery": {"term": "a"},
                 "organicResults": [{"position": 1, "url": "https://a.hu"}]},
                {"error": "quota"},
            ])

    def test_a_normal_valasz_valtozatlanul_megy(self):
        from leadgen.sources import serp

        ki = serp.SERP_ACTOROK["apify/google-search-scraper"].szetoszt(
            [{"searchQuery": {"term": "a"},
              "organicResults": [{"position": 1, "url": "https://a.hu"}]}])
        assert list(ki) == ["a"] and len(ki["a"]) == 1


class TestKotegeltFutas:
    """⚠️ AZ ACTOR TOBB KERESEST FOGAD EGY HIVASBAN.

    "Enter one full search query per line. Each line will be treated as a
    separate search." -- az actor bemeneti leirasa. A kod 2026-09-11-ig
    keresesenkent KULON futast inditott, ami minden keresesnel ujra
    megfizette az INDITASI idot (merve: 6-18 masodperc). 88 keresesnel ez
    ~25 perc pluszt jelentett.
    """

    def test_a_serp_kotegelt(self):
        from leadgen import engines
        from leadgen.sources import serp

        f = serp._forras(engines.ALL_ENGINES["ops_lookalike"])
        assert f.kotegelt is True
        assert f.payload_koteg is not None and f.szetoszt is not None

    def test_a_payload_SORONKENT_egy_keresest_ad(self):
        from leadgen import engines
        from leadgen.sources import serp
        from leadgen.sources.gyujtes import Lekerdezes

        f = serp._forras(engines.ALL_ENGINES["ops_lookalike"])
        p = f.payload_koteg([Lekerdezes("elso kereses", ""),
                             Lekerdezes("masodik kereses", "")], 0)
        # A mezo neve actoronkent mas (`queries` / `keyword`), a TARTALMA nem.
        ertek = p.get("queries") or p.get("keyword")
        assert ertek == "elso kereses\nmasodik kereses"

    def test_a_valasz_KERESESENKENT_oszlik_szet(self):
        """⚠️ A `source_runs` konyveles LEKERDEZES-szintu. Ha nem tudnank,
        melyik talalat melyik kereseshez tartozik, egy megszakadt koteg utan
        nem lehetne megmondani, mely keresesek futottak le tenylegesen."""
        from leadgen.sources import serp

        csoportok = serp.SERP_ACTOROK[
            "scraperlink/google-search-results-serp-scraper"].szetoszt([
                {"search_term": "A", "page_number": 1,
                 "results": [{"position": 1, "url": "https://a1.hu"}]},
                {"search_term": "B", "page_number": 1,
                 "results": [{"position": 1, "url": "https://b1.hu"}]},
                {"search_term": "A", "page_number": 2,
                 "results": [{"position": 1, "url": "https://a2.hu"}]},
            ])
        assert set(csoportok) == {"A", "B"}
        assert [r["url"] for r in csoportok["A"]] == ["https://a1.hu", "https://a2.hu"]
        assert len(csoportok["B"]) == 1

    def test_a_KOTEGBEN_erkezo_hiba_az_EGESZET_megallitja(self):
        """Ha az actor kvotaja elfogyott, MINDEN item hibauzenetet tartalmaz.
        Ilyenkor egyetlen kereses sem konyvelheto le sikeresnek."""
        from leadgen.sources import apify, serp

        with pytest.raises(apify.ApifyError):
            serp.SERP_ACTOROK[
                "scraperlink/google-search-results-serp-scraper"].szetoszt([
                    {"search_term": "A", "page_number": 1,
                     "results": [{"position": 1, "url": "https://a.hu"}]},
                    {"error": "Free tier limit reached (100 searches)."},
                ])

    def test_a_valasz_NELKULI_kereses_NEM_konyvelodik_le(self):
        """⚠️ "A nem tudom soha nem egyenlo a nincs-csel." Ha egy keresesre
        nem jott valasz, a `source_runs` sor hianya miatt legkozelebb ujra
        lefut -- nem vesz el veglegesen."""
        import inspect

        from leadgen.sources import gyujtes

        forras = inspect.getsource(gyujtes._futtat_kotegelve)
        ag = forras.split("if sajat is None:")[1].split("stats[")[0]
        assert "continue" in ag, \
            "a valasz nelkuli kereses is lekonyvelodik -- veglegesen elveszne"

    def test_a_koteg_NEM_zar_ki_egyetlen_keresest_sem(self):
        """⚠️ EZ A TESZT EGY MERT HIBAT OROZ (2026-09-11).

        A koteg SOK keresest tartalmaz, de EGY `apify_runs` sort hoz letre.
        Az elso valtozat az ELSO kereses nevet irta be -- es a
        `mar_lefutott` azt az egy kifejezest "mar kifizetett"-kent zarta ki.

        Merve: az elso kotegelt probafutas utan 88 helyett 87 kereses maradt
        varakozo allapotban, pedig EGYIK sem futott le sikeresen. Pont az a
        kereses veszett volna el, ami elsokent allt a sorban.
        """
        import inspect

        from leadgen.sources import gyujtes

        forras = inspect.getsource(gyujtes._futtat_kotegelve)
        assert "_apify_run_konyvelo(forras, engine, None, futas_nyom)" in forras, \
            "a koteg egy konkret kereses nevet jegyzi fel -- az kiesne a sorbol"
