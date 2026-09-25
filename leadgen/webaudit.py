#!/usr/bin/env python3
"""Weboldal-audit: SEO-hiany / elavult oldal / hianyzo uzleti funkciok.

    Google-kereses (1-2. talalati oldal)  ->  a ceg sajat weboldala
                              ↓
        MI A BAJ VELE, es MIVEL lehet megkeresni?
                              ↓
        seo_gap  |  web_modern  |  web_funkciok

MI EZ, EGY MONDATBAN: a `web_audit` engine kisvallalkozasokat hoz be
Google-keresessel, ez a modul pedig a MAR LETOLTOTT HTML-bol eldonti, hogy
melyik problemaval erdemes oket megkeresni -- es ezzel egyben minositi is
oket.

════════════════════════════════════════════════════════════════════════════
MIERT EZ A MODUL MINOSIT, ES NEM A KOZOS `pipeline.run_qualify`

A `run_qualify` egyetlen kampanyra szur (`where c.campaign = engine.campaign`)
es egyetlen kimenetet ismer: megvan-e a kulcsszo. Itt viszont a kerdes nem
az, hogy "jo lead-e", hanem hogy "MIVEL lehet megkeresni" -- es a valasz
HAROM KULONBOZO KAMPANY kozul valaszt. A szog dontese maga a minosites, a
ketto nem valaszthato szet.

Ezert van az `EngineDef.sajat_minosites` mezo: a `qualify --engine web_audit`
beszedes hibaval megall, ahelyett hogy csendben minden ceget `ready`-be tenne
a placeholder kampannyal es ures nyitomondattal.

════════════════════════════════════════════════════════════════════════════
NINCS BENNE AI -- ES EZ MERESI, NEM IZLESKERDES

Minden jel a letoltott HTML-bol MERHETO teny: van-e `viewport` meta, van-e
`<form>`, mit mond a `meta[name=generator]`, hanyadik a ceg a talalati
listaban. Egy AI-besorolas ugyanezt a dontest hozna -- csak fizetve, lassabban
es hallucinacio-kockazattal. Ugyanaz az indok, amit az `engines.Qualifier`
docstringje mond ki: nem epitunk hibalehetoseget a megbizhato lepesunkbe.

(A hianyzo szog NEM elutasitas: a ceg `scored` allapotba kerul, cimkevel.
A megorzo leadmodell szerint ez polc, nem kuka -- ha kesobb uj szog kerul a
rendszerbe, ezek a cegek egy ujrafuttatassal megkaphatjak.)

════════════════════════════════════════════════════════════════════════════
⚠️ A LEGFONTOSABB SZABALY: A HIANY ALLITASA A LEGKONNYEBBEN ELRONTHATO

Ket allitas-tipus van a harom szogben, es NEM egyenrangúak:

  VAN valami  (2. talalati oldal, Flash-tartalom, 2016-os copyright)
      -> a bizonyitek SZO SZERINT megvan. Ez biztonsagos.

  NINCS valami  (nincs ajanlatkero urlap, nincs mobil nezet)
      -> ezt CSAK arrol mondhatjuk ki, AMIT LATTUNK. Az urlap lehet
         JS-bol betoltve, lehet egy aloldalon, amit nem jartunk be.

Ezert minden hiany-allitasnak harom feltetele van:
  1. tobb oldalt is lattunk a sitebol (`_ERTEKELHETO_OLDAL`),
  2. a letoltott oldal ertelmes mennyisegu szoveget tartalmaz -- kulonben
     cookie-fal vagy WAF-oldal van a cache-ben, es MINDEN hianyozni latszik,
  3. a LEVELBEN a megfogalmazas "nem talaltam", SOHA nem "nincs".

A harmadik nem stilus: ha a cimzett tudja, hogy de igenis van urlapja, a
"nem talaltam" meg mindig igaz mondat marad, a "nincs" viszont hazugsagga
valik -- es ezzel az egesz level hitelet viszi.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

from selectolax.parser import HTMLParser

from . import config, db, engines, labels, validate
from .engines import WEB_AUDIT_KAMPANYOK, WEB_AUDIT_NEM_CEG, fold

# A placeholder + a harom vegleges kampany. Ezekhez a cegekhez nyul a modul,
# es SEMMI mashoz: egy `ops_pain` vagy `agency_partner` ceg kampanyat nem
# irhatja felul (domain lock).
KAMPANYOK = ("web_audit",) + tuple(WEB_AUDIT_KAMPANYOK.values())

# Ezekbol az allapotokbol szabad meg dolgozni.
#
# ⚠️ A `queued`/`sent`/`replied`/`done` SZANDEKOSAN NINCS ITT: ott mar FUT egy
# megkereses, es a kampany atirasa menet kozben mas levelet kuldene, mint amit
# elkezdtunk. Ezt a hatart ne told ki.
#
# A `ready` VISZONT BENNE VAN (2026-09-15). Egy `ready` leadhez meg semmi nem
# ment ki -- az export az, ami `queued`-be viszi --, tehat az ujrasorolasa nem
# szakit felbe semmit. Korabban kimaradt, es ettol egy detektor-javitas NEM
# ERTE EL a mar kesz leadeket: a `legacy_markup` szigoritasa 283 ceget nezett
# at a 424 helyett, es pont az a 67 maradt ki, amiert a javitas keszult.
# Nema hiba lett volna: a parancs lefut, zolden, csak nem azon, amire szantad.
ALLAPOTOK = ("enriched", "scored", "review", "ready")

# Ennyi karakternyi szoveg alatt az oldalt NEM ertekeljuk. Egy cookie-fal,
# egy Cloudflare-ellenorzo lap vagy egy "keszul az oldal" placeholder
# mindharom kategoriaban hianyt mutatna -- ott viszont nem az oldal rossz,
# hanem mi nem lattuk.
_MIN_SZOVEG = 400

# ⚠️ A NAGYVALLALAT-JELEK EGY HELYEN VANNAK: `engines.NAGYVALLALAT_JELEK`.
# Ket masolat csendben elcsuszna -- ugyanaz a hibaosztaly, mint a
# "hasznalhato kapcsolat" definiciojanal (`validate.CONTACT_USABLE_SQL`).
#
# ⚠️ EZ NEM SZURO, HANEM CIMKE. Ha a ceg a SAJAT cimeben/menujeben igy ir
# magarol, valoszinubb, hogy nem harom fos vallalkozas -- de arbevetel-adatunk
# nincs, tehat ez csak gyanu. A ceg ettol ugyanugy kaphat levelet; a cimke a
# riportban es az atnezesnel latszik (`nagy_ceg_gyanu`).

# Hany letoltott oldal kell egy HIANY-allitashoz. Egyetlen oldalbol nem
# jelentheto ki, hogy a siteon nincs ajanlatkero urlap.
_ERTEKELHETO_OLDAL = 2


@dataclass(frozen=True)
class Jel:
    """Egy megtalalt (vagy hianyzo) tulajdonsag.

    `mondat`: a levelbe illesztheto, EKEZETES megfogalmazas. Ez nem
    kommentar, hanem a cimzettnek meno szoveg resze -- ezert ter el a
    kod-konvenciotol (CLAUDE.md: a `.py` kommentek ASCII-ban, a leveltextus
    ekezettel).
    """
    kulcs: str
    pont: int
    mondat: str
    # Onmagaban is eleg a szoghoz. A tobbi csak pontot ad.
    eros: bool = False


@dataclass
class Audit:
    domain: str = ""
    seo: list[Jel] = field(default_factory=list)
    modern: list[Jel] = field(default_factory=list)
    funkciok: list[Jel] = field(default_factory=list)
    # A SERP-bizonyitek: hanyadik helyen all, es melyik keresesre.
    rang: int = 0
    term: str = ""
    # A keresokifejezesbol levezetett szakma. Ez donti el, melyik hianyzo
    # funkcio szamit (`engines.IPARAG_FUNKCIOK`), es ez kerul a
    # `companies.industry` mezobe is.
    iparag: str = ""
    oldalak: int = 0
    ertekelheto: bool = False
    nem_ceg: str = ""          # portal/intezmeny jel a cim/menu szovegeben
    nagy_ceg: str = ""         # "csoport tagja", "nemzetkozi" -- CSAK cimke

    def jelek(self, kategoria: str) -> list[Jel]:
        return {"seo": self.seo, "modern": self.modern,
                "funkciok": self.funkciok}[kategoria]

    def pont(self, kategoria: str) -> int:
        return sum(j.pont for j in self.jelek(kategoria))

    def as_json(self) -> dict:
        return {
            "rang": self.rang, "term": self.term, "iparag": self.iparag,
            "oldalak": self.oldalak,
            "seo": [j.kulcs for j in self.seo],
            "modern": [j.kulcs for j in self.modern],
            "funkciok": [j.kulcs for j in self.funkciok],
            "pontok": {k: self.pont(k) for k in ("seo", "modern", "funkciok")},
        }


# ═══════════════════════════════════════════════════════════════════════════
#  1. SEO -- a talalati helyezes + on-page hianyok
# ═══════════════════════════════════════════════════════════════════════════
# A SZOG KAPUJA A HELYEZES, NEM AZ ON-PAGE HIANY. Aki a sajat szakmajara a
# 2. talalati oldalon all, arrol BIZONYITHATO, hogy a keresobol nem jon
# ugyfele -- ez maga a fajdalom. Az on-page hianyok csak azt mondjak meg,
# hogy MIBOL indulnank.
#
# ⚠️ ES A FORDITOTTJA IS SZABALY: ha a ceg BARMELYIK keresesunkre az ELSO
# oldalon van, a SEO-szog kiesik. A "nem lathato a keresoben" allitas ilyenkor
# egyszeruen nem igaz -- es egy ellenorizhetoen hamis nyitomondat rosszabb,
# mint a generikus level.
_ELSO_OLDAL = 10

_OLDALSZAM_SZOVEG = {2: "második", 3: "harmadik", 4: "negyedik", 5: "ötödik"}


def _talalati_oldal(rang: int) -> int:
    """Hanyadik Google-oldalra esik ez a helyezes (10 talalat / oldal)."""
    return (max(rang, 1) - 1) // 10 + 1


def seo_jelek(tree: HTMLParser, crawl: dict, oldalak: dict[str, HTMLParser]) -> list[Jel]:
    """On-page hianyok. Mind egyetlen HTML-bol merheto, nulla plusz keres."""
    ki: list[Jel] = []

    cim = (crawl.get("title") or "").strip()
    if len(cim) < 15:
        ki.append(Jel("nincs_cim", 15,
                      "az oldal címsora üres vagy túl rövid ahhoz, hogy a Google "
                      "megértse, miről szól"))

    leiras = (crawl.get("meta_description") or "").strip()
    if len(leiras) < 30:
        ki.append(Jel("nincs_leiras", 15,
                      "hiányzik az a rövid leírás, amit a Google a találat alatt "
                      "mutat"))

    if not tree.css_first("h1"):
        ki.append(Jel("nincs_h1", 15,
                      "az oldalon nincs főcím, pedig a kereső abból indul ki"))

    if not tree.css_first('script[type="application/ld+json"]'):
        ki.append(Jel("nincs_strukturalt_adat", 10,
                      "az oldalon nincs strukturált adat (nyitvatartás, cím, "
                      "értékelés), amit a Google a találatban meg tud jeleníteni"))

    if not tree.css_first('meta[property^="og:"]'):
        ki.append(Jel("nincs_megosztasi_kep", 5,
                      "az oldal linkje kép és leírás nélkül jelenik meg, ha "
                      "valaki megosztja"))

    # ⚠️ KET OLDAL KELL HOZZA: egyetlen letoltott lapon nincs mit duplikalni.
    cimek = [(t.css_first("title").text().strip() if t.css_first("title") else "")
             for t in oldalak.values()]
    cimek = [c for c in cimek if c]
    if len(cimek) >= _ERTEKELHETO_OLDAL and len(set(cimek)) == 1:
        ki.append(Jel("azonos_cimek", 10,
                      "az aloldalak ugyanazt a címsort viselik, így a kereső "
                      "nem tudja megkülönböztetni őket"))
    return ki


# ═══════════════════════════════════════════════════════════════════════════
#  2. ELAVULTSAG -- strukturalis jelek, nem "ronda-e"
# ═══════════════════════════════════════════════════════════════════════════
# ⚠️ AMIT NEM MERUNK: a design. Az izles nem bizonyitek, es egy level, ami
# azzal kezd, hogy "regimodi az oldaluk", tamadas -- ugyanaz a hiba, amire a
# 8.3 webshop-kampany figyelmeztet ("Ne mondd, hogy rossz a platformjuk").
#
# Amit merunk, az mind TENY: hianyzik a mobil nezet, Flash-tartalom van az
# oldalon, a szerkesztoprogram neve latszik a forrasban. Ezek nem velemenyek.

# A `meta[name=generator]` ertekei, amik biztosan regi rendszert jelentenek.
# ⚠️ A PUSZTA "WordPress" NEM ELEG: az a vilag legelterjedtebb, teljesen
# aktualis rendszere. Csak a konkret, regi FOVERZIO szamit.
_REGI_GENERATOROK = (
    "joomla! 1", "joomla! 2", "joomla! 3", "wordpress 3.", "wordpress 4.",
    "drupal 6", "drupal 7", "frontpage", "dreamweaver", "microsoft word",
    "ez publish", "typo3 4", "typo3 6",
)

# ⚠️ A REGI HTML-ELEM ONMAGABAN GYENGE JEL -- MERVE (2026-09-15).
#
# A 67 `legacy_markup` jelu kesz leaden: 58-nak VAN mukodo mobil nezete,
# nyolcnal pedig EGYETLEN darab `<font>` az egesz bizonyitek
# (ejjelnappalifogaszat.hu). Ezek latszatra rendben levo, szep oldalak,
# amikben csak maradt egy regi elem -- egy WYSIWYG-bol beillesztett blokk,
# egy regi widget.
#
# A levél viszont azt allitotta roluk, hogy "a kodja meg a 2000-es evek
# elejenek megoldasait hasznalja". Ez a cimzett sajat oldalarol tett, es
# altala azonnal ellenorizheto LEBECSULES -- pont az a hiba, ami ellen a
# sablon 4. szabalya keszult ("ne minositsd az oldalt"). Felhasznaloi jelzes
# inditotta el a merest.
#
# EZERT KET SZINT VAN:
#   `_KIABALO_ELEMEK` -> onmagaban is eleg (`eros`): ezek sosem maradnak bent
#       veletlenul, es a bongeszok mar elavultkent kezelik oket
#   a tobbi (`font`, `center`) -> CSAK TAMOGATO JEL: pontot ad, de nem nyit
#       szoget, tehat sosem lesz belole nyitomondat
#
# A parser SZANDEKOSAN elemkent keresi oket es nem szovegkent: egy
# kikommentelt `<center>` igy fel sem merul (ugyanaz a lecke, mint a 8.3-ban
# -- ne ird vissza regexre).
_KIABALO_ELEMEK = ("marquee", "frameset", "blink")
_LEGACY_ELEMEK = ("font", "center") + _KIABALO_ELEMEK

_SWF = re.compile(r"\.swf\b", re.I)
_REGI_JQUERY = re.compile(r"jquery[-./]1\.\d", re.I)


def modern_jelek(tree: HTMLParser, html: str, crawl: dict, https: bool) -> list[Jel]:
    ki: list[Jel] = []

    # ⚠️ A LEGEROSEBB EGYEDULALLO JEL. A `viewport` meta nelkul a mobil
    # bongeszo 980 pixeles asztali nezetet rendereli, es azt kicsinyiti le --
    # vagyis az oldal telefonon olvashatatlanul apro. Ez nem izles kerdese,
    # hanem az, amit a latogato tenylegesen lat.
    if not crawl.get("tech", {}).get("has_viewport"):
        ki.append(Jel("nincs_mobil_nezet", 30,
                      "telefonon kicsinyítve jelenik meg, mert hiányzik "
                      "belőle a mobil nézethez tartozó beállítás",
                      eros=True))

    if not https:
        ki.append(Jel("nincs_https", 25,
                      "nem titkosított kapcsolaton fut, ezért a böngészők "
                      "„nem biztonságos” jelzéssel nyitják meg",
                      eros=True))

    gen = fold(str(crawl.get("tech", {}).get("generator") or ""))
    talalt_gen = next((g for g in _REGI_GENERATOROK if fold(g) in gen), "")
    if talalt_gen:
        ki.append(Jel("regi_rendszer", 25,
                      "egy régi szerkesztőrendszer verziójával készült, "
                      "amihez már nem jönnek biztonsági frissítések",
                      eros=True))

    if any(tree.css_first(el) for el in _KIABALO_ELEMEK):
        ki.append(Jel("elavult_elem", 25,
                      "olyan megoldások vannak rajta, amiket a böngészők már "
                      "elavultnak jelölnek, és bármelyik frissítéssel "
                      "megszűnhetnek", eros=True))
    elif any(tree.css_first(el) for el in _LEGACY_ELEMEK):
        # ⚠️ NEM `eros`: sosem lesz belole nyitomondat. Az evidence-ben es a
        # riportban viszont latszik, mert egy felujitasnal szamit.
        ki.append(Jel("legacy_markup", 10,
                      "a kódjában megmaradtak a HTML régebbi elemei"))

    # Tablazatba szervezett elrendezes: egy tablazat, amiben MASIK tablazat
    # van. Egyszeru tablazat (arak, nyitvatartas) teljesen rendben van --
    # ezert kell az egymasba agyazas.
    #
    # ⚠️ A `> 1` NEM ELIRAS: a selectolax `node.css()` MAGAT A CSOMOPONTOT IS
    # visszaadja, ha illeszkedik a szelektorra. Egy `t.css_first("table")`
    # ezert MINDEN tablazatra igazat ad -- vagyis minden arlistas oldal
    # "tablazatos elrendezesnek" latszana, es kimenne rola egy allitas.
    if any(len(t.css("table")) > 1 for t in tree.css("table")):
        ki.append(Jel("tablazatos_elrendezes", 20,
                      "táblázatos elrendezéssel készült, ami telefonon "
                      "szétesik", eros=True))

    if tree.css_first('object[type*="flash"]') or _SWF.search(html):
        ki.append(Jel("flash", 30,
                      "van rajta Flash-tartalom, amit a mai böngészők már "
                      "egyáltalán nem játszanak le", eros=True))

    # ⚠️ NEM `eros`, ES EZT MERES DONTOTTE EL. A 60 letoltott oldalon a
    # `mav.hu` CSAK ezen a jelen akadt fenn (XHTML+RDFa doctype, Drupal 7
    # kora) -- regi rendszer ugyan, de a doctype ONMAGABAN gyenge alap egy
    # olyan levelhez, aminek az elso mondata az o oldalukrol allit valamit.
    # Egy regi temaju, de mukodo es mobilbarat oldal ugyanigy kinezhet.
    if "<!doctype html public" in html[:500].lower():
        ki.append(Jel("regi_doctype", 20,
                      "a HTML egy húsz évvel ezelőtti változatára épül"))

    if _REGI_JQUERY.search(html):
        ki.append(Jel("regi_jquery", 10,
                      "a rajta futó segédprogramok évek óta nem frissültek"))

    ev = crawl.get("tech", {}).get("copyright_year")
    if ev and int(ev) <= dt.date.today().year - 3:
        ki.append(Jel("regi_copyright", 15,
                      f"a láblécében {int(ev)} a legfrissebb évszám"))
    return ki


# ═══════════════════════════════════════════════════════════════════════════
#  3. UZLETI FUNKCIOK -- amivel az oldal dolgozna a tulajdonosa helyett
# ═══════════════════════════════════════════════════════════════════════════
# A felhasznalo sajat peldaja (paladi-web.hu): arkalkulator. Egy
# kisvallalkozonal ez a leggyorsabban megterulo fejlesztes -- az oldal az
# ajanlatkerest es az idopontegyeztetest is atveheti.

# Az urlapokat NEM eleg megszamolni: majdnem minden oldalon van KERESO
# urlap, es az nem uzleti funkcio. Ezek a mezonevek/tipusok arulkodnak rola.
_KERESO_MEZOK = ("search", "keres", "kereses", "q", "s")

_FUNKCIO_MINTAK = {
    "ajanlatkero": ("ajanlatkeres", "ajanlatot ker", "arajanlat", "ajanlatkero",
                    "ajanlat kerese", "kerjen ajanlatot", "kerek ajanlatot"),
    "kalkulator": ("kalkulator", "arkalkulator", "kalkulacio", "arkalkulacio",
                   "szamold ki", "arajanlat kalkulator"),
    "foglalas": ("idopontfoglalas", "idopont foglalas", "online foglalas",
                 "foglaljon idopontot", "bejelentkezes online", "booking"),
}


def _valodi_urlap(tree: HTMLParser) -> bool:
    """Van-e olyan urlap, ami NEM kereso. Legalabb ket kitoltheto mezovel.

    ⚠️ A KETTO MINIMUM SZANDEKOS: egy hirlevel-feliratkozo (egyetlen email
    mezo) nem ajanlatkerő urlap, es a levelben sem hivatkozhatnank ra ugy.
    """
    for urlap in tree.css("form"):
        mezok = urlap.css("input, textarea, select")
        kitoltheto = []
        for m in mezok:
            tipus = (m.attributes.get("type") or "").lower()
            if tipus in ("hidden", "submit", "button", "image", "search"):
                continue
            nev = fold((m.attributes.get("name") or "") + " "
                       + (m.attributes.get("id") or ""))
            if nev.strip() in _KERESO_MEZOK:
                continue
            kitoltheto.append(m)
        if len(kitoltheto) >= 2:
            return True
    return False


def _ajanlatkero_ut(tree: HTMLParser) -> bool:
    """Van-e egyertelmu, kattinthato ajanlatkero ut a statikus DOM-ban.

    A celoldali urlap gyakran csak kattintas utan, JavaScriptbol vagy modalban
    jelenik meg. Ilyenkor a nyers HTML-ben nincs ket kitoltheto mezo, de a
    latogato szamara az ajanlatkeresi lehetoseg mar a CTA-bol bizonyithato.
    Ezert nemcsak a feliratot, hanem a JS/modalhoz hasznalt attributumokat is
    nezzuk. Egy puszta torzsszoveg nem eleg: tenyleges interaktiv elem kell.
    """
    attributumok = (
        "href", "title", "aria-label", "data-target", "data-bs-target",
        "data-modal", "data-action", "onclick", "class", "id",
    )
    for elem in tree.css('a, button, [role="button"], [onclick], [data-target], '
                         '[data-bs-target], input[type="button"], '
                         'input[type="submit"]'):
        reszek = [elem.text(separator=" ")]
        reszek.extend(elem.attributes.get(k) or "" for k in attributumok)
        # Az input gomb felirata a value-ban van, nem a node szovegeben.
        reszek.append(elem.attributes.get("value") or "")
        lapos = fold(" ".join(reszek))
        if any(m in lapos for m in _FUNKCIO_MINTAK["ajanlatkero"]):
            return True
    return False


def _dinamikus_urlap_lehet(tree: HTMLParser) -> bool:
    """Lehet-e a statikus HTML-en kivul, futas kozben betoltott urlap.

    Teljes bongeszorendereles nelkul egy vegrehajthato script vagy iframe
    mogotti DOM hianya nem bizonyithato. Ilyenkor konzervativan letiltjuk az
    urlap/ajanlatkero HIANYAROL szolo allitast. A strukturalt adatot tartalmazo
    JSON script nem fut, ezert az onmagaban nem teszi bizonytalanna az auditot.
    """
    if tree.css_first("iframe"):
        return True
    for script in tree.css("script"):
        tipus = fold(script.attributes.get("type") or "")
        if tipus in ("application/ld+json", "application/json"):
            continue
        if script.attributes.get("src") or (script.text() or "").strip():
            return True
    return False


# A hianyzo funkcio -> (jel kulcsa, pont, a levelbe illesztheto mondat).
# EGY HELYEN, mert a mondat a levelbe SZO SZERINT bekerul: ha a szoveg es a
# kulcs ket helyen allna, csendben elcsuszhatnanak.
_FUNKCIO_JELEK = {
    "ajanlatkero": ("nincs_ajanlatkero", 20,
                    "nem találtam rajta ajánlatkérési lehetőséget"),
    "kalkulator": ("nincs_kalkulator", 15,
                   "nem találtam rajta olyan kalkulátort, ami egy érdeklődőnek "
                   "előre megmutatná a nagyságrendi árat"),
    "foglalas": ("nincs_foglalas", 15,
                 "nem találtam rajta online időpontfoglalást"),
}


def funkcio_jelek(szoveg: str, van_urlap: bool, iparag: str = "",
                  ajanlatkero_hiany_biztos: bool = True) -> list[Jel]:
    """A HIANYZO uzleti funkciok. ⚠️ Minden allitas "nem talaltam" erteku.

    ⚠️ AZ IPARAG DONTI EL, MELYIK HIANY SZAMIT -- ES AZT IS, HOGY MEGY-E
    EGYALTALAN LEVEL.

    Mind a harom funkcio hianyat MERJUK, de csak az lesz `eros` (vagyis csak
    az nyit szoget), amelyik az adott szakmaban ertelmes. Egy ugyvedi irodanal
    a hianyzo arkalkulator nevetseges nyitomondat lenne; egy koltoztetonel
    pont az a horog. A tabla az `engines.IPARAG_FUNKCIOK`-ban van, mert ez
    IPARAG-ADAT, nem logika.

    Merve (2026-09-14, a 300 szog nelkuli cegen): iparag-tudatos kapuval 143
    ceg valik megszolithatova, 67 pedig helyesen marad a polcon, mert nala
    minden RELEVANS funkcio megvan. Kulonbsegtetel nelkul mind a 226 kapna
    levelet -- koztuk sok olyan, akinek a levele erolteteten hangzana.

    Ismeretlen iparagnal (`iparag=""`) egyik funkcio-hiany sem lesz `eros`:
    marad a szigoru alapeset, vagyis csak a teljesen hianyzo urlap nyit szoget.
    """
    ki: list[Jel] = []
    lapos = fold(szoveg)

    if not van_urlap:
        # A LEGEROSEBB ALLITAS, es iparagtol fuggetlen: ha SEMMILYEN uton nem
        # lehet irni nekik az oldalrol, az minden szakmaban problema.
        ki.append(Jel("nincs_urlap", 25,
                      "nem találtam rajta olyan űrlapot, amin keresztül egy "
                      "érdeklődő meg tudná keresni Önöket", eros=True))

    hianyzik = [k for k, mintak in _FUNKCIO_MINTAK.items()
                if not any(m in lapos for m in mintak)]
    if not ajanlatkero_hiany_biztos and "ajanlatkero" in hianyzik:
        hianyzik.remove("ajanlatkero")

    # ⚠️ A SORREND ITT DOL EL: a `personalization` az ELSO `eros` jel mondatat
    # teszi a levelbe. Eloszor az iparagban relevans hianyok jonnek,
    # prioritasi sorrendben; a tobbi csak tamogato jelkent, pontert.
    relevans = engines.IPARAG_FUNKCIOK.get(iparag, ())
    for kulcs in relevans:
        if kulcs in hianyzik:
            jelkulcs, pont, mondat = _FUNKCIO_JELEK[kulcs]
            ki.append(Jel(jelkulcs, pont, mondat, eros=True))
    for kulcs in hianyzik:
        if kulcs in relevans:
            continue
        jelkulcs, pont, mondat = _FUNKCIO_JELEK[kulcs]
        ki.append(Jel(jelkulcs, pont, mondat))
    return ki


# ═══════════════════════════════════════════════════════════════════════════
#  A SZOG KIVALASZTASA
# ═══════════════════════════════════════════════════════════════════════════
# ⚠️ ROGZITETT SORREND, NEM PONTSZAM-VERSENY. A harom kategoria pontjai nem
# osszehasonlithatoak egymassal (mas a merceje), ezert nem a legnagyobb
# osszeg nyer, hanem a sorrendben elso, aminek a KAPUJA teljesul:
#
#   1. modern    -- ha van EROS elavultsagi jel. Egy 2009-es oldalnal a
#                   SEO-tanacs ertelmetlen: nincs mire epiteni. Ez a legjobban
#                   lathato, legkevesbe vitathato problema.
#   2. seo       -- ha a ceg a 2. (vagy hatrabbi) talalati oldalon van.
#                   Bizonyithato, es kozvetlenul penzben merheto.
#   3. funkciok  -- ha nem talaltunk ajanlatkero utat. A leggyengebb
#                   allitas (hiany-allitas), ezert az utolso.
#
# A nem nyertes szogek NEM vesznek el: `opportunity_angles` sorkent
# elmentodnek, es az `audit_signals` jsonb mindet megorzi.
SORREND = ("modern", "seo", "funkciok")


def szog(audit: Audit) -> str:
    if not audit.ertekelheto:
        return ""
    if any(j.eros for j in audit.modern):
        return "modern"
    if audit.rang > _ELSO_OLDAL:
        return "seo"
    if audit.oldalak >= _ERTEKELHETO_OLDAL and any(j.eros for j in audit.funkciok):
        return "funkciok"
    return ""


_MAGANHANGZO = set("aáeéiíoóöőuúüűAÁEÉIÍOÓÖŐUÚÜŰ")


def _nevelo(szo: str) -> str:
    """Hatarozott nevelo a kovetkezo szo kezdohangja szerint.

    Ugyanaz a szabaly, mint a kuldo `templates._nevelo`-jeben -- es ugyanazert
    nem "a(z)": az urlapszeru alak egy szemelyes hangu levelben azonnal
    gepiesnek latszik. Ket masolat, mert a ket oldal nem importalhatja
    egymast (mas interpreter).
    """
    elso = (szo or "").lstrip("„\"'(")[:1]
    return "az" if elso in _MAGANHANGZO else "a"


def personalization(audit: Audit, valasztott: str) -> str:
    """A level ELSO bekezdese. Determinisztikus, es csak mert tenyt allit.

    ⚠️ EZ A MONDAT SZO SZERINT KIMEGY. Minden alakja olyasmire hivatkozik,
    amit a `audit_evidence` mezoben vissza lehet keresni -- ez az evidence
    grounding itteni megfeleloje, csak ingyen (a `grounding.py` AI-mondatokat
    ellenoriz; itt nincs AI, amit ellenorizni kellene).
    """
    if valasztott == "seo":
        oldal = _talalati_oldal(audit.rang)
        nev = _OLDALSZAM_SZOVEG.get(oldal, f"{oldal}.")
        if audit.domain:
            return (f"A „{audit.term}” keresésben {_nevelo(audit.domain)} "
                    f"{audit.domain} jelenleg "
                    f"a {nev} találati oldalon jelenik meg.")
        return (f"{_nevelo(audit.term).capitalize()} „{audit.term}” keresésre "
                f"jelenleg a {nev} találati oldalon jelenik meg az oldaluk.")

    ellenorzott = (f"{_nevelo(audit.domain)} {audit.domain} oldalt"
                   if audit.domain else "az oldalukat")

    if valasztott == "modern":
        # A LEGEROSEBB jel mondata megy ki, nem az osszes felsorolasa: harom
        # hiba egy bekezdesben mar szamonkeresnek hangzik.
        eros = [j for j in audit.modern if j.eros] or audit.modern
        return f"Megnéztem {ellenorzott}, és {eros[0].mondat}."

    if valasztott == "funkciok":
        eros = [j for j in audit.funkciok if j.eros] or audit.funkciok
        return f"Megnéztem {ellenorzott}, és {eros[0].mondat}."
    return ""


def evidence(audit: Audit, valasztott: str) -> str:
    """A SZO SZERINTI bizonyitek, amit az ember atnez (`review`, webui).

    Ugyanaz a szerep, mint a 8.2 `dev_evidence` mezojeé: a felhasznalo ne egy
    cimket lasson, hanem azt, amibol a dontes szuletett.
    """
    reszek = []
    if audit.rang:
        reszek.append(f"SERP: {audit.rang}. hely / „{audit.term}”")
    for kat in SORREND:
        jelek = audit.jelek(kat)
        if jelek:
            jelzo = "*" if kat == valasztott else ""
            reszek.append(f"{jelzo}{kat}: " + ", ".join(j.kulcs for j in jelek))
    return " | ".join(reszek)[:500]


# ═══════════════════════════════════════════════════════════════════════════
#  A FUTAS
# ═══════════════════════════════════════════════════════════════════════════

def _cache_oldalak(domain: str) -> dict[str, str]:
    """A mar letoltott HTML-ek, oldalkulcs szerint. ⚠️ NEM TOLT LE UJRA."""
    d = config.CACHE_DIR / domain
    if not d.exists():
        return {}
    ki: dict[str, str] = {}
    for f in sorted(d.glob("*.html")):
        try:
            ki[f.stem] = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
    return ki


def _szoveg(tree: HTMLParser) -> str:
    body = tree.css_first("body") or tree
    return re.sub(r"\s+", " ", body.text(separator=" ") if body else "")


def _link_szovegek(tree: HTMLParser) -> str:
    """A linkek szovege ES a href-je. A funkcio-mintak itt is talalhatnak:
    egy "Ajanlatkeres" gomb gyakran kep vagy ikon, a href viszont beszedes
    (`/arajanlat-keres`)."""
    reszek = []
    for a in tree.css("a[href]"):
        reszek.append(a.text(separator=" "))
        reszek.append(a.attributes.get("href") or "")
    for b in tree.css("button"):
        reszek.append(b.text(separator=" "))
    return " ".join(reszek)


def audit_ceg(domain: str, crawl: dict, rang: int, term: str) -> Audit:
    """A teljes audit egy cegre, a MAR LETOLTOTT oldalakbol.

    Tiszta fuggveny: nincs DB, nincs halozat -- ezert tesztelheto valos
    HTML-darabokkal (`tests/test_webaudit.py`).
    """
    out = Audit(domain=domain, rang=rang, term=term,
                iparag=engines.iparag_a_kifejezesbol(term))

    nyers = _cache_oldalak(domain)
    if not nyers:
        return out

    oldalak = {k: HTMLParser(h) for k, h in nyers.items()}
    index_kulcs = "index" if "index" in oldalak else sorted(oldalak)[0]
    index = oldalak[index_kulcs]
    out.oldalak = len(oldalak)

    osszes_szoveg = " ".join(_szoveg(t) for t in oldalak.values())
    # ⚠️ A CIM/MENU SZOVEGEN nezzuk a portal-jeleket, nem a teljes oldalon:
    # egy ceg blogcikke emlitheti a "hirportal" szot, a sajat menujebe
    # viszont nem irja bele.
    eros_kontextus = " ".join(filter(None, (
        crawl.get("title"), crawl.get("meta_description"), crawl.get("nav_text"))))
    lapos_eros = fold(eros_kontextus)
    out.nem_ceg = next((w for w in WEB_AUDIT_NEM_CEG if fold(w) in lapos_eros), "")
    # ⚠️ CIMKE, NEM KIZARAS. A felhasznaloi keres szo szerint az volt, hogy
    # "nem kell teljesen kiszurni, inkabb szures helyett olyan vallalkozasokat
    # keressunk, akik valoszinubb, hogy kisvallalkozasok" -- a celzas tehat az
    # iparag-listaban van, nem itt.
    #
    # Arbevetel-adatunk NINCS (a `financials` kezi import, es egyetlen
    # web_audit cegnel sincs kitoltve), tehat a meretre csak a ceg SAJAT
    # szavaibol kovetkeztethetunk. Ez gyenge jel -- eppen ezert csak latszik,
    # nem dont.
    out.nagy_ceg = engines.nagy_ceg_jel(eros_kontextus)

    if len(osszes_szoveg) < _MIN_SZOVEG:
        # Cookie-fal, WAF-oldal vagy "keszul az oldal". Nem ertekeljuk --
        # kulonben mindharom kategoriaban hianyt jelentenenk.
        return out
    out.ertekelheto = True

    https = any(str(u).startswith("https://") for u in (crawl.get("pages_found") or []))
    index_html = nyers[index_kulcs]

    out.seo = seo_jelek(index, crawl, oldalak)
    out.modern = modern_jelek(index, index_html, crawl, https)
    if not https:
        # A titkositas hianya SEO-jel is: a Google evek ota rangsorolasi
        # szempontkent kezeli. Ugyanaz a teny, ket kategoriaban.
        out.seo.append(Jel("nincs_https_seo", 10,
                           "az oldal nem titkosított kapcsolaton fut"))

    # Pozitiv bizonyitek vagy konzervativ bizonytalansagi kapu. A valodi urlap
    # a legerosebb; az
    # egyertelmu CTA akkor is eleg, ha a celoldalt/modalis urlapot JavaScript
    # tolti be; a crawler nyers `has_form` jele pedig konzervativ vedohalo.
    # Utobbi keresot/hirlevelet is jelenthet, a JavaScript/iframe pedig akar
    # mas celra is szolhat, de inkabb ne kuldjunk hiany-allitast, mint hogy egy
    # letezo, dinamikusan betoltott urlapot letagadjunk.
    dinamikus_bizonytalansag = any(
        _dinamikus_urlap_lehet(t) for t in oldalak.values()
    )
    van_urlap = (
        any(_valodi_urlap(t) for t in oldalak.values())
        or any(_ajanlatkero_ut(t) for t in oldalak.values())
        or bool(crawl.get("tech", {}).get("has_form"))
        or dinamikus_bizonytalansag
    )
    link_szoveg = " ".join(_link_szovegek(t) for t in oldalak.values())
    out.funkciok = funkcio_jelek(osszes_szoveg + " " + link_szoveg,
                                 van_urlap, out.iparag,
                                 ajanlatkero_hiany_biztos=(
                                     not dinamikus_bizonytalansag))
    return out


@dataclass
class AuditStats:
    vizsgalt: int = 0
    ready: int = 0
    versenytars: int = 0
    nem_ceg: int = 0
    nincs_szog: int = 0
    nincs_email: int = 0
    nincs_cache: int = 0
    nem_ertekelheto: int = 0
    szogek: dict = field(default_factory=dict)
    lista: list = field(default_factory=list)


_LEKERDEZES = """
    select c.id, c.company_name, c.normalized_domain, c.campaign, c.status,
           coalesce(c.audit_bonus, 0) as audit_bonus,
           s.raw_signal as crawl,
           -- ⚠️ A "hasznalhato kapcsolat" definicioja a `validate.py`-ban
           -- lakik, es CSAK ott. Ugyanezt a kerdest teszi fel az export es a
           -- `score.py` is; ket masolat csendben elcsuszna egymastol.
           (select count(*) from contacts ct
             where ct.company_id = c.id and {kapcsolat_ok}) as kapcsolatok,
           -- A LEGJOBB (legkisebb) talalati helyezes es az a kereses, amin
           -- elerte. ⚠️ A LEGJOBB, es nem a legrosszabb: ha a ceg barhol az
           -- elso oldalon van, a "nem lathato a keresoben" allitas hamis
           -- lenne. A `serp` forras rekordjaiba a `_rangsorol` irja a `_rang`
           -- mezot, a keresest pedig a `gyujtes.futtat` (`_ingest_context`).
           (select sr.raw_signal->>'_rang' from sources sr
             where sr.company_id = c.id and sr.source_type = 'serp'
               and sr.raw_signal ? '_rang'
             order by (sr.raw_signal->>'_rang')::int
             limit 1) as serp_rang,
           (select sr.raw_signal->'_ingest_context'->>'term' from sources sr
             where sr.company_id = c.id and sr.source_type = 'serp'
               and sr.raw_signal ? '_rang'
             order by (sr.raw_signal->>'_rang')::int
             limit 1) as serp_term
      from companies c
      join sources s on s.company_id = c.id and s.source_type = 'website_crawl'
     where c.campaign = any(%(kampanyok)s)
       and c.status = any(%(allapotok)s)
       and c.normalized_domain is not null
       {szures}
     order by c.signal_score desc nulls last, c.first_seen_at
     {korlat}
