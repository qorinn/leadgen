#!/usr/bin/env python3
"""A napi lanc es az utemezese (12. szakasz).

KET DOLOG VAN EBBEN A FAJLBAN:

  napi_lanc()  -- a napi lepesek egymas utan, egy paranccsal (`leadgen daily`)
  telepit()    -- launchd bejegyzes, hogy a lanc magatol induljon

─────────────────────────────────────────────────────────────────────────────
MI FUT ES MI NEM -- FELHASZNALOI DONTES (2026-08-27):

A scraper-oldal megy utemezetten, a KULDES NEM. A `sender.py --live` es a
`deliverability.py` kimarad a lancbol: a kikuldes visszafordithatatlan, es a
level a te nevedben megy ki. Ez nem technikai korlat, hanem munkamegosztas
(CLAUDE.md) -- a gep elokeszit, az ember kuld.

Amikor a valaszaranyt es a bounce-okat mar stabilnak latod, a kuldes
felveheto lesz a lancba: egy `Lepes("send", [...])` bejegyzes a `lepesek()`
vegere. A `telepit()` kimenete kiirja azt a ket parancsot, ami most kezi
marad -- hogy egy honap mulva se kelljen kitalalni, mi hianyzik a lancbol.

─────────────────────────────────────────────────────────────────────────────
MIERT launchd ES NEM cron (macOS):

A cron egy alvo gepen KIHAGYJA a futast, es soha nem potolja be. Egy
laptopnal ez azt jelenti, hogy a 07:30-as ingest minden olyan napon
elmarad, amikor a gep 07:30-kor csukva volt -- vagyis a legtobb napon,
csendben. A launchd `StartCalendarInterval` viszont a felebredes utan
BEPOTOLJA a kihagyott futast. Ez pontosan az a kulonbseg, amitol az
"automatikus" szo igaz lesz.

─────────────────────────────────────────────────────────────────────────────
A LANC HIBAKEZELESE -- A LEGFONTOSABB DONTES ITT:

Egy lepes hibaja NEM allitja meg a tobbit, KIVEVE ha a kesobbi lepes a
hibas lepes eredmenyere epul. Ket kulon eset:

  - `ingest` elszall (Apify kimaradas) -> a tobbi lepes ATTOL MEG FUT,
    mert van meg feldolgozatlan ceg a DB-ben tegnaprol. Megallni itt azt
    jelentene, hogy egy kulso szolgaltatas kimaradasa az egesz napot
    kiesteti.

  - `feedback` elszall -> az `export` NEM FUT. Ez a rendszer egyik
    invariansa (CLAUDE.md): feedback nelkul exportalni annyi, mint
    ujra kikuldeni annak, aki tegnap nemet mondott. Ezt az `export.run()`
    maga is kikenyszeriti; a lanc csak nem kerulheti meg.

A vegen MINDIG fut a riasztas-ellenorzes, akkor is, ha kozben minden
elszallt -- pont akkor van a legnagyobb szukseg ra.
"""
from __future__ import annotations

import datetime
import math
import os
import plistlib
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import config, engines

# A launchd bejegyzes azonositoja es helye. A forditott-domain nev a macOS
# konvencioja; a `leadgen` vegzodes teszi felismerhetove a `launchctl list`
# kimeneteben.
LABEL = "hu.paladi-web.leadgen.daily"
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"

# A lanc INDULASI IDEJE. A terv 07:30-tol 09:00-ig szort szet negy lepest;
# itt egyetlen futas van, mert a lepesek sorrendben egymasra epulnek es
# egyutt is percek alatt lefutnak. Negy kulon utemezes csak azt kockaztatna,
# hogy az egyik lepes meg fut, amikor a kovetkezo indul.
INDULAS_ORA = 7
INDULAS_PERC = 30

# A napi kimenet ide megy. A launchd sajat stdout-ja kulonben elveszne.
LOG_PATH = config.SENDER_DATA / "leadgen_daily.log"


def _ki(szoveg: str = "") -> None:
    """Kiiras AZONNALI kiuritessel.

    Ugyanaz az indok, mint a `_futtat()` `-u` kapcsolojanal: a launchd
    naplojaba irva a sima `print` blokkosan pufferel, es a lanc sajat
    fejlecei ("[3/7] score ...") csak a vegen jelennenek meg -- pont a
    tajekozodast lehetetlenitve el egy hosszu futas kozben.
    """
    print(szoveg, flush=True)


@dataclass
class Lepes:
    """A lanc egy lepese.

    `kotelezo`: ha ez elszall, a lanc HATRALEVO resze kimarad. Csak ott
    igaz, ahol a kesobbi lepes helyessege fugg tole (lasd a modul fejlecet).
    """
    nev: str
    argv: list[str]
    magyarazat: str
    kotelezo: bool = False


@dataclass
class LancEredmeny:
    futott: list[str] = field(default_factory=list)
    hibas: list[tuple[str, int]] = field(default_factory=list)
    kihagyott: list[str] = field(default_factory=list)


# ⚠️ MELYIK LEPES MELYIK ENGINE-HEZ TARTOZIK. Ami nincs a tablazatban, az
# KOZOS lepes (`enrich`, `guards`, `feedback`, `export`, ...) -- azok
# forrastol es kampanytol fuggetlenul futnak.
#
# MIERT TABLAZAT, ES NEM `if` A LISTA KOZOTT: ugyanaz az indok, mint a
# `cli._POTLAS_FORRASOK`-nal. Tablazatban a hiany LATSZIK (egy uj engine
# felvetelekor egyetlen helyen kell vegignezni, mi tartozik hozza), es
# tesztsor is ellenorizheti, hogy egy kikapcsolt engine ne koltsön.
_ENGINE_LEPESEK = {
    # ops_pain (Profession.hu allashirdetesek)
    "ingest-ops-pain": "ops_pain",     # FIZETOS: Apify
    "potlas-ops-pain": "ops_pain",
    "resolve-domains": "ops_pain",     # FIZETOS: a lekerdezese `campaign =
                                       # 'ops_pain'`-re van szurve
    "score": "ops_pain",               # FIZETOS: AI. Csak `profession`
                                       # forrasu ceget dolgoz fel.
    "check-ads": "ops_pain",
    "pozicio-cimek": "ops_pain",       # FIZETOS: AI, a hirdetes-cimekre
    # ops_lookalike (Google-kereses az ops_pain fajdalmaibol)
    "ingest-lookalike": "ops_lookalike",        # FIZETOS: Apify
    "potlas-lookalike": "ops_lookalike",
    "qualify-lookalike": "ops_lookalike",
    "lookalike-seeds": "ops_lookalike",         # FIZETOS: AI
    "lookalike-mondatok": "ops_lookalike",      # FIZETOS: AI
    "ingest-lookalike-2": "ops_lookalike",      # FIZETOS: Apify
    # A masodik `enrich` kizarolag a lookalike aznapi masodik korehez kell:
    # nelkule nincs mit feldolgoznia, mert az elso enrich mar mindent vitt.
    "enrich-2": "ops_lookalike",
    "qualify-lookalike-2": "ops_lookalike",
}


