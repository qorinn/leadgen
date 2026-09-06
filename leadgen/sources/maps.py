#!/usr/bin/env python3
"""Google Maps -> companies. A 4. szakasz forrasa.

A keresokifejezesek NEM itt vannak, hanem az engine definiciojaban
(leadgen/engines.py). Ez a modul iparag-fuggetlen: barmelyik EngineDef
maps_searches mezojet vegre tudja hajtani.

KOLTSEG: ~$5 / 1000 talalat (merve 2026-08-21). A `--max-results` ezert
kotelezo vedokorlat, es minden futas kiirja a tenyleges koltseget.
"""
from __future__ import annotations

from .. import db, pricing, storage
from ..blocklist import resolve_company_key
from ..engines import EngineDef
from . import apify

ACTOR = "compass/crawler-google-places"


def _upsert_company(cur, item: dict, engine: EngineDef) -> str | None:
    """Egy Maps-talalat beirasa. None, ha nem azonosithato ceggé."""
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
        return meglevo["id"]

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
    return row["id"] if row else None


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
            print(f"    - {str(item.get('title'))[:44]:<46} {item.get('website') or '-'}")
        if len(rows) > 20:
            print(f"    ... es meg {len(rows) - 20}")
        print("\n  (--dry: semmit nem irtunk)")
        return stats

    # ⚠️ REKORDONKENT SAJAT TRANZAKCIO. Ugyanaz a lecke, ami miatt ezek a sorok
    # egyaltalan beragadtak: egyetlen kozos tranzakcioban egy rossz rekord
    # (vagy egy megszakadt kapcsolat) MAGAVAL VINNE a tobbi 23-at is. Itt
    # minden sor kulon all vagy bukik, es a hiba nem allitja meg a tobbit.
    for r in rows:
        item = r["raw_signal"] or {}
        stats["talalat"] += 1
        try:
            with db.connect() as conn, conn.cursor() as cur:
                # "Uj ceg volt-e?" -- a `_upsert_company` ezt nem mondja meg,
                # a ceg `status`-abol pedig NEM vezetheto le (egy ma bekerult,
                # meg nem enrichelt ceg is `new`). A megbizhato jel a sorok
                # SZAMA a muvelet elott es utan.
                cur.execute("select count(*) as n from companies")
                elotte = cur.fetchone()["n"]

                company_id = _upsert_company(cur, item, engine)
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
                cur.execute("select count(*) as n from companies")
                uj_sor = cur.fetchone()["n"] > elotte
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
    """
    rows = db.query(
        """
        select term, location from source_runs
         where engine_key = %s and actor = %s
           and (%s = 0 or run_at > now() - make_interval(days => %s))
        """,
        (engine.key, ACTOR, refresh_days, refresh_days),
    )
    return {(r["term"], r["location"]) for r in rows}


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

    if dry:
        print(f"  osszes lekerdezes : {len(osszes)}")
        print(f"  mar lefutott      : {stats['kihagyva']}  (kihagyva)")
        print(f"  most futna        : {len(tervezett)}, max {max_results} talalatig\n")
        for term, loc, _ in tervezett[:10]:
            print(f"    - {term!r} @ {loc}")
        if len(tervezett) > 10:
            print(f"    ... es meg {len(tervezett) - 10}")
        print(f"\n  Becsult koltseg: ~${max_results * pricing.APIFY_TALALAT_USD:.2f}")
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
        payload = {
            "searchStringsArray": [term],
            "locationQuery": loc,
            "maxCrawledPlacesPerSearch": min(maradek, search.max_per_search),
            "language": "hu",
            "skipClosedPlaces": True,
        }
        if search.only_with_website:
            # Akinek nincs weboldala, azt nem tudjuk feldolgozni -- ne is
            # fizessunk erte. Az actor forrasnal szuri, nem utana.
            payload["website"] = "withWebsite"
        items = apify.run_actor(ACTOR, payload)
        stats["lekerdezes"] += 1
        maradek -= len(items)

        # RAW-FIRST: ez a kulon tranzakcio commitol, mielott a ceghez
        # kapcsolas elkezdodik. Egy kesobbi upsert-hiba sem gorgetheti
        # vissza a mar kifizetett scraper-talalatokat.
        nyers_rekordok = []
        with db.connect() as raw_conn, raw_conn.cursor() as raw_cur:
            for item in items:
                source_url = storage.stable_source_url(
                    item, "maps", ("placeId", "place_id", "cid"))
                raw = dict(item)
                raw["_ingest_context"] = {"term": term, "location": loc,
                                           "engine": engine.key}
                source_id, uj_forras = storage.save_source(
                    raw_cur, engine.key, source_url, raw,
                    processing_status="discovered")
                nyers_rekordok.append((item, source_id, uj_forras))

        # A CEGHEZ KAPCSOLAS is sajat, rovid eletu kapcsolatot kap: itt
        # mar nincs kozben Apify-hivas, tehat a kapcsolat nem all tetlenul.
        with db.connect() as conn, conn.cursor() as cur:
            for item, source_id, uj_forras in nyers_rekordok:
                stats["talalat"] += 1

                company_id = _upsert_company(cur, item, engine)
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
                if uj_forras:
                    stats["uj_ceg"] += 1
                else:
                    stats["mar_ismert"] += 1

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
                (engine.key, ACTOR, term, loc, len(items), stats["uj_ceg"]),
            )
    return stats
