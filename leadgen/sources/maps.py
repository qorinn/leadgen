#!/usr/bin/env python3
"""Google Maps -> companies. A 4. szakasz forrasa.

A keresokifejezesek NEM itt vannak, hanem az engine definiciojaban
(leadgen/engines.py). Ez a modul iparag-fuggetlen: barmelyik EngineDef
maps_searches mezojet vegre tudja hajtani.

KOLTSEG: actorfuggo, es a kulonbseg nagysagrendi -- lasd az `ACTOROK`
tablazatot lent. A `--max-results` ezert marad kotelezo vedokorlat, es
minden futas kiirja a tenyleges koltseget.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .. import config, db, pricing, storage
from ..blocklist import resolve_company_key
from ..engines import EngineDef, MapsSearch
from . import apify

# ═══════════════════════════════════════════════════════════════════════════
#  MELYIK ACTOR HOZZA A TALALATOKAT
# ═══════════════════════════════════════════════════════════════════════════
# Ket dolog kulonbozik actoronkent, semmi mas:
#   1. milyen BEMENET kell neki  (`payload`)
#   2. milyen MEZONEVEKEN adja vissza az adatot (`mezok`)
#
# Az egesz tobbi kod (upsert, raw-first mentes, source_runs konyveles) ezt a
# ket fuggvenyt hivja, es kanonikus mezonevekkel dolgozik. Uj actort felvenni
# = egy uj `MapsActor` blokk itt. A valasztas a `.env`-bol jon
# (`config.MAPS_ACTOR`), ugyanaz a minta, mint az `LLM_BULK_MODEL`-nel.
#
# MIERT ERDEMES EZZEL FOGLALKOZNI (bake-off, 2026-09-06, 8 actor, ugyanaz a
# lekerdezes Pecsre): a `compass` $0.006-ot ker helyenkent, a `kaix`
# $0.00008-ot -- 75-szoros kulonbseg ugyanazert az adatert. A 21 pecsi
# ugynoksegbol a compass 20-at, a kaix 17-et hozott, es a kaix talalt egy
# olyat is, amit a compass nem. A tobbi hat actor vagy sokkal kevesebbet
# talalt (8-13 a 21-bol), vagy hasznalhatatlan adatot adott (az `enckay` a
# cimet elcsuszva parszolja es nulla telefonszamot ad).
#
# A `compass` SZANDEKOSAN BENNE MARAD: 36 ezer havi felhasznaloja van a kaix
# 205-evel szemben, es a bake-off napjan az egyik jelolt (`johnvc`) eppen
# uzemzavaros volt. Ha a kaix kiesik, egy `.env` sor visszakapcsolja.


# A kanonikus mezok: ezt a hat erteket hasznalja a tobbi kod. Ami ezen kivul
# van az actor valaszaban, az a `sources.raw_signal`-ban marad meg -- teljes
# egeszeben, ahogy jott.
_KANONIKUS = ("title", "website", "city", "phone", "categoryName", "placeId")


@dataclass(frozen=True)
class MapsActor:
    """Egy Google Maps Apify actor: hogyan hivjuk, es hogyan olvassuk."""
    actor: str
    payload: Callable[[str, str, int, MapsSearch], dict]
    mezok: Callable[[dict], dict]
    # A `storage.stable_source_url` ezekbol a mezokbol epit stabil
    # dedup-kulcsot, ha a talalatban nincs `url`.
    id_mezok: tuple[str, ...] = ("placeId", "place_id", "cid")


def _compass_payload(term: str, loc: str, darab: int, search: MapsSearch) -> dict:
    payload = {
        "searchStringsArray": [term],
        "locationQuery": loc,
        "maxCrawledPlacesPerSearch": darab,
        "language": "hu",
        "skipClosedPlaces": True,
    }
    if search.only_with_website:
        # Akinek nincs weboldala, azt nem tudjuk feldolgozni -- ne is
        # fizessunk erte. Az actor forrasnal szuri, nem utana.
        #
        # ⚠️ EZ A SZURO PENZBE KERUL: a compass talalatonkent +$0.001-t szamol
        # MINDEN alkalmazott szuroert (a `skipClosedPlaces` is ilyen), tehat
        # a $0.004-es alapdij $0.006-ra no. Merve 2026-09-06 ugyanazon a
        # lekerdezesen: 20 hely szurokkel $0.1202, szurok nelkul $0.0802 --
        # es a szurok nelkuli halmazban mindossze 2 volt weboldal nelkul,
        # 0 pedig zarva. Vagyis $0.04-ot fizettunk azert, hogy $0.008
        # erteku haszontalan talalatot elkeruljunk.
        payload["website"] = "withWebsite"
    return payload


def _kaix_payload(term: str, loc: str, darab: int, search: MapsSearch) -> dict:
    # A kaixnak NINCS "csak weboldallal" szuroje -- de nincs is ra szukseg:
    # nem szamol kulon szuro-dijat, es a meresben a 20 talalatbol 18-nak
    # amugy is volt weboldalja. A weboldal nelkulieket a `resolve_company_key`
    # ejti ki, ugyanugy, ahogy eddig is.
    return {
        "query": term,
        "location": loc,
        "maxResults": darab,
        "language": "hu",
        # `basic`: ~50 mezo, a leggyorsabb es a legolcsobb ut. A `detailed` /
        # `rich` modok fotokat, ertekeleseket, tulajdonos-adatot is hoznak --
        # egyiket sem hasznaljuk, tehat csak fizetnenk ertuk.
        "mode": "basic",
        "searchType": "area",
        "radius": search.radius_km,
        "radiusUnit": "km",
    }


def _compass_mezok(item: dict) -> dict:
    return {k: item.get(k) for k in _KANONIKUS}


def _kaix_mezok(item: dict) -> dict:
    return {
        "title": item.get("title"),
        "website": item.get("website"),
        "city": item.get("city"),
        # A `phoneIntl` a +36-os alak. A sima `phone` a magyar helyi formatum
        # ("06 30 ..."), amit a `normalize_phone` ugyanarra hoz -- de a
        # nemzetkozi alakbol indulni kevesebb feltetelezes.
        "phone": item.get("phoneIntl") or item.get("phone"),
        # ⚠️ NEM a `primaryTypeDisplayName`: az a meresben tobbnyire
        # "Szolgaltatasok" volt, vagyis hasznalhatatlan iparag-cimke. A
        # `googleMapsTypeLabel` adja a magyar kategoriat ("Marketingugynokseg",
        # "Marketingtanacsado") -- ugyanazt, amit a compass `categoryName`-je.
        "categoryName": item.get("googleMapsTypeLabel"),
        "placeId": item.get("placeId"),
    }


ACTOROK: dict[str, MapsActor] = {
    "compass/crawler-google-places": MapsActor(
        actor="compass/crawler-google-places",
        payload=_compass_payload,
        mezok=_compass_mezok,
    ),
    "kaix/google-maps-places-scraper": MapsActor(
        actor="kaix/google-maps-places-scraper",
        payload=_kaix_payload,
        mezok=_kaix_mezok,
    ),
}


def aktiv_actor() -> MapsActor:
    """A `.env`-ben beallitott actor. Beszedes hiba, ha nincs ilyen."""
    valasztott = config.MAPS_ACTOR
    if valasztott not in ACTOROK:
        raise SystemExit(
            f"HIBA: ismeretlen MAPS_ACTOR: {valasztott!r}\n"
            f"  Varom itt: {config.BASE / '.env'}\n"
            f"  Valaszthato: {', '.join(sorted(ACTOROK))}\n"
            "  Uj actor felvetele: leadgen/sources/maps.py -> ACTOROK")
    return ACTOROK[valasztott]


def _upsert_company(cur, item: dict, engine: EngineDef) -> tuple[str | None, bool]:
    """Egy Maps-talalat beirasa. `(company_id, uj_ceg_volt_e)`.

    A `company_id` None, ha a talalat nem azonosithato ceggé.

    MIERT ADJA VISSZA A "UJ VOLT-E" JELZEST: a hivo statisztikaja korabban a
    `sources` tabla `xmax`-abol vezette le, hogy uj ceget talaltunk-e --
    vagyis valojaban azt merte, hogy uj NYERS REKORD kerult-e be. A ketto
    addig esett egybe, amig egyetlen actor hozta az adatot. Actorvaltas utan
    NEM esik egybe: a `stable_source_url` mas kulcsot ad (a compass a Maps
    `url`-jet hasznalja, a kaixnak nincs `url` mezoje, tehat `maps:<placeId>`
    lesz belole), igy egy REG ISMERT ceg is uj nyers rekordot kap az uj
    actortol. A regi szamolas ilyenkor minden ceget "ujkent" jelentett volna.
    """
    website = (item.get("website") or "").strip()
    key = resolve_company_key(
        website=website,
        company_name=item.get("title"),
        city=item.get("city"),
        phone=item.get("phone"),
    )
    if not key.usable:
        return None

    from ..normalize import normalize_company_name, normalize_phone

    nev_kulcs = normalize_company_name(item.get("title") or "")
    varos = item.get("city")

    # ⚠️ A `companies` tablan KET egyedi megszoritas van, es az `on conflict`
    # csak EGYET tud kezelni:
    #     companies_domain_uniq     (normalized_domain)
    #     companies_name_city_uniq  (name_key, city)
    #
    # Eles hiba (2026-09-05): a "Zento Marketing / Szeged" ceg mar letezett
    # DOMAIN NELKUL (egy korabbi futasbol, `error` allapotban). A Maps most
    # domainnel hozta vissza -- az `on conflict (normalized_domain)` ezt NEM
    # fogta, mert a domain uj volt, es a (name_key, city) utkozes
    # `UniqueViolation`-t dobott. Ez az EGESZ batch tranzakciojat elvitte:
    # egyetlen duplikatum miatt a tobbi ceg sem kerult be, pedig a talalatokat
    # MAR KIFIZETTUK.
    #
    # Ezert eloszor MEGKERESSUK a ceget mindket kulcs szerint, es ha megvan,
    # FRISSITJUK -- csak akkor szurunk be, ha tenyleg uj.
    cur.execute(
        """
        select id from companies
         where (%(domain)s::text is not null
                and normalized_domain = %(domain)s::text)
            or (%(nev)s::text is not null
                and name_key = %(nev)s::text
                and city is not distinct from %(varos)s::text)
         limit 1
        """,
        {"domain": key.normalized_domain, "nev": nev_kulcs, "varos": varos},
    )
    meglevo = cur.fetchone()

    if meglevo:
        # A meglevo sort NEM irjuk felul vakon: a domaint es a varost csak
        # akkor toltjuk ki, ha eddig hianyzott. Igy egy kesobbi, pontosabb
        # forras (pl. a `resolve-domains`) eredmenye nem vesz el.
        cur.execute(
            """
            update companies
               set last_seen_at      = now(),
                   phone             = coalesce(phone, %s),
                   city              = coalesce(city, %s),
                   domain            = coalesce(domain, %s),
                   normalized_domain = coalesce(normalized_domain, %s),
                   platform_url      = coalesce(platform_url, %s)
             where id = %s
            """,
            (normalize_phone(item.get("phone") or ""), varos,
             website or None, key.normalized_domain, key.platform_url,
             meglevo["id"]),
        )
        return meglevo["id"], False

    cur.execute(
        """
        insert into companies (company_name, name_key, domain, normalized_domain,
                               platform_url, industry, city, phone,
                               campaign, best_offer, signal_score, status)
             values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'new')
        on conflict (normalized_domain) where normalized_domain is not null
        do update set
              last_seen_at = now(),
              phone = coalesce(companies.phone, excluded.phone),
              city  = coalesce(companies.city, excluded.city)
          returning id, (xmax = 0) as uj_sor
        """,
        (item.get("title"), nev_kulcs,
         website or None, key.normalized_domain, key.platform_url,
         item.get("categoryName"), varos,
         normalize_phone(item.get("phone") or ""),
         engine.campaign, engine.best_offer, engine.base_score),
    )
    row = cur.fetchone()
    if not row:
        return None, False
    return row["id"], bool(row["uj_sor"])


def _datasetek_behozasa(engine: EngineDef, dry: bool = False) -> dict:
    """A POTLAS ELSO FAZISA: kifizetett, de le nem toltott datasetek.

    Az `apify_runs` tabla a FIZETES pillanataban keletkezik (a futas
    elindult), nem a sikeres letolteskor -- lasd a 018-as migraciot. Ami ott
    `imported_at is null`, annak az adata meg az Apify-nal all.

    Ket eles eset vezetett ide (2026-09-07, ugyanazon a reggelen):
      - a letoltes elszallt egy SSL-timeouton, miutan az actor mar lefutott;
      - egy inditas valasza nem ert vissza, a kod ujat inditott, es a regi
        futas adata arvan maradt.

    A DATASET LETOLTESE NEM KERUL PENZBE -- a futasert fizettunk, az
    eredmeny olvasasa ingyenes. Ezert ez a fazis kockazat nelkul futhat
    minden nap.
    """
    stats = {"futas": 0, "uj_nyers": 0, "hibas": 0}
    rows = db.query(
        """
        select run_id, dataset_id, term, location, actor
          from apify_runs
         where imported_at is null and engine_key = %s
         order by started_at
        """,
        (engine.key,),
    )
    if not rows:
        return stats

    print(f"  {len(rows)} kifizetett futas adata meg nem jott at "
          f"(a letoltes INGYENES)")
    for r in rows:
        cimke = f"{r['term']!r} @ {r['location']}"
        if dry:
            print(f"    - {cimke}  (dataset={r['dataset_id']})")
            continue
        try:
            items = apify.dataset_items(r["dataset_id"])
        except Exception as exc:  # noqa: BLE001
            stats["hibas"] += 1
            print(f"    ✗ {cimke}: {type(exc).__name__}: {exc}")
            continue

        olvaso = ACTOROK.get(r["actor"], aktiv_actor())
        uj = 0
        with db.connect() as conn, conn.cursor() as cur:
            for nyers in items:
                source_url = storage.stable_source_url(
                    nyers, "maps", olvaso.id_mezok)
                raw = dict(nyers)
                raw["_ingest_context"] = {
                    "term": r["term"], "location": r["location"],
                    "engine": engine.key, "actor": r["actor"],
                    "potolt_futasbol": r["run_id"]}
                _, uj_forras = storage.save_source(
                    cur, engine.key, source_url, raw,
                    processing_status="discovered")
                uj += int(uj_forras)
            # A futas innentol nem "behozando". A ceghez kapcsolast a potlas
            # MASODIK fazisa vegzi -- ugyanaz a kod, ami a felig kiirt
            # ingesteket is helyrehozza, tehat nem duplikaljuk ide.
            cur.execute(
                "update apify_runs set imported_at = now(), items = %s "
                " where run_id = %s", (len(items), r["run_id"]))
        stats["futas"] += 1
        stats["uj_nyers"] += uj
        print(f"    ✅ {cimke}: {len(items)} talalat, ebbol {uj} uj")

    if dry:
        print("\n  (--dry: semmit nem toltottunk le)")
    return stats


def potlas(engine: EngineDef, dry: bool = False) -> dict:
    """A NYERSEN MEGVAN, DE CEGHEZ NEM KOTOTT talalatok potlolagos feldolgozasa.

    ⚠️ MIERT KELL EZ A PARANCS -- EZ NEM ELMELETI ESET.

    Az `ingest` KET szakaszban ir (lasd `ingest()`): eloszor a nyers talalatok
    mennek a `sources` tablaba SAJAT tranzakcioban ("raw-first"), es csak utana
    kovetkezik a ceghez kapcsolas egy MASODIK tranzakcioban. Ez szandekos: ha a
    masodik elszall, a MAR KIFIZETETT nyers adat akkor is megmarad.

    Csakhogy eddig semmi nem hozta vissza. Merve (2026-09-06): 24 talalat
    ragadt be igy `processing_status='discovered'` allapotban, 2026-08-31 es
    09-04 kozott -- 24 valodi ceg, egyik sem volt meg a `companies` tablaban,
    es mind ki volt fizetve. Nem vesztek el, csak senki nem nezett rajuk.

    A `discovered` allapot pontosan ezt jelenti: "nyersen megvan, de meg nem
    dolgoztuk fel". Az `unmatched` mas -- az azt jelenti, hogy MEGNEZTUK, es
    nem volt stabil cegazonositoja; azt nem probaljuk ujra.

    A parancs INGYENES: nincs benne egyetlen Apify-hivas sem, a `raw_signal`
    mezobol dolgozik. Ezert barmikor, kockazat nelkul ujrafuttathato.
    """
    stats = {"talalat": 0, "uj_ceg": 0, "mar_ismert": 0,
             "kulcs_nelkul": 0, "hibas": 0}

    # ── 1. FAZIS: ami meg AZ APIFY-NAL all (kifizetve, le nem toltve) ─────
    # A SORREND KOTOTT: ez tolti fel a `sources` tablat, amibol a 2. fazis
    # dolgozik. Forditva a most letoltott adat egy teljes napot varna.
    letoltes = _datasetek_behozasa(engine, dry=dry)
    stats["letoltott_futas"] = letoltes["futas"]
    stats["letoltes_hibas"] = letoltes["hibas"]

    # ── 2. FAZIS: ami MAR ITT VAN, de ceghez nincs kotve ──────────────────
    rows = db.query(
        """
        select id, raw_signal from sources
         where company_id is null
           and source_type = %s
           and processing_status = 'discovered'
         order by detected_at
        """,
        (engine.key,),
    )
    if not rows:
        print("  Nincs potolando talalat -- minden nyers rekord ceghez van kotve.")
        return stats

    print(f"  {len(rows)} nyers talalat var feldolgozasra (INGYENES, nincs Apify-hivas)")
    if dry:
        for r in rows[:20]:
            item = r["raw_signal"] or {}
            print(f"    - {str(item.get('title'))[:44]:<46} "
                  f"{item.get('website') or '-'}")
        if len(rows) > 20:
            print(f"    ... es meg {len(rows) - 20}")
        print("\n  (--dry: semmit nem irtunk)")
        return stats

    # ⚠️ REKORDONKENT SAJAT TRANZAKCIO. Ugyanaz a lecke, ami miatt ezek a sorok
    # egyaltalan beragadtak: egyetlen kozos tranzakcioban egy rossz rekord
    # (vagy egy megszakadt kapcsolat) MAGAVAL VINNE a tobbi 23-at is. Itt
    # minden sor kulon all vagy bukik, es a hiba nem allitja meg a tobbit.
    for r in rows:
        nyers = r["raw_signal"] or {}
        # A nyers rekord ATTOL AZ ACTORTOL szarmazik, amelyik akkor futott --
        # nem feltetlenul attol, ami MOST van beallitva. Az actor nevet az
        # `ingest` beleirja a `_ingest_context`-be; a regi (2026-09-06 elotti)
        # sorokban ez nincs meg, azok mind a compasstol jottek.
        forras_actor = (nyers.get("_ingest_context") or {}).get(
            "actor", "compass/crawler-google-places")
        olvaso = ACTOROK.get(forras_actor, ACTOROK["compass/crawler-google-places"])
        item = olvaso.mezok(nyers)
        stats["talalat"] += 1
        try:
            with db.connect() as conn, conn.cursor() as cur:
                company_id, uj_sor = _upsert_company(cur, item, engine)
                if company_id is None:
                    cur.execute(
                        """
                        update sources
                           set processing_status = 'unmatched',
                               processing_note = 'nincs stabil cegazonosito'
                         where id = %s
                        """,
                        (r["id"],),
                    )
                    stats["kulcs_nelkul"] += 1
                    print(f"    ⚠ {str(item.get('title'))[:44]:<46} nincs cegazonosito")
                    continue
                storage.link_source(cur, r["id"], company_id)
        except Exception as exc:  # noqa: BLE001
            stats["hibas"] += 1
            print(f"    ✗ {str(item.get('title'))[:44]:<46} {type(exc).__name__}: {exc}")
            continue

        if uj_sor:
            stats["uj_ceg"] += 1
            print(f"    ✅ {str(item.get('title'))[:44]:<46} {item.get('website') or '-'}")
        else:
            stats["mar_ismert"] += 1
            print(f"    = {str(item.get('title'))[:44]:<46} (mar ismert)")

    return stats


def _mar_lefutott(engine: EngineDef, refresh_days: int) -> set[tuple[str, str]]:
    """A mar vegrehajtott (kifejezes, telepules) parosok.

    A `refresh_days`-nel regebbi futasok ujra engedelyezettek: a Google Maps
    tartalma valtozik, uj cegek jelennek meg. Nulla = soha ne ismetelj.

    ⚠️ A LEKERDEZES SZANDEKOSAN NEM SZUR ACTORRA. A kerdes az, hogy "kerestunk
    mar erre a kifejezesre ezen a telepulesen?" -- nem az, hogy "kereste-e mar
    EZ AZ ACTOR". A ketto kozotti kulonbseg penz: ha actorra szurnenk, egy
    actorvaltas utan MINDEN korabbi lekerdezes ujra lefutna, es ujra
    kifizetnenk ugyanazokat a cegeket. Pont az ellen a hiba ellen keszult ez
    a tabla (lasd 005_source_runs.sql).

    Ha egy uj actorral SZANDEKOSAN akarod ujrajarni a mar lefuttatott
    kereseseket, arra a `--force` valo -- az kimondott dontes, nem egy
    actorvaltas eszrevetlen mellekhatasa.

    A MAPS ACTOROKRA viszont szurunk: ugyanabban a tablaban vannak a
    Profession.hu futasai is, es egy engine-nek elvileg lehet mindket forrasa.
    Egy allashirdetes-kereses nem szamit elvegzett Maps-keresesnek.
    """
    rows = db.query(
        """
        select term, location from source_runs
         where engine_key = %s and actor = any(%s)
           and (%s = 0 or run_at > now() - make_interval(days => %s))
        """,
        (engine.key, sorted(ACTOROK), refresh_days, refresh_days),
    )
    kesz = {(r["term"], r["location"]) for r in rows}

    # ⚠️ AMIERT MAR FIZETTUNK, AZT SEM FUTTATJUK UJRA.
    #
    # A `source_runs` sor a feldolgozas VEGEN keletkezik, ugyanabban a
    # tranzakcioban, mint a ceghez kapcsolas -- szandekosan, hogy egy elszallt
    # feldolgozas ne jelolje "keszne" a kereset. Csakhogy ennek volt egy
    # ki nem mondott ara: ha az ingest elszallt, a KOVETKEZO NAP ugyanazt a
    # keresest ujra megvette.
    #
    # Merve (2026-09-07, a mult heti Apify-szamlan):
    #     08-29, 08-30, 08-31, 09-01, 09-03  'online marketing ugynokseg' @ Debrecen
    #     09-05  ugyanaz @ Szeged  -- HAROMSZOR egy napon
    #     09-06  ugyanaz @ Pecs    -- HAROMSZOR egy napon
    # Mind kifizetve, es nulla uj ceg: a debreceni ugynoksegeket mar 08-21-en
    # begyujtottuk. A tolcser teteje kozben ugy nezett ki, mintha elfogyott
    # volna a piac -- pedig csak ugyanazt a fiokot nyitogattuk.
    #
    # Az `apify_runs` a FIZETES pillanataban keletkezik (018-as migracio),
    # tehat egy elszallt futas is nyomot hagy. Az adata nem vesz el: azt az
    # `ingest potlas` hozza be. Ujra megvenni tehat semmit nem oldana meg.
    fizetett = db.query(
        """
        select term, location from apify_runs
         where engine_key = %s
           and (%s = 0 or started_at > now() - make_interval(days => %s))
        """,
        (engine.key, refresh_days, refresh_days),
    )
    kesz |= {(r["term"], r["location"]) for r in fizetett}
    return kesz


def ingest(engine: EngineDef, max_results: int = 50, dry: bool = False,
           refresh_days: int = 30, force: bool = False,
           location: str | None = None) -> dict:
    """A engine maps_searches lekerdezeseinek vegrehajtasa.

    FOLYTATOLAGOS: a mar lefuttatott (kifejezes + telepules) parosokat
    kihagyja, es a kovetkezo, meg nem futott lekerdezessel folytatja. Igy egy
    ujabb `ingest` UJ cegeket hoz, nem ugyanazokert fizet megegyszer.

    A `max_results` a TELJES futasra vonatkozo felso korlat -- ez vedi a keretet.
    """
    stats = {"lekerdezes": 0, "talalat": 0, "uj_ceg": 0, "mar_ismert": 0,
             "kulcs_nelkul": 0, "kihagyva": 0, "hatralevo": 0}
    osszes = [
        (term, loc, search)
        for search in engine.maps_searches
        for term in search.terms
        for loc in search.locations
    ]

    if location:
        # Egy telepulesre szukites: igy tudod eloszor a legigeretesebb
        # varost vegigvinni, es abbol dontheted el, kell-e tobb.
        osszes = [p for p in osszes if location.lower() in p[1].lower()]
        if not osszes:
            print(f"  Nincs '{location}' nevu telepules az engine kereseseiben.")
            return stats

    kesz = set() if force else _mar_lefutott(engine, refresh_days)
    tervezett = [p for p in osszes if (p[0], p[1]) not in kesz]
    stats["kihagyva"] = len(osszes) - len(tervezett)
    valasztott = aktiv_actor()

    if dry:
        print(f"  actor             : {valasztott.actor}")
        print(f"  osszes lekerdezes : {len(osszes)}")
        print(f"  mar lefutott      : {stats['kihagyva']}  (kihagyva)")
        print(f"  most futna        : {len(tervezett)}, max {max_results} talalatig\n")
        for term, loc, _ in tervezett[:10]:
            print(f"    - {term!r} @ {loc}")
        if len(tervezett) > 10:
            print(f"    ... es meg {len(tervezett) - 10}")
        egysegar = pricing.maps_talalat_usd(valasztott.actor)
        if egysegar is None:
            # Nem talalunk ki arat. Ugyanaz a szabaly, mint az LLM-eknel.
            print(f"\n  Becsult koltseg: ISMERETLEN AR -- a {valasztott.actor} "
                  "nincs a pricing.APIFY_MAPS_ARAK tablaban.")
        else:
            # :.5f es nem {egysegar}: a kaix ara 8e-05, amit a Python
            # alapertelmezesben tudomanyos alakban irna ki.
            print(f"\n  Becsult koltseg: ~${max_results * egysegar:.4f} "
                  f"(${egysegar:.5f}/talalat)")
        return stats

    if not tervezett:
        print(f"  Minden lekerdezes lefutott mar (utolso {refresh_days} napban).")
        print("  Ujrafuttatas: --force, vagy uj kereso-kifejezes/telepules")
        print("  felvetele a leadgen/engines.py maps_searches mezojebe.")
        return stats

    maradek = max_results
    # ⚠️ A DB-KAPCSOLAT NEM LEHET NYITVA AZ APIFY-HIVAS ALATT.
    #
    # Korabban egyetlen `with db.connect()` fogta kozre az EGESZ ciklust --
    # tehat a kapcsolat nyitva allt (tetlenul) minden Apify-hivas alatt is,
    # ami 6-46 masodperc. A Supabase poolere a tetlen kapcsolatot lezarja, es
    # a kovetkezo iras `psycopg.OperationalError: server closed the connection
    # unexpectedly`-vel elszall.
    #
    # Merve: EZ okozta a 09-04-i es a 09-06-i ingest-bukast -- mindketto UTAN,
    # hogy az actor mar lefutott es a talalatokat KIFIZETTUK (31 ill. 21
    # talalat, $0.19 + $0.13). A hiba tehat nem "nem gyujtottunk", hanem
    # "gyujtottunk, fizettunk, es eldobtuk".
    #
    # Mostantol minden DB-muvelet SAJAT, rovid eletu kapcsolatot nyit,
    # KOZVETLENUL az iras elott. Az Apify-varakozas alatt nincs nyitott
    # kapcsolat, amit a pooler lezarhatna.
    for term, loc, search in tervezett:
        if maradek <= 0:
            stats["hatralevo"] = len(tervezett) - stats["lekerdezes"]
            break
        payload = valasztott.payload(
            term, loc, min(maradek, search.max_per_search), search)

        # A `run_actor` nem adja vissza a futas azonositoit -- a visszahivas
        # viszont megkapja oket, tehat itt fogjuk el, hogy a feldolgozas
        # vegen meg tudjuk jelolni importaltnak.
        futas_nyom: dict[str, str] = {}

        def _feljegyez(run_id: str, dataset_id: str,
                       _t: str = term, _l: str = loc) -> None:
            """A futas elindult -- MOSTANTOL FIZETUNK ERTE.

            Az alapertelmezett argumentumok (`_t`, `_l`) NEM kozmetika: a
            closure kulonben a ciklusvaltozo VEGSO erteket latna, es minden
            futas ugyanazzal a keresokifejezessel kerulne be.
            """
            futas_nyom["dataset_id"] = dataset_id
            db.execute(
                """
                insert into apify_runs (run_id, dataset_id, actor, engine_key,
                                        term, location)
                     values (%s, %s, %s, %s, %s, %s)
                on conflict (run_id) do nothing
                """,
                (run_id, dataset_id, valasztott.actor, engine.key, _t, _l))

        items = apify.run_actor(valasztott.actor, payload,
                                run_indult=_feljegyez)
        stats["lekerdezes"] += 1
        maradek -= len(items)

        # RAW-FIRST: ez a kulon tranzakcio commitol, mielott a ceghez
        # kapcsolas elkezdodik. Egy kesobbi upsert-hiba sem gorgetheti
        # vissza a mar kifizetett scraper-talalatokat.
        nyers_rekordok = []
        with db.connect() as raw_conn, raw_conn.cursor() as raw_cur:
            for nyers in items:
                source_url = storage.stable_source_url(
                    nyers, "maps", valasztott.id_mezok)
                raw = dict(nyers)
                # Az ACTOR neve is bekerul: enelkul a `potlas` nem tudna,
                # melyik mezoterkeppel kell olvasnia a nyers rekordot.
                raw["_ingest_context"] = {"term": term, "location": loc,
                                           "engine": engine.key,
                                           "actor": valasztott.actor}
                source_id, _ = storage.save_source(
                    raw_cur, engine.key, source_url, raw,
                    processing_status="discovered")
                nyers_rekordok.append((valasztott.mezok(nyers), source_id))

        # A CEGHEZ KAPCSOLAS is sajat, rovid eletu kapcsolatot kap: itt
        # mar nincs kozben Apify-hivas, tehat a kapcsolat nem all tetlenul.
        with db.connect() as conn, conn.cursor() as cur:
            for item, source_id in nyers_rekordok:
                stats["talalat"] += 1

                company_id, uj_ceg = _upsert_company(cur, item, engine)
                if company_id is None:
                    cur.execute(
                        """
                        update sources
                           set processing_status = 'unmatched',
                               processing_note = 'nincs stabil cegazonosito'
                         where id = %s
                        """,
                        (source_id,),
                    )
                    stats["kulcs_nelkul"] += 1
                    continue

                storage.link_source(cur, source_id, company_id)
                if uj_ceg:
                    stats["uj_ceg"] += 1
                else:
                    stats["mar_ismert"] += 1

            # Az adat ATJOTT es fel van dolgozva -- a futas nem "behozando"
            # tobbe. UGYANEBBEN a tranzakcioban, mint a ceghez kapcsolas: ha
            # az elszall, a futas maradjon behozandonak.
            if futas_nyom.get("dataset_id"):
                cur.execute(
                    "update apify_runs set imported_at = now(), items = %s "
                    " where dataset_id = %s and imported_at is null",
                    (len(items), futas_nyom["dataset_id"]))

            # A lekerdezes lefutott -- jegyezzuk fel, hogy legkozelebb ne
            # fizessunk ugyanezert megegyszer. UGYANABBAN a tranzakcioban,
            # mint a ceghez kapcsolas: ha az elszall, a "mar lefutott"
            # jelzes se maradjon ott -- kulonben a kovetkezo futas
            # atugorna ezt a lekerdezest, es a talalatok elvesznenek.
            cur.execute(
                """
                insert into source_runs (engine_key, actor, term, location,
                                         results, new_companies)
                     values (%s, %s, %s, %s, %s, %s)
                on conflict (engine_key, actor, term, location) do update
                        set results = excluded.results,
                            new_companies = excluded.new_companies,
                            run_at = now()
                """,
                (engine.key, valasztott.actor, term, loc,
                 len(items), stats["uj_ceg"]),
            )
    return stats
