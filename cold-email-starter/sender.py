#!/usr/bin/env python3
"""Fo futtato: kivalasztja a mai cimzetteket es kikuldi a leveleket.

Hasznalat:
    python3 sender.py --dry     # SEMMIT nem kuld, csak megmutatja a tervet
    python3 sender.py --live    # eles kuldes

ALAPERTELMEZES A SZARAZ FUTAS. Elesben kuldeni csak explicit --live
kapcsoloval lehet. Ez szandekos: a veletlen kikuldes visszafordithatatlan.

A sorrend, amit betart:
  1. Guards (valasz / leiratkozas / bounce) - ha ez hibara fut, MEGALL.
  2. Idoablak es napi keret ellenorzese.
  3. Friss cold levelek a napi keretig.

A follow-upok 2026-09-17-tol ki vannak kapcsolva. A tervezes tovabbra is a
`templates.LADDER`-t olvassa, amelynek egyetlen aktiv foka a `cold`.
"""
from __future__ import annotations

import argparse
import datetime
import sys
import time

import config
import guards
import limits
import mailer
import store
import templates
import verify


# A LETRA A `templates.LADDER`-BOL JON, NEM BEDROTOZVA.
#
# !! EZ 2026-09-10-IG NEM IGY VOLT, es a CLAUDE.md kulon jelezte is: "a
# `templates.LADDER` konstans jelenleg deklarativ: a `build_plan` nem
# olvassa". A ket hely igy csendben szetcsuszhatott -- aki a LADDER-t
# roviditette, azt hitte, kevesebb level megy ki, kozben semmi nem valtozott.
#
# A LADDER a SORRENDET es a NAPOKAT adja; a sablon a kampanybol jon
# (`templates.for_campaign`), es POZICIO szerint parosul a letra fokahoz.
# Ezert maradhat a `CAMPAIGNS`-ben harom sablon akkor is, ha a letra ketto.
_LETRA = [(nev, nap) for nev, nap, _ in templates.LADDER]


def _kovetkezo_fok(stage: str):
    """`(index, nev, hany_nap)` vagy None, ha ez volt az utolso fok.

    A None NEM hiba: azt jelenti, hogy a lead vegigment a sorozaton.
    """
    nevek = [n for n, _ in _LETRA]
    if stage not in nevek:
        return None
    i = nevek.index(stage) + 1
    if i >= len(_LETRA):
        return None
    nev, nap = _LETRA[i]
    return i, nev, nap


def _stage_of(email_addr: str, sent_rows: list[dict]) -> tuple[str | None, datetime.date | None]:
    """Melyik fokon all ez a cim, es mikor ment ki az EREDETI cold?"""
    rows = [r for r in sent_rows if (r.get("email") or "").lower() == email_addr]
    if not rows:
        return None, None
    rows.sort(key=lambda r: r.get("ts", ""))
    original = rows[0]
    try:
        original_date = datetime.date.fromisoformat((original.get("ts") or "")[:10])
    except ValueError:
        original_date = None
    stages = {r.get("template") for r in rows}
    if "follow_up_2" in stages:
        return "done", original_date
    if "follow_up_1" in stages:
        return "follow_up_1", original_date
    return "cold", original_date


def build_plan(limit: int) -> list[tuple[dict, str, callable]]:
    """(lead, fok_neve, sablon_fuggveny) harmasok, prioritas szerint."""
    sent_rows = store.sent_rows()
    dnc = store.dnc_emails()
    today = datetime.date.today()

    lead_by_email = {}
    for lead in store.leads():
        addr = (lead.get("email") or "").strip().lower()
        if addr:
            lead_by_email[addr] = lead

    followups: list = []
    fresh: list = []

    for addr, lead in lead_by_email.items():
        if addr in dnc:
            continue
        if verify.looks_unsendable(addr):
            continue

        stage, original_date = _stage_of(addr, sent_rows)

        # A sablonkeszlet a lead `campaign` mezojebol jon (a scraper irja ki).
        # Ismeretlen/ures ertek eseten az alapertelmezett kampanyra esik vissza.
        sablonok = templates.for_campaign(lead.get("campaign"))

        if stage is None:
            fresh.append((lead, _LETRA[0][0], sablonok[0]))
            continue
        if stage == "done" or original_date is None:
            continue

        kovetkezo = _kovetkezo_fok(stage)
        if kovetkezo is None:
            continue                      # ez volt az utolso fok a letran
        index, nev, nap = kovetkezo
        if (today - original_date).days >= nap:
            followups.append((lead, nev, sablonok[index]))

    return (followups + fresh)[:limit]


