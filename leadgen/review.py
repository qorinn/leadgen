#!/usr/bin/env python3
"""Emberi dontes: review/hold/rejected vagy automatikusan versenytarskent
kizart cegek jovahagyasa/elutasitasa.

EGY FORRAS, KET HIVO (WEBUI-TERV.md F5, ugyanaz a minta, mint a
report.py *_adat() fuggvenyei -- lasd annak modul-docstringjet): a CLI
`review --approve/--reject/--suppressed` es a webui `/api/review/*` router
UGYANEZEKET a fuggvenyeket hivja. Korabban ez a logika a cli.py-ban, egy
argparse-kezelo torzsebe volt irva -- ha a webui kulon SQL-t irna ugyanerre,
ket hely donthetne el csendben maskepp, melyik statusz-atmenet engedelyezett.

A fuggvenyek DOMAIN szerint dolgoznak, nem company_id szerint -- ez szandekos:
igy a CLI (`--approve <domain>`, `--reject <domain>`) viselkedese es kimenete
szo szerint valtozatlan marad. A webui router (id-bol jon a URL-ben) old fel
id -> domain iranyban, mielott ide hivna.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import db, enrich, labels, normalize

# Azok a `companies.status` ertekek, ahol a dontes MEG HATRAVAN: itt varunk
# embert, es itt van ertelme a jovahagyas/elutasitas parosnak.
#
# MIERT ITT VAN, ES MIERT KERUL AT A `/api/meta`-ba: a webui listajaban a
# dontesi gombok csak ezeknel a statuszoknal jelennek meg. Ha a frontend a
# `"review"` stringet irna le sajat maganak, ket helyen kellene karbantartani
# ugyanazt az uzleti listat -- pontosan az, amit a WEBUI-TERV Invariansok #1
# tilt, es amit a `test_a_frontend_nem_drotoz_be_uzleti_listat` teszt fog is.
DONTESRE_VARO_STATUSZOK = ("review",)


@dataclass
class ApproveResult:
    talalt: bool
    uj_status: str | None = None


def approve(domain: str) -> ApproveResult:
    """A gep automatikus VERSENYTARS-dontese (es a review/hold/rejected
    allapot) felulbiralhato innen. Mas suppression-ok (leiratkozas, bounce)
    ezen a fuggvenyen at sem oldhatok fel veletlenul -- a WHERE-ben nincsenek
    benne."""
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            select c.id,
                   exists (
                     select 1 from contacts ct
                      where ct.company_id = c.id
                        and ct.local_check is distinct from 'fail'
                        and coalesce(ct.verify_result, '') <> 'invalid'
                        and coalesce(ct.bounce_state, '') <> 'hard_bounce'
                   ) as van_kapcsolat
              from companies c
             where c.normalized_domain = %s
               and (
                 c.status in ('review', 'hold', 'rejected')
                 or (c.status = 'suppressed' and exists (
                   select 1 from suppression sp
                    where sp.normalized_domain = c.normalized_domain
                      and sp.reason = 'competitor'
                 ))
               )
            """,
            (domain,))
        hit = cur.fetchone()
        if not hit:
            return ApproveResult(talalt=False)

        cur.execute("delete from suppression where normalized_domain = %s "
                    "and reason = 'competitor'", (domain,))
        uj_status = "ready" if hit["van_kapcsolat"] else "scored"
        cur.execute(
            "update companies set status = %s, status_note = 'kezi jovahagyas' "
            "where id = %s", (uj_status, hit["id"]))
        for label in ("manual_review", "enterprise_hold", "legacy_rejected"):
            labels.clear_label(cur, hit["id"], label)
    return ApproveResult(talalt=True, uj_status=uj_status)


@dataclass
class BounceOverrideResult:
    talalt: bool
    cim: str | None = None