def _bekapcsolt(engine_kulcs: str) -> bool:
    """Fut-e meg ez az engine. ⚠️ EZ A `enabled` MASODIK, UJ JELENTESE.

    2026-09-14-ig az `enabled` CSAK az `engines.get()`-et nyitotta meg, vagyis
    a kezi CLI-parancsokat. A napi lanc viszont fixen felsorolta a lepeseket,
    tehat egy kikapcsolt engine FIZETOS lepesei (Apify-kereses, AI-hivasok)
    minden reggel tovabb futottak volna, es olyan leadekert fizetnenk, amiket
    nem hasznalunk. Nem hibakent latszana, hanem sehogy: a lanc zolden fut.

    Az `ops_pain` es az `ops_lookalike` 2026-09-21 ota ujra aktiv, szigoru
    korai KKV-szurokkel. Az `enabled=False` tovabbra is a napi lancbol is
    kiveszi egy engine hozza tartozo lepeseit.

    ⚠️ AMIT EZ NEM ALLIT LE: a mar FUTO sorozatokat. Azokat a
    `contract.APPROVED_CAMPAIGNS` es az `export` kezeli. A ketto szandekosan
    kulon kapcsolo (CLAUDE.md: "az `enabled` NEM a kuldes kapuja").
    """
    if not engine_kulcs:
        return True                     # kozos lepes: mindig fut
    engine = engines.ALL_ENGINES.get(engine_kulcs)
    return bool(engine and engine.enabled)


def _napi_scrape_keretek() -> dict[str, int]:
    """A kuldo aktualis rampjehez igazodó, biztonsagos napi felső korlatok.

    A scraper nem tudja megjosolni, melyik talalat esik ki domain, kapcsolat
    vagy relevancia miatt. Ezert nem pontosan a napi kuldesi keretet, hanem
    annak kis tartalekkal novelt erteket kerjuk be minden fo forrasbol.
    Mindegyik csak FELSO KORLAT: a dedup miatt korabban megvett keresest nem
    futtatunk ujra, es ha nincs uj jelolt, nincs plusz koltseg.
    """
    cel = config.daily_lead_target()
    return {
        "maps": max(100, cel),
        "ops_pain": max(60, math.ceil(cel / 2)),
        # A SERP-nel ez keresesi darabszam, nem talalati darabszam. Egy
        # keres kulon actor-keret, ezert sokkal kisebb szam is boven eleg.
        "webaudit_kereses": max(25, math.ceil(cel / 5)),
        "domain_feloldas": max(40, math.ceil(cel / 2)),
    }


