#!/usr/bin/env python3
"""leadgen parancssor.

    .venv/bin/python -m leadgen.cli db migrate
    .venv/bin/python -m leadgen.cli db check

Ez a modul SZANDEKOSAN vekony: csak argumentumot elemez es kiir. Minden
uzleti logika a tobbi modul fuggvenyeiben van, hogy a 13. szakasz webes
felulete ugyanazokat hivhassa -- a CLI ne legyen zsakutca.

Parancscsoportok:
    db      -- migracio, allapot, kapcsolodasi adatok
    export  -- DB -> cold-email-starter/data/leads.csv
    report  -- hol tart a tolcser, es mi fer bele a mai keretbe
    dev     -- fejlesztoi teszt-adat (sosem eles)
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from . import (alerts, cegnev, classify, config, db, deadev, dev, engines, evals,
               export, feedback, financials, llm, llmcheck, pipeline,
               lookalike, pozicio, report, review, schedule, score,
               webaudit, webshop)
from .sources import maps, profession, serp


def _cmd_db_migrate(_args: argparse.Namespace) -> int:
    print(f"Migraciok innen: {config.MIGRATIONS_DIR}")
    applied = db.migrate()
    print(f"\nKesz. Ujonnan alkalmazva: {len(applied)}")
    return 0


def _cmd_db_check(_args: argparse.Namespace) -> int:
    info = db.server_info()
    version = str(info.get("version", "?")).split(",")[0]
    print(f"Szerver : {version}")
    print(f"Adatbazis: {info.get('db')}")
    print()

    counts = db.check()
    missing = [t for t, n in counts.items() if n is None]
    width = max(len(t) for t in counts)
    for table, n in counts.items():
        state = "HIANYZIK" if n is None else f"{n} sor"
        print(f"  {table:<{width}}  {state}")

    if missing:
        print(f"\nHIBA: {len(missing)} tabla hianyzik. Futtasd: db migrate")
        return 1
    print(f"\nMind a {len(counts)} tabla megvan.")
    return 0


def _cmd_db_info(_args: argparse.Namespace) -> int:
    """Kapcsolodasi adatok jelszo NELKUL -- hibakeresesre."""
    from urllib.parse import urlsplit

    u = urlsplit(config.require_database_url())
    print(f"host      = {u.hostname}")
    print(f"port      = {u.port}")
    print(f"felhasznalo = {u.username}")
    print(f"adatbazis = {(u.path or '').lstrip('/')}")
    print(f"jelszo    = {'meg van adva' if u.password else 'HIANYZIK'}")
    if u.port == 6543:
        print("\nFIGYELEM: ez a transaction pooler (6543). A migraciok elhasalnak rajta.")
        print("Kerd a session poolert (5432).")
    print(f"\nkuldo konyvtar = {config.SENDER_DIR}  "
          f"({'letezik' if config.SENDER_DIR.exists() else 'HIANYZIK'})")
    print(f"email validacio = {config.EMAIL_VALIDATION}")
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    export.run(dry=args.dry, limit=args.limit, skip_feedback=args.skip_feedback)
    return 0


def _cmd_guards(_args: argparse.Namespace) -> int:
    """A kuldo vedelmi kore: valaszok, leiratkozasok, bounce-ok beolvasasa
    a postafiokbol a kuldo CSV-ibe. NEM KULD SEMMIT (lasd send.guards_futtat)."""
    from . import send as send_modul
    kod, kimenet = send_modul.guards_futtat()
    if kimenet:
        print(kimenet)
    if kod != 0:
        print(f"\n  A guards hibara futott (exit {kod}).")
        print("  A kuldes elott ez UGYIS ujra lefut -- a `sender.py` elso lepese.")
    return kod


def _cmd_ramp(_args: argparse.Namespace) -> int:
    """A napi keret ujraertekelese a kihagyott napokra is. NEM KULD."""
    from . import send as send_modul
    kod, kimenet = send_modul.ramp_futtat()
    if kimenet:
        print(kimenet)
    if kod != 0:
        print(f"\n  A ramp-ertekeles hibara futott (exit {kod}).")
        print("  Ez nem allitja meg a lancot: a keret a mai erteken marad.")
    return kod


def _cmd_feedback(_args: argparse.Namespace) -> int:
    """Onalloan is futtathato -- pl. ha latsz egy valaszt a postafiokban,
    es azonnal at akarod vezetni a DB-be."""
    feedback.run(verbose=True)
    return 0


def _cmd_dev_seed(_args: argparse.Namespace) -> int:
    created = dev.seed()
    print(f"Teszt-cegek: {created} uj, a tobbi mar letezett.")
    print("Torles: leadgen dev clear-seed")
    return 0


def _cmd_dev_clear_seed(_args: argparse.Namespace) -> int:
    print(f"Torolve: {dev.clear_seed()} teszt-ceg.")
    return 0


def _cmd_ingest_maps(args: argparse.Namespace) -> int:
    engine = engines.get(args.engine)
    print(f"Engine: {engine.label}")
    stats = maps.ingest(engine, max_results=args.max_results, dry=args.dry,
                        refresh_days=args.refresh_days, force=args.force,
                        location=args.location)
    if not args.dry:
        print(f"\n  lefuttatott lekerdezes={stats['lekerdezes']}  "
              f"korabban mar lefutott={stats['kihagyva']} (kihagyva)")
        print(f"  talalat={stats['talalat']} uj ceg={stats['uj_ceg']} "
              f"mar ismert={stats['mar_ismert']} kulcs nelkul={stats['kulcs_nelkul']}")
        if stats["hatralevo"]:
            print(f"\n  Meg {stats['hatralevo']} lekerdezes var -- a keret ({args.max_results}) "
                  f"elfogyott.\n  Futtasd ujra ugyanezt a parancsot: onnan folytatja.")
    return 0


# Melyik engine-hez melyik forras potlasa tartozik.
#
# ⚠️ MIERT TABLAZAT, ES NEM `if` -- ELES HIBA (2026-09-08): a korabbi valtozat
# feltetelekbol vezette le a forrasokat (`if engine.maps_searches`, `if
# engine.key == 'ops_pain'`). Az `ops_lookalike` egyik agra sem illett, ezert
# az `ingest potlas --engine ops_lookalike` CSENDBEN NEM CSINALT SEMMIT: a
# lanc-lepes lefutott, exit 0-val, ures kimenettel. Egy elszallt keresesi
# ingest adata igy beragadt volna, mert a `mar_lefutott` mar kizarja a
# kifizetett kereseseket.
#
# Tablazatban a hiany LATSZIK, es tesztsor is ellenorizheto (lasd
# `test_serp.py`: minden fizetos forrasnak van potlasa).
_POTLAS_FORRASOK: dict[str, list[tuple[str, object]]] = {
    "agency_partner": [("Google Maps", maps.potlas)],
    "ops_pain": [("Profession.hu", profession.potlas)],
    "ops_lookalike": [("Google kereses", serp.potlas)],
    # A `web_audit` ugyanazt a SERP-forrast hasznalja, mas kereseskeszlettel.
    # ⚠️ E NELKUL A SOR NELKUL a kifizetett talalatai csendben beragadnanak:
    # a `mar_lefutott` mar kizarna a kereseseket, es semmi nem hozna be a
    # nyers sorokat (lasd a tablazat folotti kommentet).
    "web_audit": [("Google kereses", serp.potlas)],
}


def _cmd_ingest_potlas(args: argparse.Namespace) -> int:
    """Az engine MINDEN forrasanak potlasa.

    ⚠️ MIERT KELL MINDEN FORRASRA: a `mar_lefutott` kizarja azokat a
    kereseseket, amikert MAR FIZETTUNK -- eppen azert, hogy ne vegyuk meg
    megegyszer. Ennek az ara, hogy az adatot valakinek be KELL hoznia. Ha egy
    forras potlasa kimarad, a kifizetett adata csendben beragad.
    """
    # A `get()` kikapcsolt engine-re hibat dob -- a POTLAS viszont ingyenes es
    # a minositestol fuggetlen, ezert kozvetlenul olvassuk.
    engine = engines.ALL_ENGINES.get(args.engine)
    if engine is None:
        elerheto = ", ".join(sorted(engines.ALL_ENGINES))
        raise SystemExit(f"HIBA: ismeretlen engine: {args.engine!r}\n"
                         f"  Elerheto: {elerheto}")
    print(f"Engine: {engine.label}")

    forrasok = _POTLAS_FORRASOK.get(engine.key, [])
    if not forrasok:
        print(f"  Ehhez az engine-hez nincs bekotott forras "
              f"(_POTLAS_FORRASOK, cli.py).")
        return 0

    osszes = {"talalat": 0, "uj_ceg": 0, "mar_ismert": 0,
              "kulcs_nelkul": 0, "hibas": 0}
    for nev, potlas_fv in forrasok:
        if len(forrasok) > 1:
            print(f"\n-- {nev} --")
        stats = potlas_fv(engine, dry=args.dry)
        for kulcs in osszes:
            osszes[kulcs] += stats.get(kulcs, 0)

    if not args.dry and osszes["talalat"]:
        print(f"\n  feldolgozva={osszes['talalat']} uj ceg={osszes['uj_ceg']} "
              f"mar ismert={osszes['mar_ismert']} "
              f"kulcs nelkul={osszes['kulcs_nelkul']} hibas={osszes['hibas']}")
        if osszes["uj_ceg"]:
            print("\n  Az uj cegek `new` allapotban vannak -> jon az enrich:")
            print("    ./leadgen.sh enrich")
    return 0


def _cmd_check_ads(args: argparse.Namespace) -> int:
    stats = profession.frissesseg_ellenorzes(limit=args.limit, dry=args.dry)
    if stats["vizsgalt"]:
        print(f"\n  vizsgalt={stats['vizsgalt']} el={stats['el']} "
              f"lejart={stats['lejart']} nem derult ki={stats['nem_derult_ki']}")
        if stats["lejart"]:
            ige = "kerulne" if args.dry else "kerult"
            print(f"\n  {stats['lejart']} ceg `hold` allapotba {ige} -- a hirdetes,")
            print("  amire hivatkoznank, mar nem letezik. NEM vegleges: ha ujra")
            print("  hirdetnek, vagy masik kampany talal rajuk, visszajonnek.")
            print("    ./leadgen.sh review --approve <domain>   # ha megis kell")
    return 0


def _cmd_enrich(args: argparse.Namespace) -> int:
    if getattr(args, "reclassify", False):
        pipeline.reclassify_contacts()
        return 0
    if getattr(args, "rescan_contacts", False):
        pipeline.rescan_contacts(limit=args.limit)
        return 0
    if getattr(args, "redo_errors", False):
        n = pipeline.redo_errors(limit=args.limit)
        print(f"{n} hibas ceg visszaallitva 'new' statuszba.")
        print("  Kovetkezo lepes: leadgen enrich")
        return 0
    if getattr(args, "redo", None):
        eredmeny = pipeline.redo(args.redo)
        if not eredmeny.talalt:
            print("Nincs ilyen ceg.")
            return 1
        if eredmeny.blocked:
            print(f"{args.redo}: folyamatban levo (queued/sent) megkereses van rajta -- "
                  f"eloszor zard le: leadgen review --reject {args.redo}")
            return 1
        print(f"{args.redo}: ujra 'new' statuszban "
              f"(torolt regi/gyanus kontakt: {eredmeny.torolt_kapcsolat}).")
        print("  Kovetkezo lepes: leadgen enrich")
        return 0
    pipeline.run_enrich(limit=args.limit)
    return 0


def _kikapcsolt_engine_stop(engine) -> None:
    """⚠️ KIKAPCSOLT ENGINE-RE NEM KOLTUNK -- SEM A LANCBOL, SEM KEZZEL.

    2026-09-14 elott ez a ket ingest-parancs SZANDEKOSAN megkerulte az
    `engines.get()`-et: akkor az `enabled=False` azt jelentette, hogy "a
    minosites meg nincs kesz", es a gyujtes ettol fuggetlenul ment.

    Az `enabled` jelentese azota mas: "ez az engine nem fut tobbe" -- a napi
    lanc is kihagyja a lepeseit. Ha a kezi parancs tovabbra is atmenne, a
    kikapcsolas fel-kikapcsolas lenne: a lanc nem koltene, de egy kezi
    inditas (vagy a webui "Futtatas" gombja) igen.
    """
    if engine.enabled:
        return
    raise SystemExit(
        f"HIBA: a(z) {engine.key!r} engine ki van kapcsolva -- nem gyujtunk "
        f"hozza uj cegeket.\n"
        f"  Visszakapcsolas: leadgen/engines.py -> enabled=True\n"
        f"  (A mar begyujtott leadek megvannak: ./leadgen.sh report "
        f"--campaign {engine.campaign})")


def _cmd_ingest_ops_pain(args: argparse.Namespace) -> int:
    engine = engines.ALL_ENGINES["ops_pain"]
    print(f"Engine: {engine.label}")
    _kikapcsolt_engine_stop(engine)
    profession.ingest(engine, max_results=args.max_results, dry=args.dry,
                      location=args.location or "",
                      resolve_maps=args.resolve_maps,
                      refresh_days=args.refresh_days, force=args.force)
    return 0


def _cmd_ingest_lookalike(args: argparse.Namespace) -> int:
    """Hasonlo cegek keresese az ops_pain fajdalmaibol szarmaztatott
    kifejezesekkel."""
    engine = engines.ALL_ENGINES["ops_lookalike"]
    print(f"Engine: {engine.label}")
    _kikapcsolt_engine_stop(engine)
    kifejezesek = tuple(lookalike.keresesek(limit=args.limit_searches))
    if not kifejezesek:
        print("  Nincs egyetlen keresokifejezes sem.")
        print("  Eloszor a magokat kell elkesziteni:")
        print("    ./leadgen.sh lookalike seeds")
        return 0
    serp.ingest(engine, keresesek=kifejezesek, max_results=args.max_results,
                dry=args.dry, refresh_days=args.refresh_days, force=args.force)
    if not args.dry:
        print("\n  ⚠️ Ezek a cegek NEM kapnak levelet: az `ops_lookalike`")
        print("     kampany nincs a contract.APPROVED_CAMPAIGNS-ben.")
    return 0


def _cmd_ingest_webaudit(args: argparse.Namespace) -> int:
    """Kisvallalkozasok begyujtese Google-keresessel (1-2. talalati oldal)."""
    engine = engines.ALL_ENGINES["web_audit"]
    print(f"Engine: {engine.label}")
    kifejezesek = engines.serp_kifejezesek(engine)
    if args.limit_searches:
        kifejezesek = kifejezesek[:args.limit_searches]
    serp.ingest(engine, keresesek=kifejezesek, max_results=args.max_results,
                dry=args.dry, refresh_days=args.refresh_days, force=args.force)
    if not args.dry:
        print("\n  A cegek `new` allapotban vannak. Kovetkezo ket lepes:")
        print("    ./leadgen.sh enrich        # a weboldaluk letoltese")
        print("    ./leadgen.sh webaudit      # SEO / modernizalas / funkciok")
    return 0


def _cmd_preview(args: argparse.Namespace) -> int:
    """A levelek elonezete -- MEG NEM JOVAHAGYOTT kampanyhoz is.

    Ket lepes, ket interpreteren: a scraper (3.12) osszerakja a sorokat a
    DB-bol, a kuldo (3.9) rendereli a sablonjaival. A `templates.py`-t nem
    importalhatjuk ide, ezert subprocess -- ugyanaz a minta, mint a
    `send.mintalevel`-nel.
    """
    if args.mondatok:
        # A NYITOMONDATOK ALAKONKENT -- a sablonirashoz ez a hasznosabb nezet:
        # egyetlen mondat mindig rendben nez ki, a gond csak tobbet egyutt
        # nezve latszik (CLAUDE.md, 2026-08-25).
        alakok = export.preview_mondatok(args.campaign or "")
        if not alakok:
            print("Nincs nyitomondat egyetlen kesz leadnel sem.")
            return 1
        osszes = sum(n for _, _, n in alakok)
        print(f"{len(alakok)} kulonbozo nyitomondat-alak, {osszes} kesz leaden "
              f"(kampany: {args.campaign or 'mind'})")
        print("  A valtozo resz (idezet, evszam) kicsillagozva.\n")
        for kampany, minta, n in alakok:
            print(f"  {n:>4}x  [{kampany}]")
            print(f"        {minta}\n")
        return 0

    sorok = export.preview_sorok(campaign=args.campaign or "", limit=args.limit)
    if not sorok:
        print(f"Nincs kesz lead ehhez a kampanyhoz: {args.campaign or '(mind)'}")
        print("  Mit nez: `ready` allapot + hasznalhato email + nincs tiltva.")
        print("  Allapot: ./leadgen.sh report")
        return 1

    fajl = export.preview_kiiras(sorok)
    print(f"{len(sorok)} lead elonezete  (kampany: {args.campaign or 'mind'}, "
          f"fok: {args.stage})")
    print(f"  A sorok ide kerultek: {fajl}")
    print("  ⚠️ A data/leads.csv NEM valtozott, es ez a parancs SEMMIT nem kuld ki.\n")

    proc = subprocess.run(
        ["python3", "preview.py", "--leads", str(fajl.resolve()),
         "--stage", args.stage],
        cwd=config.SENDER_DIR, capture_output=True, text=True)
    print(proc.stdout, end="")
    if proc.returncode != 0:
        print((proc.stderr or "").strip()[-500:])
        return 1
    return 0


def _cmd_cegnevek(args: argparse.Namespace) -> int:
    """A megszolitasba illesztheto cegnev (AI, olcso)."""
    hiany = llm.kulcs_hianyzik(config.LLM_BULK_MODEL)
    if hiany:
        print(f"HIBA: {hiany}")
        return 1
    cegnev.feldolgoz(campaign=args.campaign or "", limit=args.limit,
                     dry=args.dry)
    return 0


def _cmd_webaudit(args: argparse.Namespace) -> int:
    webaudit.run(limit=args.limit, mind=args.all, dry=args.dry)
    return 0


def _cmd_lookalike(args: argparse.Namespace) -> int:
    if args.lookalike_cmd == "seeds":
        lookalike.magok_keszitese(limit=args.limit, dry=args.dry,
                                  ujraszamol=args.ujraszamol)
    elif args.lookalike_cmd == "mondatok":
        lookalike.mondatok_frissitese(limit=args.limit, dry=args.dry,
                                      ujra=args.ujra)
    else:
        lookalike.magok_riport()
    return 0


def _cmd_pozicio_cimek(args: argparse.Namespace) -> int:
    hiany = llm.kulcs_hianyzik(config.LLM_BULK_MODEL)
    if hiany:
        print(f"HIBA: {hiany}")
        return 1
    pozicio.feldolgoz(limit=args.limit, dry=args.dry)
    return 0


def _cmd_fix_names(args: argparse.Namespace) -> int:
    pipeline.nevek_javitasa(limit=args.limit, dry=args.dry)
    return 0


def _cmd_llm_check(args: argparse.Namespace) -> int:
    if args.summary:
        llmcheck.osszesites()
        return 0
    models = args.model or [config.LLM_BULK_MODEL, config.LLM_QUALITY_MODEL]
    return llmcheck.run(models, ismetles=args.repeat,
                        keret_usd=args.budget, dry=args.dry)


def _cmd_score(args: argparse.Namespace) -> int:
    hiany = llm.kulcs_hianyzik(config.LLM_BULK_MODEL)
    if hiany:
        print(f"HIBA: {hiany}")
        print("  (vagy allitsd at a LLM_BULK_MODEL-t olyan modellre, amihez van kulcsod)")
        return 1
    score.run(limit=args.limit, dry=args.dry)
    return 0


def _cmd_resolve_domains(args: argparse.Namespace) -> int:
    stats = profession.resolve_pending(limit=args.limit, dry=args.dry,
                                       retry_failed=args.retry_failed)
    if stats.get("technikai_hiba"):
        # KULON sor, mert ez NEM a cegrol szol: kulso szolgaltatas hibaja.
        # A szamlalojuk nem nott, tehat holnap ujra sorra kerulnek.
        print(f"\n  {stats['technikai_hiba']} cegnel technikai hiba volt "
              f"(Apify/halozat) -- ez NEM szamit kiserletnek,")
        print("  holnap ujra sorra kerulnek.")
    if stats.get("feladva"):
        reszek = []
        if stats.get("nem_azonosithato"):
            reszek.append(f"{stats['nem_azonosithato']} a nevbol nem "
                          f"azonosithato (nem koltottunk ra)")
        maradek = stats["feladva"] - stats.get("nem_azonosithato", 0)
        if maradek:
            reszek.append(f"{maradek} elerte a "
                          f"{profession.MAX_FELOLDAS_KISERLET} eredmenytelen "
                          f"kereses hatarat")
        print(f"\n  {stats['feladva']} ceg kikerult a listabol: "
              + ", ".join(reszek) + ".")
        print("  Ha a feloldas logikaja javul, hozd vissza oket:")
        print("    ./leadgen.sh resolve-domains --retry-failed")
    return 0


def _cmd_enrich_deadev(args: argparse.Namespace) -> int:
    deadev.run(limit=args.limit, mind=args.all, dry=args.dry)
    return 0


def _cmd_enrich_financials(args: argparse.Namespace) -> int:
    """7.1 -- KEZI/IMPORTALT adat. A portalt nem kerdezzuk le automatikusan;
    az indoklas a leadgen/financials.py fejleceben all."""
    if args.import_file:
        path = Path(args.import_file)
        if not path.exists():
            print(f"HIBA: nincs ilyen fajl: {path}")
            return 1
        stats = financials.import_csv(path, dry=args.dry)
        return 0 if not stats.hibas else 1

    if args.set:
        rows = db.query("select id, company_name from companies "
                        "where normalized_domain = %s", (args.set,))
        if not rows:
            print(f"Nincs ilyen ceg: {args.set}")
            return 1
        if args.missing:
            financials.jelold_hianyzonak(rows[0]["id"])
            print(f"{rows[0]['company_name']}: nincs kozzetett beszamolo (megjelolve)")
            return 0
        if args.revenue is None and args.headcount is None:
            print("HIBA: adj meg legalabb --revenue vagy --headcount erteket")
            print("  (vagy --missing, ha nincs kozzetett beszamoloja)")
            return 1
        ertek = financials.ment(rows[0]["id"], revenue=args.revenue,
                                headcount=args.headcount, financial_year=args.year,
                                forras="manual")
        print(f"{rows[0]['company_name']}: economic_value = {ertek}")
        return 0

    financials.run(limit=args.limit)
    return 0


def _cmd_webshop(args: argparse.Namespace) -> int:
    webshop.run(limit=args.limit, mind=args.all, dry=args.dry)
    return 0


def _cmd_qualify(args: argparse.Namespace) -> int:
    engine = engines.get(args.engine)
    print(f"Engine: {engine.label}")
    pipeline.run_qualify(engine, limit=args.limit)
    return 0


def _cmd_alert(args: argparse.Namespace) -> int:
    """12. szakasz: eszreveszi, ha baj van, es szol -- egyszer."""
    talalatok = alerts.run(dry=args.dry,
                           skip_deliverability=args.skip_deliverability)
    # A KIMENETI KOD JELZES, NEM HIBA -- ugyanaz a minta, mint a
    # deliverability.py-nal: 1 = van riasztas. Cronban ezt ne ertelmezd
    # hibanak; pont ezert nem 2-vel vagy kivetellel jelzunk.
    return 1 if talalatok else 0


def _cmd_daily(args: argparse.Namespace) -> int:
    """A teljes napi lanc egy paranccsal (12. szakasz)."""
    return schedule.napi_lanc(dry=args.dry, limit=args.limit,
                              skip_ingest=args.skip_ingest)


def _cmd_schedule(args: argparse.Namespace) -> int:
    if args.action == "install":
        return schedule.telepit(dry=args.dry)
    if args.action == "uninstall":
        return schedule.eltavolit()
    return schedule.allapot()


def _cmd_report(args: argparse.Namespace) -> int:
    if args.economic:
        return report.economic()
    if args.campaign:
        return report.campaign(args.campaign)
    if args.grounding:
        return report.grounding()
    if args.signal == "dead_dev":
        return report.dead_dev()
    if args.replies:
        return report.replies()
    return report.run(daily_view=args.daily)


def _cmd_classify_replies(args: argparse.Namespace) -> int:
    hiany = llm.kulcs_hianyzik(config.LLM_QUALITY_MODEL)
    if hiany:
        print(f"HIBA: {hiany}")
        return 1
    classify.run(limit=args.limit, dry=args.dry)
    return 0


def _cmd_eval_bakeoff(args: argparse.Namespace) -> int:
    # Az alapertelmezes a configbol jon, nem a parserbol: igy a .env-ben
    # beallitott modell szamit alapnak, es nem kell ket helyen irni.
    args.model = args.model or [config.LLM_BULK_MODEL]
    esetek = evals.betolt()
    csoportok: dict[str, int] = {}
    for e in esetek:
        csoportok[e.get("csoport", "?")] = csoportok.get(e.get("csoport", "?"), 0) + 1
    print(f"Tesztkeszlet: {len(esetek)} eset  {csoportok}")
    if csoportok.get("hatareset", 0) < 5:
        print("\nFIGYELEM: 5-nel kevesebb hatareset van a keszletben. A terv szerint")
        print("a dontest EZEK adjak -- a konnyu eseteken minden modell jo lesz.\n")

    eredmenyek = []
    for model in args.model:
        print(f"\n{'=' * 60}\n{model}\n{'=' * 60}")
        eredmenyek.append(evals.futtat(model, esetek))
    evals.tablazat(eredmenyek)

    for r in eredmenyek:
        if r.tevedesek:
            print(f"\n--- {r.model}: ahol maskepp dontott, mint te ---")
            for t in r.tevedesek:
                print(f"  {t}")
    return 0


def _cmd_eval_sentences(args: argparse.Namespace) -> int:
    models = args.model or [config.LLM_QUALITY_MODEL]
    return evals.mondatok(models, limit=args.limit)


def _cmd_eval_robustness(args: argparse.Namespace) -> int:
    args.model = args.model or [config.LLM_BULK_MODEL]
    for model in args.model:
        print(f"\n{'=' * 60}\n{model} -- robusztussagi teszt (terv C)\n{'=' * 60}")
        evals.robusztussag(model)
    return 0


def _cmd_engines(_args: argparse.Namespace) -> int:
    print(f"{'kulcs':22} {'allapot':10} {'kampany':18} nev")
    print("-" * 80)
    for key, e in sorted(engines.ALL_ENGINES.items()):
        allapot = "aktiv" if e.enabled else "kikapcsolva"
        print(f"{key:22} {allapot:10} {e.campaign:18} {e.label}")
    print("\nUj iparag felvetele: leadgen/engines.py -- az iparag adat, nem kod.")
    return 0


def _cmd_review(args: argparse.Namespace) -> int:
    """Emberi dontes. Az AUTOMATIKUS dontesek is felulbirlhatok innen.

    A tenyleges logika a leadgen/review.py-ban van (EGY forras, a webui
    `/api/review/*` router UGYANEZEKET a fuggvenyeket hivja -- annak a
    modulnak a docstringje adja az indoklast). Ez a fuggveny csak a
    parancssori bemenetet/kimenetet alakitja.
    """
    if args.contacts:
        rows = review.contacts_for(args.contacts)
        if not rows:
            print(f"Nincs ismert kontakt ehhez: {args.contacts}")
            return 0
        print(f"{args.contacts} -- {len(rows)} ismert cim:\n")
        for r in rows:
            jelzo = " <- JELENLEG EZ MEGY KIKULDESRE" if r["preferred"] else ""
            print(f"  {r['email']:<38} tipus={r['email_type'] or '?':<9} "
                  f"forras={r['source_kind'] or '(regi)':<7} "
                  f"validacio={r['verify_result'] or 'unknown'}{jelzo}")
        print(f"\nValasztas: leadgen review --pick-contact {args.contacts} <email>")
        return 0

    if args.add_contact:
        adomain, aemail = args.add_contact
        eredmeny = review.add_contact(adomain, aemail)
        if not eredmeny.ok:
            print(eredmeny.hiba)
            return 1
        mit = "mar ismert volt" if eredmeny.mar_letezett else "felveve"
        print(f"{adomain}: {aemail} {mit} (tipus: {eredmeny.email_type}), "
              f"es mostantol ez a valasztott cim.")
        if eredmeny.kikuldesre_all:
            print("  A mar sorban allo levél cimzettjet is atallitottam.")
        print("  A leads.csv-be az EXPORT viszi at: ./leadgen.sh export")
        return 0

    if args.pick_contact:
        pdomain, pemail = args.pick_contact
        eredmeny = review.pick_contact(pdomain, pemail)
        if eredmeny.talalt:
            print(f"Beallitva: {pdomain} mostantol {pemail} cimre kuld.")
        else:
            print("Nincs ilyen ceg+email par. Ellenorizd: "
                  f"leadgen review --contacts {pdomain}")
            return 1
        return 0

    if args.bounce_override:
        eredmeny = review.bounce_override(args.bounce_override)
        if not eredmeny.talalt:
            print("Nincs hard bounce miatt kizart ceg ezen a domainen.")
            return 1
        print(f"{args.bounce_override}: a ceg visszahozva (status = 'new').")
        if eredmeny.cim:
            print(f"  A rossz cim ({eredmeny.cim}) TOVABBRA IS tiltva marad.")
        print("  Uj cim kell hozza:  leadgen enrich --redo "
              f"{args.bounce_override} && leadgen enrich")
        return 0

    if args.approve:
        eredmeny = review.approve(args.approve)
        print(f"Jovahagyva: 1 ceg -> {eredmeny.uj_status}" if eredmeny.talalt else
              "Nincs jovahagyhato review/hold/competitor ceg ezen a domainen.")
        return 0

    if args.suppressed:
        rows = review.suppressed_competitors()
        if not rows:
            print("Nincs automatikusan kizart ceg.")
            return 0
        print(f"{len(rows)} ceget a rendszer AUTOMATIKUSAN zart ki versenytarskent.\n")
        print("Ha valamelyiket tevesnek tartod, visszahozhatod:")
        print("  ./leadgen.sh review --approve <domain>\n")
        for r in rows:
            print(f"  https://{r['normalized_domain']}")
            print(f"    {r['company_name']}")
            print(f"    {r['status_note']}")
            print(f"    cim: {(r['title'] or '')[:88]}\n")
        return 0
    if args.reject:
        reason = args.reason or "manual_block"
        eredmeny = review.reject(args.reject, reason)
        if eredmeny.talalt:
            print(f"Elutasitva: {args.reject} -> suppressed ({reason})")
            print("A leads.csv-bol a kovetkezo exportnal tunik el:")
            print("  ./leadgen.sh export")
        else:
            print("Nincs ilyen ceg (vagy mar tiltolistan van).")
        return 0

    rows = review.review_queue()
    if not rows:
        print("Nincs atnezendo ceg.")
        return 0
    print(f"{len(rows)} ceg var emberi dontesre.\n")
    print("A gyenge kizaro jel gyakran ugyfel-referenciabol vagy blogcikkbol jon,")
    print("nem a ceg sajat szolgaltatas-listajabol. Nyisd meg az oldalt es dontsd el.\n")
    for r in rows:
        print(f"  https://{r['normalized_domain']}")
        print(f"    {r['company_name']}   {r['email'] or '(nincs email)'}")
        print(f"    {r['status_note']}")
        print(f"    jovahagyas : leadgen review --approve {r['normalized_domain']}")
        print(f"    elutasitas : leadgen review --reject  {r['normalized_domain']}\n")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="leadgen", description="Lead-scraper")
    sub = parser.add_subparsers(dest="group", required=True)

    db_parser = sub.add_parser("db", help="adatbazis-muveletek")
    db_sub = db_parser.add_subparsers(dest="action", required=True)
    db_sub.add_parser("migrate", help="a meg nem futtatott migraciok").set_defaults(
        func=_cmd_db_migrate)
    db_sub.add_parser("check", help="tablak es sorszamok").set_defaults(
        func=_cmd_db_check)
    db_sub.add_parser("info", help="kapcsolodasi adatok (jelszo nelkul)").set_defaults(
        func=_cmd_db_info)

    exp = sub.add_parser("export", help="leadek kiirasa a kuldonek")
    exp.add_argument("--dry", action="store_true",
                     help="csak megmutatja, mit irna ki -- nem ir es nem allit sorba")
    exp.add_argument("--limit", type=int, default=0,
                     help="ennyi UJ leadnel tobbet ne allitson sorba (adagolas)")
    exp.add_argument("--skip-feedback", action="store_true",
                     help="csak fejlesztes kozben: kihagyja a kotelezo feedback-importot")
    exp.set_defaults(func=_cmd_export)

    gd = sub.add_parser("guards", help="valaszok/leiratkozasok/bounce-ok a postafiokbol "
                                       "a kuldo CSV-ibe (NEM kuld)")
    gd.set_defaults(func=_cmd_guards)

    sub.add_parser(
        "ramp",
        help="a napi keret ujraertekelese (INGYENES, nem kuld es nem nyit IMAP-ot)"
    ).set_defaults(func=_cmd_ramp)

    fb = sub.add_parser("feedback", help="a kuldo CSV-inek beolvasasa a DB-be")
    fb.set_defaults(func=_cmd_feedback)

    rp = sub.add_parser("report", help="hol tart a tolcser, es mi tortenik ma")
    rp.add_argument("--daily", action="store_true",
                    help="csak a mai kep: napi keret vs. sorbanallas")
    rp.add_argument("--replies", action="store_true",
                    help="a valaszok besorolas szerinti bontasa")
    rp.add_argument("--signal", metavar="NEV", choices=("dead_dev",),
                    help="egy signal reszletes bontasa (pl. dead_dev)")
    rp.add_argument("--grounding", action="store_true",
                    help="az AI-allitasok es a hozzajuk tartozo idezetek")
    rp.add_argument("--economic", action="store_true",
                    help="7.1: LOW/MEDIUM/HIGH bontas es a penzugyi adatok")
    rp.add_argument("--campaign", metavar="NEV",
                    help="egy kampany cegei (pl. webshop_growth)")
    rp.set_defaults(func=_cmd_report)

    al = sub.add_parser("alert", help="riasztasok ellenorzese es kikuldese (12. szakasz)")
    al.add_argument("--dry", action="store_true",
                    help="csak megmutatja -- nem ir DB-be es nem kuld emailt")
    al.add_argument("--skip-deliverability", action="store_true",
                    help="a kuldo kezbesitesi orjarata nelkul (az IMAP-ot igenyel)")
    al.set_defaults(func=_cmd_alert)

    dl = sub.add_parser("daily", help="a teljes napi lanc egy paranccsal (12. szakasz)")
    dl.add_argument("--dry", action="store_true",
                    help="csak megmutatja, mit futtatna -- semmit nem hajt vegre")
    dl.add_argument("--limit", type=int, default=0,
                    help="export-adagolas: ennyi UJ leadnel tobbet ne allitson sorba")
    dl.add_argument("--skip-ingest", action="store_true",
                    help="a FIZETOS forras-lekerdezes nelkul (a lanc tobbi resze fut)")
    dl.set_defaults(func=_cmd_daily)

    sh = sub.add_parser("schedule", help="a napi lanc utemezese (launchd)")
    sh_sub = sh.add_subparsers(dest="action", required=True)
    sh_i = sh_sub.add_parser("install", help="launchd bejegyzes telepitese")
    sh_i.add_argument("--dry", action="store_true",
                      help="csak kiirja a plist tartalmat -- nem telepit")
    sh_i.set_defaults(func=_cmd_schedule)
    sh_sub.add_parser("uninstall", help="az utemezes eltavolitasa").set_defaults(
        func=_cmd_schedule)
    sh_sub.add_parser("status", help="fut-e az utemezes, es mikor futott utoljara").set_defaults(
        func=_cmd_schedule)

    cr = sub.add_parser("classify-replies", help="AI valasz-osztalyozas (6. szakasz)")
    cr.add_argument("--dry", action="store_true",
                    help="csak megmutatja a besorolast -- SEMMIT nem ir")
    cr.add_argument("--limit", type=int, default=50)
    cr.set_defaults(func=_cmd_classify_replies)

    ev = sub.add_parser("eval", help="modell-ertekeles (bake-off)")
    ev_sub = ev.add_subparsers(dest="action", required=True)
    bo = ev_sub.add_parser("bakeoff", help="a 30 eset vegigfuttatasa")
    bo.add_argument("--model", action="append", default=None,
                    help="tobbszor is megadhato -- egymas mellett meri oket")
    bo.set_defaults(func=_cmd_eval_bakeoff)
    ms = ev_sub.add_parser("sentences",
                           help="B) teszt: personalization mondatok VAKON")
    ms.add_argument("--model", action="append", default=None,
                    help="tobbszor is megadhato (alap: a QUALITY modell)")
    ms.add_argument("--limit", type=int, default=8,
                    help="ennyi leadre generaljon mondatot")
    ms.set_defaults(func=_cmd_eval_sentences)

    rb = ev_sub.add_parser("robustness", help="tamado bemenetek (terv C)")
    rb.add_argument("--model", action="append", default=None)
    rb.set_defaults(func=_cmd_eval_robustness)

    sub.add_parser("engines", help="elerheto lead engine-ek").set_defaults(func=_cmd_engines)

    rv = sub.add_parser("review", help="emberi dontesre varo cegek")
    rv.add_argument("--approve", metavar="DOMAIN", help="jo lead -> ready")
    rv.add_argument("--reject", metavar="DOMAIN",
                    help="ne keressuk meg -> suppressed (mar exportalt leadre is)")
    rv.add_argument("--reason", metavar="OK", default=None,
                    choices=("manual_block", "competitor", "existing_client",
                             "negative_reply", "unsubscribe"),
                    help="a tiltas oka (alapertelmezes: manual_block)")
    rv.add_argument("--suppressed", action="store_true",
                    help="az AUTOMATIKUSAN kizart cegek (felulbirlhatod oket)")
    rv.add_argument("--contacts", metavar="DOMAIN",
                    help="a ceghez tartozo osszes ismert email, valasztashoz")
    rv.add_argument("--pick-contact", metavar=("DOMAIN", "EMAIL"), nargs=2,
                    help="ezt a cimet hasznalja a rendszer kikuldeskor, a rangsor helyett")
    rv.add_argument("--add-contact", metavar=("DOMAIN", "EMAIL"), nargs=2,
                    help="KEZZEL ellenorzott uj cim felvetele a ceghez (es "
                         "beallitasa kikuldesre)")
    rv.add_argument("--bounce-override", metavar="DOMAIN",
                    help="hard bounce miatt kizart ceg visszahozasa, ha a cim "
                         "kinyerese volt hibas (a rossz cim tiltva marad)")
    rv.set_defaults(func=_cmd_review)

    ing = sub.add_parser("ingest", help="cegek betoltese egy forrasbol")
    ing_sub = ing.add_subparsers(dest="source", required=True)
    m = ing_sub.add_parser("maps", help="Google Maps (Apify)")
    m.add_argument("--engine", default="agency_partner")
    m.add_argument("--max-results", type=int, default=50,
                   help="felso korlat a TELJES futasra (~$0.005 / talalat)")
    m.add_argument("--dry", action="store_true", help="csak a terv, nem koltunk")
    m.add_argument("--refresh-days", type=int, default=30,
                   help="ennyi napnal regebbi lekerdezes ujra futhat (0 = soha)")
    m.add_argument("--location", metavar="VAROS",
                   help="csak erre a telepulesre fusson (pl. Budapest)")
    m.add_argument("--force", action="store_true",
                   help="minden lekerdezes ujra fut, meg a mar lefuttatottak is")
    m.set_defaults(func=_cmd_ingest_maps)

    pot = ing_sub.add_parser(
        "potlas",
        help="INGYENES: mar letoltott, de ceghez nem kotott talalatok potlasa")
    pot.add_argument("--engine", default="agency_partner")
    pot.add_argument("--dry", action="store_true",
                     help="csak megmutatja, mit potolna -- nem ir")
    pot.set_defaults(func=_cmd_ingest_potlas)

    op = ing_sub.add_parser("ops-pain", help="Profession.hu allashirdetesek")
    op.add_argument("--max-results", type=int, default=50,
                    help="felso korlat a TELJES futasra (koltsegfek)")
    op.add_argument("--location", metavar="VAROS", default="",
                    help="pl. Budapest (uresen: orszagos)")
    op.add_argument("--dry", action="store_true",
                    help="csak a terv -- NEM kolt")
    op.add_argument("--resolve-maps", action="store_true",
                    help="FIZETOS: Google Maps a domain feloldasahoz (~$0.005/ceg)")
    op.add_argument("--refresh-days", type=int, default=1,
                    help="ennyi napon belul ne fusson ujra ugyanaz a kereses "
                         "(alap: 1 = naponta egyszer; 0 = mindig fusson)")
    op.add_argument("--force", action="store_true",
                    help="minden kereses fusson, meg a ma mar lefuttatottak is")
    op.set_defaults(func=_cmd_ingest_ops_pain)

    lk = ing_sub.add_parser(
        "lookalike",
        help="hasonlo cegek Google-keresessel (az ops_pain fajdalmaibol)")
    lk.add_argument("--max-results", type=int, default=0,
                    help="felso korlat a TELJES futasra (0 = MINDEN uj kereses)")
    lk.add_argument("--limit-searches", type=int, default=0,
                    help="ennyi keresokifejezest hasznaljon (0 = mind)")
    lk.add_argument("--dry", action="store_true", help="csak a terv -- NEM kolt")
    lk.add_argument("--refresh-days", type=int, default=30,
                    help="ennyi napnal regebbi kereses futhat ujra")
    lk.add_argument("--force", action="store_true",
                    help="minden kereses fusson, a mar lefuttatottak is")
    lk.set_defaults(func=_cmd_ingest_lookalike)

    wa = ing_sub.add_parser(
        "webaudit",
        help="kisvallalkozasok Google-keresessel (1-2. talalati oldal)")
    wa.add_argument("--max-results", type=int, default=60,
                    help="felso korlat a TELJES futasra (0 = MINDEN uj kereses)")
    wa.add_argument("--limit-searches", type=int, default=0,
                    help="ennyi keresokifejezest hasznaljon a lista elejerol "
                         "(0 = mind)")
    wa.add_argument("--dry", action="store_true", help="csak a terv -- NEM kolt")
    wa.add_argument("--refresh-days", type=int, default=30,
                    help="ennyi napnal regebbi kereses futhat ujra")
    wa.add_argument("--force", action="store_true",
                    help="minden kereses fusson, a mar lefuttatottak is")
    wa.set_defaults(func=_cmd_ingest_webaudit)

    la = sub.add_parser(
        "lookalike",
        help="a hasonlo-ceg keresesek magjai (iparag + keresokifejezesek)")
    la_sub = la.add_subparsers(dest="lookalike_cmd")
    ls = la_sub.add_parser("seeds",
                           help="magok keszitese a meglevo fajdalmakbol (AI)")
    ls.add_argument("--limit", type=int, default=20)
    ls.add_argument("--dry", action="store_true", help="nem ir DB-be")
    ls.add_argument("--ujraszamol", action="store_true",
                    help="a MAR MEGLEVO magokat is ujraszamolja (kimondott "
                         "dontes: az elmozdulo kifejezesek ujrafizetest okoznak)")
    ls.set_defaults(func=_cmd_lookalike)
    lm = la_sub.add_parser(
        "mondatok",
        help="a nyitomondatok frissitese (a keresokifejezesekhez NEM nyul)")
    lm.add_argument("--limit", type=int, default=100)
    lm.add_argument("--dry", action="store_true", help="nem ir DB-be")
    lm.add_argument("--ujra", action="store_true",
                    help="a MAR helyes formaju mondatokat is ujragenerálja")
    lm.set_defaults(func=_cmd_lookalike)

    la_sub.add_parser("list", help="mi all keszen").set_defaults(
        func=_cmd_lookalike)
    la.set_defaults(func=_cmd_lookalike, lookalike_cmd=None)

    pc = sub.add_parser(
        "pozicio-cimek",
        help="a hirdetes-cimek levelbe illesztheto alakja (AI, gyorsitotarazott)")
    pc.add_argument("--limit", type=int, default=100)
    pc.add_argument("--dry", action="store_true", help="nem ir DB-be")
    pc.set_defaults(func=_cmd_pozicio_cimek)

    fn = sub.add_parser(
        "fix-names",
        help="INGYENES: gyanus cegnevek javitasa a mar letoltott oldalbol")
    fn.add_argument("--limit", type=int, default=200)
    fn.add_argument("--dry", action="store_true", help="csak megmutatja")
    fn.set_defaults(func=_cmd_fix_names)

    lc = sub.add_parser("llm-check",
                        help="eles API-teszt: mukodik-e, es MENNYIBE kerul")
    lc.add_argument("--model", action="append", default=None,
                    help="tobbszor is megadhato (alap: a ket beallitott modell)")
    lc.add_argument("--repeat", type=int, default=1,
                    help="ennyi hivas modellenkent")
    lc.add_argument("--budget", type=float, default=0.50,
                    help="koltsegfek USD-ben: e felett el sem indul")
    lc.add_argument("--dry", action="store_true",
                    help="csak a becsult koltseg -- NEM hiv API-t")
    lc.add_argument("--summary", action="store_true",
                    help="az eddigi merések osszesitese modellenkent")
    lc.set_defaults(func=_cmd_llm_check)

    sc = sub.add_parser("score", help="AI-minosites + evidence grounding (10. szakasz)")
    sc.add_argument("--limit", type=int, default=20)
    sc.add_argument("--dry", action="store_true",
                    help="csak megmutatja a minositest -- SEMMIT nem ir")
    sc.set_defaults(func=_cmd_score)

    rd = sub.add_parser("resolve-domains",
                        help="a domain nelkul beragadt cegek feloldasa (FIZETOS)")
    rd.add_argument("--limit", type=int, default=20)
    rd.add_argument("--dry", action="store_true", help="csak a terv -- nem kolt")
    rd.add_argument("--retry-failed", action="store_true",
                    help="a mar feladott cegeket is probalja ujra "
                         "(a feloldas logikajanak javitasa utan)")
    rd.set_defaults(func=_cmd_resolve_domains)

    ca = sub.add_parser(
        "check-ads",
        help="INGYENES: elnek-e meg az ops_pain leadek allashirdetesei")
    ca.add_argument("--limit", type=int, default=50)
    ca.add_argument("--dry", action="store_true",
                    help="csak megmutatja, mit tenne `hold`-ba -- nem ir")
    ca.set_defaults(func=_cmd_check_ads)

    en = sub.add_parser("enrich", help="weboldalak feldolgozasa (`new` -> `enriched`)")
    en.add_argument("--limit", type=int, default=25)
    en.add_argument("--redo", metavar="DOMAIN",
                    help="ceg visszaallitasa `new` statuszba, ujra-enrichmenthez "
                         "(pl. az enrich.py egy javitasa utan)")
    en.add_argument("--redo-errors", action="store_true",
                    help="MINDEN `error` statuszu ceg ujraprobalasa (a --limit szabja meg, hany)")
    en.add_argument("--reclassify", action="store_true",
                    help="a tarolt email-tipusok (generic/personal/sales/role) "
                         "ujraszamolasa a mai szabalyok szerint")
    en.add_argument("--rescan-contacts", action="store_true",
                    help="tovabbi email-cimek gyujtese a mar feldolgozott cegekhez "
                         "(CSAK hozzaad: nem torol, statuszt nem valtoztat)")
    en.set_defaults(func=_cmd_enrich)
    en_sub = en.add_subparsers(dest="action")
    dd = en_sub.add_parser("dead-dev",
                           help="8.2: ki keszitette a weboldalt, es el-e meg")
    dd.add_argument("--all", action="store_true",
                    help="a mar megvizsgaltakat is ujra nezi")
    dd.add_argument("--limit", type=int, default=200)
    dd.add_argument("--dry", action="store_true",
                    help="csak megmutatja -- semmit nem ir")
    dd.set_defaults(func=_cmd_enrich_deadev)

    fin = en_sub.add_parser(
        "financials",
        help="7.1: arbevetel/letszam (KEZI vagy importalt -- nincs portal-lekeres)")
    fin.add_argument("--limit", type=int, default=20,
                     help="ennyi ceg kerul a kezi worklistbe")
    fin.add_argument("--import", dest="import_file", metavar="FAJL",
                     help="kitoltott worklist vagy csoportos beszamolo-export beolvasasa")
    fin.add_argument("--set", metavar="DOMAIN",
                     help="egyetlen ceg adata a parancssorbol")
    fin.add_argument("--revenue", type=float, metavar="FT",
                     help="ertekesites netto arbevetele FORINTBAN (nem ezer Ft-ban!)")
    fin.add_argument("--headcount", type=int, metavar="FO")
    fin.add_argument("--year", type=int, metavar="EV",
                     help="melyik uzleti ev beszamoloja")
    fin.add_argument("--missing", action="store_true",
                     help="--set mellett: nincs kozzetett beszamoloja")
    fin.add_argument("--dry", action="store_true",
                     help="--import mellett: csak megmutatja, mit irna be")
    fin.set_defaults(func=_cmd_enrich_financials)

    ql = sub.add_parser("qualify", help="minosites (`enriched` -> `ready`/`scored`/`review`)")
    ql.add_argument("--engine", default="agency_partner")
    ql.add_argument("--limit", type=int, default=200)
    ql.set_defaults(func=_cmd_qualify)

    ws = sub.add_parser("webshop-growth",
                        help="8.3: dobozos webshop platform + magas arbevetel")
    ws.add_argument("--limit", type=int, default=200)
    ws.add_argument("--all", action="store_true",
                    help="a mar megvizsgaltakat is ujra nezi")
    ws.add_argument("--dry", action="store_true",
                    help="csak megmutatja -- semmit nem ir")
    ws.set_defaults(func=_cmd_webshop)

    wau = sub.add_parser(
        "webaudit",
        help="weboldal-audit: SEO-hiany / elavult oldal / uzleti funkciok")
    wau.add_argument("--limit", type=int, default=0,
                     help="ennyi ceget soroljon be (0 = MIND -- a lepes ingyenes)")
    wau.add_argument("--all", action="store_true",
                     help="a mar auditalt cegeket is ujra besorolja")
    wau.add_argument("--dry", action="store_true",
                     help="csak megmutatja -- semmit nem ir")
    wau.set_defaults(func=_cmd_webaudit)

    cn = sub.add_parser(
        "cegnevek",
        help="a megszolitasba illesztheto cegnev (AI, ~$0.0002/ceg)")
    cn.add_argument("--campaign", metavar="NEV",
                    help="csak ennek a kampanynak a cegei")
    cn.add_argument("--limit", type=int, default=0,
                    help="ennyi ceget nezzen at (0 = MIND)")
    cn.add_argument("--dry", action="store_true",
                    help="csak listazza a jelolteket -- NEM hiv modellt")
    cn.set_defaults(func=_cmd_cegnevek)

    pw = sub.add_parser(
        "preview",
        help="a TELJES levelek elonezete -- meg nem jovahagyott kampanyhoz is")
    pw.add_argument("--campaign", metavar="NEV",
                    help="pl. web_funkciok (uresen: minden kesz lead)")
    pw.add_argument("--limit", type=int, default=5,
                    help="ennyi leadet mutasson (alap: 5)")
    pw.add_argument("--stage", default="cold",
                    choices=("cold", "follow_up_1", "follow_up_2"),
                    help="melyik fok levelet rendereld")
    pw.add_argument("--mondatok", action="store_true",
                    help="csak a nyitomondatok, ALAKONKENT osszesitve "
                         "(sablonirashoz ez a hasznosabb nezet)")
    pw.set_defaults(func=_cmd_preview)

    dev_parser = sub.add_parser("dev", help="fejlesztoi eszkozok")
    dev_sub = dev_parser.add_subparsers(dest="action", required=True)
    dev_sub.add_parser("seed", help="teszt-cegek beszurasa (.invalid domainek)").set_defaults(
        func=_cmd_dev_seed)
    dev_sub.add_parser("clear-seed", help="teszt-cegek torlese").set_defaults(
        func=_cmd_dev_clear_seed)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
