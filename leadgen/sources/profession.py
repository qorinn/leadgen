#!/usr/bin/env python3
"""Profession.hu allashirdetes-forras (9. szakasz).

    kereses -> hirdetesek -> ceg -> DOMAIN FELOLDAS -> companies

════════════════════════════════════════════════════════════════════════════
A 0.3 ELOTESZT EREDMENYE (2026-08-22, `solidcode/profession-hu-scraper`)

A terv kotelezove teszi, hogy a forrast MERESSEL ellenorizzuk, mielott
epitenenk ra. Amit meresre kaptunk (5-os lekerdezes, "szervizkoordinator",
Budapest -> 2 talalat, $0.005):

  ✅ `description`      MEGVAN, TELJES SZOVEG (1978 karakter az elso talalatnal)
                        Szo szerint benne: "Munkalapok felvetele, kezelese es
                        nyomon kovetese", "Kapcsolattartas a szerelokkel",
                        "adminisztracio elvegzese" -- pontosan az a fajdalom-jel,
                        amit az engine keres.
     FIGYELEM: csak `includeDetails=True` mellett! Enelkul csak a cim jon.

  ✅ `companyName`, `location`, `postedAt`, `url`  -- mind megvan
  ❌ `website` / `domain`  -- NINCS. A ceg weboldala SEHOL nem szerepel.
     A `companyProfileUrl` a profession.hu sajat profiloldalara mutat, es
     azon sincs kulso link (ellenorizve: 0 kulso link a HTML-ben).

Vagyis az engine mukodokepes, de a DOMAIN FELOLDAS valodi munka -- nem
"kiolvassuk a valaszbol".

════════════════════════════════════════════════════════════════════════════
A DOMAIN FELOLDAS LEPCSOI (terv 9/4, bovitve 2026-09-05, szukitve 09-07)

Olcsotol a dragaig, es az elso talalat nyer:

  1. A HIRDETES SZOVEGEBEN levo URL           -- ingyen
  2. `name_key` egyezes a mar ismert cegekkel -- ingyen
  3. Google SEARCH a cegnevre                 -- ~$0.0005/ceg
  4. Google MAPS lekerdezes a cegnevre        -- ~$0.005/ceg

A Search azert elozi meg a Mapset, mert TIZEDANNYIBA kerul es magasabb a
talalati aranya: a Maps-hez Google Cegprofil kell, a Search barmit megtalal,
ami indexelve van.

⚠️ MINDKET FIZETOS LEPCSO TALALGAT, ezert mindketto atmegy a
`_ceg_e_az_oldal()` ellenorzesen -- lasd annak a docstringjet: ellenorzes
nelkul a "24/7 Hungary Zrt." a `24.hu` hirportalt kapta volna domainkent.

⚠️ KIVETT LEPCSO (2026-09-07, felhasznaloi dontes): a DOMAIN-KITALALAS
(`_domain_talalgatas`, `KITALALAS_AKTIV = False`). A kod megmaradt, de nem
fut. Az ok: az a lepcso nem KERESTE a ceget, hanem ELOALLITOTT egy domaint a
nevbol -- es ha a kitalalt domain letezett es a cegnev szavai szerepeltek
rajta, atment az ellenorzesen. Elesben a "Profession Services" igy kapta a
`professionservices.hu`-t, es a kontakt vegul a SAJAT leadforrasunk
ugyfelszolgalata lett. Reszletek a fuggveny docstringjeben.

Ha egyik sem talal: a ceg BEKERUL `status='error'` allapotban, `name_key`
kulccsal. NEM VESZ EL -- a terv kifejezetten ezt irja elo. Kesobb egy masik
forras (vagy kezi kiegeszites) megadhatja a domaint, es a lead feleled.

MIERT NEM A GOOGLE MAPS AZ ELSO: mert penz. Egy 200 hirdeteses backfill
$1 lenne csak a feloldasra -- miközben a cegek egy resze mar ismert, vagy
a hirdetes szovegeben ott a weboldal.
"""
from __future__ import annotations

import re
from typing import Any

import httpx
from selectolax.parser import HTMLParser

from .. import (blocklist, db, engines, enrich, labels, normalize,
                pricing, storage)
from ..engines import EngineDef
from . import apify, gyujtes

ACTOR = "solidcode/profession-hu-scraper"
SOURCE_TYPE = "profession"

# A hirdetes szovegeben elofordulo weboldal. A profession.hu sajat linkjeit
# es a kozossegi oldalakat nem vesszuk figyelembe.
_URL_MINTA = re.compile(r"\b((?:https?://)?(?:www\.)?[a-z0-9][a-z0-9-]*\.[a-z]{2,}(?:\.[a-z]{2,})?)\b", re.I)
_URL_TILTOTT = ("profession.hu", "gmail.com", "freemail.hu", "citromail.hu")


def _domain_a_szovegbol(szoveg: str, cegnev: str) -> str | None:
    """1. lepcso: a hirdetes szovegeben szereplo weboldal. Ingyen.

    Csak akkor fogadjuk el, ha a domain "hasonlit" a cegnevre -- kulonben egy
    veletlen emlitett oldal (partner, szoftvernev) lenne a ceg domainje.
    """
    kulcs = normalize.normalize_company_name(cegnev) or ""
    szavak = {sz for sz in kulcs.split() if len(sz) >= 4}
    if not szavak:
        return None

    for talalat in _URL_MINTA.findall(szoveg or ""):
        domain = normalize.normalize_domain(talalat)
        if not domain or domain in _URL_TILTOTT or blocklist.is_platform(domain):
            continue
        torzs = normalize.strip_accents(domain.split(".")[0].lower())
        # A cegnev valamelyik szava szerepeljen a domainben (vagy forditva).
        if any(sz in torzs or torzs in sz for sz in szavak):
            return domain
    return None


def _domain_a_dbbol(cegnev: str, varos: str | None) -> str | None:
    """2. lepcso: mar ismerjuk ezt a ceget? Ingyen.

    A `name_key` a normalizalt cegnev (jogi forma nelkul, ekezettelenul) --
    ugyanaz a kulcs, amit a blocklist.company_key hasznal.
    """
    kulcs = normalize.normalize_company_name(cegnev)
    if not kulcs:
        return None
    rows = db.query(
        "select normalized_domain from companies "
        " where name_key = %s and normalized_domain is not null limit 2",
        (kulcs,))
    # Ha ket kulonbozo ceg is ugyanazon a neven fut, NEM talalgatunk.
    if len(rows) == 1:
        return rows[0]["normalized_domain"]
    return None


