#!/usr/bin/env python3
"""Elonezet es teszt-kuldes. A kikuldes ELOTTI utolso ellenorzes.

    python3 preview.py                          # TELJES levelek a kepernyore
    python3 preview.py --stage follow_up_1      # a 2. level elonezete
    python3 preview.py --send-to en@sajat.hu --limit 2
    python3 preview.py --leads ../cache/preview-leads.csv   # meg NEM jovahagyott
                                                            # kampany elonezete

MIBEN MAS, MINT A `sender.py --dry`:
  - a teljes levelet mutatja, nem az elso 400 karaktert
  - barmelyik fokot (cold / follow_up_1 / follow_up_2) tudja renderelni,
    nem csak azt, ami eppen esedekes
  - el tudja kuldeni MAGADNAK a mintat, a valodi cimzett erintese nelkul

FONTOS, MIT NEM CSINAL A --send-to:
  - NEM ir a sent.csv-be, tehat a valodi lead szekvenciaja erintetlen marad
    (kulonben a ceg ugy szerepelne, mint akinek mar kuldtunk)
  - NEM szamit bele a napi keretbe a mi rendszerunkben
  - a GOOGLE viszont valodi levelnek szamolja (a Workspace napi limitjebe
    beleszamit) -- nehany teszt-level mellett ez erdektelen
"""
from __future__ import annotations

import argparse
import csv
import sys

import config
import mailer
import store
import templates

SEP = "═" * 74


