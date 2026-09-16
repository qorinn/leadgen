#!/usr/bin/env python3
"""A feldolgozasi lanc: new -> enriched -> ready/scored/review/suppressed.

BATCH-ELT, ROVID FUTASOK. A terv "Fontos: mi fut hol" fejezete ezt irja elo:
minden lepes a DB `status` oszlopabol olvassa, hol tart, dolgozik egy adagot,
majd visszair. Ha egy futas elszall, csak az adott adag marad `error`-ban, a
tobbi ep -- es a kovetkezo futas automatikusan a kovetkezo adagot viszi.

Ettol lesz a rendszer ujraindithato: nincs allapot a folyamat memoriajaban.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import db, enrich, labels, normalize
from .engines import EngineDef


# ─── Enrichment ────────────────────────────────────────────────────────────

def run_enrich(limit: int = 0, verbose: bool = True) -> dict:
    """A `new` statuszu cegek weboldalanak feldolgozasa. `limit=0` = MIND.

    ⚠️ MIERT NINCS RAJTA KOLTSEGKORLAT: az enrichben NINCS AI-hivas. Sima
    HTTP-letoltes es HTML-parszolas -- a cegnev levezetese is tiszta Python
    (`cegnev_a_crawlbol`). Az egyetlen "ar" az ido: cegenkent ~4,5 masodperc,
    es 1 masodperc szunet ket keres kozott UGYANANNAL a domainnel (ez
    udvariassag, nem sebessegkorlat).

    A korabbi `limit=25` / a lancban `--limit 50` csak a lanc futasidejet
    hatarolta. Felhasznaloi dontes (2026-09-11): NE torlodjanak fel a leadek
    -- ami aznap bejon, az aznap menjen at a feldolgozason.
    """
    stats = {"feldolgozva": 0, "sikeres": 0, "hiba": 0, "kapcsolat": 0,
             "domain_nelkul": 0, "nev_javitva": 0}

    rows = db.query(
        """
        select c.id, c.company_name, c.normalized_domain, c.domain,
               c.scored_at, c.personalization, c.campaign,
               exists (select 1 from company_labels cl
                        where cl.company_id = c.id
                          and cl.label = 'provisional_name') as nev_ideiglenes
          from companies c
         where c.status = 'new'
         order by c.signal_score desc nulls last, c.first_seen_at
         {}
        """.format("limit %s" if limit else ""),
        (limit,) if limit else (),
    )
    if not rows:
        if verbose:
            print("  Nincs feldolgozando ceg (`new` statuszban).")
        return stats

    for row in rows:
        stats["feldolgozva"] += 1
        domain = row["normalized_domain"]

        if not domain:
            # Csak platform-oldal (Facebook stb.) -- nincs mit letolteni.
            with db.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "update companies set status = 'error', status_note = %s where id = %s",
                    ("nincs sajat domain (csak platform-oldal)", row["id"]),
                )
                labels.set_label(cur, row["id"], "domain_missing",
                                 {"reason": "nincs sajat domain"})
            stats["domain_nelkul"] += 1
            continue

        # Az EREDETI URL-t adjuk at (a forras tudja legjobban, hol el az oldal),
        # a normalizalt domain csak fallback.
        extract = enrich.fetch_site(domain, original_url=row.get("domain"), verbose=verbose)

        with db.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                insert into sources (company_id, source_type, source_url, raw_signal)
                     values (%s, 'website_crawl', %s, %s)
                on conflict (source_type, source_url) do update
                        set raw_signal = excluded.raw_signal, detected_at = now()
                """,
                (row["id"], f"https://{domain}", db.Json(extract.as_json())),
            )

            if not extract.ok:
                cur.execute(
                    "update companies set status = 'error', status_note = %s where id = %s",
                    (f"enrichment: {extract.error}"[:200], row["id"]),
                )
                stats["hiba"] += 1
                continue

            # ─── CEGNEV JAVITASA A LETOLTOTT OLDALBOL ────────────────
            #
            # A `serp.py` a Google TALALAT CIMEBOL veszi a nevet, mert az
            # ingest pillanataban nincs mas -- es az gyakran OLDALCIM:
            # "Rolunk", "Szerviz", "Kezdolap". A level igy "Tisztelt Rolunk
            # Csapata!" alakban indulna.
            #
            # ⚠️ CSAK A GYANUS NEVET IRJUK FELUL. Egy Mapsrol vagy
            # cegjegyzekbol szarmazo nev pontosabb, mint amit egy `<title>`-bol
            # kitalalunk -- azt nem cserelhetjuk le csendben.
            # ⚠️ CSAK A FORRAS JELZESERE JAVITUNK, NEM HEURISZTIKARA.
            #
            # Eles proba (2026-09-08): a "gyanus-e a nev" heurisztikara
            # inditva 42 ceg jott vissza, es a tobbsegnek MAPSROL szarmazo,
            # HELYES neve volt. A csere rosszabbat adott volna:
            #     "Kontraszt Web es Video Studio" -> "videofelvetel keszites"
            #     "Dog and Pony online marketing" -> "Marketingtanacsado"
            # A Maps a ceg VALODI nevet adja, csak hosszan -- azt egy
            # `<title>`-darabbal lecserelni mindig rontas.
            #
            # A `provisional_name` cimket viszont a SERP-forras teszi ra, ahol
            # BIZTOSAN tudjuk, hogy a nev a Google talalat cimebol jott.
            ideiglenes = bool(row.get("nev_ideiglenes"))
            if ideiglenes:
                uj_nev = enrich.cegnev_a_crawlbol(
                    extract.site_name, extract.title, domain)
                if uj_nev and uj_nev != row["company_name"]:
                    cur.execute(
                        "update companies set company_name = %s, name_key = %s "
                        " where id = %s",
                        (uj_nev, normalize.normalize_company_name(uj_nev),
                         row["id"]))
                    stats["nev_javitva"] = stats.get("nev_javitva", 0) + 1
                    if verbose:
                        print(f"      nev: {row['company_name']!r} -> {uj_nev!r}")
                if ideiglenes:
                    labels.clear_label(cur, row["id"], "provisional_name")

            for email, email_type, source_kind in enrich.pick_contacts(extract, domain):
                cur.execute(
                    """
                    insert into contacts (company_id, email, email_type,
                                          source_kind, local_check, source_url)
                         values (%s, %s, %s, %s, 'pass', %s)
                    on conflict (email) do nothing
                    """,
                    (row["id"], email, email_type, source_kind, f"https://{domain}"),
                )
                if cur.rowcount:
                    stats["kapcsolat"] += 1

            cur.execute("""
                select count(*) as n from contacts
                 where company_id = %s
                   and local_check is distinct from 'fail'
                   and coalesce(verify_result, '') <> 'invalid'
                   and coalesce(bounce_state, '') <> 'hard_bounce'
            """, (row["id"],))
            kapcsolatok = int(cur.fetchone()["n"])
            if kapcsolatok:
                labels.clear_label(cur, row["id"], "contact_missing")
            else:
                labels.set_label(cur, row["id"], "contact_missing",
                                 {"checked_url": f"https://{domain}"})
            labels.clear_label(cur, row["id"], "domain_missing")

            # A tech ujjlenyomat es a footer a cegre kerul: a 8.2 ("halott
            # fejleszto") engine kesobb ebbol dolgozik, ujra-letoltes nelkul.
            kovetkezo_status = "enriched"
            if row.get("scored_at"):
                kovetkezo_status = (
                    "ready" if kapcsolatok and row.get("personalization")
                    and row.get("campaign") else "scored"
                )
            cur.execute(
                """
                update companies
                   set status = %s,
                       status_note = null,
                       signal_score = signal_score
                                      + case when %s then 15 else 0 end
                 where id = %s
                """,
                (kovetkezo_status,
                 bool(extract.tech.get("copyright_year"))
                 and extract.tech["copyright_year"] <= 2023, row["id"]),
            )
            stats["sikeres"] += 1

    if verbose:
        print(f"\n  feldolgozva={stats['feldolgozva']} sikeres={stats['sikeres']} "
              f"hiba={stats['hiba']} uj kapcsolat={stats['kapcsolat']}")
    return stats