# Ceges/foldrajzi toltelekszavak, amik a cegnevben szerepelnek, de a ceg
# SAJAT oldalan gyakran nincsenek kiirva. Ha ezeket is megkovetelnenk, helyes
# domaineket utasitanank el -- merve: `melonapp.hu` a "technology"-n,
# `menziesaviation.hu` a "hungary"-n bukott el.
#
# ⚠️ IPARAGI szo (autojavito, szerviz, marketing) SZANDEKOSAN NINCS itt: az a
# megkulonbozteto resz egyik fele, es pont az akadalyozza meg, hogy egy
# VERSENYTARS oldalat fogadjuk el (lasd a docstring `greenpowergarage.hu`
# peldajat).
_ALTALANOS_NEVRESZ = {
    "hungary", "hungaria", "magyarorszag", "magyar", "budapest",
    "international", "global", "europe", "european", "eu",
    "group", "holding", "holdings", "company", "corporation",
    "technology", "technologies", "tech", "systems", "system",
    "solutions", "solution", "services", "service", "consulting",
    "invest", "investment", "partners", "team",
}


class TechnikaiHiba(RuntimeError):
    """Kulso szolgaltatas hibaja a feloldas kozben.

    ⚠️ EZ NEM AZ, HOGY "nincs talalat". Ez azt jelenti, hogy MEG SEM TUDTUK
    KERDEZNI -- Apify-kimaradas, halozati zavar, idotullepes.

    Miert kell kulon kivetel: a ket fizetos lepcso korabban `except
    Exception: return None`-t hasznalt, tehat egy Apify-kimaradas
    MEGKULONBOZTETHETETLEN volt attol, hogy megkerestuk es nem talaltuk.
    Egy szamlalo, ami a kettot egybeveszi, harom rossz napon vegleg kiejtene
    egy tokeletesen feloldhato ceget -- csendben.
    """


def _megkulonbozteto_szavak(cegnev: str) -> list[str]:
    """A cegnev azon szavai, amik TENYLEG azonositjak a ceget.

    Toltelek nelkul (`_ALTALANOS_NEVRESZ`), 3 karakter felett. Ha ez ures,
    a nevbol elvileg sem lehet megtalalni a ceget -- lasd
    `azonosithato_a_nevbol()`.
    """
    alap = normalize.normalize_company_name(cegnev) or ""
    return [w for w in alap.split()
            if len(w) >= 3 and w not in _ALTALANOS_NEVRESZ]


def azonosithato_a_nevbol(cegnev: str) -> bool:
    """Van-e ertelme egyaltalan elkezdeni a feloldast?

    Ez DETERMINISZTIKUS: ugyanaz a nev holnap is ugyanezt a valaszt adja.
    Ezert ha `False`, az ujraprobalas nem "meg egy esely", hanem garantaltan
    ugyanaz az eredmeny -- csak fizetunk erte megegyszer.

    Peldak a valos adatbol: `24/7 Hungary Zrt.` -> a "hungary" toltelek, a
    "24" es a "7" harom karakter alatt van, tehat nem marad semmi. Ellenorzes
    nelkul ez a ceg a `24.hu` hirportalt kapta volna.
    """
    return bool(_megkulonbozteto_szavak(cegnev))


def _ceg_e_az_oldal(domain: str, cegnev: str) -> bool:
    """Tenyleg EZE a cege ez a domain? Ingyen -- a sajat crawlerunkkel.

    ⚠️ EZ A LEPCSO NEM ELHAGYHATO, es nem is kozmetika. A 3. es 4. lepcso
    egyarant TALALGAT: a domain-kitalalas nevbol epit cimet, a Google Search
    pedig egy talalati listat ad. Mindketto adhat mas ceget.

    Merve (2026-09-05, a 32 beragadt cegen):
      - ellenorzes NELKUL a "24/7 Hungary Zrt." -> `24.hu` lett (hirportal)
      - a "Palla Autojavito Kft." Search-talalatai kozott a #3 egy MASIK
        autoszerviz volt (`greenpowergarage.hu`)

    Egy rossz domain nem "hianyzo adat", hanem AKTIV KAR: lecrawloljuk egy
    idegen ceg oldalat, az o cimeit vesszuk fel kapcsolatnak, es VEGUL NEKIK
    kuldunk levelet a mi leadunk neveben.

    A SZABALY A 21 MAR FELOLDOTT CEG MERESEBOL SZULETETT (2026-09-05), nem
    elmeletbol. Ket korabbi, szigorubb valtozat MEGBUKOTT valos adaton:

      "minden szo szerepeljen"  -> elutasitotta a `melonapp.hu`-t, mert a
          "Melon HR Technology Kft." nevbol a "technology" szo nincs az
          oldalon. Ugyanigy bukott a `menziesaviation.hu` a "hungary"-n.
          A ceges nevekben levo ALTALANOS szavak (Hungary, Technology,
          Services, Group) gyakran nincsenek kiirva a sajat oldalon.

      "legyen benne a <title>-ben" -> elutasitotta a `vizmuvek.hu`-t, aminek
          a cime "Ugyintezes - Kezdolap". Sok ceg cimeben egyaltalan nincs
          cegnev.

    Egy "legalabb a fele egyezzen" valtozat is MEGBUKOTT: a "Palla
    Autojavito Kft."-t elfogadta a `greenpowergarage.hu`-ra, mert az
    "autojavito" szo egy MASIK autoszerviz oldalan is ott van. Az iparagi
    szo tehat barmely versenytarsra illeszkedik -- pont a legveszelyesebb
    eset.

    A MOSTANI szabaly: eldobjuk a ceges/foldrajzi toltelekszavakat
    (`_ALTALANOS_NEVRESZ`), es a MARADEK MINDEGYIKE szerepeljen az oldal
    szovegeben. Igy a megkulonbozteto resz ("palla", "melon", "menzies")
    kotelezo, a toltelek ("technology", "hungary") viszont nem.
    """
    kulcsszavak = _megkulonbozteto_szavak(cegnev)
    if not kulcsszavak:
        # Csak toltelekbol allo nev ("24/7 Hungary") -- domain alapjan nem
        # azonosithato, ezert NEM talalgatunk.
        return False

    try:
        with httpx.Client(timeout=10, follow_redirects=True,
                          headers=enrich.FEJLECEK) as c:
            r = c.get(f"https://{domain}")
        if r.status_code >= 400:
            return False
        szoveg = normalize.strip_accents(
            enrich._text_of(HTMLParser(r.text))).lower()
    except Exception:  # noqa: BLE001
        return False

    domain_szoveg = normalize.strip_accents(domain.lower())
    return all(w in szoveg or w in domain_szoveg for w in kulcsszavak)


# ⚠️ A DOMAIN-KITALALAS KI VAN VEVE A FOLYAMATBOL (2026-09-07, felhasznaloi
# dontes). A fuggveny SZANDEKOSAN megmarad -- lasd a docstringjet, hogy miert.
KITALALAS_AKTIV = False