def lepesek(limit: int = 0, skip_ingest: bool = False) -> list[Lepes]:
    """A napi lanc lepesei, sorrendben.

    A SORREND NEM CSEREHETO FEL: minden lepes a megelozo kimenetebol dolgozik
    (uj ceg -> enrichelt ceg -> minositett ceg -> exportalt lead).

    A KIKAPCSOLT ENGINE LEPESEI KIMARADNAK (`_bekapcsolt`). A kozos lepesek
    (`enrich`, `guards`, `feedback`, `export`, ...) mindig futnak: azok
    forrastol es kampanytol fuggetlenek.
    """
    out: list[Lepes] = []
    scrape_keret = _napi_scrape_keretek()

    if not skip_ingest:
        # FIZETOS LEPES. A `--max-results` a koltsegfek: egy elszabadult
        # ciklus igy sem tud tobb szazat elkolteni egy nap. A talalat ARA az
        # actortol fugg (`.env` -> MAPS_ACTOR) -- az aktualis szamot a
        # `pricing.APIFY_MAPS_ARAK` tartja, ide szandekosan nem masoljuk be.
        out.append(Lepes(
            "ingest", ["ingest", "maps", "--max-results", str(scrape_keret["maps"])],
            f"uj cegek a Google Mapsrol (FIZETOS, keret: {scrape_keret['maps']} talalat)"))

        # FIZETOS LEPES: Profession.hu allashirdetesek (`ops_pain` engine).
        #
        # 2026-09-07-en kerult a lancba, a kampany elesitesevel egyutt. Addig
        # a forras csak kezzel volt futtathato -- ami azt jelentette, hogy az
        # `ops_pain` utanpotlasa megallt, amint valaki elfelejtette elinditani.
        #
        # ⚠️ A `--resolve-maps` SZANDEKOSAN NINCS ITT. A domain-feloldas a
        # 3. lepes (`resolve-domains`) dolga, sajat kolteskerettel: ha az
        # ingest is feloldana, ket helyen kolthetnenk ugyanarra, es a napi
        # keret kiszamithatatlanna valna. A domain nelkul bekerult ceg
        # `error` allapotban var -- nem vesz el.
        #
        # A `--refresh-days 1` alapertelmezes miatt ugyanaz a kereses naponta
        # legfeljebb egyszer fut.
        out.append(Lepes(
            "ingest-ops-pain", ["ingest", "ops-pain", "--max-results",
                                str(scrape_keret["ops_pain"])],
            f"uj allashirdetesek a Profession.hu-rol (FIZETOS, keret: {scrape_keret['ops_pain']})"))

        # FIZETOS LEPES: Google-kereses kisvallalkozasokra (`web_audit`).
        #
        # ⚠️ A KOLTSEGFEK A KERESESEK SZAMA (`--limit-searches`), NEM A
        # TALALATOKE. ELES ESET (2026-09-12, az elso futas): a lepes
        # `--max-results 60`-nal indult, es MIND A 96 kereses lefutott egy
        # menetben, ~1800 talalattal.
        #
        # Az ok: a SERP-forras KOTEGELT (`Forras.kotegelt`), tehat minden
        # kereses EGY actor-hivasba megy. A `max_results` keretet a kotegelt
        # ag csak a `payload_koteg`-nek adja at -- a `serp.py` payloadja
        # viszont fix darabszamot ker keresesenkent, tehat a keret NEM
        # hatott. Nem dobott hibat, es a naplobol sem latszott.
        #
        # A `--limit-searches` viszont a kifejezes-listat vagja le MEG a
        # hivas elott, tehat kotegelt futasnal is valodi fek. A limitet a
        # mar lefutott keresek kiszurese UTAN alkalmazzuk, igy a napi lanc
        # tenyleg tovabblep a listaban, nem mindig az elso elemeket nezi.
        out.append(Lepes(
            "ingest-webaudit", ["ingest", "webaudit", "--limit-searches",
                                 str(scrape_keret["webaudit_kereses"])],
            "kisvallalkozasok Google-keresessel "
            f"(FIZETOS, keret: {scrape_keret['webaudit_kereses']} uj kereses)"))

    out += [
        # INGYENES, es KOZVETLENUL az `ingest` UTAN a helye.
        #
        # Az `ingest` ket tranzakcioban ir: eloszor a nyers talalatok
        # (`sources`), aztan a ceghez kapcsolas. Ha a masodik elszall -- amire
        # bizonyitottan van precedens --, a KIFIZETETT nyers adat megmarad, de
        # ceg nem lesz belole, es semmi nem hozza vissza.
        #
        # Merve (2026-09-06): 24 ilyen talalat ragadt be 08-31 es 09-04 kozott.
        # Mind a 24 valodi, addig ismeretlen ceg volt. Nem hibauzenetkent
        # latszott, hanem sehogy -- a lanc "ingest hibara futott" sora utan
        # senki nem tudta, hogy az adat egy resze MEGVAN.
        #
        # Ha nincs mit potolni, a lepes egyetlen SELECT utan visszater.
        Lepes("potlas", ["ingest", "potlas"],
              "mar kifizetett, de ceghez nem kotott talalatok (INGYENES)"),
        # ⚠️ MINDEN FIZETOS FORRASNAK KELL POTLAS-LEPES. A `_mar_futott`
        # kizarja azokat a kereseseket, amikert mar fizettunk -- hogy ne
        # vegyuk meg megegyszer. Ennek az ara, hogy az adatot valakinek be
        # KELL hoznia. Potlas nelkul a kifizetett adat csendben beragadna: a
        # kereses tobbe nem futna le, es senki nem nezne a nyers sorokra.
        # (Ezert nem eleg egyetlen `potlas` lepes: az az `--engine`
        # alapertelmezese miatt csak a Mapset potolna.)
        Lepes("potlas-ops-pain", ["ingest", "potlas", "--engine", "ops_pain"],
              "ugyanaz az allashirdetesekre (INGYENES)"),
        Lepes("potlas-webaudit", ["ingest", "potlas", "--engine", "web_audit"],
              "ugyanaz a kisvallalkozasi keresesekre (INGYENES)"),
        # FIZETOS, de nagysagrenddel olcsobb a tobbinel (~$0.0005/kereses).
        #
        # A MAGOKAT NEM ITT KESZITJUK: azok a `score` lepes utan jonnek
        # (`lookalike-seeds`), mert a `score` termeli a fajdalmakat, amikbol
        # szarmaznak. Ez a lepes tehat a TEGNAPI magokkal dolgozik -- es ez
        # szandekos: igy a ma behozott cegek MEG MA atmennek az enrichen,
        # nem varnak egy napot a kovetkezo lancra.
        #
        # Az osszes tenylegesen UJ mag keresese lefut. A regi, tul tag magokat
        # a lookalike engedelyezo listaja mar a hivas elott kiveszi, a mar
        # megvasarolt kereseket pedig a source_runs/apify_runs dedup fogja meg.
        Lepes("ingest-lookalike",
              ["ingest", "lookalike", "--max-results", "0"],
              "hasonlo cegek Google-keresessel (FIZETOS, MINDEN uj kereses)"),
        Lepes("potlas-lookalike",
              ["ingest", "potlas", "--engine", "ops_lookalike"],
              "ugyanaz a keresesi talalatokra (INGYENES)"),
        # FIZETOS LEPES (~$0.005/ceg), a `--limit` a koltsegfek: max ~$0.20/nap.
        #
        # MIERT AZ ENRICH ELOTT: a feloldott ceg `new` allapotba kerul, amit az
        # `enrich` dolgoz fel. Ha ez a lepes az enrich UTAN futna, a frissen
        # feloldott cegek egy teljes napot varnanak a kovetkezo lancra --
        # pedig ugyanabban a futasban vegig tudnanak menni.
        #
        # NEM `kotelezo`: egy Apify-kimaradas ne allitsa meg a lancot. Ha nincs
        # feloldasra varo ceg, a parancs EGYETLEN Apify-hivas nelkul ter vissza,
        # tehat nem kerul penzbe egy ures nap sem.
        Lepes("resolve-domains", ["resolve-domains", "--limit",
                                   str(scrape_keret["domain_feloldas"])],
              "domain nelkul beragadt cegek feloldasa "
              f"(FIZETOS, keret: {scrape_keret['domain_feloldas']} ceg)"),
        # ⚠️ NINCS KORLAT (felhasznaloi dontes, 2026-09-11). Az enrichben
        # NINCS AI-hivas -- sima HTTP-letoltes es HTML-parszolas --, tehat a
        # korlat csak a lanc futasidejet hatarolta. Cserebe a leadek
        # feltorlodtak: ami aznap bejott, az napokig varhatott.
        #
        # AZ IDO-KOLTSEG: ~4,5 masodperc cegenkent. 100 uj cegnel ~8 perc.
        Lepes("enrich", ["enrich", "--limit", "0"],
              "weboldalak feldolgozasa (`new` -> `enriched`, MIND)"),
        # A `qualify` a `pipeline.run_qualify`-t hivja: kulcsszo-alapu,
        # AI-hivas nelkuli dontes `enriched` -> `ready`/`review`/`scored`/
        # `suppressed` kozott, az `--engine` sajat kulcsszavai szerint. A
        # `--engine` alapertelmezese (`agency_partner`) annak az engine-nek
        # felel meg, amely a kozos qualifier-lepest hasznalja. Az ops_pain
        # es az ops_lookalike sajat, kulon lepest kap lejjebb.
        #
        # KORABBAN EZ HIANYZOTT A LANCBOL: az `enrich` utan a cegek
        # `enriched` allapotban vartak, es semmi nem vitte oket tovabb
        # `ready`/`review` fele, amig valaki kezzel le nem futtatta a
        # `qualify`-t. Az ops_pain engine-t ez nem erinti: az a `score`
        # lepesen (AI-utvonal) keresztul mar most is automatikusan kapja
        # meg a sajat `ready`/`scored` dontesét.
        Lepes("qualify", ["qualify", "--limit", "0"],
              "minosites (`enriched` -> `ready`/`review`/`scored`, MIND)"),
        # ⚠️ A `qualify` KAMPANYRA SZUR (`where c.campaign = %s`), es az
        # `--engine` alapertelmezese az `agency_partner`. Egy uj engine
        # cegei ezert CSAK akkor minosulnek, ha van sajat lepesuk -- e
        # nelkul orokre `enriched` allapotban allnanak, es senki nem tudna,
        # miert nem lesz beloluk lead.
        #
        # Az `ops_pain` cegei nem itt minosulnek, hanem a `score` lepesben
        # (AI + evidence grounding), mert ott a hirdetes szovege a bizonyitek.
        Lepes("qualify-lookalike",
              ["qualify", "--engine", "ops_lookalike", "--limit", "0"],
              "a hasonlo cegek minositese (`enriched` -> `ready`/`review`, MIND)"),
        # A `web_audit` cegek besorolasa. ⚠️ NEM a `qualify` vegzi (az egy
        # kampanyra szur, ez harom kozott oszt) -- lasd
        # `EngineDef.sajat_minosites` es `webaudit.py`.
        #
        # INGYENES: a mar letoltott HTML-bol dolgozik, nincs benne sem
        # halozat, sem AI. Ezert nincs rajta szuk keret sem.
        # ⚠️ NINCS KORLAT (`--limit 0`). A lepes ingyenes -- nincs benne sem
        # halozat, sem AI --, tehat a korlat semmit nem vedett, viszont
        # 2026-09-14-re 366 ceg torlodott fel besorolatlanul.
        Lepes("webaudit", ["webaudit", "--limit", "0"],
              "weboldal-audit: SEO-hiany / elavult oldal / uzleti funkciok"),
        # FIZETOS (AI), de nagysagrenddel olcsobb mindennel: ~$0.0002/ceg,
        # es CSAK az uj cegekre fut (`companies.name_raw` a gyorsitotar).
        #
        # ⚠️ AZ EXPORT ELOTT KELL LEFUTNIA: a nev a level ELSO SORABA kerul
        # ("Tisztelt {nev}!"), es a sorba allitaskor mar ezt visszuk at a
        # `leads.csv`-be. Ha kesobb futna, egy napig a nyers oldalcim menne
        # ki megszolitaskent.
        Lepes("cegnevek", ["cegnevek", "--limit", "300"],
              "a megszolitasba illesztheto cegnev (AI, olcso)"),
        Lepes("dead-dev", ["enrich", "dead-dev", "--limit", "50"],
              "8.2: ki keszitette a weboldalt, es el-e meg"),
        Lepes("score", ["score", "--limit", "100"],
              "AI-minosites + evidence grounding"),
        # A SORREND KOTOTT: a `score` termeli a fajdalmakat
        # (`opportunity_angles.pain`), ez a lepes pedig azokbol szarmaztat
        # iparagot es keresokifejezest. Elotte futva mindig a tegnapi
        # fajdalmakat latna, es egy uj vertikum egy napot csuszna.
        #
        # A KERESES viszont a lanc ELEJEN van (`ingest-lookalike`) -- az a
        # TEGNAPI magokkal dolgozik, hogy a behozott cegek meg ma atmenjenek
        # az enrichen. A ketto tehat szandekosan van szetvalasztva.
        #
        # Olcso (~$0.0005/fajdalom), es csak az UJ fajdalmakra fut: a mar
        # meglevo magokat nem szamolja ujra (az `--ujraszamol` kimondott
        # dontes, mert az elmozdulo kifejezesek ujrafizetest okoznanak).
        Lepes("lookalike-seeds", ["lookalike", "seeds", "--limit", "50"],
              "uj keresokifejezesek a mai fajdalmakbol (AI, olcso)"),
        # ⚠️ A MAG-KESZITES UTAN, ES CSAK A HIANYZOKRA. A nyitomondat SZO
        # SZERINT a level elso bekezdese lesz, kotott szerkezetben ("Több
        # <iparag> láttam már, hogy..."). Ha a modell elteveszti a format, ez
        # a lepes javitja -- a mar helyes mondatokat kihagyja, tehat
        # gyakorlatilag ingyen fut.
        #
        # KULON LEPES, ES NEM A `seeds` RESZE: az ujrageneralas ott a
        # KERESOKIFEJEZESEKET is ujrairna, azok pedig elmozdulnanak. A
        # `source_runs` dedup a kifejezes SZOVEGERE kulcsol, tehat egy
        # elmozdult kifejezes uj keresesnek latszana, es ujra kifizetnenk
        # gyakorlatilag ugyanazokat a cegeket.
        Lepes("lookalike-mondatok", ["lookalike", "mondatok", "--limit", "60"],
              "a hianyzo nyitomondatok potlasa (AI, olcso)"),

        # ─── AZNAPI MASODIK KOR (felhasznaloi keres, 2026-09-11) ──────────
        #
        # A lanc eleje meg a TEGNAPI magokkal keresett. A `score` viszont MA
        # talalt uj fajdalmakat, a `lookalike-seeds` MA csinalt beloluk
        # keresokifejezeseket -- azok kereses nelkul egy napot varnanak.
        #
        # Ez a harom lepes zarja be a kort MEG MA:
        #   kereses  -> az uj magok kifejezeseivel
        #   enrich   -> a most behozott cegek weboldala
        #   qualify  -> es mar `ready` is lehet beloluk
        #
        # ⚠️ MIERT KELL MASODIK `enrich` IS: az elso (8. lepes) akkor futott,
        # amikor ezek a cegek meg nem leteztek. Enelkul a mai talalatok
        # `new` allapotban allnanak masnapig -- pont az a feltorlodas, ami
        # ellen ez az egesz keszult.
        #
        # A POTLAS-t NEM ismeteljuk: ha ez a kereses elszall, a holnapi
        # `potlas-lookalike` (6. lepes) behozza a kifizetett adatot.
        Lepes("ingest-lookalike-2", ["ingest", "lookalike", "--max-results", "0"],
              "a MAI uj magok keresesei (FIZETOS)"),
        Lepes("enrich-2", ["enrich", "--limit", "0"],
              "a most behozott cegek weboldala (`new` -> `enriched`)"),
        Lepes("qualify-lookalike-2",
              ["qualify", "--engine", "ops_lookalike", "--limit", "0"],
              "a mai hasonlo cegek minositese"),
        Lepes("webshop", ["webshop-growth", "--limit", "50"],
              "8.3: dobozos webshop platform felismerese"),
        # A GUARDS A FEEDBACK ELE KELL. A guards IRJA a `bounces.csv`-t es a
        # `do-not-contact.csv`-t, a `feedback` pedig EZEKET olvassa -- forditva
        # a feedback a tegnapi allapotot latna.
        #
        # MIERT KERULT BE (2026-09-02): a guards eddig CSAK a `sender.py`
        # reszekent futott, tehat egy olyan napon, amikor nem kuldtel, a
        # valaszok / leiratkozasok / visszapattanasok feldolgozatlanul
        # maradtak. Eles eset: egy 08-31-en kikuldott level percekkel a kuldes
        # UTAN pattant vissza -- a guards akkor mar lefutott, es ket napig
        # senki nem vette eszre.
        #
        # NEM KOTELEZO: egy IMAP-kimaradas ne allitsa meg a lancot. A valodi
        # kapu ugyis a kuldesnel van -- a `sender.py` elso lepese megint a
        # guards, es ott a hiba MAR megallitja a kuldest (CLAUDE.md
        # Invariansok #2). Itt a guards csak elorehozza a felismerest.
        Lepes("guards", ["guards"],
              "valaszok/leiratkozasok/bounce-ok a postafiokbol (NEM kuld)"),
        # ⚠️ A GUARDS UTAN KELL: az frissiti a `bounces.csv`-t, amibol a ramp
        # szamol. Elotte futva a tegnapi bounce-ok egy resze meg hianyozna,
        # es egy rossz napot "tisztanak" vennenk.
        #
        # MIERT VAN EGYALTALAN A LANCBAN (eles eset, 2026-09-10): a ramp
        # eddig CSAK akkor ertekelt, ha valaki lefuttatta az esti
        # `deliverability.py`-t. A felhasznalo harom egymast koveto napon
        # kuldott (09-07/08/09), a napi keret megis 15-on allt, mert az esti
        # futtatas elmaradt -- es a harom tiszta nap ELVESZETT, mert a ramp
        # nem tudott visszamenoleg ertekelni. Nema hiba: a rendszer mukodott,
        # csak a keret nem nott, es semmi nem jelezte.
        #
        # ⚠️ CSAK LEZART NAPOT ERTEKEL (tegnapig). A mai nap meg valtozhat:
        # a kuldesi ablak 17:00-ig tart, es a bounce-ok is kesobb erkeznek.
        # Ezert biztonsagos reggel futtatni, es ezert marad az ESTI
        # `deliverability.py` a napi RIPORT helye.
        Lepes("ramp", ["ramp"],
              "a napi keret ujraertekelese a lezart napokra (INGYENES)"),
        # ⚠️ AZ EXPORT ELE KELL, ES CSAK IDE.
        #
        # Az ops_pain lead ERTEKE maga az allashirdetes: azt allitjuk, hogy
        # epp most van naluk egy adminisztracios fajdalom. Ha a hirdetes mar
        # nem el, az allitas alapja tunt el -- vagy betoltottek a poziciot,
        # vagy visszavontak.
        #
        # Merve (2026-09-07, az elesites elott): a 23 exportra varo ops_pain
        # leadbol 13 hirdetese MAR NEM ELT. Vagyis a kampany elso napjan a
        # leadek tobbsege olyan hirdetesre hivatkozott volna, ami nem letezik.
        #
        # INGYENES (sajat HTTP-keres), es NEM `kotelezo`: ha a profession.hu
        # epp nem elerheto, az ne allitsa meg az egesz lancot -- a
        # `hirdetes_el()` ilyenkor "nem derult ki"-t ad, es a lead marad
        # `ready`. Egy halozati zavar nem bizonyitja, hogy a hirdetes megszunt.
        Lepes("check-ads", ["check-ads", "--limit", "100"],
              "elnek-e meg az ops_pain allashirdetesek (INGYENES)"),
        # A feedback KOTELEZO: enelkul az export ujra kikuldene annak, aki
        # tegnap nemet mondott. Az `export.run()` maga is kikenyszeriti, de
        # a lanc se kerulhesse meg.
        Lepes("feedback", ["feedback"],
              "a kuldo CSV-inek beolvasasa (KOTELEZO az export elott)",
              kotelezo=True),
        # ⚠️ AZ EXPORT ELE KELL. Az export a `lead_position` mezot a
        # `title_clean`-bol veszi, ha van -- ha ez a lepes utana futna, a mai
        # uj hirdetesek NYERS cimmel kerulnenek a leads.csv-be, es a level
        # mondat kozepen nagybetus, helynevet tartalmazo cimet hasznalna.
        #
        # Olcso: a CIMRE gyorsitotarazunk, nem a cegre, es ugyanaz a cim
        # tobb hirdetesben is elofordul. Merve az elso teljes futason
        # (2026-09-09): 72 hirdetes, 63 AI-hivas, 6 cache -- innentol napi
        # nehany uj cim.
        Lepes("pozicio-cimek", ["pozicio-cimek", "--limit", "100"],
              "a hirdetes-cimek levelbe illesztheto alakja (AI, olcso)"),
        Lepes("classify-replies", ["classify-replies", "--limit", "50"],
              "AI valasz-osztalyozas (a `feedback` altal behozott valaszokra)"),
    ]

    export_argv = ["export"]
    if limit:
        export_argv += ["--limit", str(limit)]
    out.append(Lepes("export", export_argv,
                     "DB -> leads.csv (a kuldo innen dolgozik)"))

    # ⚠️ A KIKAPCSOLT ENGINE LEPESEI ITT ESNEK KI, EGY HELYEN. A lista fent
    # TELJES marad: igy egy engine visszakapcsolasa egyetlen sor
    # (`enabled=True`), es a lepesek sorrendje sem csuszik el kozben.
    return [l for l in out if _bekapcsolt(_ENGINE_LEPESEK.get(l.nev, ""))]