def main() -> int:
    parser = argparse.ArgumentParser(description="Cold email kuldo")
    parser.add_argument("--live", action="store_true", help="ELES kuldes (enelkul szaraz futas)")
    parser.add_argument("--dry", action="store_true", help="szaraz futas (alapertelmezes)")
    parser.add_argument("--skip-guards", action="store_true", help="csak fejlesztes kozben")
    parser.add_argument("--limit", type=int, default=0, help="felso korlat erre a futasra")
    args = parser.parse_args()

    live = args.live and not args.dry
    store.init_all()

    if not config.smtp_accounts():
        store.log("HIBA: SMTP_ACCOUNTS nincs beallitva. Masold a .env.example-t .env-re.")
        return 1

    # 1. Vedelmi reteg
    if not args.skip_guards:
        try:
            stats = guards.run()
            store.log(f"Guards ok: {stats}")
        except Exception as exc:  # noqa: BLE001
            store.log(f"Guards HIBA -> nem kuldunk semmit: {exc}")
            return 1

    # 2. Idoablak (szaraz futasnal nem akadaly, hogy barmikor tesztelhess)
    open_now, why = limits.in_send_window()
    if live and not open_now:
        store.log(f"Nem kuldunk: {why}")
        return 0

    # 3. Keret
    remaining = limits.remaining_today()
    if args.limit:
        remaining = min(remaining, args.limit)
    if remaining <= 0:
        store.log(f"A mai keret elfogyott ({store.sent_today_count()}/{limits.daily_cap()}).")
        return 0

    plan = build_plan(remaining)
    if not plan:
        store.log("Nincs kuldheto cimzett. Toltsd fel a data/leads.csv fajlt.")
        return 0

    store.log(
        f"Terv: {len(plan)} level | mai keret {limits.daily_cap()} | "
        f"eddig ma {store.sent_today_count()} | mod: {'ELES' if live else 'SZARAZ'}"
    )

    sent = failed = 0
    for lead, stage, render in plan:
        addr = (lead.get("email") or "").strip().lower()
        msg = render(lead)

        if not live:
            print(f"\n--- [{stage}] -> {addr}")
            print(f"Targy: {msg['subject']}")
            print(msg["body"][:400] + ("..." if len(msg["body"]) > 400 else ""))
            continue

        account = mailer.next_account()
        if account is None:
            store.log("Nincs elerheto kuldo fiok.")
            break

        ok, err = mailer.send(addr, msg["subject"], msg["body"], account)
        if ok:
            store.record_send(addr, stage, msg["template"], msg["subject"], account["user"])
            sent += 1
            store.log(f"OK [{stage}] {addr} ({account['user']})")
            time.sleep(limits.send_delay())
        else:
            failed += 1
            # A NAPLOZAS NEM ELHAGYHATO: a sender.log ember-olvasasra valo, a
            # ramp viszont gepi szamot var. Enelkul a deliverability.py nem
            # tudna, hany elutasitas volt ma, es a REJECT_RATE_ALERT kuszob
            # soha nem sulne el (12. szakasz).
            store.record_reject(addr, account["user"], err)
            store.log(f"HIBA [{stage}] {addr}: {err}")

    if live:
        store.log(f"Futas vege: kikuldve={sent} hiba={failed}")
    else:
        store.log(f"Szaraz futas vege: {len(plan)} level menne ki. Eles kuldes: --live")
    return 0


if __name__ == "__main__":
    sys.exit(main())