def _domain_talalgatas(cegnev: str) -> str | None:
    """A domain kitalalasa a CEGNEVBOL. Ingyen.

    ⚠️ EZ A LEPCSO JELENLEG NEM FUT (`KITALALAS_AKTIV = False`).

    MIERT VOLT BENNE: a magyar kkv-k domainje gyakran a cegnev ekezet
    nelkuli, egybeirt alakja (`Auto Palace Buda Kft.` -> `autopalacebuda.hu`).
    Merve a 32 beragadt cegen: 9 talalat (28%), nulla koltseggel, es olyan
    cegeknel is, amiket a Google Maps nem ismer.

    MIERT VETTUK KI: a `_ceg_e_az_oldal()` ellenorzes NEM eleg eros ehhez a
    lepcsohoz. A talalgatas ugyanis nem "megkeresi a ceget", hanem ELOALLIT
    egy domaint a nevbol -- es ha az a domain LETEZIK es a cegnev szavai
    veletlenul szerepelnek rajta, atmegy az ellenorzesen.

    ELES ESET, ami a dontest kivaltotta: a "Profession Services" nevbol
    `professionservices.hu` lett, az oldalon szerepelt a "profession" es a
    "services" szo, tehat atment. A kontakt viszont a
    `ugyfelszolgalat@profession.hu` cim lett -- vagyis a SAJAT
    leadforrasunk ugyfelszolgalatanak kuldtunk volna hideg levelet.

    A masik ket lepcso (Google Search, Google Maps) ezt nem tudja
    elkovetni: azok LETEZO talalati listabol valasztanak, nem allitanak elo
    domaint. Fizetosek, de nem talalnak ki cegeket.

    VISSZAKAPCSOLAS: `KITALALAS_AKTIV = True`. Elotte viszont erdemes
    szigoritani -- pl. megkovetelni, hogy a domain torzse a cegnev
    MEGKULONBOZTETO reszet tartalmazza (`_megkulonbozteto_szavak`), ne csak
    barmelyik szavat.
    """
    if not KITALALAS_AKTIV:
        return None
    alap = normalize.normalize_company_name(cegnev) or ""
    szavak = alap.split()
    if not szavak:
        return None
    egybe = "".join(szavak)
    jeloltek = [f"{egybe}.hu", f"{egybe}.com"]
    if len(szavak) > 1:
        jeloltek.append("-".join(szavak) + ".hu")

    for domain in jeloltek:
        if blocklist.is_platform(domain):
            continue
        if _ceg_e_az_oldal(domain, cegnev):
            return domain
    return None


# Az OLCSO Search actor. A hivatalos `apify/google-search-scraper` ugyanezt
# adja, de $4.50/1000 kereses helyett ez $0.50/1000 -- KILENCSZER olcsobb, es
# merve negyszer gyorsabb (10 mp vs 43 mp). Ugyanazt a domaint talalta meg a
# teszteseteken (2026-09-05).
SEARCH_ACTOR = "scraperlink/google-search-results-serp-scraper"


def _domain_a_searchbol(cegnev: str, varos: str | None) -> str | None:
    """4. lepcso: Google Search a cegnevre. ~$0.0005/ceg.

    MIERT A MAPS ELOTT: a Maps-hez Google Cegprofil kell, ES abban kitoltott
    weboldal. Egy B2B ceg (ipari beszallito, szoftvercég, nagykereskedes)
    gyakran nincs is a Mapsen -- a nevere kereseskor viszont az elso talalat
    a sajat oldala. Merve 6 cegen: 5-nel az #1 talalat a ceg sajat domainje
    volt. Raadasul tizedannyiba kerul, mint a Maps ($0.0005 vs $0.005).

    A talalati lista NAGY RESZE katalogus (`nemzeticegtar`, `ceginformacio`,
    `profession.hu`) -- ezeket a `blocklist` szuri. Ami marad, az MEG MINDIG
    csak jelolt: a `_ceg_e_az_oldal()` dont rola.
    """
    kereses = f"{cegnev} {varos or ''}".strip()
    try:
        items = apify.run_actor(SEARCH_ACTOR, {
            "keyword": kereses,
            "limit": "10",
            "country": "HU",
            "hl": "hu",
        }, timeout=300, verbose=False)
    except Exception as exc:  # noqa: BLE001
        # NEM `return None`: az azt jelentene, hogy "megkerestuk, nincs".
        # Egy Apify-kimaradas nem bizonyit semmit a cegrol.
        raise TechnikaiHiba(f"google search: {type(exc).__name__}: {exc}") from exc

    for item in items or []:
        for talalat in (item.get("results") or []):
            domain = normalize.normalize_domain(
                talalat.get("link") or talalat.get("url") or "")
            if not domain or blocklist.is_platform(domain):
                continue
            if _ceg_e_az_oldal(domain, cegnev):
                return domain
    return None


def _domain_a_mapsbol(cegnev: str, varos: str | None) -> str | None:
    """5. lepcso: Google Maps lekerdezes. FIZETOS (~$0.005/ceg).

    Csak akkor fut, ha a hivo oldal kifejezetten kerte (`--resolve-maps`).

    ⚠️ EZ IS ATMEGY A `_ceg_e_az_oldal()` ELLENORZESEN (2026-09-05 ota).
    Korabban nem: azt feltetelezteuk, hogy a Google Cegprofilban szereplo
    weboldal hiteles. Elesben megcafolodott -- a Maps NEM a pontos ceget
    talalja meg, hanem a legjobban illeszkedo HELYET:

        "BSJI 23 Kft."      -> budapest.hu   (Budapest fovaros oldala!)
        "Profession Services" -> profession.hu (a SAJAT forrasunk)
        "BP BSC"            -> bp.com        (British Petroleum)
        "MADS - Marton Aron Iskolaszovetkezet" -> mads.hu

    Egyik sem "hianyzo adat", hanem AKTIV KAR: lecrawloltuk volna oket, es
    az o cimeikre ment volna level. Merve ugyanaznap: a Maps negy talalatabol
    NEGY bukott meg az ellenorzesen.
    """
    kereses = f"{cegnev} {varos or 'Hungary'}".strip()
    try:
        items = apify.run_actor("compass/crawler-google-places", {
            "searchStringsArray": [kereses],
            "maxCrawledPlacesPerSearch": 1,
            "language": "hu",
        }, timeout=300, verbose=False)
    except Exception as exc:  # noqa: BLE001
        raise TechnikaiHiba(f"google maps: {type(exc).__name__}: {exc}") from exc
    for it in items or []:
        domain = normalize.normalize_domain(it.get("website") or "")
        if not domain or blocklist.is_platform(domain):
            continue
        if _ceg_e_az_oldal(domain, cegnev):
            return domain
    return None


