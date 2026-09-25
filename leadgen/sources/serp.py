#!/usr/bin/env python3
"""Google keresesi talalatok mint lead-forras.

A TELJES TERV: docs/TERV-GOOGLE-KERESES-FORRAS.md (2026-09-04). Ez a modul
annak az 5. fejezete, a 2026-09-08-i mintavetel tanulsagaival.

MI EZ, EGY MONDATBAN: az `ops_pain` engine mar AZONOSITOTT egy mukodesi
problemat egy cegnel (az allashirdetesbol, idezettel). Ez a forras megkeresi
azokat a cegeket, AKIK UGYANAZT CSINALJAK -- feltetelezve, hogy hasonlo a
bajuk.

⚠️⚠️ A LEGFONTOSABB SZABALY, AMI EBBOL A FORRASBOL KOVETKEZIK ⚠️⚠️

    A FELTETELEZES CELOZ, NEM ALLIT.

A rendszer alapszabalya: NINCS BIZONYITEK -> NINCS ALLITAS -> NINCS EMAIL
(lasd `grounding.py`). Az `ops_pain`-nel a hirdetes bizonyitek ARROL A
CEGROL. Itt viszont a B cegrol SEMMIT nem tudunk -- csak azt, hogy ugyanabban
a szakmaban van, mint az A ceg, akinek a fajdalmat ismerjuk.

Ezert a levelben:
  - a fajdalom-hipotezis CSAK a celzast vezérli (a cimzett nem latja),
  - a szemelyre szabott mondat a SAJAT WEBOLDALUKBOL idez,
  - a szakmai megfigyeles altalanoskent mondhato ki ("Szervizeknel gyakran
    latom, hogy..."), mert az igaz -- de "onoknel" alakban SOHA.

Aki ezt a modult bovíti: a `score.py` grounding-kapuja ezt nem tudja
kikenyszeriteni helyetted, mert itt nincs mihez hasonlitani a fajdalmat.
A vedelem a PROMPTBAN es a sablonban van.
"""
from __future__ import annotations

from typing import Any

from dataclasses import dataclass
from typing import Callable

from .. import blocklist, config, db, engines, labels, normalize, pricing, storage
from ..engines import EngineDef
from . import apify, gyujtes

# ═══════════════════════════════════════════════════════════════════════════
#  AZ ACTOR CSEREHETO  --  es ez nem kenyelmi kerdes
# ═══════════════════════════════════════════════════════════════════════════
#
# ⚠️ ELES ESET (2026-09-11): a `scraperlink` actor ingyenes kerete (100
# kereses) elfogyott, es ettol kezdve MINDEN hivas hibauzenetet adott vissza
# -- SIKERES futaskent. A lookalike kereses egy csapasra leallt.
#
# A felhasznalo jogos kerdese: "mas actornal nem tudjuk, hogy van-e ilyen
# limit". Pontosan ezert nincs bedrotozva egyetlen actor sem. Ugyanaz a
# minta, mint a `maps.py` `ACTOROK` tablazataban: a `.env` `SERP_ACTOR`
# sora dönt, a hivo kod nem valtozik.
#
# AMIT TUDUNK A KETTOROL (merve):
#
#   apify/google-search-scraper        ~$4.50/1000 kereses   ELSO FELES
#       Az Apify SAJAT actora. 2026-09-11-en ellenorizve: MUKODIK, nincs
#       ingyenes-keret kapu. Lassabb (~43 mp vs 10 mp).
#
#   scraperlink/google-search-...      ~$0.50/1000 kereses   HARMADIK FELES
#       Kilencszer olcsobb es negyszer gyorsabb, es a 2026-09-05-i meresen
#       UGYANAZT a domaint talalta meg. DE: 100 kereses utan a fejleszto
#       sajat kapuja lezarja, amig a fiok nem fizetos Apify-csomagon van.
#
# A VOLUMENUNKON A KOLTSEGKULONBSEG ELHANYAGOLHATO: napi ~15 keresesnel a
# dragabb actor is ~$2/honap. Egy fizetos Apify-csomag $49/honap.