def napi_lanc(dry: bool = False, limit: int = 0, skip_ingest: bool = False) -> int:
    """A napi lepesek egymas utan. Visszateres: 0 = rendben, 1 = volt hiba.

    MIERT SUBPROCESS ES NEM KOZVETLEN FUGGVENYHIVAS: minden lepes sajat
    folyamatban fut, tehat egy lepes osszeomlasa (memoria, elszallt kulso
    hivas) nem viszi magaval a lancot. A CLI mar minden lepesre ad
    belepesi pontot -- ugyanazt hivjuk, amit te is kezzel hivnal, tehat
    nincs ket kulon ut, ami szetcsuszhatna.
    """
    from . import alerts

    sorozat = lepesek(limit=limit, skip_ingest=skip_ingest)
    eredmeny = LancEredmeny()

    _ki(f"NAPI LANC -- {datetime.datetime.now().isoformat(timespec='seconds')}")
    _ki(f"{len(sorozat)} lepes\n")

    if dry:
        for i, lepes in enumerate(sorozat, 1):
            jel = "  [KOTELEZO]" if lepes.kotelezo else ""
            _ki(f"  {i}. {lepes.nev:<18} {lepes.magyarazat}{jel}")
            _ki(f"     ./leadgen.sh {' '.join(lepes.argv)}")
        _ki(f"\n  {len(sorozat) + 1}. alert            riasztasok ellenorzese (MINDIG fut)")
        _ki("\n(--dry: semmit nem futtattunk)")
        _ki("\nA KULDES SZANDEKOSAN NEM RESZE A LANCNAK:")
        _ki("  cd cold-email-starter && python3 sender.py --dry   # nezd at")
        _ki("  cd cold-email-starter && python3 sender.py --live  # EMBER inditja")
        return 0

    megallt = False
    for i, lepes in enumerate(sorozat, 1):
        if megallt:
            eredmeny.kihagyott.append(lepes.nev)
            continue

        _ki(f"\n{'=' * 68}\n[{i}/{len(sorozat)}] {lepes.nev} -- {lepes.magyarazat}\n{'=' * 68}")
        kod = _futtat(lepes.argv)
        _step_health_frissit(lepes.nev, kod == 0)

        if kod == 0:
            eredmeny.futott.append(lepes.nev)
            continue

        eredmeny.hibas.append((lepes.nev, kod))
        _ki(f"\n!! A(z) `{lepes.nev}` lepes hibara futott (exit {kod}).")
        if lepes.kotelezo:
            # Nem "csendben tovabb": a kesobbi lepesek helyessege fugg tole.
            _ki("   Ez KOTELEZO lepes -- a lanc hatralevo resze KIMARAD.")
            _ki("   (feedback nelkul exportalni annyi, mint ujra kikuldeni")
            _ki("    annak, aki tegnap nemet mondott)")
            megallt = True
        else:
            _ki("   A lanc tovabb megy: van meg feldolgozatlan ceg tegnaprol,")
            _ki("   es egy kulso szolgaltatas kimaradasa ne essen ki egy egesz napot.")

    # A RIASZTAS MINDIG FUT, akkor is, ha fent minden elszallt -- pont
    # olyankor a legfontosabb. A `skip_deliverability=True` azert kell, mert
    # a `deliverability.py` IMAP-ot nyit es a ramp-ertekelest is elvegzi:
    # az a kuldesi ablak zarasa utan, az esti futasban a helye, nem reggel.
    _ki(f"\n{'=' * 68}\n[riasztas] a nap allapotanak ellenorzese\n{'=' * 68}")
    try:
        alerts.run(skip_deliverability=True)
    except Exception as exc:  # noqa: BLE001
        _ki(f"A riasztas-ellenorzes hibara futott: {type(exc).__name__}: {exc}")
        eredmeny.hibas.append(("alert", 1))

    _osszefoglalo(eredmeny)
    return 1 if eredmeny.hibas else 0