def nevek_javitasa(limit: int = 200, dry: bool = False,
                   verbose: bool = True) -> dict:
    """A gyanus cegnevek javitasa a MAR LETOLTOTT oldal adataibol.

    ⚠️ NEM CRAWLOL UJRA -- a `sources.raw_signal`-bol dolgozik, amit az
    `enrich` mar elmentett. Ingyenes, es barmikor ujrafuttathato.

    MIKOR KELL: a `serp.py` a Google talalat cimebol veszi a nevet
    ("Rolunk", "Szerviz"), es a nev-javitas csak 2026-09-08-tol fut az
    enrich reszekent. A KORABBAN bekerult cegeknel utolag kell atvezetni.
    """
    stats = {"vizsgalt": 0, "javitva": 0, "valtozatlan": 0}
    # ⚠️ CSAK AZ IDEIGLENES VAGY GYANUS NEVEKET NEZZUK. Egy eles proba
    # mutatta meg, miert (2026-09-08): szures nelkul 42 ceg jott vissza, es a
    # tobbsegnek MAPSROL szarmazo, HELYES neve volt -- a csere rosszabbat
    # adott volna ("Kontraszt Web es Video Studio" -> "videofelvetel
    # keszites"). A Maps a ceg valodi nevet adja, csak hosszan.
    # ⚠️ A SZURES AZ SQL-BEN VAN, NEM A CIKLUSBAN. Elobb a `limit` vagta le a
    # listat, es CSAK UTANA szurtunk a cimkere -- mivel a rendezes a
    # legregebbi ceggel kezd, a frissen bekerult (es eppen javitando) cegek
    # a limiten kivul estek. A parancs igy "0 javitva"-t jelentett, holott
    # volt mit javitani.
    rows = db.query("""
        select c.id, c.company_name, c.normalized_domain, s.raw_signal
          from companies c
          join sources s on s.company_id = c.id
                        and s.source_type = 'website_crawl'
         where exists (select 1 from company_labels cl
                        where cl.company_id = c.id
                          and cl.label = 'provisional_name')
         order by c.first_seen_at
         limit %s
    """, (limit,))

    for row in rows:
        stats["vizsgalt"] += 1
        rs = row["raw_signal"] or {}
        uj_nev = enrich.cegnev_a_crawlbol(
            rs.get("site_name") or "", rs.get("title") or "",
            row["normalized_domain"] or "")
        if not uj_nev or uj_nev == row["company_name"]:
            # A nev mar helyes -- a cimke lekerul, hogy ne nezzuk ujra.
            stats["valtozatlan"] += 1
            if not dry:
                db.execute("delete from company_labels where company_id = %s "
                           "  and label = 'provisional_name'", (row["id"],))
            continue
        if verbose:
            print(f"  {str(row['company_name'])[:28]:<30} -> {uj_nev[:38]}")
        if dry:
            stats["javitva"] += 1
            continue
        db.execute(
            "update companies set company_name = %s, name_key = %s where id = %s",
            (uj_nev, normalize.normalize_company_name(uj_nev), row["id"]))
        db.execute("delete from company_labels where company_id = %s "
                   "  and label = 'provisional_name'", (row["id"],))
        stats["javitva"] += 1

    if verbose:
        print(f"\n  gyanus nev={stats['vizsgalt']}  javitva={stats['javitva']}  "
              f"mar helyes volt={stats['valtozatlan']}"
              + ("   [SZARAZ -- nem irtam]" if dry else ""))
    return stats