def _feloldas(hirdetes: dict, maps: bool) -> tuple[str | None, str]:
    """Az OT lepcso egymas utan, OLCSOTOL A DRAGAIG. (domain, honnan).

    Az elso talalat nyer, tehat a dragabb lepcso csak akkor fut, ha az
    olcsobb nem talalt. A `maps` kapcsolo a KET FIZETOS lepcsore vonatkozik
    (4-5): a hivo oldal igy tudja koltseg nelkul futtatni az egeszet.

        1. hirdetes szovege     ingyen
        2. mar ismert cegnev    ingyen
        3. domain-kitalalas     ingyen      (~28%, merve 2026-09-05)
        4. Google Search        $0.0005     (a maradek nagy resze)
        5. Google Maps          $0.005      (vegso tartalek)

    MIERT VAN A SEARCH A MAPS ELOTT: tizedannyiba kerul, es magasabb a
    talalati aranya -- a Maps-hez Google Cegprofil kell, a Search viszont
    barmit megtalal, ami indexelve van. A Maps ott er tobbet, ahol a ceg
    fizikai uzlet/telephely (szerviz, etterem, bolt); ezert marad utolsonak,
    nem esik ki.
    """
    cegnev = hirdetes.get("companyName") or ""
    varos = hirdetes.get("addressLocality") or hirdetes.get("location")
    szoveg = " ".join(str(hirdetes.get(k) or "") for k in
                      ("description", "responsibilities", "requirements"))

    d = _domain_a_szovegbol(szoveg, cegnev)
    if d:
        return d, "hirdetes szovege"
    d = _domain_a_dbbol(cegnev, varos)
    if d:
        return d, "mar ismert ceg"
    d = _domain_talalgatas(cegnev)
    if d:
        return d, "domain-kitalalas"
    if maps:
        # Az INGEST szamara egy technikai hiba ugyanaz, mint a "nem talaltam":
        # a hirdetes akkor is bekerul, a ceg `error` allapotba megy, es a
        # `resolve-domains` kesobb ugyis utoleri. A megkulonboztetes CSAK ott
        # szamit, ahol szamlalo van -- lasd `resolve_pending()`.
        try:
            d = _domain_a_searchbol(cegnev, varos)
            if d:
                return d, "google search"
        except TechnikaiHiba:
            pass
        try:
            d = _domain_a_mapsbol(cegnev, varos)
            if d:
                return d, "google maps"
        except TechnikaiHiba:
            pass
    return None, "nem sikerult"


# ─── Az ingest ─────────────────────────────────────────────────────────────

def _mar_futott(engine: EngineDef, refresh_days: int) -> set[tuple[str, str]]:
    """Mely (kifejezes + telepules) parosok futottak le a friss ablakban.

    KET SZINTU ISMETLODES-VEDELEM VAN, ES A KETTO MAS:

      REKORD-szint (`sources` UNIQUE)  -- ugyanaz a HIRDETES nem kerul be
                                         ketszer. Ez mindig aktiv.
      LEKERDEZES-szint (`source_runs`) -- ugyanaz a KERESES nem FUT LE ujra
                                         a friss ablakon belul. Ez sporol.

    A masodik nelkul a napon belul megismetelt futas ujra kifizetne az
    Apify-lekerdezest, hiaba nem lenne belole egyetlen uj hirdetes sem.
    (Merve: a 9. szakasz eles tesztjenek 2. futasa $0.01-be kerult ugy, hogy
    0 uj hirdetest hozott. Ezt a hianyt a felhasznalo kerdese talalta meg.)

    MIERT 1 NAP AZ ALAPERTELMEZES, ES NEM 30 (mint a Mapsnel): allashirdetes
    NAPONTA jelenik meg uj. A Maps-nel egy cegkereses eredmenye hetekig
    ugyanaz, itt viszont pont a frissesseg a lenyeg.
    """
    # A kifizetett-de-feldolgozatlan kereseseket is kizarjuk: az adatukat a
    # `potlas` hozza be INGYEN, ujravasarlas nelkul. (Amig a potlas nem
    # ismerte a profession rekordjait, ez a kapcsolo `False` volt -- kulonben
    # egy elszallt futas adata beragadt volna.)
    return gyujtes.mar_lefutott(engine.key, (ACTOR,), refresh_days)


def ingest(engine: EngineDef, max_results: int = 50, dry: bool = False,
           location: str = "", terms: tuple[str, ...] = (),
           resolve_maps: bool = False, refresh_days: int = 1,
           force: bool = False, verbose: bool = True) -> dict:
    """Hirdetesek betoltese. KET SZINTEN inkrementalis (lasd `_mar_futott`)."""
    kifejezesek = terms or _alapkifejezesek(engine)
    stats = {"lekerdezes": 0, "talalat": 0, "uj_hirdetes": 0, "mar_ismert": 0,
             "uj_ceg": 0, "domain_nelkul": 0, "kihagyva": 0, "kihagyott_kereses": 0}

    futott = set() if force else _mar_futott(engine, refresh_days)
    varo = [k for k in kifejezesek if (k, location) not in futott]
    stats["kihagyott_kereses"] = len(kifejezesek) - len(varo)

    if dry:
        print(f"[SZARAZ] {len(varo)} kifejezes futna, max {max_results} talalat:")
        for k in varo:
            print(f"    {k!r} @ {location or 'orszagos'}")
        if stats["kihagyott_kereses"]:
            print(f"\n  {stats['kihagyott_kereses']} kereses KIHAGYVA: "
                  f"{refresh_days} napon belul mar lefutott.")
            print("  Ha megis kell: --force vagy --refresh-days 0")
        print("\n  Ez NEM kolt. Eles futas: a --dry nelkul.")
        return stats

    if not varo:
        print(f"Minden kereses lefutott mar {refresh_days} napon belul -- "
              f"nem koltunk.")
        print("  Holnap ujra futtathato, vagy most: --force")
        return stats

    forras = _forras(resolve_maps=resolve_maps, verbose=verbose)
    lekerdezesek = [gyujtes.Lekerdezes(term=k, location=location) for k in varo]
    gyujtes.futtat(forras, engine, lekerdezesek, max_results, stats, verbose=verbose)

    if verbose:
        _riport(stats)
    return stats


def _forras(resolve_maps: bool, verbose: bool) -> gyujtes.Forras:
    """A forras-leiro. Az `ingest` ES a `potlas` is ezt hasznalja."""
    return gyujtes.Forras(
        # A Profession fix `profession` erteket ir a `sources.source_type`-ba
        # (a Maps az engine kulcsat) -- a ket konvencio elter, es a DB-ben mar
        # mindketto benne van.
        source_type=SOURCE_TYPE,
        actor=ACTOR,
        # Egyetlen actor van; a Maps futasai NEM szamitanak elvegzett
        # allashirdetes-keresesnek, ezert nem kerulnek ide.
        rokon_actorok=(ACTOR,),
        id_mezok=("jobId", "id", "positionId", "professionId"),
        url_prefix="profession",
        payload=lambda lek, maradek: {
            "searchQuery": lek.term,
            "includeDetails": True,      # ⚠️ ENELKUL NINCS `description`
            "descriptionFormat": "text",
            "maxResults": min(maradek, 50),
            **({"location": lek.location} if lek.location else {}),
        },
        elokeszit=lambda rekordok: _domaineket_felold(rekordok, resolve_maps, verbose),
        feldolgoz=_ceghez_kapcsol,
    )


