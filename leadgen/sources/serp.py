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

from .. import blocklist, db, labels, normalize, storage
from ..engines import EngineDef
from . import apify, gyujtes

# A MAR BEKOTOTT, OLCSO actor. A terv (2026-09-04) az `apify/google-search-
# scraper`-t javasolta ($1.80/1000 oldal), de a `profession.py` domain-
# feloldasa ota ez a masik mar fut a rendszerben $0.50/1000 aron, ES megadja
# a `page_number` + `position` mezot -- vagyis mindent tud, amiert a dragabbat
# valasztottuk volna.
ACTOR = "scraperlink/google-search-results-serp-scraper"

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


def _kibont(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Az actor valaszabol lapos talalat-lista.

    ⚠️ AZ ACTOR MINDENT KETSZER AD VISSZA. Merve (2026-09-08,
    'autobuszos szemelyszallitas Debrecen'): HAROM dataset item jott vissza --
    az elso ketto egy-egy Google-oldal (10-10 talalat), a HARMADIK pedig egy
    OSSZESITO, ami ugyanazt a 20 talalatot megismetli. Kibontas nelkul minden
    ceg ketszer kerulne feldolgozasra.

    Nem az osszesito itemet probaljuk felismerni (a kulcsai lapok szamatol
    fuggenek), hanem URL SZERINT DEDUPALUNK -- ez akkor is helyes marad, ha az
    actor valasza valtozik.

    A `position` LAPONKENT ujraindul (mindket lapon 1-tol), ezert a valodi
    rangsor-helyet magunk szamoljuk ki.
    """
    # ⚠️ AZ ACTOR A HIBAT IS "SIKERES" FUTASKENT ADJA VISSZA.
    #
    # ELES ESET (2026-09-11): az actor ingyenes kerete (100 kereses) elfogyott,
    # es ettol kezdve MINDEN futas `SUCCEEDED` statusszal ert veget -- a
    # dataset viszont nem talalatokat tartalmazott, hanem ezt:
    #
    #     {"error": "Free tier limit reached (100 searches). An Apify paid
    #                plan is required to continue: ...", "keyword": "..."}
    #
    # A kod ezt "nulla talalat"-kent ertelmezte, tehat:
    #   - a kereses SIKERESKENT konyvelodott (`source_runs`), vagyis soha
    #     tobbe nem futott volna le ujra -- 20 keresokifejezes igy veszett el
    #   - es kozben minden ures futasert FIZETTUNK ($0.0005)
    #
    # A "nem tudom" SOHA nem lehet egyenlo a "nincs"-csel -- ugyanaz a
    # szabaly, mint a `guards`-nal ("guards hiba = nem kuldunk semmit").
    for item in items or []:
        hiba = (item or {}).get("error")
        if hiba:
            raise apify.ApifyError(
                f"{ACTOR}: a valasz hibat tartalmaz, nem talalatokat -- "
                f"{str(hiba)[:200]}")

    latott: dict[str, dict[str, Any]] = {}
    for item in items or []:
        try:
            lap = int(item.get("page_number") or 1)
        except (TypeError, ValueError):
            lap = 1
        for t in (item.get("results") or []):
            url = str(t.get("url") or t.get("link") or "").strip()
            if not url:
                continue
            try:
                poz = int(t.get("position") or 0)
            except (TypeError, ValueError):
                poz = 0
            rang = (lap - 1) * 10 + poz if poz else 999
            regi = latott.get(url)
            # Ugyanaz az URL tobb itemben is szerepel -- a LEGJOBB helyezes
            # szamit, mert az az igazi Google-rangsor.
            if regi is None or rang < regi["_rang"]:
                latott[url] = {**t, "url": url, "_rang": rang, "_lap": lap}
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


def _szetoszt(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """A kotegelt valasz szetbontasa keresesenkent, a `search_term` mezo alapjan.

    ⚠️ ELOSZOR A HIBAT NEZZUK, es az EGESZ kotegre. Ha az actor kvotaja
    elfogyott, MINDEN item hibauzenetet tartalmaz -- ilyenkor egyetlen
    kereses sem konyvelheto le sikeresnek.
    """
    csoportok: dict[str, list[dict[str, Any]]] = {}
    for item in items or []:
        hiba = (item or {}).get("error")
        if hiba:
            raise apify.ApifyError(
                f"{ACTOR}: a valasz hibat tartalmaz, nem talalatokat -- "
                f"{str(hiba)[:200]}")
        term = str((item or {}).get("search_term") or "").strip()
        if term:
            csoportok.setdefault(term, []).append(item)

    # A `_kibont` vegzi a dedupot es a rangsor-szamitast -- keresesenkent.
    return {term: _kibont(reszek) for term, reszek in csoportok.items()}


def _payload_koteg(lekerdezesek, maradek: int) -> dict[str, Any]:
    """Minden kereses EGY hivasban: soronkent egy, ahogy az actor keri.

    "Enter one full search query per line. Each line will be treated as a
    separate search." -- az actor bemeneti leirasa.
    """
    return {
        "keyword": "\n".join(lek.term for lek in lekerdezesek),
        "limit": _limit_ertek(TALALAT_KERESESENKENT),
        "country": "HU",
        "hl": "hu",
    }


def _forras(engine: EngineDef) -> gyujtes.Forras:
    return gyujtes.Forras(
        source_type=SOURCE_TYPE,
        actor=ACTOR,
        rokon_actorok=(ACTOR,),
        id_mezok=("url",),
        url_prefix="serp",
        payload=lambda lek, maradek: {
            "keyword": lek.term,
            "limit": _limit_ertek(min(maradek, TALALAT_KERESESENKENT)),
            "country": "HU",
            "hl": "hu",
        },
        kibont=_kibont,
        # ⚠️ KOTEGELT: minden kereses EGY actor-futasban. Kulon futasokban
        # minden kereses ujra megfizeti az INDITASI idot (merve: 6-18
        # masodperc) -- 88 keresesnel ez ~25 perc pluszt jelentene.
        kotegelt=True,
        payload_koteg=_payload_koteg,
        szetoszt=_szetoszt,
        feldolgoz=lambda cur, rekord, resz: _ceghez_kapcsol(cur, rekord, resz, engine),
    )


def ingest(engine: EngineDef, keresesek: tuple[str, ...], max_results: int = 0,
           dry: bool = False, refresh_days: int = 30, force: bool = False,
           verbose: bool = True) -> dict:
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

    futott = set() if force else gyujtes.mar_lefutott(
        engine.key, (ACTOR,), refresh_days)
    varo = [k for k in keresesek if (k, "") not in futott]
    stats["kihagyott_kereses"] = len(keresesek) - len(varo)

    if dry:
        keret = f"max {max_results} talalat" if max_results else "MINDEN uj kereses"
        print(f"[SZARAZ] {len(varo)} kereses futna ({keret}):")
        for k in varo:
            print(f"    {k!r}")
        if stats["kihagyott_kereses"]:
            print(f"\n  {stats['kihagyott_kereses']} kereses KIHAGYVA "
                  f"({refresh_days} napon belul mar lefutott).")
        print(f"\n  Becsult koltseg: ~${len(varo) * 0.0005:.4f}  "
              f"(~$0.0005/kereses)")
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