def reclassify_contacts(verbose: bool = True) -> dict:
    """A tarolt `email_type` ujraszamolasa a MAI szabalyok szerint.

    A tipus a cim helyi reszebol szamolhato (`enrich.classify_email`), tehat
    tiszta ujraszamolas: nincs halozat, nincs koltseg, barmikor futtathato.

    MIERT KELL: a tipus a KINYERES pillanataban dol el es beleirodik a
    `contacts.email_type`-ba. Ha a szabaly kesobb valtozik -- uj tipus
    (`sales`), vagy egy hianyzo elotag potlasa (`hi@`) --, a MAR TAROLT sorok
    a regi szabaly szerint maradnak, es az export csendben a regi rangsor
    szerint valaszt. A hiba nema: a level kimegy, csak nem a legjobb cimre.
    """
    rows = db.query("select id, email, email_type from contacts")
    valtozott: list[tuple[str, str, str]] = []
    with db.connect() as conn, conn.cursor() as cur:
        for r in rows:
            uj = enrich.classify_email(r["email"])
            if uj != (r["email_type"] or ""):
                cur.execute("update contacts set email_type = %s where id = %s",
                            (uj, r["id"]))
                valtozott.append((r["email"], r["email_type"] or "(nincs)", uj))

    if verbose:
        for email, regi, uj in valtozott:
            print(f"  {email:38} {regi} -> {uj}")
        print(f"\n  megnezve={len(rows)} atsorolva={len(valtozott)}")
    return {"nezve": len(rows), "valtozott": len(valtozott)}