def _sorok(leads_path: str | None):
    """A leadek forrasa: alapbol a kuldo `data/leads.csv`-je.

    ⚠️ MIERT LEHET MASIK FAJL IS (2026-09-15): a `leads.csv`-be CSAK
    jovahagyott kampany kerul (`contract.APPROVED_CAMPAIGNS`) -- pont ez a
    vedelem akadalyozta meg, hogy egy MEG IRAS ALATT LEVO sablont meg lehessen
    nezni valodi adattal. A kor: a szoveghez elonezet kell, az elonezethez
    jovahagyas, a jovahagyashoz kesz szoveg.

    A `--leads` ezt bontja fel ugy, hogy a kaput NEM gyengiti: a scraper
    kulon fajlba irja az elonezeti sorokat (`leadgen preview`), a `leads.csv`
    erintetlen marad, es a `sender.py` tovabbra is csak abbol dolgozik.
    """
    if not leads_path:
        return store.leads()
    with open(leads_path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _leads(limit: int, leads_path: str | None = None) -> list[dict]:
    out, latott = [], set()
    for lead in _sorok(leads_path):
        addr = (lead.get("email") or "").strip().lower()
        if not addr or addr in latott:
            continue
        latott.add(addr)
        out.append(lead)
        if limit and len(out) >= limit:
            break
    return out


# A teszt-kuldesnel hasznalt, ARTALMATLAN leiratkozo cim. Nem letezo utvonal:
# ha rakattintasz, a weboldal 404-et ad, es NEM tortenik semmi.
TESZT_UNSUB = "https://paladi-web.hu/leiratkozas/TESZT-EZ-A-LINK-NEM-MUKODIK"


def _semlegesitett(lead: dict) -> dict:
    """A teszt-levelbol kiveszi a VALODI leiratkozo tokent.

    MIERT KELL: a --send-to a valodi lead szovegét kuldi el neked, es abban
    benne van az O szemelyes leiratkozo linkje. Ha teszt kozben rakattintasz
    -- ami pont az, amit egy teszteles soran az ember tenni akar --, akkor egy
    VALODI ceget iratsz le, veglegesen, es a kovetkezo export csendben kihagyja
    a listabol. Semmi nem jelezne, hogy ez tortent.

    A masolat miatt az eredeti lead dict erintetlen marad.
    """
    if not (lead.get("unsub_url") or "").strip():
        return lead
    masolat = dict(lead)
    masolat["unsub_url"] = TESZT_UNSUB
    return masolat


def _render(lead: dict, stage: str) -> dict:
    """A kert fok renderelese. `None`, ha ennek a kampanynak nincs ilyen foka.

    ⚠️ NEM BONTHATJUK KI FIXEN HAROM SABLONRA. A kampanyok sablonkeszlete
    2026-09-14 ota KULONBOZO HOSSZU lehet: a regiek harom sablont tartanak (a
    mar kikuldott harmadik levelek nyoma igy ertelmezheto marad), az ujak
    ketto -- oda sosem ment ki harmadik level. Egy `cold, fu1, fu2 = ...`
    kibontas az uj kampanyokon ValueError-t dobna, vagyis a felhasznalo
    ellenorzo eszkoze allna meg.

    A fok NEVET a `contract.STAGES` sorrendje adja, a sablont pedig a POZICIO
    -- ugyanugy, ahogy a `sender.build_plan` parositja a letra fokat a
    kampany sablonjaval.
    """
    sablonok = templates.for_campaign(lead.get("campaign"))
    fokok = ("cold", "follow_up_1", "follow_up_2")
    i = fokok.index(stage)
    if i >= len(sablonok):
        return None
    return sablonok[i](lead)


def main() -> int:
    ap = argparse.ArgumentParser(description="Levelek elonezete es teszt-kuldes")
    ap.add_argument("--stage", default="cold",
                    choices=("cold", "follow_up_1", "follow_up_2"))
    ap.add_argument("--limit", type=int, default=0, help="ennyi leadet nezz/kuldj")
    ap.add_argument("--send-to", metavar="CIM",
                    help="ELESBEN elkuldi a mintakat erre a cimre (magadnak)")
    ap.add_argument("--leads", metavar="FAJL",
                    help="masik lead-fajlbol olvasson (a `leadgen preview` "
                         "irja; a data/leads.csv-hez NEM nyul)")
    args = ap.parse_args()

    store.init_all()
    leads = _leads(args.limit, args.leads)
    if not leads:
        if args.leads:
            print(f"Nincs sor ebben a fajlban: {args.leads}")
            return 1
        print("Nincs lead a data/leads.csv-ben. Futtasd: ./leadgen.sh export")
        return 1
    if args.leads:
        print(f"[ELONEZET] a leadek innen jonnek: {args.leads}")
        print("  A data/leads.csv erintetlen, es ez a futas SEMMIT nem kuld ki.\n")

    if not args.send_to:
        print(f"{len(leads)} lead | fok: {args.stage}\n")
        for lead in leads:
            msg = _render(lead, args.stage)
            if msg is None:
                # Ennek a kampanynak nincs ilyen foka (az uj kampanyok ket
                # sablonbol allnak). Ez NEM hiba -- de latszodjon, kulonben
                # ugy tunne, mintha a lead eltunt volna a listabol.
                print(SEP)
                print(f"CIMZETT : {lead.get('email')}")
                print(f"KAMPANY : {lead.get('campaign') or '(alapertelmezett)'}")
                print(f"  (ennek a kampanynak nincs {args.stage} foka -- "
                      f"ket levelbol all)")
                print()
                continue
            print(SEP)
            print(f"CIMZETT : {lead.get('email')}")
            print(f"CEG     : {lead.get('company')}")
            print(f"KAMPANY : {lead.get('campaign') or '(alapertelmezett)'}")
            print(f"FORRAS  : {lead.get('source_url') or '-'}")
            print(f"TARGY   : {msg['subject']}")
            print("─" * 74)
            print(msg["body"])
            print()
        return 0

    # ─── Teszt-kuldes magadnak ────────────────────────────────────────────
    accounts = config.smtp_accounts()
    if not accounts:
        print("HIBA: nincs beallitva SMTP_ACCOUNTS.")
        return 1

    print(f"TESZT-KULDES -> {args.send_to}")
    print(f"  {len(leads)} minta, fok: {args.stage}")
    print("  A valodi cimzettek NEM kapnak semmit, es a sent.csv sem valtozik.")
    print("  A leiratkozo link teszt-cimre mutat -- nyugodtan rakattinthatsz.\n")

    kuldve = 0
    for lead in leads:
        msg = _render(_semlegesitett(lead), args.stage)
        if msg is None:
            print(f"  -    {lead.get('company')}: ennek a kampanynak nincs "
                  f"{args.stage} foka")
            continue
        # A targyba jelolest teszunk, hogy a postafiokodban azonnal lasd,
        # melyik teszt-level melyik ceghez tartozott.
        targy = f"[TESZT: {lead.get('company') or lead.get('email')}] {msg['subject']}"
        ok, err = mailer.send(args.send_to, targy, msg["body"], accounts[0])
        if ok:
            kuldve += 1
            print(f"  OK   {lead.get('company')}")
        else:
            print(f"  HIBA {lead.get('company')}: {err}")

    print(f"\nKikuldve: {kuldve}/{len(leads)}")
    print("A sent.csv NEM valtozott -- a valodi leadek tovabbra is varakoznak.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