def _step_health_frissit(nev: str, sikeres: bool) -> None:
    """Egy lepes egeszsegenek nyilvantartasa (2026-09-04).

    ELOZMENY: az `ingest` tobb egymast koveto napon elszallt (Apify-timeout,
    majd egy Supabase-kapcsolat megszakadasa), es ez csak a naplofajlban
    latszott -- amit senki nem olvas naponta. Ez a NEGYEDIK mod, ahogy a
    rendszer csendben elromolhat, a `leadgen/alerts.py` fejleceben leirt
    harom mellett: "a napi lanc egyik lepese ujra es ujra elszall".

    Egy sikertelen DB-iras itt SOSEM allithatja meg a lancot -- ez csak
    megfigyeles, nem vedelem. Ha a step_health tabla maga nem erheto el
    (pl. epp az a Supabase-kapcsolat szakadt meg, amit figyelnenk), a hiba
    csendben elnyelodik, es a lanc folytatodik.
    """
    try:
        from . import db
        with db.connect() as conn, conn.cursor() as cur:
            if sikeres:
                cur.execute(
                    """
                    insert into step_health (step, consecutive_failures, last_ok_at)
                         values (%s, 0, now())
                    on conflict (step) do update
                            set consecutive_failures = 0, last_ok_at = now(),
                                updated_at = now()
                    """,
                    (nev,))
            else:
                cur.execute(
                    """
                    insert into step_health (step, consecutive_failures, last_fail_at)
                         values (%s, 1, now())
                    on conflict (step) do update
                            set consecutive_failures = step_health.consecutive_failures + 1,
                                last_fail_at = now(), updated_at = now()
                    """,
                    (nev,))
    except Exception:  # noqa: BLE001
        pass