def potlas(engine: EngineDef, dry: bool = False) -> dict:
    """A mar kifizetett, de ceghez nem kotott hirdetesek feldolgozasa.

    ⚠️ `resolve_maps=False`, KOTELEZOEN. A potlas igerete az, hogy INGYEN
    fut -- barmikor, kockazat nelkul ujrafuttathato, es a napi lancban minden
    nap fut. A feloldas ingyenes lepcsoi (hirdetes szovege, mar ismert ceg)
    itt is lefutnak; a fizetos lepcsokre a kulon `resolve-domains` parancs
    valo, ami a CEGEKBOL indul, nem a hirdetesekbol.
    """
    return gyujtes.potlas(_forras(resolve_maps=False, verbose=True), engine,
                          dry=dry,
                          cimke=lambda nyers: str(nyers.get("companyName") or "?"))


def _alapkifejezesek(engine: EngineDef) -> tuple[str, ...]:
    from ..engines import _OPS_PAIN_SEARCHES
    return _OPS_PAIN_SEARCHES


def _domaineket_felold(rekordok: list[gyujtes.NyersRekord], maps: bool,
                       verbose: bool) -> None:
    """A domain feloldasa MINDEN rekordra -- a TRANZAKCION KIVUL.

    ⚠️ MIERT NEM A `_ceghez_kapcsol`-BAN, AHOL KORABBAN VOLT: a feldolgozas
    most egy ujrajatszhato tranzakcioban fut (`db.tranzakcio`), mert a gep
    elalhat kozben. A `_feloldas` viszont `--resolve-maps` mellett FIZETOS
    Apify-hivas -- egy visszajatszas ujra kifizetne. A lassu, kulso munka
    ezert a tranzakcio ele kerult.

    Ez egyben azt a szabalyt is helyreallitja, ami a Mapsnel mar all: nincs
    nyitott DB-kapcsolat egy halozati hivas alatt.
    """
    # Amit mar ceghez kotottunk, arra NEM koltunk feloldast. A `uj_forras`
    # jelzes onmagaban nem eleg: egy ismert hirdetes lehet meg kotetlen is.
    regiek = [r.source_id for r in rekordok if not r.uj_forras]
    mar_kotott = set()
    if regiek:
        mar_kotott = {
            r["id"] for r in db.query(
                "select id from sources "
                " where id = any(%s) and company_id is not null", (regiek,))
        }

    for rekord in rekordok:
        if rekord.source_id in mar_kotott:
            rekord.extra["mar_kotott"] = True
            continue
        cegnev = (rekord.adat.get("companyName") or "").strip()
        if not cegnev:
            continue

        # A legkorabbi adatalapu kapu: az Apify-hirdetest mar megkaptuk, de
        # domainfeloldasra, crawlra es AI-ra meg egy fillert sem koltottunk.
        # Korabban ugyanez csak `_ceghez_kapcsol`-ban futott, mikozben ez az
        # elokeszito mar elotte kifizethette a Google/Maps feloldast.
        indok = engines.ops_pain_nem_relevans(
            cegnev,
            rekord.adat.get("category") or "",
            rekord.adat.get("title") or "",
            rekord.adat.get("description") or "",
            rekord.adat.get("responsibilities") or "",
        )
        if indok:
            rekord.extra["nem_celcsoport"] = indok
            if verbose:
                print(f"    ⃠ {cegnev[:34]:<36} {indok[:55]}")
            continue
        domain, honnan = _feloldas(rekord.adat, maps)
        rekord.extra["domain"] = domain
        rekord.extra["honnan"] = honnan
        if verbose:
            # A KIIRAS IS IDE TARTOZIK: a tranzakcion belulrol egy
            # visszajatszas megismetelne ugyanazokat a sorokat.
            jel = "✅" if domain else "❔"
            print(f"    {jel} {cegnev[:34]:<36} "
                  f"{domain or '(nincs domain)':<24} {honnan}")


def _ceghez_kapcsol(cur, rekord: gyujtes.NyersRekord, resz: dict) -> None:
    """Egy kifizetett hirdetesbol ceg. CSAK DB-muvelet.

    ⚠️ IDE NEM JOHET HALOZATI HIVAS: a `gyujtes.futtat` ezt ujrajatszhato
    tranzakcioban futtatja. A feloldas mar megtortent (`_domaineket_felold`),
    az eredmenye a `rekord.extra`-ban var.
    """
    def _szamlal(kulcs: str) -> None:
        resz[kulcs] = resz.get(kulcs, 0) + 1

    if rekord.extra.get("mar_kotott"):
        _szamlal("mar_ismert")
        return

    cegnev = (rekord.adat.get("companyName") or "").strip()
    if not cegnev:
        cur.execute(
            """
            update sources set processing_status = 'unmatched',
                               processing_note = 'hianyzik a cegnev'
             where id = %s
            """,
            (rekord.source_id,),
        )
        _szamlal("kihagyva")
        if rekord.uj_forras:
            _szamlal("uj_hirdetes")
        return

    if rekord.uj_forras:
        _szamlal("uj_hirdetes")

    # ═══ CELCSOPORT-KAPU ══════════════════════════════════════════════════
    #
    # ⚠️ ITT ALL, ES NEM KESOBB, MERT INNENTOL PENZBE KERUL: a ceg letrejotte
    # utan jon a domain-feloldas (Apify, ~$0.005/ceg), az enrichment es a
    # `score.py` AI-hivasa. Egy egyetemre vagy egy fuvarozo cegre koltott
    # feloldas akkor is elveszett penz, ha a levél sosem megy ki.
    #
    # ⚠️ ES NEM AZ ENGINE `exclude_hard`-jaban: az `OPS_PAIN.qualifier` SOHA
    # nem fut le (a `pipeline.run_qualify` csak az `agency_partner` es az
    # `ops_lookalike` utjan hivodik). Aki oda irja a szigoritast, az csendben
    # semmit nem er el.
    #
    # A nyers hirdetes MEGMARAD (`sources.raw_signal`): nem adatot dobunk el,
    # csak nem csinalunk belole leadet. Ha a celcsoport valaha valtozik, a
    # `potlas` ujra feldolgozza oket.
    indok = rekord.extra.get("nem_celcsoport") or engines.ops_pain_nem_relevans(
        cegnev,
        rekord.adat.get("category") or "",
        rekord.adat.get("title") or "",
        rekord.adat.get("description") or "",
        rekord.adat.get("responsibilities") or "",
    )
    if indok:
        cur.execute(
            """
            update sources set processing_status = 'unmatched',
                               processing_note = %s
             where id = %s
            """,
            (f"nem celcsoport: {indok}"[:200], rekord.source_id))
        _szamlal("nem_celcsoport")
        return

    domain = rekord.extra.get("domain")
    honnan = rekord.extra.get("honnan", "nem sikerult")
    varos = rekord.adat.get("addressLocality") or ""
    kulcs = normalize.normalize_company_name(cegnev)

    if not domain and not kulcs:
        cur.execute(
            """
            update sources set processing_status = 'unmatched',
                               processing_note = 'nincs stabil cegazonosito'
             where id = %s
            """,
            (rekord.source_id,),
        )
        _szamlal("kihagyva")
        return

    # A ceg: domain szerint, vagy ha nincs, nev+telepules szerint.
    if domain:
        cur.execute("select id from companies where normalized_domain = %s", (domain,))
    else:
        cur.execute("select id from companies where name_key = %s and city = %s",
                    (kulcs, varos))
    letezo = cur.fetchone()

    if letezo:
        company_id = letezo["id"]
    else:
        cur.execute("""
            insert into companies (company_name, name_key, normalized_domain,
                                   domain, city, industry, campaign,
                                   signal_score, status, status_note)
                 values (%s, %s, %s, %s, %s, %s, 'ops_pain', %s, %s, %s)
              returning id
        """, (cegnev, kulcs, domain,
              f"https://{domain}" if domain else None, varos,
              rekord.adat.get("category") or "", 40,
              # A domain nelkuli ceg NEM VESZ EL: `error` allapotban var,
              # amig valamelyik kesobbi forras megadja a domaint.
              "new" if domain else "error",
              None if domain else f"nincs feloldhato domain ({honnan})"))
        company_id = cur.fetchone()["id"]
        _szamlal("uj_ceg")
        if not domain:
            _szamlal("domain_nelkul")

    # A teljes, eredeti hirdetes mar a cegazonositas ELOTT bekerult. Itt
    # csak hozzakapcsoljuk a ceghez es feljegyezzuk a feloldas modjat.
    raw = dict(rekord.raw)
    raw["domain_resolution"] = honnan
    storage.save_source(cur, SOURCE_TYPE, rekord.source_url, raw,
                        company_id=company_id, processing_status="linked")
    storage.link_source(cur, rekord.source_id, company_id)
    if domain:
        labels.clear_label(cur, company_id, "domain_missing")
    else:
        labels.set_label(cur, company_id, "domain_missing",
                         {"resolution": honnan}, source_id=rekord.source_id)