@dataclass(frozen=True)
class SerpActor:
    """Egy SERP actor: hogyan hivjuk, es hogyan olvassuk a valaszat."""
    actor: str
    # (keresokifejezesek, talalat/kereses) -> payload
    payload: Callable[[list[str], int], dict[str, Any]]
    # dataset item-ek -> {keresokifejezes: [nyers talalat, ...]}
    #
    # A nyers talalat KOZOS alakra hozva: `url`, `title`, `position`, `_lap`.
    # Igy a `_kibont`, a `_ceg_e` es a `_ceghez_kapcsol` actor-fuggetlen.
    szetoszt: Callable[[list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]


def _hibat_dob(item: dict[str, Any]) -> None:
    """⚠️ AZ ACTOR A HIBAT IS "SIKERES" FUTASKENT ADHATJA VISSZA.

    A `scraperlink` a kvota elfogyasa utan `SUCCEEDED` statusszal tert
    vissza, es a hibauzenetet az ADATBA tette. A kod ezt NULLA TALALATKENT
    ertelmezte, tehat a kereses sikeresen lekonyvelodott (`source_runs`) --
    20 keresokifejezes igy veszett volna el veglegesen --, es kozben minden
    ures futasert fizettunk.

    A "nem tudom" SOHA nem lehet egyenlo a "nincs"-csel.
    """
    hiba = (item or {}).get("error")
    if hiba:
        raise apify.ApifyError(
            f"a valasz hibat tartalmaz, nem talalatokat -- {str(hiba)[:200]}")


def _scraperlink_szetoszt(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    ki: dict[str, list[dict[str, Any]]] = {}
    for item in items or []:
        _hibat_dob(item)
        term = str((item or {}).get("search_term") or "").strip()
        if not term:
            continue
        try:
            lap = int(item.get("page_number") or 1)
        except (TypeError, ValueError):
            lap = 1
        for t in (item.get("results") or []):
            ki.setdefault(term, []).append({
                "url": t.get("url") or t.get("link") or "",
                "title": t.get("title") or "",
                "description": t.get("description") or "",
                "position": t.get("position") or 0,
                "_lap": lap,
            })
    return ki


def _apify_szetoszt(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Az Apify SAJAT actora. A `searchQuery.term` mondja meg, melyik kereses.

    A talalatok a `organicResults` tombben vannak, es a `position` MAR a
    teljes rangsor (nem laponkent ujrainduló), ezert a `_lap` mindig 1.
    """
    ki: dict[str, list[dict[str, Any]]] = {}
    for item in items or []:
        _hibat_dob(item)
        term = str(((item or {}).get("searchQuery") or {}).get("term") or "").strip()
        if not term:
            continue
        for t in (item.get("organicResults") or []):
            ki.setdefault(term, []).append({
                "url": t.get("url") or "",
                "title": t.get("title") or "",
                "description": t.get("description") or "",
                "position": t.get("position") or 0,
                "_lap": 1,
            })
    return ki


SERP_ACTOROK: dict[str, SerpActor] = {
    "apify/google-search-scraper": SerpActor(
        actor="apify/google-search-scraper",
        payload=lambda terms, darab: {
            "queries": "\n".join(terms),
            "countryCode": "hu",
            "languageCode": "hu",
            "maxPagesPerQuery": 2,
            "resultsPerPage": darab,
        },
        szetoszt=_apify_szetoszt,
    ),
    "scraperlink/google-search-results-serp-scraper": SerpActor(
        actor="scraperlink/google-search-results-serp-scraper",
        payload=lambda terms, darab: {
            "keyword": "\n".join(terms),
            "limit": _limit_ertek(darab),
            "country": "HU",
            "hl": "hu",
        },
        szetoszt=_scraperlink_szetoszt,
    ),
}


def aktiv_actor() -> SerpActor:
    """A `.env`-ben beallitott actor. Beszedes hiba, ha nincs ilyen."""
    valasztott = config.SERP_ACTOR
    if valasztott not in SERP_ACTOROK:
        elerheto = ", ".join(sorted(SERP_ACTOROK))
        raise SystemExit(
            f"HIBA: ismeretlen SERP_ACTOR: {valasztott!r}\n  Elerheto: {elerheto}")
    return SERP_ACTOROK[valasztott]


SOURCE_TYPE = "serp"

# Hany talalatot kerunk keresesenkent. 20 = az elso ket Google-oldal.
TALALAT_KERESESENKENT = 20

# ⚠️ AZ ACTOR CSAK EZEKET AZ ERTEKEKET FOGADJA EL a `limit` mezoben.
#
# ELES HIBA (2026-09-09): a payload `str(min(maradek, 20))`-at kuldott, ahol a
# `maradek` a MEG HATRALEVO keret -- vagyis tetszoleges szam. Az elso ket
# kereses veletlenul kerek szamot adott (40, 20), a harmadikra viszont mar
# egy "csunya" ertek jott ki, es az actor HTTP 400-zal elutasitotta:
#
#     Field input.limit must be equal to one of the allowed values:
#     "10", "20", "30", "40", "50", "100", "all"
#
# A hiba az ELSO eles lancfutason bukott ki, a kezi teszten nem -- ott a
# keret veletlenul pont a megengedett ertekekre esett.
_ENGEDETT_LIMIT = (10, 20, 30, 40, 50, 100)


def _limit_ertek(maradek: int) -> str:
    """A legnagyobb MEGENGEDETT limit, ami meg belefer a keretbe.

    Ha a maradek a legkisebb megengedett ertek ala esik, akkor is 10-et
    kerunk: a keret tullepese legfeljebb nehany talalat, a `futtat` pedig a
    kovetkezo korben ugyis megall (`maradek <= 0`).
    """
    jok = [e for e in _ENGEDETT_LIMIT if e <= maradek]
    return str(jok[-1] if jok else _ENGEDETT_LIMIT[0])


def _rangsorol(talalatok: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """URL szerinti dedup + valodi rangsor-hely, EGY keresesen belul.

    ⚠️ A `position` LAPONKENT UJRAINDULHAT (a scraperlinknel igy van): a 2.
    oldal elso talalata `position=1`, pedig a 11. helyezett. A `_lap` mezobol
    szamoljuk ki a valodi helyet -- e nelkul egy gyenge, 2. oldali talalatot
    elso helyezettnek hinnenk.

    Ugyanaz az URL tobb lapon is szerepelhet: a LEGJOBB helyezes szamit.
    """
    latott: dict[str, dict[str, Any]] = {}
    for t in talalatok or []:
        url = str(t.get("url") or "").strip()
        if not url:
            continue
        try:
            poz = int(t.get("position") or 0)
        except (TypeError, ValueError):
            poz = 0
        lap = int(t.get("_lap") or 1)
        rang = (lap - 1) * 10 + poz if poz else 999
        regi = latott.get(url)
        if regi is None or rang < regi["_rang"]:
            latott[url] = {**t, "url": url, "_rang": rang}
    return sorted(latott.values(), key=lambda r: r["_rang"])


def _ceg_e(talalat: dict[str, Any]) -> tuple[bool, str]:
    """Ceg sajat weboldala-e a talalat? `(igen, indok)`.

    ⚠️ EZ CSAK AZ OLCSO ELOSZURES. A talalati lista nagy resze katalogus,
    hirportal vagy blogcikk -- ezeket ingyen ki lehet dobni, MIELOTT crawlra
    es AI-hivasra koltenenk rajuk. A vegso dontes a `qualify` lepese.
    """
    domain = normalize.normalize_domain(talalat.get("url") or "")
    if not domain:
        return False, "nincs domain"
    if blocklist.is_platform(domain):
        return False, "katalogus/platform"
    # Melyen linkelt aloldal (pl. /blog/2024/cikk-cime) tipikusan cikk, nem
    # cegprofil. A ceg SAJAT oldalanak a gyokeret akarjuk.
    utvonal = (talalat.get("url") or "").split(domain, 1)[-1]
    if utvonal.count("/") > 3:
        return False, "melyen linkelt aloldal"
    return True, ""


def _ceghez_kapcsol(cur, rekord: gyujtes.NyersRekord, resz: dict,
                    engine: EngineDef) -> None:
    """Egy keresesi talalatbol ceg. CSAK DB-muvelet.

    ⚠️ IDE NEM JOHET HALOZATI HIVAS: a `gyujtes.futtat` ezt ujrajatszhato
    tranzakcioban futtatja.
    """
    def _szamlal(kulcs: str) -> None:
        resz[kulcs] = resz.get(kulcs, 0) + 1

    talalat = rekord.adat
    ok, indok = _ceg_e(talalat)
    if not ok:
        cur.execute(
            "update sources set processing_status = 'unmatched', "
            "                   processing_note = %s where id = %s",
            (indok, rekord.source_id))
        _szamlal("kihagyva")
        return

    if engine.key == "ops_lookalike":
        cel_indok = engines.nem_celcsoport(
            str(talalat.get("title") or ""),
            str(talalat.get("description") or ""),
            csak_kisvallalkozas=True,
        )
        if cel_indok:
            cur.execute(
                "update sources set processing_status = 'unmatched', "
                "processing_note = %s where id = %s",
                (f"nem celcsoport: {cel_indok}"[:200], rekord.source_id))
            _szamlal("kihagyva")
            return

    domain = normalize.normalize_domain(talalat.get("url") or "")
    cegnev = _cegnev(talalat, domain)
    nev_kulcs = normalize.normalize_company_name(cegnev)

    # Ugyanaz a ket-kulcsos keresés, mint a `maps._upsert_company`-ben: a
    # `companies` tablan KET egyedi megszoritas van, es egy `on conflict`
    # csak egyet tud kezelni.
    cur.execute(
        """
        select id, campaign from companies
         where (%(domain)s::text is not null
                and normalized_domain = %(domain)s::text)
            or (%(nev)s::text is not null and name_key = %(nev)s::text
                and city is null)
         limit 1
        """,
        {"domain": domain, "nev": nev_kulcs})
    meglevo = cur.fetchone()

    if meglevo:
        # ⚠️ A MEGLEVO KAMPANYT NEM IRJUK FELUL. Domain lock: egy ceg egy
        # kampanyba tartozik. Ha egy ceg mar `agency_partner` vagy `ops_pain`,
        # attol meg megtalalhatja ez a kereses -- de nem kaphat masodik
        # sequence-t. (Ugyanaz a szabaly, mint a 8.3-nal.)
        cur.execute("update companies set last_seen_at = now() where id = %s",
                    (meglevo["id"],))
        storage.link_source(cur, rekord.source_id, meglevo["id"])
        _szamlal("mar_ismert")
        return

    cur.execute(
        """
        insert into companies (company_name, name_key, domain, normalized_domain,
                               campaign, best_offer, signal_score, status)
             values (%s, %s, %s, %s, %s, %s, %s, 'new')
          returning id
        """,
        (cegnev, nev_kulcs, f"https://{domain}", domain,
         engine.campaign, engine.best_offer, engine.base_score))
    company_id = cur.fetchone()["id"]
    storage.link_source(cur, rekord.source_id, company_id)
    # ⚠️ A NEV ITT MEG IDEIGLENES. A Google talalat CIME gyakran oldalcim
    # ("Rolunk", "Szerviz", "Buszberles Debrecen"), nem cegnev -- de az
    # ingest pillanataban nincs jobb forrasunk. Az `enrich` a letoltott
    # oldalbol javitja, es akkor torli ezt a cimket.
    #
    # MIERT CIMKE, ES NEM A "gyanus-e a nev" heurisztika: az oldalcim NEM
    # mindig latszik gyanusnak. A "Buszberles Debrecen" harom rendes szo,
    # nevelo es irasjel nelkul -- semmilyen szabaly nem fogja meg. Itt
    # viszont BIZTOSAN tudjuk, hogy honnan jott.
    labels.set_label(cur, company_id, "provisional_name",
                     {"from": "serp_title"}, source_id=rekord.source_id)
    _szamlal("uj_ceg")


def _cegnev(talalat: dict[str, Any], domain: str) -> str:
    """A cegnev a talalat cimebol. A Google cime `Cegnev - valami | valami`
    alaku; az ELSO tagot vesszuk, mert az szokott a nev lenni."""
    cim = str(talalat.get("title") or "").strip()
    for elvalaszto in (" | ", " – ", " - ", " — "):
        if elvalaszto in cim:
            cim = cim.split(elvalaszto)[0].strip()
            break
    return cim or domain


def _forras(engine: EngineDef) -> gyujtes.Forras:
    valasztott = aktiv_actor()

    def _szetoszt(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        return {term: _rangsorol(reszek)
                for term, reszek in valasztott.szetoszt(items).items()}

    return gyujtes.Forras(
        source_type=SOURCE_TYPE,
        actor=valasztott.actor,
        # ⚠️ MINDEN SERP actor rokon: a dedup kerdese az, hogy "kerestunk mar
        # erre a kifejezesre", nem az, hogy MELYIK actor kereste. Actorra
        # szurve egy actorvaltas ujra megvenne az egeszet.
        rokon_actorok=tuple(sorted(SERP_ACTOROK)),
        id_mezok=("url",),
        url_prefix="serp",
        payload=lambda lek, maradek: valasztott.payload(
            [lek.term], TALALAT_KERESESENKENT),

        # ⚠️ KOTEGELT: minden kereses EGY actor-futasban. Kulon futasokban
        # minden kereses ujra megfizeti az INDITASI idot (merve: 6-18
        # masodperc) -- 88 keresesnel ez ~25 perc pluszt jelentene.
        kotegelt=True,
        payload_koteg=lambda leks, keret: valasztott.payload(
            [l.term for l in leks], TALALAT_KERESESENKENT),
        szetoszt=_szetoszt,
        feldolgoz=lambda cur, rekord, resz: _ceghez_kapcsol(cur, rekord, resz, engine),
    )


def ingest(engine: EngineDef, keresesek: tuple[str, ...], max_results: int = 0,
           dry: bool = False, refresh_days: int = 30, force: bool = False,
           verbose: bool = True, max_searches: int = 0) -> dict:
    """Keresesi talalatok betoltese. `max_results=0` = MINDEN UJ kereses.

    ⚠️ A NULLA NEM "korlatlan koltes": a `mar_lefutott` kizarja azokat a
    kereseseket, amik mar futottak (`source_runs`) vagy amikert mar
    fizettunk (`apify_runs`). Ami marad, az tenylegesen UJ -- es azt a
    felhasznalo dontese szerint (2026-09-11) egyben le kell futtatni, hogy a
    leadek ne torlodjanak fel.

    MERVE (2026-09-11): keresesenkent atlag 17,9 uj ceg, ~$0.001/kereses.
    A 120 varakozo kifejezes teljes ara nagysagrendileg 10 cent.
    """
    stats = {"lekerdezes": 0, "talalat": 0, "uj_ceg": 0, "mar_ismert": 0,
             "kihagyva": 0, "kihagyott_kereses": 0, "hatralevo": 0}

    valasztott = aktiv_actor()
    futott = set() if force else gyujtes.mar_lefutott(
        engine.key, tuple(sorted(SERP_ACTOROK)), refresh_days)
    osszes_varo = [k for k in keresesek if (k, "") not in futott]
    stats["kihagyott_kereses"] = len(keresesek) - len(osszes_varo)
    varo = osszes_varo[:max_searches] if max_searches else osszes_varo
    stats["hatralevo"] = len(osszes_varo) - len(varo)

    if dry:
        keret = f"max {max_results} talalat" if max_results else "MINDEN uj kereses"
        print(f"[SZARAZ] {len(varo)} kereses futna ({keret}):")
        for k in varo:
            print(f"    {k!r}")
        if stats["kihagyott_kereses"]:
            print(f"\n  {stats['kihagyott_kereses']} kereses KIHAGYVA "
                  f"({refresh_days} napon belul mar lefutott).")
        if stats["hatralevo"]:
            print(f"  {stats['hatralevo']} uj kereses a kovetkezo futasra marad.")
        # ⚠️ AZ AKTIV ACTOR ARAVAL, NEM BEDROTOZOTT SZAMMAL. Az actor a
        # `.env`-bol jon, es a ketto ara kilencszeres kulonbseget mutat --
        # egy fix szam eppen a koltseg-ellenorzest tenne hasznalhatatlanna.
        egysegar = pricing.serp_kereses_usd(valasztott.actor)
        if egysegar is None:
            print(f"\n  Becsult koltseg: ISMERETLEN AR "
                  f"({valasztott.actor} nincs a pricing.APIFY_SERP_ARAK-ban)")
        else:
            print(f"\n  Becsult koltseg: ~${len(varo) * egysegar:.4f}  "
                  f"(~${egysegar}/kereses, {valasztott.actor})")
        print("  Ez NEM kolt. Eles futas: a --dry nelkul.")
        return stats

    if not varo:
        print(f"Minden kereses lefutott mar {refresh_days} napon belul.")
        return stats

    lekerdezesek = [gyujtes.Lekerdezes(term=k, location="") for k in varo]
    gyujtes.futtat(_forras(engine), engine, lekerdezesek, max_results, stats,
                   verbose=verbose)

    if verbose:
        print(f"\n  kereses={stats['lekerdezes']}  talalat={stats['talalat']}")
        print(f"  uj ceg={stats['uj_ceg']}  mar ismert={stats['mar_ismert']}  "
              f"kihagyva={stats['kihagyva']} (katalogus/cikk)")
    return stats


def potlas(engine: EngineDef, dry: bool = False) -> dict:
    """A mar kifizetett, de ceghez nem kotott keresesi talalatok."""
    return gyujtes.potlas(_forras(engine), engine, dry=dry,
                          cimke=lambda ny: str(ny.get("title") or ny.get("url") or "?"))
