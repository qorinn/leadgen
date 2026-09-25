"""A weboldal-audit (`leadgen/webaudit.py`) tesztjei.

MIERT ER TESZTET (CLAUDE.md: "csak a nema hibakra irunk tesztet"):

Ez a modul HIANYT allit -- "nem talaltam ajanlatkero urlapot", "hianyzik a
mobil nezet" --, es a hiany allitasa a legkonnyebben elrontheto dolog az
egesz rendszerben. Ha egy detektor tul erzekeny, a level olyat mond a
cimzettnek a SAJAT oldalarol, ami nem igaz -- es ezt o azonnal latja.
Semmi nem dob hibat: a level kimegy, csak nevetsegesse tesz minket.

A masodik nema hiba: a besorolas harom kampany kozott oszt. Ha a kozos
`qualify` futna rajuk, minden ceg `ready` lenne a PLACEHOLDER kampannyal es
ures nyitomondattal -- kivetel nelkul, csendben.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from selectolax.parser import HTMLParser

from leadgen import config, engines, webaudit

REPO = Path(__file__).resolve().parent.parent

# Egy "eleg hosszu" oldalszoveg: e nelkul a modul NEM ertekel (cookie-fal).
TOLTELEK = "Szolgáltatásaink és bemutatkozás. " * 30


def _oldal(torzs: str, fej: str = "", cim: str = "Teszt Kft. — autószerviz") -> str:
    return (f"<html><head><title>{cim}</title>{fej}</head>"
            f"<body>{torzs}<p>{TOLTELEK}</p></body></html>")


def _cache(tmp_path, monkeypatch, domain: str, oldalak: dict[str, str]) -> None:
    """A letoltott HTML-ek kirakasa a cache-be, ahogy az `enrich` tenne."""
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    d = tmp_path / domain
    d.mkdir(parents=True, exist_ok=True)
    for kulcs, html in oldalak.items():
        (d / f"{kulcs}.html").write_text(html, encoding="utf-8")


VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">'

# Egy teljesen rendben levo crawl-kivonat (`sources.raw_signal`).
JO_CRAWL = {
    "title": "Teszt Kft. — autószerviz Debrecen, gumiszerelés és klíma",
    "meta_description": "Autószerviz Debrecenben: gumiszerelés, klímatöltés, "
                        "műszaki vizsga felkészítés, karosszéria javítás.",
    "nav_text": "Kezdőlap Szolgáltatások Árak Kapcsolat",
    "tech": {"has_viewport": True},
    "pages_found": ["https://teszt.hu", "https://teszt.hu/kapcsolat"],
}


# ═══════════════════════════════════════════════════════════════════════════
#  1. URLAP-FELISMERES -- itt a hamis pozitiv KIMEGY EGY LEVELBEN
# ═══════════════════════════════════════════════════════════════════════════

class TestUrlap:
    def test_a_kereso_urlap_nem_uzleti_funkcio(self):
        """Majdnem minden oldalon van kereso. Ha az urlapnak szamitana, a
        "nem talaltam urlapot" allitas SOSEM szuletne meg -- vagyis a
        `web_funkciok` kampany csendben ures maradna."""
        tree = HTMLParser('<form><input type="search" name="s">'
                          '<input type="submit"></form>')
        assert webaudit._valodi_urlap(tree) is False

    def test_a_hirlevel_feliratkozo_nem_ajanlatkero(self):
        """Egyetlen email-mezo nem ajanlatkero urlap -- a levelben nem
        hivatkozhatnank ra ugy, mintha az lenne."""
        tree = HTMLParser('<form><input type="email" name="email">'
                          '<button>Feliratkozom</button></form>')
        assert webaudit._valodi_urlap(tree) is False

    def test_a_valodi_kapcsolatfelvetel_urlap_szamit(self):
        tree = HTMLParser('<form><input name="nev"><input name="email">'
                          '<textarea name="uzenet"></textarea></form>')
        assert webaudit._valodi_urlap(tree) is True

    def test_a_rejtett_mezok_nem_szamitanak(self):
        """Egy csak rejtett mezoket tartalmazo urlap (pl. nyelvvalto,
        kosar-post) nem kitoltheto -- nem ezen keres meg valaki."""
        tree = HTMLParser('<form><input type="hidden" name="lang">'
                          '<input type="hidden" name="token">'
                          '<input type="submit"></form>')
        assert webaudit._valodi_urlap(tree) is False

    def test_az_ajanlatkero_link_kapcsolatfelveteli_ut(self):
        tree = HTMLParser('<a href="/ajanlatkeres">Ajánlatkérés</a>')
        assert webaudit._ajanlatkero_ut(tree) is True

    def test_a_javascriptes_modal_gomb_kapcsolatfelveteli_ut(self):
        tree = HTMLParser(
            '<button data-bs-target="#arajanlatModal">Kérek ajánlatot</button>'
        )
        assert webaudit._ajanlatkero_ut(tree) is True

    def test_a_puszta_szoveg_nem_kattinthato_ajanlatkero_ut(self):
        tree = HTMLParser('<p>Árajánlatkérés telefonon lehetséges.</p>')
        assert webaudit._ajanlatkero_ut(tree) is False

    def test_a_javascript_miatt_a_hiany_nem_bizonyithato(self):
        tree = HTMLParser('<main id="app"></main><script src="/app.js"></script>')
        assert webaudit._dinamikus_urlap_lehet(tree) is True

    def test_a_json_ld_nem_vegrefhajthato_javascript(self):
        tree = HTMLParser(
            '<script type="application/ld+json">{"@type":"LocalBusiness"}</script>'
        )
        assert webaudit._dinamikus_urlap_lehet(tree) is False

    def test_a_cta_az_auditban_is_tiltja_a_nincs_urlap_allitast(
            self, tmp_path, monkeypatch):
        torzs = ('<h1>Klímaszerelés</h1>'
                 '<a href="/ajanlatkeres">Ajánlatkérés</a>'
                 + '<p>Megbízható helyi szolgáltatás és részletes tájékoztatás. </p>' * 12)
        _cache(tmp_path, monkeypatch, "teszt.hu", {
            "index": _oldal(torzs, fej=VIEWPORT),
            "kapcsolat": _oldal(torzs, fej=VIEWPORT, cim="Kapcsolat"),
        })
        a = webaudit.audit_ceg("teszt.hu", JO_CRAWL, 3,
                               "klímaszerelés Debrecen")
        assert "nincs_urlap" not in [j.kulcs for j in a.funkciok]
        assert "nincs_ajanlatkero" not in [j.kulcs for j in a.funkciok]

    def test_a_js_es_iframe_az_auditban_is_tiltja_a_hianyallitast(
            self, tmp_path, monkeypatch):
        torzs = ('<h1>Klímaszerelés</h1><script src="/app.js"></script>'
                 + '<p>Megbízható helyi szolgáltatás és részletes tájékoztatás. </p>' * 12)
        _cache(tmp_path, monkeypatch, "teszt.hu", {
            "index": _oldal(torzs, fej=VIEWPORT),
            "kapcsolat": _oldal(torzs + '<iframe src="/kapcsolat-widget"></iframe>',
                                 fej=VIEWPORT, cim="Kapcsolat"),
        })
        a = webaudit.audit_ceg("teszt.hu", JO_CRAWL, 3,
                               "klímaszerelés Debrecen")
        kulcsok = [j.kulcs for j in a.funkciok]
        assert "nincs_urlap" not in kulcsok
        assert "nincs_ajanlatkero" not in kulcsok


# ═══════════════════════════════════════════════════════════════════════════
#  2. ELAVULTSAG -- a kulcsszo onmagaban keves (8.2/8.3 ismetlodo lecke)
# ═══════════════════════════════════════════════════════════════════════════

class TestElavultsag:
    def _jelek(self, html, crawl=None, https=True):
        tree = HTMLParser(html)
        return {j.kulcs for j in webaudit.modern_jelek(
            tree, html, crawl or JO_CRAWL, https)}

    def test_a_mai_wordpress_nem_elavult(self):
        """⚠️ A PUSZTA "WordPress" A VILAG LEGELTERJEDTEBB RENDSZERE. Ha az
        elavultsagnak szamitana, a magyar KKV-oldalak tobbsegere kimenne egy
        "regi rendszer" allitas -- tevesen."""
        crawl = dict(JO_CRAWL, tech={"has_viewport": True,
                                     "generator": "WordPress 6.4.2"})
        assert "regi_rendszer" not in self._jelek(_oldal(""), crawl)

    def test_a_regi_joomla_elavult(self):
        crawl = dict(JO_CRAWL, tech={"has_viewport": True,
                                     "generator": "Joomla! 1.5 - Open Source"})
        assert "regi_rendszer" in self._jelek(_oldal(""), crawl)

    def test_a_kikommentelt_legacy_elem_nem_talalat(self):
        """⚠️ PARSZOLUNK, NEM REGEXELUNK -- ugyanaz a lecke, mint a 8.3-ban
        (ndmarketing.hu kikommentelt stylesheetje). Ezt ne ird vissza
        regexre."""
        assert "legacy_markup" not in self._jelek(
            _oldal("<!-- <center>régi kód</center> -->"))

    def test_a_valodi_legacy_elem_talalat(self):
        assert "legacy_markup" in self._jelek(_oldal("<center>Üdvözöljük!</center>"))

    def test_egy_regi_ELEM_ONMAGABAN_NEM_nyit_szoget(self):
        """⚠️ EZ A TESZT EGY LEBECSULO MONDATOT ELOZ MEG -- MERVE 2026-09-15.

        A 67 `legacy_markup` jelu kesz leadbol 58-nak VOLT mukodo mobil
        nezete, nyolcnal pedig egyetlen darab `<font>` volt az egesz
        bizonyitek. A level megis azt allitotta roluk, hogy "a kodja meg a
        2000-es evek elejenek megoldasait hasznalja" -- ez a cimzett altal
        azonnal ellenorizheto lebecsules a sajat, gyakran szep oldalarol.
        """
        jelek = webaudit.modern_jelek(
            HTMLParser(_oldal("<font size='2'>ár</font>", fej=VIEWPORT)),
            _oldal("<font size='2'>ár</font>", fej=VIEWPORT), JO_CRAWL, True)
        legacy = [j for j in jelek if j.kulcs == "legacy_markup"]
        assert legacy and legacy[0].eros is False
        assert not any(j.eros for j in jelek), \
            "egyetlen regi elem szoget nyitott"

    def test_a_kiabalo_elem_viszont_eleg(self):
        """A `<marquee>` / `<blink>` / `<frameset>` sosem marad bent
        veletlenul -- ezek onmagukban is allitasra alkalmasak."""
        html = _oldal("<marquee>Akció!</marquee>", fej=VIEWPORT)
        jelek = webaudit.modern_jelek(HTMLParser(html), html, JO_CRAWL, True)
        eros = [j for j in jelek if j.eros]
        assert [j.kulcs for j in eros] == ["elavult_elem"]

    def test_a_szoveg_nem_minositi_az_oldalt(self):
        """A sablon 4. szabalya: a TENYT mondjuk ki, a kovetkeztetest a
        cimzettre bizzuk. Ezek a szavak ertekitéletet hordoznak."""
        tiltott = ("2000-es évek", "elavult oldal", "régimódi", "csúnya",
                   "ronda", "idejétmúlt")
        for kulcs, (_, _, mondat) in webaudit._FUNKCIO_JELEK.items():
            for szo in tiltott:
                assert szo not in mondat, f"{kulcs}: {szo}"
        html = _oldal("<center>x</center><marquee>y</marquee>")
        for j in webaudit.modern_jelek(HTMLParser(html), html, JO_CRAWL, True):
            for szo in tiltott:
                assert szo not in j.mondat, f"{j.kulcs}: {szo}"

    def test_az_egyszeru_tablazat_nem_elrendezes(self):
        """Egy arlista vagy nyitvatartas TABLAZAT -- teljesen rendben van.
        Csak az egymasba agyazott tablazat jelent elrendezest."""
        assert "tablazatos_elrendezes" not in self._jelek(
            _oldal("<table><tr><td>Hétfő</td><td>8-16</td></tr></table>"))

    def test_az_egymasba_agyazott_tablazat_elrendezes(self):
        assert "tablazatos_elrendezes" in self._jelek(
            _oldal("<table><tr><td><table><tr><td>menü</td></tr></table>"
                   "</td></tr></table>"))

    def test_a_hianyzo_viewport_eros_jel(self):
        crawl = dict(JO_CRAWL, tech={"has_viewport": False})
        jelek = webaudit.modern_jelek(HTMLParser(_oldal("")), _oldal(""), crawl, True)
        eros = [j for j in jelek if j.kulcs == "nincs_mobil_nezet"]
        assert eros and eros[0].eros is True

    def test_a_mobilbarat_oldal_nem_kap_ilyen_jelet(self):
        assert "nincs_mobil_nezet" not in self._jelek(_oldal("", fej=VIEWPORT))


# ═══════════════════════════════════════════════════════════════════════════
#  3. A HIANY-ALLITAS HAROM KAPUJA
# ═══════════════════════════════════════════════════════════════════════════

class TestHianyKapuk:
    def test_a_cookie_fal_nem_ertekelheto(self, tmp_path, monkeypatch):
        """⚠️ EZ A TESZT HAMIS LEVELET ELOZ MEG. Egy cookie-fal vagy egy
        Cloudflare-ellenorzo lap mogul MINDEN hianyzik: nincs h1, nincs
        urlap, nincs leiras. Ilyenkor nem az oldal rossz -- mi nem lattuk."""
        _cache(tmp_path, monkeypatch, "teszt.hu",
               {"index": "<html><body><p>Sütik elfogadása</p></body></html>"})
        a = webaudit.audit_ceg("teszt.hu", JO_CRAWL, 14, "autószerviz Debrecen")
        assert a.ertekelheto is False
        assert webaudit.szog(a) == "", "cookie-falra is kampanyt valasztottunk"

    def test_letoltott_oldal_nelkul_nincs_szog(self, tmp_path, monkeypatch):
        monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
        a = webaudit.audit_ceg("nincs-ilyen.hu", JO_CRAWL, 14, "x")
        assert a.oldalak == 0 and webaudit.szog(a) == ""

    def test_egyetlen_oldalbol_nem_allitunk_hianyt(self, tmp_path, monkeypatch):
        """A `funkciok` szoghoz legalabb ket letoltott oldal kell: az urlap
        lehet egy aloldalon, amit nem jartunk be."""
        _cache(tmp_path, monkeypatch, "teszt.hu", {"index": _oldal("", fej=VIEWPORT)})
        a = webaudit.audit_ceg("teszt.hu", JO_CRAWL, 5, "autószerviz Debrecen")
        assert a.ertekelheto is True
        assert webaudit.szog(a) == ""

    def test_a_hiany_mondatai_mind_nem_talaltam_alakuak(self):
        """⚠️ "NEM TALALTAM", SOHA NEM "NINCS". Ha a cimzett tudja, hogy van
        neki urlapja, a "nem talaltam" meg mindig igaz mondat marad."""
        jelek = webaudit.funkcio_jelek("", van_urlap=False)
        assert jelek
        for j in jelek:
            assert j.mondat.startswith("nem találtam"), \
                f"{j.kulcs}: hiany-allitas 'nincs' alakban: {j.mondat!r}"


# ═══════════════════════════════════════════════════════════════════════════
#  4. A SZOG KIVALASZTASA
# ═══════════════════════════════════════════════════════════════════════════

class TestSzog:
    def test_az_elso_oldalas_cegre_nincs_seo_szog(self, tmp_path, monkeypatch):
        """⚠️ EZ A TESZT EGY ELLENORIZHETOEN HAMIS ALLITAST ELOZ MEG. Aki az
        elso talalati oldalon van, arrol nem mondhatjuk, hogy nem latszik a
        keresoben -- o maga latja a legjobban, hogy de igen."""
        _cache(tmp_path, monkeypatch, "teszt.hu",
               {"index": _oldal('<h1>Autószerviz</h1><form><input name="nev">'
                                '<input name="email"><textarea></textarea></form>'
                                '<a href="/arajanlat">Ajánlatkérés</a>'
                                '<a href="/kalkulator">Kalkulátor</a>'
                                '<a href="/idopontfoglalas">Időpontfoglalás</a>',
                                fej=VIEWPORT + '<script type="application/ld+json">{}</script>'
                                    + '<meta property="og:title" content="x">'),
                "kapcsolat": _oldal("<h1>Kapcsolat</h1>", fej=VIEWPORT,
                                    cim="Kapcsolat — Teszt Kft.")})
        a = webaudit.audit_ceg("teszt.hu", JO_CRAWL, 4, "autószerviz Debrecen")
        assert webaudit.szog(a) == ""

    def test_a_masodik_oldalas_cegre_seo_szog_jar(self, tmp_path, monkeypatch):
        _cache(tmp_path, monkeypatch, "teszt.hu",
               {"index": _oldal('<h1>Autószerviz</h1><form><input name="nev">'
                                '<input name="email"><textarea></textarea></form>'
                                '<a href="/arajanlat">Ajánlatkérés</a>'
                                '<a href="/kalkulator">Kalkulátor</a>'
                                '<a href="/idopontfoglalas">Időpontfoglalás</a>',
                                fej=VIEWPORT),
                "kapcsolat": _oldal("<h1>Kapcsolat</h1>", fej=VIEWPORT,
                                    cim="Kapcsolat — Teszt Kft.")})
        a = webaudit.audit_ceg("teszt.hu", JO_CRAWL, 14, "autószerviz Debrecen")
        assert webaudit.szog(a) == "seo"
        assert "második találati oldalon" in webaudit.personalization(a, "seo")

    def test_az_elavultsag_megelozi_a_seo_t(self, tmp_path, monkeypatch):
        """⚠️ ROGZITETT SORREND, NEM PONTVERSENY. Egy 2009-es oldalnal a
        SEO-tanacs ertelmetlen: nincs mire epiteni."""
        crawl = dict(JO_CRAWL, tech={"has_viewport": False})
        _cache(tmp_path, monkeypatch, "teszt.hu",
               {"index": _oldal("<h1>Autószerviz</h1>"),
                "kapcsolat": _oldal("<h1>Kapcsolat</h1>", cim="Kapcsolat")})
        a = webaudit.audit_ceg("teszt.hu", crawl, 14, "autószerviz Debrecen")
        assert a.rang > 10 and a.seo          # a SEO-jelek is megvannak
        assert webaudit.szog(a) == "modern"   # de nem az nyer

    def test_a_talalati_oldal_szamitasa(self):
        assert webaudit._talalati_oldal(1) == 1
        assert webaudit._talalati_oldal(10) == 1
        assert webaudit._talalati_oldal(11) == 2
        assert webaudit._talalati_oldal(21) == 3

    def test_a_nyitomondat_tartalmazza_az_ellenorzott_domaint(self):
        a = webaudit.Audit(domain="teszt.hu", rang=11,
                           term="autószerviz Debrecen", ertekelheto=True)
        assert "teszt.hu" in webaudit.personalization(a, "seo")

        jel = webaudit.Jel("x", 30, "van egy ellenőrzött jele", eros=True)
        a.modern = [jel]
        a.funkciok = [jel]
        assert "teszt.hu" in webaudit.personalization(a, "modern")
        assert "teszt.hu" in webaudit.personalization(a, "funkciok")

    def test_a_domain_elott_helyes_a_nevelo(self):
        jel = webaudit.Jel("x", 30, "van egy ellenőrzött jele", eros=True)
        a = webaudit.Audit(domain="autoodor.hu", rang=11,
                           term="autószerviz Debrecen", ertekelheto=True,
                           modern=[jel], funkciok=[jel])
        assert "az autoodor.hu" in webaudit.personalization(a, "seo")
        assert "az autoodor.hu oldalt" in webaudit.personalization(a, "modern")
        assert "az autoodor.hu oldalt" in webaudit.personalization(a, "funkciok")

    def test_domain_nelkul_megmarad_a_regi_nevelo_logika(self):
        a = webaudit.Audit(rang=11, term="autószerviz Debrecen", ertekelheto=True)
        assert webaudit.personalization(a, "seo").startswith("Az „autó")
        b = webaudit.Audit(rang=11, term="fogászat Pécs", ertekelheto=True)
        assert webaudit.personalization(b, "seo").startswith("A „fog")


# ═══════════════════════════════════════════════════════════════════════════
#  5. A KAMPANY-KAPUK
# ═══════════════════════════════════════════════════════════════════════════

class TestKampanyKapuk:
    def test_a_kozos_qualify_nem_futhat_erre_az_engine_re(self):
        """⚠️ EZ A TESZT EGY CSENDES, TELJES ELCSUSZAST OR. A `run_qualify`
        egy kampanyra szur es `ready`-t ir; ez az engine harom kampany kozott
        oszt. Kivetel nelkul minden ceg a PLACEHOLDER kampannyal es URES
        nyitomondattal lenne `ready`."""
        from leadgen import pipeline
        with pytest.raises(SystemExit):
            pipeline.run_qualify(engines.ALL_ENGINES["web_audit"])

    def test_a_harom_kampany_elesitve_van(self):
        """ELESITVE 2026-09-15, miutan a felhasznalo mindharom ELSO levelet
        atirta a sajat hangjara, es a `leadgen preview` paranccsal valodi
        leadeken ellenorizte a renderelt szoveget.

        A tesztsor SZANDEKOSAN mindket iranyban rogziti az allapotot: a
        kivetelük is kimondott dontes legyen, ne egy `contract.py` sor
        mellekhatasa. A jovahagyott halmaz egeszet a
        `test_grounding.TestSablonKapu` orzi.
        """
        from leadgen.contract import APPROVED_CAMPAIGNS
        for kampany in engines.WEB_AUDIT_KAMPANYOK.values():
            assert kampany in APPROVED_CAMPAIGNS

    def test_a_harom_kampanynak_van_sablonja(self):
        """Jovahagyaskor legyen mit atirni -- es ne a DEFAULT_CAMPAIGN
        ugynoksegi levele menjen ki helyettuk (`templates.for_campaign`
        ismeretlen nevnel oda esik vissza)."""
        forras = (REPO / "cold-email-starter" / "templates.py").read_text(encoding="utf-8")
        for kampany in engines.WEB_AUDIT_KAMPANYOK.values():
            assert f'"{kampany}": (' in forras, f"nincs sablon: {kampany}"

    def test_a_placeholder_kampanybol_soha_nem_lesz_level(self):
        """A `web_audit` csak azt jeloli, hogy a ceg meg nem ment at az
        auditon. Ha sablon tartozna hozza, egy besorolatlan ceg is kaphatna
        levelet -- olyat, aminek nincs mondanivaloja."""
        from leadgen.contract import APPROVED_CAMPAIGNS
        forras = (REPO / "cold-email-starter" / "templates.py").read_text(encoding="utf-8")
        assert '"web_audit": (' not in forras
        assert "web_audit" not in APPROVED_CAMPAIGNS
        assert engines.ALL_ENGINES["web_audit"].campaign == "web_audit"

    def test_a_versenytarsat_kizarjuk(self):
        """Aki weboldalt es SEO-t arul, annak ugyanezt eladni nem gyengebb
        lead, hanem hiba."""
        q = engines.ALL_ENGINES["web_audit"].qualifier.check(
            "Weboldal készítés és keresőoptimalizálás Debrecenben")
        assert not q.ok and q.is_competitor

    def test_a_hetkoznapi_kisvallalkozas_atmegy(self):
        """⚠️ NINCS KOTELEZO KULCSSZO (`min_hits=0`). Barmelyik szakma jo
        lehet; a kerdes csak az, hogy van-e megszolithato problemaja."""
        q = engines.ALL_ENGINES["web_audit"].qualifier.check(
            "Kertépítés, öntözőrendszer telepítés, füvesítés")
        assert q.ok

    def test_a_bonusz_nem_kumulal(self):
        """⚠️ A `signal_score` KUMULATIV. Ha a modul kozvetlenul abba irna, egy
        `--all` ujrafuttatas minden alkalommal ujra hozzaadna a bonuszt, es a
        rangsor csendben elromlana (ugyanaz, mint a `financial_bonus`-nal)."""
        import ast
        fa = ast.parse(Path(webaudit.__file__).read_text(encoding="utf-8"))
        fv = next(n for n in fa.body
                  if isinstance(n, ast.FunctionDef) and n.name == "_bonusz")
        # ⚠️ A DOCSTRING NELKUL: az maga is idezi a rossz alakot ("signal_score
        # + 20" -- pont azt magyarazza el, amit tilos csinalni).
        torzs = [n for n in fv.body if not (isinstance(n, ast.Expr)
                                            and isinstance(n.value, ast.Constant))]
        forras = "\n".join(ast.unparse(n) for n in torzs)
        assert "audit_bonus = %s" in forras
        assert "signal_score = greatest" in forras
        assert "signal_score + " not in forras, \
            "a bonusz kozvetlenul a kumulativ signal_score-ba irodik"


# ═══════════════════════════════════════════════════════════════════════════
#  6. IPARAG-TUDATOS FUNKCIO-HIANY
# ═══════════════════════════════════════════════════════════════════════════

class TestIparag:
    """⚠️ EZ DONTI EL, MIROL SZOL A LEVEL -- ES HOGY MEGY-E EGYALTALAN.

    A hiba mindket iranyban nema: tul szuk kapunal jo leadeket hagyunk a
    polcon (a 300 szog nelkuli cegbol 143-at), tul tagnal viszont olyan
    levelet kuldunk, aminek a nyitomondata erolteteten hangzik -- egy ugyvedi
    irodanak a hianyzo arkalkulator nem problema.
    """

    def test_a_kifejezesbol_kiderul_a_szakma(self):
        assert engines.iparag_a_kifejezesbol("autószerviz Pécs") == "autószerviz"
        assert engines.iparag_a_kifejezesbol("sátorbérlés Győr") == "sátorbérlés"

    def test_a_hosszabb_szakmanev_nyer(self):
        """A "redőny és árnyékoló" ne akadjon el egy rovidebb, vele kezdodo
        neven -- ezert megy hossz szerint csokkeno sorrendben."""
        assert engines.iparag_a_kifejezesbol(
            "redőny és árnyékoló Budapest") == "redőny és árnyékoló"

    def test_ismeretlen_szakma_nem_talalgat(self):
        assert engines.iparag_a_kifejezesbol("valami egészen más Eger") == ""

    def test_az_ugyvedi_irodanak_a_kalkulator_hianya_NEM_szog(self):
        """⚠️ EZ A TESZT EGY EROLTETETT LEVELET ELOZ MEG."""
        jelek = webaudit.funkcio_jelek("", van_urlap=True, iparag="ügyvédi iroda")
        eros = [j.kulcs for j in jelek if j.eros]
        assert eros == ["nincs_ajanlatkero"], eros

    def test_a_koltoztetonel_a_kalkulator_hianya_szog(self):
        jelek = webaudit.funkcio_jelek("", van_urlap=True, iparag="költöztetés")
        assert [j.kulcs for j in jelek if j.eros][0] == "nincs_kalkulator"

    def test_ismeretlen_iparagnal_marad_a_szigoru_alapeset(self):
        """Iparag nelkul egyetlen funkcio-hiany sem nyit szoget -- csak a
        TELJESEN hianyzo urlap."""
        jelek = webaudit.funkcio_jelek("", van_urlap=True, iparag="")
        assert not any(j.eros for j in jelek)
        jelek2 = webaudit.funkcio_jelek("", van_urlap=False, iparag="")
        assert [j.kulcs for j in jelek2 if j.eros] == ["nincs_urlap"]

    def test_a_meglevo_funkcio_nem_hianyzik(self):
        szoveg = "Kérjen ajánlatot online! Időpontfoglalás és árkalkulátor."
        assert webaudit.funkcio_jelek(szoveg, van_urlap=True,
                                      iparag="költöztetés") == []

    def test_minden_kereses_szakmajahoz_van_tabla_sor(self):
        """⚠️ EGY UJ KERESOKIFEJEZES E NELKUL CSENDBEN HASZNALHATATLAN LENNE:
        tabla-sor hijan egyetlen funkcio-hianya sem nyitna szoget, tehat a
        kifizetett keresesbol sosem lenne lead."""
        e = engines.ALL_ENGINES["web_audit"]
        szakmak = {t for keres in e.serp_searches for t in keres.terms}
        hianyzik = sorted(szakmak - set(engines.IPARAG_FUNKCIOK))
        assert not hianyzik, f"nincs IPARAG_FUNKCIOK sor: {hianyzik}"

    def test_a_tabla_csak_ismert_funkciokra_hivatkozik(self):
        ismert = set(webaudit._FUNKCIO_JELEK)
        for szakma, funkciok in engines.IPARAG_FUNKCIOK.items():
            assert set(funkciok) <= ismert, f"{szakma}: {funkciok}"


# ═══════════════════════════════════════════════════════════════════════════
#  7. A LETRA: EGY FOLLOW-UP
# ═══════════════════════════════════════════════════════════════════════════

class TestEgyFollowUp:
    """Felhasznaloi dontes (2026-09-14): az uj kampanyokban egy follow-up."""

    def _templates(self):
        import sys
        kuldo = REPO / "cold-email-starter"
        if str(kuldo) not in sys.path:
            sys.path.insert(0, str(kuldo))
        import templates
        return templates

    def test_az_uj_kampanyok_KET_sablonbol_allnak(self):
        t = self._templates()
        for kampany in engines.WEB_AUDIT_KAMPANYOK.values():
            assert len(t.CAMPAIGNS[kampany]) == 2, kampany

    def test_a_REGI_kampanyok_harmadik_sablonja_megmarad(self):
        """Ott a mar KIKULDOTT harmadik levelek nyoma ertelmezheto kell
        maradjon -- ezert nem toroltuk oket."""
        t = self._templates()
        assert len(t.CAMPAIGNS["ops_pain"]) == 3

    def test_az_elonezet_elbirja_a_ketto_hosszu_kampanyt(self):
        """⚠️ A `preview.py` 2026-09-14-ig FIXEN harmat bontott ki
        (`cold, fu1, fu2 = ...`), tehat a felhasznalo ellenorzo eszkoze
        ValueError-rel allt volna meg az uj kampanyokon."""
        import ast
        forras = (REPO / "cold-email-starter" / "preview.py").read_text(
            encoding="utf-8")
        fa = ast.parse(forras)
        fv = next(n for n in fa.body
                  if isinstance(n, ast.FunctionDef) and n.name == "_render")
        # A DOCSTRING NELKUL: az maga is idezi a rossz alakot, mert epp azt
        # magyarazza el, amit tilos csinalni.
        torzs = [n for n in fv.body if not (isinstance(n, ast.Expr)
                                            and isinstance(n.value, ast.Constant))]
        kod = "\n".join(ast.unparse(n) for n in torzs)
        assert "cold, fu1, fu2" not in kod
        assert "len(sablonok)" in kod


# ═══════════════════════════════════════════════════════════════════════════
#  8. A NAPI LANC
# ═══════════════════════════════════════════════════════════════════════════

class TestLanc:
    def test_a_lepesek_a_lancban_vannak(self):
        from leadgen import schedule
        nevek = [l.nev for l in schedule.lepesek()]
        for lepes in ("ingest-webaudit", "potlas-webaudit", "webaudit"):
            assert lepes in nevek, f"hianyzik a lancbol: {lepes}"

    def test_az_audit_az_enrich_UTAN_van(self):
        """Az audit a MAR LETOLTOTT HTML-bol dolgozik. Elotte futva nem
        talalna semmit, es a cegek egy napot varnanak."""
        from leadgen import schedule
        nevek = [l.nev for l in schedule.lepesek()]
        assert nevek.index("enrich") < nevek.index("webaudit")

    def test_a_fizetos_keresesnek_van_bekotott_potlasa(self):
        """⚠️ ADATVESZTEST OR: a `mar_lefutott` kizarja a mar kifizetett
        kereseseket, tehat a nyers talalatokat valakinek be KELL hoznia."""
        from leadgen import cli
        assert "web_audit" in cli._POTLAS_FORRASOK
        assert cli._POTLAS_FORRASOK["web_audit"]