def bounce_override(domain: str) -> BounceOverrideResult:
    """Egy hard bounce miatt kizart ceg visszahozasa -- EMBERI dontes.

    MIKOR JOGOS: ha a visszapattanast nem a ceg okozta, hanem MI. Valos eset
    (2026-09-02): az enrichment egy urlap-placeholderbol
    (`<input placeholder="x@y.hu">`) olvasott ki cimet, tehat a cim sosem
    letezett. A konzervativ hard-bounce szabaly (feedback.py, 2026-08-20)
    azt feltetelezi, hogy a cim egy ELAVULT FORRASBOL jott, es ezert a
    masodik cim is rossz lenne -- ez itt nem all.

    AMI NEM VALTOZIK: a CIM-szintu suppression marad. A rossz cimre soha tobbe
    nem megy level; a ceg viszont megkeresheto egy masik, ujra kinyert cimen.
    A `bounce_override` cimke tartos: a `feedback` ezt latva nem teszi vissza
    a ceget suppressionbe, amikor a guards kesobb ujra beolvassa ugyanazt a
    bounce-ot a postafiokbol.
    """
    with db.connect() as conn, conn.cursor() as cur:
        # A FELTETEL A HARD BOUNCE LETE, NEM A CEG MAI ALLAPOTA. A ket eset,
        # amiben ezt hivni kell, kulonbozo statuszban talalja a ceget:
        #   - a guards mar lefutott  -> a ceg `suppressed`
        #   - a guards MEG NEM futott -> a ceg meg `sent`/`queued`, es a
        #     felulbiralas MEGELOZI a suppressiont (a cimke miatt a feedback
        #     mar nem fogja kizarni, amikor a bounce-ot beolvassa)
        # A masodik eset nelkul a parancsot csak azutan lehetne hasznalni,
        # hogy a rendszer mar kizarta a ceget -- vagyis meg kellene varni egy
        # olyan allapotot, amit epp meg akarunk elozni.
        cur.execute(
            """
            select c.id,
                   (select ct.email from contacts ct
                     where ct.company_id = c.id and ct.bounce_state = 'hard_bounce'
                     order by ct.updated_at desc limit 1) as bounced
              from companies c
             where c.normalized_domain = %s
               and (
                 exists (select 1 from contacts ct
                          where ct.company_id = c.id
                            and ct.bounce_state = 'hard_bounce')
                 or c.status_note like 'hard bounce:%%'
               )
            """,
            (domain,))
        hit = cur.fetchone()
        if not hit:
            return BounceOverrideResult(talalt=False)

        labels.set_label(cur, hit["id"], "bounce_override",
                         {"reason": "a cim kinyerese volt hibas, nem a ceg"})
        # A ceg visszaall feldolgozasra. A kontaktja (a rossz cim) tovabbra is
        # `hard_bounce`, tehat az export nem veszi figyelembe -- uj cim kell.
        cur.execute(
            "update companies set status = 'new', "
            "status_note = 'bounce felulbiralva -- uj cim kell' where id = %s",
            (hit["id"],))
    return BounceOverrideResult(talalt=True, cim=hit["bounced"])


@dataclass
class RejectResult:
    talalt: bool


def reject(domain: str, reason: str = "manual_block") -> RejectResult:
    """MIERT NEM CSAK `review` ALLAPOTBOL: az 5. szakasz emberi feladata az,
    hogy a kikuldes elott VEGIGOLVASD a dry-run kimenetet -- "ez az utolso
    visszafordithato pont". Csakhogy amit ott latsz, az mar `queued`:
    exportalva van a leads.csv-be. Ha innen nem lehetne kihuzni egy ceget, a
    felulvizsgalatnak nem lenne eszkoze. A `sent` is benne van: onnan a
    kihuzas a MEG HATRALEVO follow-upokat allitja le."""
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("select id from companies where normalized_domain = %s "
                    "and status in ('review','queued','sent','ready','enriched','new')",
                    (domain,))
        hit = cur.fetchone()
        if not hit:
            return RejectResult(talalt=False)

        cur.execute("update companies set status = 'suppressed', status_note = %s "
                    "where id = %s",
                    (f"kezi elutasitas: {reason}", hit["id"]))
        cur.execute("insert into suppression (normalized_domain, reason, note) "
                    "values (%s, %s, 'kezi elutasitas') "
                    "on conflict (normalized_domain) where normalized_domain is not null "
                    "and email is null do nothing", (domain, reason))
        # A folyamatban levo megkereses lezarasa. Enelkul a domain lock
        # reszleges indexe szerint a szekvencia orokre "aktiv" maradna.
        cur.execute("update outreach set status = 'stopped' "
                    "where company_id = %s and status in ('queued','sent')",
                    (hit["id"],))
    return RejectResult(talalt=True)


def suppressed_competitors() -> list[dict]:
    """A rendszer altal AUTOMATIKUSAN kizart versenytarsak, felulbiralhatok
    (`review --suppressed`, `GET /api/review/suppressed`)."""
    return db.query("""
        select c.id, c.normalized_domain, c.company_name, c.status_note,
               s.raw_signal->>'title' as title
          from companies c
          left join sources s on s.company_id = c.id and s.source_type = 'website_crawl'
         where c.status = 'suppressed' and c.status_note like 'versenytars%'
         order by c.normalized_domain
    """)


def contacts_for(domain: str) -> list[dict]:
    """Egy ceghez tartozo OSSZES ismert kontakt, a `review --pick-contact`
    valasztasahoz. Tobb valodi cim (support@, info@, szemelynevek) kozul
    algoritmus nem tudja eldonteni, melyik a helyes -- ez emberi dontes."""
    return db.query(
        """
        select ct.id, ct.email, ct.email_type, ct.source_kind, ct.verify_result,
               ct.local_check, ct.bounce_state,
               (c.preferred_contact_id = ct.id) as preferred
          from contacts ct
          join companies c on c.id = ct.company_id
         where c.normalized_domain = %s
         order by (c.preferred_contact_id = ct.id) desc, ct.created_at
        """,
        (domain,))