def rescan_contacts(limit: int = 25, verbose: bool = True) -> dict:
    """Ujra megnezi a weboldalakat, es CSAK HOZZAAD cimeket. Nem torol, es a
    ceg statuszahoz sem nyul.

    MIERT NEM A `redo()` VALO ERRE: az `redo()` TOROL (a regi, gyanus
    kontaktokat) es `new`-ra allitja a statuszt. Az helyes, ha egy konkret
    ceg cime hibasnak bizonyult -- de rossz, ha csak TOBB cimet szeretnenk
    osszegyujteni egy mar mukodo cegnel:

      - a torles utan, ha a letoltes epp elszall, a ceg elveszti a MEGLEVO,
        jo cimet is;
      - a `new` statusz kiutne a folyamatban levo cegeket a tolcserbol.

    Ez a fuggveny ezert kizarolag `insert ... on conflict do nothing`-ot
    csinal. Ujrafuttathato, es a legrosszabb esetben nem talal semmit.

    MIKOR KELL: ha az `enrich.py` kinyerese BOVULT (uj forras, pl. a
    2026-09-02-i Cloudflare-visszafejtes es JSON-LD), es a mar feldolgozott
    cegeknel utolag is meg akarjuk talalni, amit korabban nem lattunk.
    """
    stats = {"nezve": 0, "uj_kapcsolat": 0, "hiba": 0}
    rows = db.query(
        """
        select id, company_name, normalized_domain, domain
          from companies
         where normalized_domain is not null
           and status <> 'new'
         order by signal_score desc nulls last, first_seen_at
         limit %s
        """,
        (limit,))

    for row in rows:
        stats["nezve"] += 1
        domain = row["normalized_domain"]
        extract = enrich.fetch_site(domain, original_url=row.get("domain"), verbose=False)
        if not extract.ok:
            stats["hiba"] += 1
            if verbose:
                print(f"  -    {domain:34} {extract.error[:60]}")
            continue

        ujak = []
        with db.connect() as conn, conn.cursor() as cur:
            for email, email_type, source_kind in enrich.pick_contacts(extract, domain):
                cur.execute(
                    """
                    insert into contacts (company_id, email, email_type,
                                          source_kind, local_check, source_url)
                         values (%s, %s, %s, %s, 'pass', %s)
                    on conflict (email) do nothing
                    """,
                    (row["id"], email, email_type, source_kind, f"https://{domain}"))
                if cur.rowcount:
                    ujak.append(email)
                    stats["uj_kapcsolat"] += 1
            if ujak:
                labels.clear_label(cur, row["id"], "contact_missing")
        if verbose and ujak:
            print(f"  + {len(ujak):2} {domain:34} {', '.join(ujak[:3])}"
                  f"{' ...' if len(ujak) > 3 else ''}")

    if verbose:
        print(f"\n  megnezve={stats['nezve']} uj kapcsolat={stats['uj_kapcsolat']} "
              f"elerhetetlen={stats['hiba']}")
    return stats