# Ennyi EREDMENYTELEN kereses utan a ceg kikerul a munkalistabol.
#
# ⚠️ MI SZAMIT BELE, ES MI NEM -- EZ A FONTOSABB RESZ:
#
#   ⃠ "a nevbol nem azonosithato"  -> AZONNAL kikerul, nulla koltseggel.
#     Ez determinisztikus: a `24/7 Hungary Zrt.` nevbol holnap sem lesz tobb
#     megkulonbozteto szo. Itt az ujraprobalas nem "meg egy esely", hanem
#     garantaltan ugyanaz az eredmeny -- csak fizetunk erte megegyszer.
#
#   ⚠ TECHNIKAI HIBA (Apify-kimaradas, halozat) -> NEM SZAMIT BELE.
#     Ez nem a cegrol szol. Ha beleszamitana, harom rossz nap vegleg kiejtene
#     egy tokeletesen feloldhato ceget, es soha senki nem tudna meg, miert.
#
#   ❔ "megkerestuk, nem talaltuk"  -> EZ szamit, es EZERT van 2 kiserlet.
#     Ez az EGYETLEN eset, ahol az ujraprobalasnak van ertelme: a Google
#     talalati listaja valtozik, es egy ceg kaphat kesobb weboldalt. De ez
#     lassu valtozas -- napi ismetlessel a masodik kiserlet utan mar nem tanul
#     tobbet a rendszer, csak fizet.
#
# Korabban ez a szam 3 volt, es MINDHAROM esetet egybevette. Az elso ketto
# szetvalasztasa utan a 3. kiserlet mar nem vedett semmi ellen.
MAX_FELOLDAS_KISERLET = 2