@dataclass
class PickContactResult:
    talalt: bool


def pick_contact(domain: str, email: str) -> PickContactResult:
    """Kezi kivalasztas: ez a cim menjen kikuldesre, a rangsor helyett
    (lasd export.SQL_NEW -- a `preferred_contact_id` mindent felulir)."""
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """
            update companies set preferred_contact_id = ct.id
              from contacts ct
             where companies.normalized_domain = %s
               and ct.company_id = companies.id
               and ct.email = %s
            returning companies.id
            """,
            (domain, (email or "").strip().lower()))
        hit = cur.fetchone()
    return PickContactResult(talalt=bool(hit))


@dataclass
class AddContactResult:
    ok: bool
    hiba: str = ""
    mar_letezett: bool = False
    email_type: str = ""
    kikuldesre_all: bool = False


def add_contact(domain: str, email: str) -> AddContactResult:
    """KEZZEL ellenorzott cim felvetele egy ceghez.

    MIERT KELL: a `pick_contact` csak a MAR ISMERT cimek kozul valaszt. Ha a
    scraper nem talalta meg a kozponti cimet, eddig nem volt mod bevinni --
    pedig a felhasznalo egy perc alatt megnezi a kapcsolat oldalt.

    Eles eset (2026-09-08): az `agrikon-alfa.hu` kapcsolat oldalan 30 cim
    volt, de az `email@agrikon-alfa.hu` kiesett, mert az `enrich.EMAIL_JUNK`
    a sablon-placeholderekre (`email@example.com`) keszult mintaja az
    `email@` kezdetu VALODI cimet is eldobja.

    HAROM DOLOG TORTENIK, es a masodik-harmadik nem hagyhato el (ugyanaz az
    indoklas, mint a `send.kontakt_csere`-nel):

    1. a kontakt felvetele -- `local_check='pass'`, mert EMBER nezte meg;
       a Reoon-validacio az export kapujaban ettol fuggetlenul lefut;
    2. `preferred_contact_id` -- enelkul a rangsor tovabbra is a regi cimet
       valasztana;
    3. a MAR SORBAN ALLO (`queued`) outreach sor atallitasa -- az export
       `SQL_INFLIGHT`-ja onnan veszi a cimet, nem a preferenciabol.

    A `sent` allapotu sort NEM nyuljuk: a kuldo a szekvencia-fokot email-cim
    szerint vezeti le (`sender._stage_of`), tehat egy mar megkeresett cegnek
    az uj cim ujra COLD levelet jelentene (lasd `send.CSEREHETO_FOK`).

    A `leads.csv`-t ez a fuggveny NEM irja ujra -- ahhoz export kell.
    """
    cim = normalize.normalize_email(email)
    if not cim:
        return AddContactResult(ok=False, hiba=f"nem ervenyes email cim: {email!r}")
    dom = (domain or "").strip().lower()

    tipus = enrich.classify_email(cim)
    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("select id from companies where normalized_domain = %s", (dom,))
        ceg = cur.fetchone()
        if not ceg:
            return AddContactResult(ok=False, hiba=f"nincs ilyen ceg: {dom}")

        # A cim mashol is letezhet: az `email` oszlop GLOBALISAN egyedi.
        cur.execute("select id, company_id from contacts where email = %s", (cim,))
        meglevo = cur.fetchone()
        if meglevo and meglevo["company_id"] != ceg["id"]:
            return AddContactResult(
                ok=False,
                hiba="ez a cim mar egy MASIK ceghez van felveve")

        if meglevo:
            kontakt_id = meglevo["id"]
        else:
            cur.execute(
                """
                insert into contacts (company_id, email, email_type,
                                      source_kind, local_check, source_url)
                     values (%s, %s, %s, 'manual', 'pass', %s)
                  returning id
                """,
                (ceg["id"], cim, tipus, f"https://{dom}"))
            kontakt_id = cur.fetchone()["id"]

        cur.execute("update companies set preferred_contact_id = %s where id = %s",
                    (kontakt_id, ceg["id"]))
        cur.execute(
            "update outreach set contact_id = %s "
            " where company_id = %s and status = 'queued'",
            (kontakt_id, ceg["id"]))
        sorban = cur.rowcount > 0

    return AddContactResult(ok=True, mar_letezett=bool(meglevo),
                            email_type=tipus, kikuldesre_all=sorban)


def review_queue() -> list[dict]:
    """Az emberi dontesre varo cegek (`review` statuszuak)."""
    return db.query("""
        select c.id, c.normalized_domain, c.company_name, c.status_note, c.signal_summary,
               (select ct.email from contacts ct where ct.company_id = c.id limit 1) as email
          from companies c where c.status = 'review'
         order by c.signal_score desc nulls last, c.company_name
    """)