"""


def run(limit: int = 0, mind: bool = False, dry: bool = False,
        verbose: bool = True) -> AuditStats:
    """A `web_audit` cegek besorolasa. `limit=0` = MIND, `mind=True`: a mar
    auditaltakat is.

    INGYENES es ujrafuttathato: nincs benne halozat, nincs benne AI. Ha egy
    detektor javul, egy `--all` futas az egesz meglevo allomanyt atsorolja.

    ⚠️ A NULLA "NINCS FELSO HATAR", NEM "NULLA CEG" -- ugyanaz a konvencio,
    mint az `enrich`-nel es a `qualify`-nal. ELES ESET (2026-09-14): a lanc
    `--limit 200`-zal futott, es 366 ceg `enriched` allapotban torlodott fel,
    besorolatlanul. Nem hibakent latszott, hanem sehogy: a lepes zolden
    lefutott, csak nem ert a sor vegere. Mivel a lepes INGYENES (nincs benne
    sem halozat, sem AI), a korlat semmit nem vedett -- csak varakozo sort
    epitett.
    """
    stats = AuditStats()
    engine = engines.ALL_ENGINES["web_audit"]
    szures = "" if mind else "and c.audit_checked_at is null"
    rows = db.query(
        _LEKERDEZES.format(szures=szures,
                           kapcsolat_ok=validate.CONTACT_USABLE_SQL,
                           korlat="limit %(limit)s" if limit else ""),
        {"kampanyok": list(KAMPANYOK), "allapotok": list(ALLAPOTOK),
         "limit": limit})

    if not rows:
        if verbose:
            print("Nincs auditalando ceg."
                  + ("" if mind else " (A mar auditaltak ujra: --all)"))
            print("  Uj cegek: ./leadgen.sh ingest webaudit")
        return stats

    for row in rows:
        stats.vizsgalt += 1
        domain = row["normalized_domain"]
        crawl = dict(row["crawl"] or {})
        try:
            rang = int(row["serp_rang"] or 0)
        except (TypeError, ValueError):
            rang = 0

        a = audit_ceg(domain, crawl, rang, row["serp_term"] or "")

        # ─── versenytars: a SAJAT szakmankat arulja ───────────────────
        szoveg = " ".join(_szoveg(HTMLParser(h))
                          for h in _cache_oldalak(domain).values())
        eros = " ".join(filter(None, (crawl.get("title"),
                                      crawl.get("meta_description"),
                                      crawl.get("nav_text"))))
        q = engine.qualifier.check(szoveg, strong_context=eros)
        if not q.ok and q.is_competitor:
            stats.versenytars += 1
            if not dry:
                _versenytars(row, q.blockers[:3])
            continue

        if a.nem_ceg:
            stats.nem_ceg += 1
            if not dry:
                _polcra(row, f"nem ceg-weboldal ({a.nem_ceg})", "nem_ceg", a)
            continue

        if not a.oldalak:
            stats.nincs_cache += 1
            if not dry:
                _polcra(row, "nincs letoltott oldal a cache-ben",
                        "audit_no_angle", a)
            continue

        if not a.ertekelheto:
            stats.nem_ertekelheto += 1
            if not dry:
                _polcra(row, "a letoltott oldal ures vagy cookie-fal",
                        "audit_no_angle", a)
            continue

        valasztott = szog(a)
        if not valasztott:
            stats.nincs_szog += 1
            if not dry:
                _polcra(row, "nincs megszolithato problema az oldalon",
                        "audit_no_angle", a)
            continue

        stats.szogek[valasztott] = stats.szogek.get(valasztott, 0) + 1
        mondat = personalization(a, valasztott)
        stats.lista.append(
            f"{(row['company_name'] or '')[:32]:<34} {valasztott:<9} "
            f"{('#' + str(a.rang)) if a.rang else '-':<5} {mondat[:60]}")

        if not row["kapcsolatok"]:
            stats.nincs_email += 1
            if not dry:
                _atvezet(row, a, valasztott, mondat, kesz=False)
            continue

        stats.ready += 1
        if not dry:
            _atvezet(row, a, valasztott, mondat, kesz=True)

    if verbose:
        _riport(stats, dry)
    return stats


def _versenytars(row, blockers: list[str]) -> None:
    """⚠️ AZ EGYETLEN VEGLEGES KIZARAS EBBEN A MODULBAN.

    A megorzo leadmodell szerint gyenge jel miatt nem szabad `rejected`-et
    allitani -- a bizonyithato kozvetlen versenytars viszont kivetel
    (CLAUDE.md). Aki weboldalt es SEO-t arul, annak ugyanezt eladni nem
    "gyengebb lead", hanem hiba.
    """
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            insert into suppression (normalized_domain, reason, note)
                 values (%s, 'competitor', %s)
            on conflict (normalized_domain) where normalized_domain is not null
                                             and email is null do nothing
            """,
            (row["normalized_domain"], f"webaudit: {', '.join(blockers)}"))
        cur.execute(
            """update companies
                  set status = 'suppressed', status_note = %s,
                      audit_checked_at = now()
                where id = %s""",
            (f"versenytars: {', '.join(blockers)}"[:200], row["id"]))