def _futtat(argv: list[str]) -> int:
    """Egy CLI-lepes sajat folyamatban, a venv Pythonjaval.

    A `-u` (unbuffered) NEM ELHAGYHATO. A Python fajlba iranyitva blokkosan
    pufferel, tehat egy launchd-bol futo lanc naploja PERCEKIG URES marad, es
    a mar lefutott lepesek kimenete csak a folyamat vegen jelenik meg. Elesben
    merve: 5 perc futas utan a naplo meg mindig csak az elso lepest mutatta.
    Egy beragadt lancnal pont ez a legrosszabb: nem latszik, HOL akadt el --
    ami az egesz naplozas celja lenne.

    A `PYTHONUNBUFFERED` a gyerekfolyamatoknak is szol; a sajat kimenetunket
    a `flush=True` viszi ki (lasd `_ki()`).
    """
    proc = subprocess.run(
        cli_parancs(argv), cwd=config.BASE, env=cli_kornyezet(),
    )
    return proc.returncode


def cli_parancs(argv: list[str]) -> list[str]:
    """A CLI egy lepesenek teljes parancssora, a venv Pythonjaval.

    KULON FUGGVENY, mert ket hivoja van: a napi lanc (`_futtat`) es a webes
    felulet job-kezeloje (`webui/api/jobs.py`, F6). Ha a ketto kulon epitene
    fel a parancsot, egy nap az egyik `-u` nelkul indulna -- es pont az elo
    naplo (a felulet egesz ertelme) allna le, csendben.
    """
    return [str(config.BASE / ".venv" / "bin" / "python"),
            "-u", "-m", "leadgen.cli", *argv]


def cli_kornyezet() -> dict[str, str]:
    """A gyerekfolyamat kornyezete. A `PYTHONUNBUFFERED` az EGESZ folyamatfara
    hat -- a lanc sajat fejlecere is, nem csak a lepesekere."""
    return dict(os.environ, PYTHONUNBUFFERED="1")


def _osszefoglalo(e: LancEredmeny) -> None:
    _ki(f"\n{'=' * 68}\nOSSZEFOGLALO\n{'=' * 68}")
    _ki(f"  lefutott : {len(e.futott)}  ({', '.join(e.futott) or '-'})")
    if e.hibas:
        _ki(f"  HIBAS    : {len(e.hibas)}  "
              + ", ".join(f"{nev} (exit {kod})" for nev, kod in e.hibas))
    if e.kihagyott:
        _ki(f"  kihagyva : {len(e.kihagyott)}  ({', '.join(e.kihagyott)})")
    _ki("\n  A mai kep:  ./leadgen.sh report --daily")
    _ki("  A kuldes (EMBER inditja):")
    _ki("    cd cold-email-starter && python3 sender.py --dry")


# ─── launchd ───────────────────────────────────────────────────────────────

def _plist_dict() -> dict:
    """A launchd bejegyzes tartalma.

    HAROM DOLOG, AMI ITT SZANDEKOS:

    1. `RunAtLoad` = False. A telepites pillanataban NE induljon el egy
       fizetos (Apify) futas -- azt te inditsd, amikor keszen allsz ra.

    2. A `PATH` KEZZEL VAN MEGADVA. A launchd nagyon szuk kornyezettel indit,
       amiben nincs benne a Homebrew (`/opt/homebrew/bin`). A lanc a rendszer
       `python3`-jat is hivja (a kuldo allapotahoz), tehat a `/usr/bin` is
       kell. E nelkul a futas "command not found"-dal halna el, es csak a
       logbol derulne ki -- napokkal kesobb.

    3. `StandardOutPath` / `StandardErrorPath`. A launchd kimenete kulonben
       elveszik. Ez a fajl az elso hely, ahova egy nem futo lanc eseten
       nezni kell.
    """
    return {
        "Label": LABEL,
        # ⚠️ A `caffeinate -i` NEM ELHAGYHATO.
        #
        # A gep akkumulatoron 1 perc tetlenseg utan elalszik (`pmset -g custom`:
        # `sleep 1`). Egy futo folyamat ezt NEM akadalyozza meg -- macOS-en
        # ehhez teljesitmeny-assertion kell, amit a `caffeinate` tart fenn.
        #
        # Enelkul a napi lanc DARABOKBAN fut. Merve (2026-09-06, pmset naplo):
        #
        #   07:40:01  Sleep      <- a gep elalszik, AMIKOR a lanc indul
        #   07:56:37  DarkWake   <- 16 perc mulva par masodpercre felebred
        #   07:56:39  Sleep      <- es azonnal vissza
        #   ... igy tovabb 10:08-ig
        #
        # A lanc ezert tartott 2,5 orat -- nem lassu volt, hanem felfuggesztve.
        # Es ezert szakadtak meg a halozati kapcsolatok: minden alvas eldobta
        # a nyitott Apify- es Supabase-kapcsolatokat. Ez okozta az `ingest`
        # nyolc napon at tarto bukasat (RemoteProtocolError, ReadTimeout,
        # "server closed the connection unexpectedly") -- harom kulonbozo
        # hibauzenet, EGY kozos ok.
        #
        # ⚠️ `-s` ES `-i` -- A KETTO MAST TILT, ES A `-s` A LENYEG.
        #
        #   -i : csak a TETLENSEGI alvast tiltja (PreventUserIdleSystemSleep)
        #   -s : magat a rendszer-alvast tiltja (PreventSystemSleep).
        #        A man szerint "valid only when system is running on AC power".
        #
        # MIERT NEM VOLT ELEG A `-i` (merve 2026-09-08 es 09-09, ket egymast
        # koveto napon): a Power Nap karbantarto ablaka fix ideig tart
        # (`SleepService: window begins with cap time=180 secs`), majd
        # `Sleep Service Back to Sleep` neven VISSZAKULDI aludni a gepet. Ez
        # nem tetlensegi alvas, tehat a `-i` nem elozi meg.
        #
        # 09-09-i meres, HALOZATON, 100%-on:
        #     07:25:00  Wake       <- a pmset utemezett, TELJES ebresztese
        #     07:26:15  DarkWake   <- 75 masodperc mulva mar visszaaludt
        #     07:42:42  DarkWake   <- a lanc vegul csak itt indult el
        #     07:58, 08:15        <- es kozben meg ketszer elaludt
        # A lanc igy 54 percig tartott, amibol ~34 perc alvas volt.
        #
        # ⚠️ AZ EBRESZTES TIPUSA NEM A PROBLEMA. A 07:25-os ebredes MAR MA IS
        # teljes `Wake` volt, nem DarkWake -- megsem segitett, mert semmi nem
        # TARTOTTA ebren a lanc inditasaig. Az ebresztest atallitani ezert
        # onmagaban nem old meg semmit; a `-s` assertion az, ami tart.
        #
        # A FEDEL LECSUKASA TOVABBRA IS ELALTATJA a gepet -- azt egyetlen
        # assertion sem elozi meg, es nem is akarjuk elvenni a felhasznalotol
        # az iranyitast.
        "ProgramArguments": [
            "/usr/bin/caffeinate", "-s", "-i",
            str(config.BASE / "leadgen.sh"), "daily",
        ],
        "WorkingDirectory": str(config.BASE),
        "StartCalendarInterval": {"Hour": INDULAS_ORA, "Minute": INDULAS_PERC},
        "RunAtLoad": False,
        "StandardOutPath": str(LOG_PATH),
        "StandardErrorPath": str(LOG_PATH),
        "EnvironmentVariables": {
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": str(Path.home()),
            # A NAPLO KULONBEN PERCEKIG URES MARAD. A Python fajlba iranyitva
            # blokkosan pufferel, es a `leadgen.sh` a venv Pythont `-u` nelkul
            # inditja (helyesen: azt ember is futtatja terminalbol). Elesben
            # merve: 50 masodperc futas utan a launchd naploja meg mindig
            # teljesen ures volt. Egy beragadt lancnal pont az nem latszana,
            # HOL akadt el. Kornyezeti valtozokent az EGESZ folyamatfara hat,
            # tehat a lanc sajat fejlecere is, nem csak a lepesekere.
            "PYTHONUNBUFFERED": "1",
        },
    }