def resolve_pending(limit: int = 20, dry: bool = False,
                    verbose: bool = True, retry_failed: bool = False) -> dict:
    """A domain nelkul beragadt cegek feloldasa Google Maps-szel. FIZETOS.

    MIERT KELL KULON PARANCS, ES MIERT NEM AZ INGEST RESZE:
    az ingest INKREMENTALIS -- a mar latott hirdetest kiejti, MIELOTT a
    feloldasig jutna. Vagyis egy `--resolve-maps`-szel megismetelt ingest
    NEM oldana fel a korabban beragadt cegeket: azok hirdeteseit mar
    ismerjuk, tehat meg sem neznenk oket. Ez a parancs a CEGEKBOL indul,
    nem a hirdetesekbol -- ezert eri utol oket.

    (Ezt a hibat a 9. szakasz eles tesztje talalta meg: 11 ceg maradt
    domain nelkul, es semmilyen ingest-kapcsoloval nem lehetett volna
    utolerni oket.)
    """
    stats = {"vizsgalt": 0, "feloldva": 0, "sikertelen": 0, "feladva": 0,
             "nem_azonosithato": 0, "technikai_hiba": 0}

    if retry_failed and not dry:
        # A feloldas logikaja valtozik (1 lepcsorol 5-re bovult, es bovulhet
        # meg). E nelkul a kapcsolo nelkul egy jovobeli javitas SOHA nem erne el
        # azokat a cegeket, amiket a regi, gyengebb logika adott fel.
        #
        # ⚠️ A `not dry` NEM ELHAGYHATO. A `--dry` igerete az, hogy NEM IR --
        # es ez a nullazas irna. Elesben (2026-09-06) egy `--retry-failed --dry`
        # csendben visszaallitotta mind az ot ceg szamlalojat, tehat pont azt
        # a hatast valtotta ki, aminek a megnezese lett volna a cel.
        n = db.execute(
            """
            update companies set resolve_attempts = 0
             where normalized_domain is null and campaign = 'ops_pain'
               and resolve_attempts > 0
            """)
        if verbose and n:
            print(f"  {n} korabban feladott ceg visszakerult a listaba "
                  f"(--retry-failed)\n")

    # `--retry-failed --dry` eseten a szamlalot NEM nullaztuk, tehat a
    # munkalistat ugy kell osszeallitani, mintha nullaztuk volna -- kulonben a
    # szaraz futas ures listat mutatna, es azt sugallna, hogy nincs mit tenni.
    hatar = MAX_FELOLDAS_KISERLET if not (retry_failed and dry) else 10 ** 9
    rows = db.query("""
        select c.id, c.company_name, c.city, c.resolve_attempts
          from companies c
         where c.normalized_domain is null
           and c.campaign = 'ops_pain'
           and c.status = 'error'
           and c.resolve_attempts < %s
         order by c.first_seen_at
         limit %s
    """, (hatar, limit))

    if not rows:
        if verbose:
            print("Nincs feloldasra varo ceg.")
            feladott = db.query("""
                select count(*) as n from companies
                 where normalized_domain is null and campaign = 'ops_pain'
                   and status = 'error' and resolve_attempts >= %s
            """, (MAX_FELOLDAS_KISERLET,))[0]["n"]
            if feladott:
                print(f"  ({feladott} ceg kikerult a listabol -- vagy a nevuk "
                      f"alapjan nem azonosithatoak,\n"
                      f"   vagy {MAX_FELOLDAS_KISERLET} kereses sem talalt "
                      f"rajuk semmit. Ujraprobalas:\n"
                      f"   ./leadgen.sh resolve-domains --retry-failed)")
        return stats

    if verbose:
        # A koltsegbecsles CSAK azokra a cegekre vonatkozik, amiket tenyleg
        # le fogunk kerdezni. A nevbol nem azonosithatoak ingyen esnek ki --
        # ha oket is beleszamolnank, a becsles tobbet igerne, mint a valosag.
        fizetos = [r for r in rows if azonosithato_a_nevbol(r["company_name"])]
        koltseg = len(fizetos) * pricing.APIFY_TALALAT_USD
        print(f"{len(rows)} ceg feloldasa  (ebbol {len(fizetos)} fizetos "
              f"lekerdezes, ~${koltseg:.3f})"
              + ("   [SZARAZ FUTAS]" if dry else ""))

    for row in rows:
        stats["vizsgalt"] += 1
        if dry:
            print(f"    lekerdezne: {row['company_name']} @ {row['city'] or 'Hungary'}")
            continue

        # ── 0. A NEVBOL ELVILEG AZONOSITHATO A CEG? ──────────────────────
        # Ez a lepes INGYENES es DETERMINISZTIKUS. Ha a nevbol nem marad
        # megkulonbozteto resz, akkor a Search es a Maps is csak talalgatna,
        # es a talalatot ugyanez a szabaly utasitana el a masik vegen. Nincs
        # ertelme kifizetni -- se ma, se harom nap mulva.
        if not azonosithato_a_nevbol(row["company_name"]):
            stats["nem_azonosithato"] += 1
            stats["feladva"] += 1
            if verbose:
                print(f"    ⃠ {row['company_name'][:40]:<42} a nevbol nem "
                      f"azonosithato (nem koltunk ra)")
            with db.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    update companies
                       set status_note = %s, resolve_attempts = %s
                     where id = %s
                    """,
                    ("a cegnev csak altalanos szavakbol all -- domain alapjan "
                     "nem azonosithato", MAX_FELOLDAS_KISERLET, row["id"]))
                # A cimke teszi ATNEZHETOVE: a `review` felulet igy ki tudja
                # listazni, mi az, amit a gep elvileg sem tud megoldani, es
                # ami emberi kiegeszitest (kezi domain) igenyel.
                labels.set_label(cur, row["id"], "domain_unresolvable",
                                 {"reason": "a nevbol nem azonosithato"})
            continue

        # UGYANAZ a lepcsosor, mint az ingestnel -- olcsotol a dragaig.
        # A 3. lepcso (kitalalas) INGYENES, tehat ezeknel a mar beragadt
        # cegeknel is erdemes eloszor megprobalni: merve a 32 beragadt cegen
        # 9-et old fel nulla koltseggel.
        #
        # A ket FIZETOS lepcso `TechnikaiHiba`-t dob, ha meg sem tudta
        # kerdezni. Azt KULON kezeljuk: az nem a cegrol szol.
        honnan = "domain-kitalalas"
        technikai: str | None = None
        domain = _domain_talalgatas(row["company_name"])
        if not domain:
            honnan = "google search"
            try:
                domain = _domain_a_searchbol(row["company_name"], row["city"])
            except TechnikaiHiba as exc:
                technikai = str(exc)
        if not domain and technikai is None:
            honnan = "google maps"
            try:
                domain = _domain_a_mapsbol(row["company_name"], row["city"])
            except TechnikaiHiba as exc:
                technikai = str(exc)

        if not domain and technikai is not None:
            # ⚠️ A SZAMLALO NEM NO. Egy Apify-kimaradas nem bizonyit semmit a
            # cegrol -- ha beleszamitana, harom rossz nap vegleg kiejtene egy
            # tokeletesen feloldhato ceget, es soha senki nem tudna meg, miert.
            stats["technikai_hiba"] += 1
            if verbose:
                print(f"    ⚠ {row['company_name'][:40]:<42} "
                      f"{technikai[:40]} (nem szamit kiserletnek)")
            continue

        if not domain:
            stats["sikertelen"] += 1
            hanyadik = (row.get("resolve_attempts") or 0) + 1
            elfogyott = hanyadik >= MAX_FELOLDAS_KISERLET
            if elfogyott:
                stats["feladva"] += 1
            if verbose:
                jel = f"  ({hanyadik}/{MAX_FELOLDAS_KISERLET}"
                jel += " -- tobbet nem probaljuk)" if elfogyott else ")"
                print(f"    ❔ {row['company_name'][:40]:<42} nem talalt{jel}")
            db.execute(
                """
                update companies
                   set status_note = %s,
                       resolve_attempts = resolve_attempts + 1
                 where id = %s
                """,
                (f"domain-feloldas sikertelen ({hanyadik}. kiserlet)", row["id"]))
            continue

        # Ha kozben mar letezik ez a domain (masik forrasbol), NE hozzunk
        # letre duplikatumot -- a domain a fo dedupe kulcs.
        utkozes = db.query(
            "select id from companies where normalized_domain = %s and id <> %s",
            (domain, row["id"]))
        if utkozes:
            stats["sikertelen"] += 1
            if verbose:
                print(f"    ⚠ {row['company_name'][:40]:<42} {domain} (mar letezik)")
            db.execute("update companies set status_note = %s where id = %s",
                       (f"a feloldott domain ({domain}) mar mas ceghez tartozik",
                        row["id"]))
            continue

        stats["feloldva"] += 1
        if verbose:
            print(f"    ✅ {row['company_name'][:40]:<42} {domain}  ({honnan})")
        with db.connect() as conn, conn.cursor() as cur:
            cur.execute("""
                update companies
                   set normalized_domain = %s, domain = %s,
                       status = 'new', status_note = %s
                 where id = %s
            """, (domain, f"https://{domain}", f"domain feloldva: {honnan}", row["id"]))
            labels.clear_label(cur, row["id"], "domain_missing")

    if verbose:
        print(f"\n  feloldva={stats['feloldva']}  sikertelen={stats['sikertelen']}")
        if stats["feloldva"]:
            print("  A feloldott cegek `new` allapotba kerultek -> jon az enrich:")
            print("    ./leadgen.sh enrich")
    return stats


def _riport(stats: dict) -> None:
    print(f"\n  lekerdezes={stats['lekerdezes']}  talalat={stats['talalat']}")
    print(f"  uj hirdetes={stats['uj_hirdetes']}  mar ismert={stats['mar_ismert']} "
          f"(kihagyva)")
    print(f"  uj ceg={stats['uj_ceg']}  ebbol domain nelkul={stats['domain_nelkul']}")
    if stats.get("kihagyott_kereses"):
        print(f"  kihagyott kereses={stats['kihagyott_kereses']} "
              f"(a friss ablakon belul mar lefutott -- nem koltottunk ra)")
    if stats["domain_nelkul"]:
        print(f"\n  {stats['domain_nelkul']} ceghez nem talaltunk domaint. NEM VESZTEK EL:")
        print("  `error` allapotban varnak. Ha kesz vagy fizetni a feloldasert:")
        print("    ./leadgen.sh ingest ops-pain --resolve-maps")
    if stats["mar_ismert"] and not stats["uj_hirdetes"]:
        print("\n  Minden hirdetest lattunk mar -- az inkrementalitas mukodik.")


# ═══════════════════════════════════════════════════════════════════════════
#  A HIRDETES MEG EL-E? (frissesseg-ellenorzes a kuldes elott)
# ═══════════════════════════════════════════════════════════════════════════
#
# ⚠️ MIERT KELL, ES MIERT NEM ELEG A `posted_at` DATUM:
#
# Az ops_pain lead ERTEKE maga a hirdetes: azt allitjuk, hogy epp most van
# naluk egy adminisztracios fajdalom, amire embert keresnek. Ha a hirdetes mar
# nem el, az allitas alapja tunt el -- vagy betoltottek a poziciot (akkor a
# fajdalom megoldodott), vagy visszavontak.
#
# A `posted_at`-bol ezt NEM lehet kiszamolni. A profession.hu hirdetesei nem
# egyseges ideig futnak: a meresben (2026-09-07, 12 lead) volt 26 napos
# hirdetes, ami MEG ELT, es 16 napos, ami mar nem. Egy "N napnal regebbi =
# halott" szabaly tehat egyszerre dobna el elo hirdeteseket es engedne at
# halottakat. Az egyetlen megbizhato jel maga az oldal.
#
# MERVE (2026-09-07, a 12 exportra varo ops_pain leaden): 9 lejart, 3 elt.
# Vagyis a kampany elesitesekor a leadek HAROMNEGYEDE olyan hirdetesre
# hivatkozott volna, ami mar nem letezik.
#
# HOGYAN LATSZIK A LEJARAT: a profession.hu a lejart hirdetes URL-jerol a
# KATEGORIA-LISTAra iranyit at (`/allas/...` -> `/allasok/diszpecser/...`),
# es 200-at ad. A statuszkod tehat hasznalhatatlan -- a VEGSO URL utja donti el.

_ELO_HIRDETES_UT = "/allas/"


def hirdetes_el(url: str, kliens: httpx.Client | None = None) -> bool | None:
    """El-e meg ez a profession.hu hirdetes?

        True  -- el
        False -- lejart (a hirdetes-URL a kategoria-listara iranyit)
        None  -- NEM DERULT KI (halozati hiba)

    A `None` kulon ertek, es a hivo oldal nem kezelheti `False`-kent: egy
    halozati zavar nem bizonyitja, hogy a hirdetes megszunt. Ugyanaz a lecke,
    mint a domain-feloldasnal (`TechnikaiHiba`) es az Apify-inditasnal
    (`NemTudjuk`) -- a "nem tudom" sosem egyenlo a "nem"-mel.
    """
    if not url or "profession.hu" not in url:
        return None
    sajat = kliens is None
    c = kliens or httpx.Client(timeout=20, follow_redirects=True,
                               headers=enrich.FEJLECEK)
    try:
        r = c.get(url)
    except Exception:  # noqa: BLE001
        return None
    finally:
        if sajat:
            c.close()
    if r.status_code >= 400:
        return False
    return _ELO_HIRDETES_UT in str(r.url)


def frissesseg_ellenorzes(limit: int = 50, dry: bool = False,
                          verbose: bool = True) -> dict:
    """Az exportra varo ops_pain leadek hirdeteseinek ujraellenorzese.

    A lejart hirdetesu ceg `hold` allapotba kerul, NEM `suppressed`-be. Ez
    szandekos (CLAUDE.md, megorzo leadmodell): a ceg letezik, a fajdalma
    valoszinuleg megvan, csak EZ a konkret hivatkozasi alapunk szunt meg.
    Egy kesobbi hirdetes vagy egy masik kampany (`dead_dev`, `webshop_growth`)
    barmikor visszahozhatja.

    INGYENES: sajat HTTP-keres, nincs benne Apify- vagy AI-hivas.
    """
    stats = {"vizsgalt": 0, "el": 0, "lejart": 0, "nem_derult_ki": 0}
    rows = db.query(
        """
        select distinct on (c.id) c.id, c.company_name, s.source_url
          from companies c
          join sources s on s.company_id = c.id
         where c.campaign = 'ops_pain'
           and c.status = 'ready'
           and s.source_type = %s
         order by c.id, s.detected_at desc
         limit %s
        """,
        (SOURCE_TYPE, limit),
    )
    if not rows:
        if verbose:
            print("  Nincs ellenorzendo ops_pain lead.")
        return stats

    if verbose:
        print(f"  {len(rows)} exportra varo lead hirdetesenek ellenorzese "
              f"(INGYENES)")

    with httpx.Client(timeout=20, follow_redirects=True,
                      headers=enrich.FEJLECEK) as c:
        for row in rows:
            stats["vizsgalt"] += 1
            el = hirdetes_el(row["source_url"], kliens=c)
            nev = row["company_name"][:38]

            if el is None:
                stats["nem_derult_ki"] += 1
                if verbose:
                    print(f"    ⚠ {nev:<40} nem derult ki (marad `ready`)")
                continue
            if el:
                stats["el"] += 1
                if verbose:
                    print(f"    ✅ {nev:<40} el a hirdetes")
                continue

            stats["lejart"] += 1
            if verbose:
                print(f"    ❌ {nev:<40} LEJART -> hold")
            if dry:
                continue
            with db.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    update companies
                       set status = 'hold',
                           status_note = 'a hirdetes mar nem el (ops_pain)'
                     where id = %s and status = 'ready'
                    """,
                    (row["id"],))
                labels.set_label(cur, row["id"], "ad_expired",
                                 {"url": row["source_url"]})

    if dry and stats["lejart"]:
        print("\n  (--dry: semmit nem irtunk)")
    return stats