def varos_a_kifejezesbol(term: str, iparag: str) -> str:
    """A keresokifejezes varos-resze. Ures, ha nem ismerjuk fel a szakmat.

    MIERT ER EZ BARMIT: a SERP-forras nem ad sem iparagot, sem varost, ezert
    2026-09-14-ig MIND A 986 `web_audit` cegnel `NULL` volt a `companies`
    ket mezoje -- pedig az adat vegig ott allt a keresokifejezesben, amit mi
    magunk allitottunk ossze (`SerpSearch.kifejezesek()`).
    """
    if not iparag or not (term or "").strip():
        return ""
    maradek = term[len(iparag):].strip()
    return maradek if maradek and len(maradek) < 40 else ""


def _cegadat_frissites(cur, company_id, a: Audit) -> None:
    """Iparag, varos es a "nagy ceg" cimke -- minden agon ugyanugy.

    ⚠️ AZ IPARAG ES A VAROS CSAK AKKOR IRODIK BE, HA MEG URES (`coalesce`).
    Egy Mapsrol szarmazo iparag pontosabb, mint amit mi a keresokifejezesbol
    vezetunk le -- azt nem irhatjuk felul csendben.
    """
    cur.execute(
        """update companies
              set industry = coalesce(industry, nullif(%s, '')),
                  city = coalesce(city, nullif(%s, ''))
            where id = %s""",
        (a.iparag, varos_a_kifejezesbol(a.term, a.iparag), company_id))
    if a.nagy_ceg:
        labels.set_label(cur, company_id, "nagy_ceg_gyanu", {"jel": a.nagy_ceg})
    else:
        labels.clear_label(cur, company_id, "nagy_ceg_gyanu")