def telepit_adat() -> dict:
    """A tenyleges telepites (launchd plist iras + betoltes), dict-kent
    (webui F10 -- "Utemezes" telepites gomb). A `--dry` elonezet a
    `telepit()`-ben marad: az csak a CLI-nek szol, oldalhatas nelkul, tehat
    nincs ertelme az API-n keresztul elerhetove tenni.
    """
    plist = _plist_dict()
    PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Ha mar be van toltve, eloszor kivesszuk: a `load` egy mar betoltott
    # labelre hibat ad, es a regi (esetleg mas idopontu) bejegyzes maradna
    # eletben. Az `unload` hibajat elnyeljuk -- ha nem volt betoltve, az nem hiba.
    subprocess.run(["launchctl", "unload", str(PLIST_PATH)],
                   capture_output=True, text=True)
    PLIST_PATH.write_bytes(plistlib.dumps(plist))

    proc = subprocess.run(["launchctl", "load", str(PLIST_PATH)],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        return {"ok": False, "hiba": proc.stderr.strip()}
    return {"ok": True, "hiba": None}


def telepit(dry: bool = False) -> int:
    plist = _plist_dict()
    tartalom = plistlib.dumps(plist).decode("utf-8")

    if dry:
        print(f"Ide kerulne: {PLIST_PATH}\n")
        print(tartalom)
        print(f"Indulas: minden nap {INDULAS_ORA:02d}:{INDULAS_PERC:02d}")
        print("\n(--dry: nem telepitettunk)")
        return 0

    eredmeny = telepit_adat()
    if not eredmeny["ok"]:
        print(f"HIBA: a launchctl load nem sikerult:\n{eredmeny['hiba']}")
        return 1

    print(f"Telepitve: {PLIST_PATH}")
    print(f"A napi lanc minden nap {INDULAS_ORA:02d}:{INDULAS_PERC:02d}-kor indul.")
    print(f"A kimenete ide kerul: {LOG_PATH}")
    print("\nAMI NEM FUT MAGATOL (szandekosan):")
    print("  cd cold-email-starter && python3 sender.py --live   # a KULDES")
    print("  cd cold-email-starter && python3 deliverability.py  # az esti jelentes")
    print("\nEllenorzes:  ./leadgen.sh schedule status")
    print("Eltavolitas: ./leadgen.sh schedule uninstall")
    return 0


def eltavolit_adat() -> dict:
    """A tenyleges eltavolitas, dict-kent (webui F10 -- eltavolitas gomb)."""
    if not PLIST_PATH.exists():
        return {"ok": True, "volt_telepitve": False}
    subprocess.run(["launchctl", "unload", str(PLIST_PATH)],
                   capture_output=True, text=True)
    PLIST_PATH.unlink()
    return {"ok": True, "volt_telepitve": True}


def eltavolit() -> int:
    eredmeny = eltavolit_adat()
    if not eredmeny["volt_telepitve"]:
        print(f"Nincs telepitve (nincs ilyen fajl: {PLIST_PATH})")
        return 0
    print(f"Eltavolitva: {PLIST_PATH}")
    print("A napi lanc tovabbra is futtathato kezzel: ./leadgen.sh daily")
    return 0


# ─── A LANC ELO ALLAPOTA (lepesenkent) ─────────────────────────────────────
#
# MIERT A NAPLOBOL, ES NEM A `step_health` TABLABOL: a `step_health` azt
# tartja nyilvan, hogy egy lepes HANY NAPJA bukik egymas utan -- az a
# riasztashoz kell. Itt viszont az EPPEN FUTO nap erdekel: hol tart most a
# lanc, melyik lepes megy, melyik bukott el MA. Ez csak a naploban van meg.
#
# ⚠️ A LEPESLISTA A `lepesek()`-BOL JON, NEM A NAPLOBOL. Igy egy jovobeli uj
# lepes automatikusan megjelenik a feluleten is -- nem kell sehol felvenni.
# A naplo csak az ALLAPOTOT adja hozza. Ami a naploban szerepel, de a mai
# listaban mar nincs (atnevezett vagy torolt lepes), a lista vegere kerul,
# hogy egy regi futas se tunjon el.

_LANC_FEJLEC = re.compile(r"^NAPI LANC -- (\S+)")
_LEPES_FEJLEC = re.compile(r"^\[(\d+)/(\d+)\] (\S+) -- (.*)$")
_HIBA_SOR = re.compile(r"^!! A\(z\) `(\S+)` lepes hibara futott \(exit (-?\d+)\)")


def _lanc_fut_e() -> bool:
    """Fut-e eppen egy `daily` folyamat.

    ⚠️ NEM A NAPLO FRISSESSEGEBOL kovetkeztetunk. Egy lassu lepes
    (`resolve-domains`, `score`) percekig nem ir semmit -- egy idoalapu
    heurisztika ilyenkor "megszakadt"-nak jelentene egy tokeletesen elo
    lancot.
    """
    try:
        proc = subprocess.run(["pgrep", "-f", "leadgen.cli daily"],
                              capture_output=True, text=True, timeout=5)
        return proc.returncode == 0 and bool(proc.stdout.strip())
    except Exception:  # noqa: BLE001
        return False


def _utolso_futas_sorai(sorok: list[str]) -> list[str]:
    """A naplo utolso lanc-futasanak sorai."""
    kezdet = None
    for i in range(len(sorok) - 1, -1, -1):
        if _LANC_FEJLEC.match(sorok[i]):
            kezdet = i
            break
    return sorok[kezdet:] if kezdet is not None else []


def lanc_allapot_adat(kimenet_sorok: int = 12) -> dict:
    """A legutobbi (vagy eppen futo) lanc allapota, LEPESENKENT.

    A felulet ebbol rajzolja az elo folyamatabrat. Ugyanaz a szetvalasztas,
    mint mindenhol: ez adja az adatot, a megjelenites mashol dol el.
    """
    fut = _lanc_fut_e()
    alap = {
        "fut": fut, "kezdet": None, "utoljara_irva": None, "eltelt_mp": None,
        "befejezodott": False, "megallt": False,
        "lepesek": [], "naplo_utvonal": str(LOG_PATH),
    }
    if not LOG_PATH.exists():
        alap["lepesek"] = _ures_lepeslista()
        return alap

    sorok = LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
    futas = _utolso_futas_sorai(sorok)
    if not futas:
        alap["lepesek"] = _ures_lepeslista()
        return alap

    fejlec = _LANC_FEJLEC.match(futas[0])
    alap["kezdet"] = fejlec.group(1) if fejlec else None
    alap["utoljara_irva"] = datetime.datetime.fromtimestamp(
        LOG_PATH.stat().st_mtime).isoformat(timespec="seconds")

    # ── a naplo feldolgozasa ──────────────────────────────────────────────
    naplobeli: dict[str, dict] = {}
    sorrend: list[str] = []
    aktualis: str | None = None
    befejezodott = False
    megallt = False

    for sor in futas:
        m = _LEPES_FEJLEC.match(sor)
        if m:
            aktualis = m.group(3)
            if aktualis not in naplobeli:
                sorrend.append(aktualis)
                naplobeli[aktualis] = {"allapot": "ok", "hiba": None,
                                       "kimenet": []}
            continue
        h = _HIBA_SOR.match(sor)
        if h:
            nev = h.group(1)
            if nev in naplobeli:
                naplobeli[nev]["allapot"] = "hibas"
                naplobeli[nev]["hiba"] = f"exit {h.group(2)}"
            continue
        if sor.startswith("OSSZEFOGLALO"):
            befejezodott = True
            aktualis = None
            continue
        if "a lanc hatralevo resze KIMARAD" in sor:
            megallt = True
        if aktualis and sor.strip() and not sor.startswith("="):
            naplobeli[aktualis]["kimenet"].append(sor.rstrip())

    # Az UTOLSO elkezdett lepes meg nem fejezodott be, ha nincs osszefoglalo.
    if not befejezodott and sorrend:
        utolso = sorrend[-1]
        if naplobeli[utolso]["allapot"] == "ok":
            naplobeli[utolso]["allapot"] = "fut" if fut else "megszakadt"

    alap["befejezodott"] = befejezodott
    alap["megallt"] = megallt

    if alap["kezdet"]:
        try:
            k = datetime.datetime.fromisoformat(alap["kezdet"])
            v = (datetime.datetime.now() if (fut or not befejezodott)
                 else datetime.datetime.fromtimestamp(LOG_PATH.stat().st_mtime))
            alap["eltelt_mp"] = max(0, int((v - k).total_seconds()))
        except ValueError:
            pass

    # ── a KANONIKUS lista, es ra a naplo allapota ─────────────────────────
    ki: list[dict] = []
    latott: set[str] = set()
    elozo_kesz = True
    for i, lepes in enumerate(lepesek(), 1):
        latott.add(lepes.nev)
        adat = naplobeli.get(lepes.nev)
        if adat is None:
            # Meg nem jart itt a lanc. Ha egy KOTELEZO lepes elbukott,
            # a hatralevo resz KIMARAD -- ezt kulon jeloljuk.
            allapot = "kimaradt" if megallt else ("var" if not befejezodott
                                                  else "nem_futott")
            adat = {"allapot": allapot, "hiba": None, "kimenet": []}
        ki.append({
            "sorszam": i, "nev": lepes.nev, "magyarazat": lepes.magyarazat,
            "parancs": "./leadgen.sh " + " ".join(lepes.argv),
            "kotelezo": lepes.kotelezo,
            "allapot": adat["allapot"], "hiba": adat["hiba"],
            "kimenet": adat["kimenet"][-kimenet_sorok:],
        })
        elozo_kesz = adat["allapot"] == "ok"

    # A naploban szerepel, de a mai listaban mar nincs (atnevezett lepes).
    for nev in sorrend:
        if nev in latott:
            continue
        adat = naplobeli[nev]
        ki.append({
            "sorszam": len(ki) + 1, "nev": nev,
            "magyarazat": "(mar nem resze a lancnak)", "parancs": "",
            "kotelezo": False, "allapot": adat["allapot"],
            "hiba": adat["hiba"], "kimenet": adat["kimenet"][-kimenet_sorok:],
        })

    alap["lepesek"] = ki
    return alap


def _ures_lepeslista() -> list[dict]:
    """Meg nem futott lanc: minden lepes "var" allapotban."""
    return [{"sorszam": i, "nev": l.nev, "magyarazat": l.magyarazat,
             "parancs": "./leadgen.sh " + " ".join(l.argv),
             "kotelezo": l.kotelezo, "allapot": "var", "hiba": None,
             "kimenet": []}
            for i, l in enumerate(lepesek(), 1)]


def allapot_adat() -> dict:
    """Fut-e az utemezes, es mit mond a legutobbi futas -- dict-kent (F1).

    Ugyanaz a szetvalasztas, mint a `report.py`-ban: az `/api/schedule/status`
    ezt hivja, az `allapot()` ezt irja ki -- egy igazsag, ket megjelenites.
    """
    if not PLIST_PATH.exists():
        return {"installed": False, "loaded": False, "launchctl_lines": [],
                "start_time": f"{INDULAS_ORA:02d}:{INDULAS_PERC:02d}",
                "log_path": str(LOG_PATH), "log_last_written": None,
                "log_last_lines": []}

    proc = subprocess.run(["launchctl", "list", LABEL],
                          capture_output=True, text=True)
    loaded = proc.returncode == 0
    launchctl_lines: list[str] = []
    if loaded:
        for sor in proc.stdout.splitlines():
            if '"LastExitStatus"' in sor or '"PID"' in sor:
                launchctl_lines.append(sor.strip().rstrip(";"))

    log_last_written = None
    log_last_lines: list[str] = []
    if LOG_PATH.exists():
        log_last_written = datetime.datetime.fromtimestamp(
            LOG_PATH.stat().st_mtime).isoformat(timespec="minutes")
        sorok = LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        log_last_lines = sorok[-5:]

    return {
        "installed": True, "loaded": loaded,
        "launchctl_lines": launchctl_lines,
        "start_time": f"{INDULAS_ORA:02d}:{INDULAS_PERC:02d}",
        "log_path": str(LOG_PATH),
        "log_last_written": log_last_written,
        "log_last_lines": log_last_lines,
    }


def allapot() -> int:
    """Be van-e toltve, es mit mond a legutobbi futas."""
    adat = allapot_adat()
    print(f"plist : {PLIST_PATH}")
    if not adat["installed"]:
        print("        NINCS TELEPITVE")
        print("\nTelepites: ./leadgen.sh schedule install")
        return 0

    if adat["loaded"]:
        print("        telepitve es BETOLTVE")
        # A launchctl kimenetebol a ket erdekes sor: az utolso kilepesi kod
        # es a PID (ha epp fut).
        for sor in adat["launchctl_lines"]:
            print(f"        {sor}")
    else:
        print("        a fajl megvan, de NINCS BETOLTVE")
        print("        Betoltes: ./leadgen.sh schedule install")

    print(f"\nindulas: minden nap {adat['start_time']}")
    print(f"naplo  : {adat['log_path']}")
    if adat["log_last_written"]:
        print(f"         utoljara irva: {adat['log_last_written']}")
        if adat["log_last_lines"]:
            print("\n  az utolso 5 sor:")
            for sor in adat["log_last_lines"]:
                print(f"    {sor}")
    else:
        print("         (meg nem futott)")
    return 0