def redo_errors(limit: int = 50) -> int:
    """A `status='error'` cegek visszaallitasa `new`-ra, ujraprobalasra.

    MIERT KELL: egy `error` cegert SOHA semmi nem nyul ujra. A `run_enrich`
    csak `new` statuszt olvas, tehat egy PILLANATNYI hiba -- timeout, egy
    perces kiszolgalo-kimaradas, egy 403 -- veglegesen kiejti a ceget a
    tolcserbol. Merve (2026-09-02): a kontakt nelkuli 61 cegbol 26 volt
    `error`, es ebbol OT MAR UGYANABBAN A PERCBEN elerheto volt kezzel
    probalva (allinagency.hu, publica.hu, chiro.hu, exaline.hu,
    marketing-consulting.hu). Nem a weboldaluk volt rossz, hanem a
    pillanat, amikor megneztuk.

    A kontaktokhoz NEM nyul (ellentetben a `redo()`-val): itt nincs okunk
    gyanakodni a meglevo cimekre, csak ujra meg akarjuk nezni az oldalt.
    """
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            update companies set status = 'new', status_note = 'ujraprobalas (error)'
             where id in (
               select id from companies where status = 'error'
                order by signal_score desc nulls last, first_seen_at
                limit %s
             )
            """,
            (limit,))
        return cur.rowcount


@dataclass
class RedoResult:
    talalt: bool
    blocked: bool = False
    torolt_kapcsolat: int = 0


def redo(domain: str) -> RedoResult:
    """Egy mar feldolgozott ceg ujra `new` statuszba allitasa, hogy a
    kovetkezo `enrich` futas ujra letoltse es kinyerje a kontaktjait --
    pl. az enrich.py egy javitasa (2026-09-02: HTML-attributumbol tevesen
    kiolvasott placeholder-email) utan.

    A `source_kind IS NULL` kontaktokat -- ezeket a JAVITAS ELOTTI kod irta,
    tehat a HTML-attributumbol is szarmazhatnak -- torli, DE csak akkor, ha
    semmilyen outreach sor nem hivatkozik rajuk (a kuldesi elozmenyt sosem
    torli csendben). Ha egy ilyen cimre mar ment level, azt kezzel kell
    atnezni (`review --contacts <domain>`).

    Ha a cegnek FOLYAMATBAN levo (`queued`/`sent`) megkeresese van, a redo
    NEM fut le -- eloszor `review --reject <domain>`-nel le kell zarni,
    kulonben a domain lock alatt fel-ujraindulna a szekvencia.
    """
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("select id from companies where normalized_domain = %s", (domain,))
        hit = cur.fetchone()
        if not hit:
            return RedoResult(talalt=False)

        cur.execute(
            "select 1 from outreach where company_id = %s and status in ('queued','sent') limit 1",
            (hit["id"],))
        if cur.fetchone():
            return RedoResult(talalt=True, blocked=True)

        cur.execute(
            """
            delete from contacts
             where company_id = %s
               and source_kind is null
               and not exists (
                 select 1 from outreach where outreach.contact_id = contacts.id
               )
            """,
            (hit["id"],))
        torolt = cur.rowcount

        cur.execute(
            "update companies set status = 'new', status_note = 'ujra-enrichment' "
            "where id = %s", (hit["id"],))

    return RedoResult(talalt=True, torolt_kapcsolat=torolt)


# ─── Minosites ─────────────────────────────────────────────────────────────

def run_qualify(engine: EngineDef, limit: int = 0, verbose: bool = True) -> dict:
    """Az `enriched` cegek minositese az engine kulcsszavai alapjan.

    `limit=0` = MIND. A minosites determinisztikus es ingyenes (kulcsszo-
    egyezes a mar letoltott oldalon), tehat nincs ok korlatozni -- a korlat
    csak feltorlodast okozna.
    """
    # ⚠️ VAN ENGINE, AMIT NEM EZ MINOSIT -- ES A CSENDES FUTAS ITT ARTANA.
    #
    # Ez a fuggveny EGY kampanyra szur (`where c.campaign = engine.campaign`)
    # es a vegen `ready`-t ir. A `web_audit` viszont HAROM kampany kozott
    # oszt (SEO / modernizalas / uzleti funkciok), es a szog kivalasztasa
    # maga a minosites -- azt a `webaudit.py` vegzi.
    #
    # Egy `qualify --engine web_audit` e nelkul lefutna, es minden ceget
    # `ready`-be tenne a PLACEHOLDER kampannyal (`web_audit`) es URES
    # nyitomondattal. Nem dobna hibat: a leadek egyszeruen rossz allapotban
    # allnanak, es az export "jova nem hagyott kampany"-kent hagyna ki oket.
    if engine.sajat_minosites:
        raise SystemExit(
            f"HIBA: a(z) {engine.key!r} engine-t nem a kozos `qualify` minositi.\n"
            f"  Helyette: ./leadgen.sh {engine.sajat_minosites}")

    stats = {"vizsgalt": 0, "ready": 0, "versenytars": 0, "atnezendo": 0,
             "nem_fit": 0, "nincs_email": 0, "altalanos_level": 0}

    rows = db.query(
        """
        select c.id, c.company_name, c.normalized_domain,
               s.raw_signal,
               (select count(*) from contacts ct where ct.company_id = c.id) as kapcsolatok,
               -- Az IPARAGI mondat a lookalike-kampanyhoz. Mas engine-nel
               -- NULL, tehat nem zavar: a `sources.source_type='serp'`
               -- feltetel csak ott teljesul.
               --
               -- A ceg -> mag kapcsolat a KERESOKIFEJEZESEN keresztul megy: a
               -- `gyujtes.futtat` minden nyers rekordba beleirja, melyik
               -- keresesbol jott (`_ingest_context.term`), a mag pedig tarolja
               -- a sajat kereseseit. Igy nem kellett uj oszlop a `companies`-ba.
               (select ls.problema
                  from sources sr
                  join lookalike_seeds ls
                    on ls.aktiv
                   and ls.keresesek ? (sr.raw_signal->'_ingest_context'->>'term')
                 where sr.company_id = c.id and sr.source_type = 'serp'
                 limit 1) as lookalike_problema
          from companies c
          join sources s on s.company_id = c.id and s.source_type = 'website_crawl'
         where c.status = 'enriched' and c.campaign = %s
         order by c.signal_score desc nulls last
         {}
        """.format("limit %s" if limit else ""),
        (engine.campaign, limit) if limit else (engine.campaign,),
    )

    for row in rows:
        stats["vizsgalt"] += 1
        raw = dict(row["raw_signal"] or {})
        # Az engine `personalization` visszahivasa csak `(QualifyResult, dict)`-et
        # kap -- nincs DB-hozzaferese, es nem is lehet (a minosites
        # determinisztikus es ingyenes lepes). Ami a mondathoz kell, azt a
        # lekerdezes hozza, es itt adjuk at.
        raw["_lookalike_problema"] = row.get("lookalike_problema") or ""
        # A minositeshez a letoltott oldalak szoveget hasznaljuk. A raw_signal
        # csak a kivonatot orzi, ezert a cache-bol olvassuk vissza a szoveget.
        szoveg = _cached_text(row["normalized_domain"])
        szoveg += " " + (raw.get("title") or "") + " " + (raw.get("meta_description") or "")

        # Cim + meta leiras + menu = "eros kontextus". Ami itt szerepel, az a
        # ceg sajat ajanlata, nem ugyfel-referencia.
        eros = " ".join(filter(None, (
            raw.get("title"), raw.get("meta_description"), raw.get("nav_text"))))
        q = engine.qualifier.check(szoveg, strong_context=eros)

        if not q.ok and q.is_competitor:
            db.execute(
                """
                insert into suppression (normalized_domain, reason, note)
                     values (%s, 'competitor', %s)
                on conflict (normalized_domain) where normalized_domain is not null
                                                 and email is null do nothing
                """,
                (row["normalized_domain"], f"kizaro kulcsszo: {', '.join(q.blockers[:3])}"),
            )
            db.execute(
                "update companies set status = 'suppressed', status_note = %s where id = %s",
                (f"versenytars: {', '.join(q.blockers[:3])}"[:200], row["id"]),
            )
            stats["versenytars"] += 1
            continue

        if not q.ok and q.needs_review:
            # Gyenge kizaro jel: lehet ugyfel-referencia vagy blogcikk is.
            # NEM dobjuk el -- a `leadgen review` listazza emberi dontesre.
            with db.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    update companies set status = 'review',
                                         personalization = %s,
                                         signal_summary = %s,
                                         status_note = %s
                     where id = %s
                    """,
                    (engine.personalization(q, raw),
                     f"{engine.label} | kulcsszavak: {', '.join(q.hits[:5])}"[:300],
                     f"ATNEZENDO -- gyenge kizaro jel: {', '.join(q.blockers[:3])}"[:200],
                     row["id"]),
                )
                labels.set_label(cur, row["id"], "manual_review",
                                 {"blockers": q.blockers[:3]})
            stats["atnezendo"] = stats.get("atnezendo", 0) + 1
            continue

        if not q.ok:
            # Ez csak azt jelenti, hogy EHHEZ a kampanyhoz nincs eleg eros
            # jel. A ceg ettol meg mas szolgaltatasi iranyban jo lead lehet.
            with db.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    "update companies set status = 'scored', status_note = %s where id = %s",
                    (f"nincs alatamasztott kampanyszog: {q.reason}"[:200], row["id"]),
                )
                labels.set_label(cur, row["id"], "personalization_missing",
                                 {"reason": q.reason, "campaign": engine.campaign})
            stats["nem_fit"] += 1
            continue

        if not row["kapcsolatok"]:
            with db.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    update companies
                       set status = 'scored', personalization = %s,
                           signal_summary = %s,
                           status_note = 'minositest atment, de nincs email cim'
                     where id = %s
                    """,
                    (engine.personalization(q, raw),
                     f"{engine.label} | talalt kulcsszavak: {', '.join(q.hits[:5])}"[:300],
                     row["id"]),
                )
                labels.set_label(cur, row["id"], "contact_missing",
                                 {"campaign": engine.campaign})
            stats["nincs_email"] += 1
            continue

        mondat = engine.personalization(q, raw)

        # ⚠️ VAN KAMPANY, AHOL A SZEMELYRE SZABAS NEM DISZ, HANEM FELTETEL.
        # Az `ops_lookalike`-nal az iparagi mondat AZ EGYETLEN relevancia-jel:
        # nelkule a level teljesen generikus hideg email. Ilyenkor NEM megy
        # `ready`-be, hanem emberi dontesre var.
        if engine.personalization_kotelezo and not mondat.strip():
            with db.connect() as conn, conn.cursor() as cur:
                cur.execute(
                    """update companies set status = 'review',
                                            signal_summary = %s,
                                            status_note = %s
                        where id = %s""",
                    (f"{engine.label} | talalt kulcsszavak: {', '.join(q.hits[:5])}"[:300],
                     "ATNEZENDO -- nincs szemelyre szabas, altalanos level menne ki",
                     row["id"]))
                labels.set_label(cur, row["id"], "personalization_missing",
                                 {"campaign": engine.campaign,
                                  "note": "a kampany megkoveteli a szemelyre szabast"})
            stats["atnezendo"] = stats.get("atnezendo", 0) + 1
            continue

        with db.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                update companies
                   set status = 'ready',
                       personalization = %s,
                       signal_summary = %s,
                       status_note = null,
                       signal_score = signal_score + 10
                 where id = %s
                """,
                (mondat,
                 f"{engine.label} | talalt kulcsszavak: {', '.join(q.hits[:5])}"[:300],
                 row["id"]),
            )
            labels.clear_label(cur, row["id"], "contact_missing")
            labels.clear_label(cur, row["id"], "manual_review")
            if mondat.strip():
                labels.clear_label(cur, row["id"], "personalization_missing")
            else:
                # ⚠️ READY, DE SZEMELYRE SZABAS NELKUL -- ez LATSZODJON.
                #
                # A sablon ilyenkor a sajat, altalanos tartalek-mondatara esik
                # vissza: a level nem lesz teves, de teljesen generikus. Az
                # `ops_lookalike`-nal ez kulonosen szamit, mert ott az iparagi
                # mondat AZ EGYETLEN relevancia-jel.
                #
                # Merve (2026-09-08): 15 `ready` lookalike-leadbol 13 igy allt,
                # mert egy kezi tesztkeresesbol szarmaztak, amihez nincs mag.
                # Cimke nelkul ez a kikuldesig lathatatlan maradt volna.
                labels.set_label(cur, row["id"], "personalization_missing",
                                 {"campaign": engine.campaign,
                                  "note": "a sablon tartalek-mondata megy ki"})
                stats["altalanos_level"] = stats.get("altalanos_level", 0) + 1
        stats["ready"] += 1

    if verbose:
        print(f"  vizsgalt={stats['vizsgalt']}  READY={stats['ready']}  "
              f"ATNEZENDO={stats['atnezendo']}  versenytars={stats['versenytars']}  "
              f"nincs kampanyszog={stats['nem_fit']}  nincs email={stats['nincs_email']}")
        if stats["atnezendo"]:
            print(f"\n  {stats['atnezendo']} ceg emberi dontesre var: leadgen review")
        if stats["altalanos_level"]:
            print(f"\n  ⚠️ {stats['altalanos_level']} `ready` ceg SZEMELYRE SZABAS "
                  f"NELKUL: a sablon altalanos tartalek-mondata menne ki.")
    return stats


def _cached_text(domain: str) -> str:
    """A letoltott HTML-bol kinyert szoveg, ujra-letoltes nelkul."""
    from selectolax.parser import HTMLParser
    from . import config

    d = config.CACHE_DIR / domain
    if not d.exists():
        return ""
    parts = []
    for f in sorted(d.glob("*.html")):
        try:
            parts.append(enrich._text_of(HTMLParser(f.read_text(encoding="utf-8"))))
        except Exception:
            continue
    return " \n".join(parts)