def _polcra(row, indok: str, cimke: str, a: Audit) -> None:
    """`scored` allapot -- POLC, NEM KUKA.

    A ceg megmarad minden adataval; ha kesobb uj szog kerul a rendszerbe, egy
    `webaudit --all` futas visszahozza. Ezert mentjuk el a jeleket akkor is,
    ha egyik szog kapuja sem nyilt ki.
    """
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """update companies
                  set status = 'scored', status_note = %s,
                      audit_angle = null, audit_signals = %s,
                      audit_evidence = %s, audit_checked_at = now()
                where id = %s""",
            (indok[:200], db.Json(a.as_json()), evidence(a, ""), row["id"]))
        labels.set_label(cur, row["id"], cimke, {"indok": indok})
        _cegadat_frissites(cur, row["id"], a)
        _bonusz(cur, row, 0)


def _atvezet(row, a: Audit, valasztott: str, mondat: str, kesz: bool) -> None:
    """A nyertes szog atvezetese: kampany + nyitomondat EGYSZERRE.

    ⚠️ A KETTO EGYUTT ALKOT EGY LEVELET. Elesben latszott a 8.3-nal
    (2026-08-26): a ceg megkapta az uj kampanyt, de a `personalization`
    mezoben egy korabbi szogbol szuletett mondat maradt -- a level masrol
    szolt, mint a nyitomondata. Itt ugyanez all fenn, mert egy `--all` futas
    atsorolhat egy ceget `seo`-rol `modern`-re.
    """
    kampany = WEB_AUDIT_KAMPANYOK[valasztott]
    allapot = "ready" if kesz else "scored"
    osszegzes = (f"Weboldal-audit | {valasztott} | {evidence(a, valasztott)}")[:300]

    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            update companies
               set status = %s,
                   campaign = %s,
                   best_offer = coalesce(best_offer, 'website'),
                   personalization = %s,
                   signal_summary = %s,
                   status_note = %s,
                   audit_angle = %s,
                   audit_signals = %s,
                   audit_evidence = %s,
                   audit_checked_at = now()
             where id = %s
            """,
            (allapot, kampany, mondat, osszegzes,
             None if kesz else "az audit atment, de nincs email cim",
             valasztott, db.Json(a.as_json()), evidence(a, valasztott),
             row["id"]))

        if kesz:
            labels.clear_label(cur, row["id"], "contact_missing")
            labels.clear_label(cur, row["id"], "audit_no_angle")
            labels.clear_label(cur, row["id"], "personalization_missing")
        else:
            labels.set_label(cur, row["id"], "contact_missing",
                             {"campaign": kampany})

        _szogek_mentese(cur, row["id"], a, valasztott)
        _cegadat_frissites(cur, row["id"], a)
        _bonusz(cur, row, min(a.pont(valasztott), 30))


def _szogek_mentese(cur, company_id, a: Audit, valasztott: str) -> None:
    """MINDEN kategoria elmentese, nem csak a nyertese.

    A megorzo leadmodell szerint a tobbi irany nem vesz el: ha a felhasznalo
    kesobb mas kampannyal akarja megkeresni ugyanezt a ceget, itt megvan,
    mit talaltunk -- ujra-letoltes nelkul.
    """
    cur.execute("delete from opportunity_angles where company_id = %s "
                "  and model = 'rule:webaudit'", (company_id,))
    cur.execute("select coalesce(max(rank), 0) as r from opportunity_angles "
                " where company_id = %s", (company_id,))
    rank = int(cur.fetchone()["r"])
    for kat in SORREND:
        jelek = a.jelek(kat)
        if not jelek:
            continue
        rank += 1
        cur.execute(
            """
            insert into opportunity_angles
              (company_id, rank, angle_type, pain, claim, quote, score,
               confidence, selected, model)
            values (%s, %s, 'website', %s, %s, %s, %s, 1.0, %s, 'rule:webaudit')
            on conflict (company_id, rank) do update
               set angle_type = excluded.angle_type, pain = excluded.pain,
                   claim = excluded.claim, quote = excluded.quote,
                   score = excluded.score, selected = excluded.selected,
                   model = excluded.model
            """,
            (company_id, rank, f"web audit: {kat}",
             personalization(a, kat)[:500],
             ", ".join(j.kulcs for j in jelek)[:500],
             min(a.pont(kat), 100), kat == valasztott))


def _bonusz(cur, row, uj: float) -> None:
    """⚠️ IDEMPOTENS: regi bonusz le, uj bonusz fel.

    A `signal_score` KUMULATIV. `signal_score + 20` alakban irva minden
    ujrafuttatas (`--all`) ujra hozzaadna, es a rangsor csendben elromlana --
    pontosan az a hiba, amit a `financials.bonus` / `webshop._bonusz_ujraszamol`
    mar egyszer megtanitott.
    """
    regi = float(row["audit_bonus"] or 0)
    if float(uj) == regi:
        return
    cur.execute(
        """update companies
              set audit_bonus = %s,
                  signal_score = greatest(coalesce(signal_score, 0) - %s + %s, 0)
            where id = %s""",
        (uj, regi, uj, row["id"]))


def _riport(stats: AuditStats, dry: bool) -> None:
    print(f"\nvizsgalt: {stats.vizsgalt}   READY: {stats.ready}   "
          f"nincs email: {stats.nincs_email}   nincs szog: {stats.nincs_szog}")
    print(f"  versenytars: {stats.versenytars}   nem ceg: {stats.nem_ceg}   "
          f"nincs letoltott oldal: {stats.nincs_cache}   "
          f"nem ertekelheto: {stats.nem_ertekelheto}")
    if stats.szogek:
        print("\n  " + "   ".join(
            f"{WEB_AUDIT_KAMPANYOK[k]}: {n}" for k, n in sorted(stats.szogek.items())))
    for sor in stats.lista[:30]:
        print(f"  {sor}")
    if stats.szogek:
        print("\n  ⚠️ A HAROM SABLON MEG VAZLAT. Amig nincsenek benne a")
        print("     contract.APPROVED_CAMPAIGNS listaban, ezek a leadek NEM")
        print("     exportalodnak. Lasd: TEENDOK.md")
    if dry:
        print("\n  [SZARAZ FUTAS -- semmit nem irtam a DB-be]")
