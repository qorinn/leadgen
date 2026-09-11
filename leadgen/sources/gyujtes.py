#!/usr/bin/env python3
"""A FIZETOS gyujtes kozos vaza -- minden Apify-alapu leadforrasnak.

MIERT VAN EZ A MODUL

A Google Maps (`maps.py`) es a Profession.hu (`profession.py`) ingestje
hat lepesbol all, es ebbol OT szo szerint ugyanaz. A hatodik -- "a nyers
rekordbol ceg" -- forrasonkent kulonbozik, es kulonboznie is kell.

Amig ket masolat letezett, a javitasok csak az egyikbe kerultek be. Merve
(2026-09-08): a `maps.py` mar hordozta a fizetes-vedelmet, a `profession.py`
meg nem -- es aznap a `'diszpecser'` kereses 27 talalatat kifizettuk
($0.063), kettot mentettunk el belole, a `source_runs` sor pedig sosem
iródott ki, tehat masnap ujra megvettuk volna ugyanazt.

Innentol egy hely van. Egy uj leadforras a `Forras` dataclasst tolti ki es a
`futtat()`-ot hivja -- a hat vedelmet ingyen kapja meg.

A HAT LEPES

  1. A mar lefuttatott (kifejezes + telepules) parosok kiszurese
  2. Keret (`max_results`): felso hatar a TELJES futasra
  3. Az actor hivasa, es a futas feljegyzese a FIZETES pillanataban
  4. RAW-FIRST: a nyers rekordok kulon, commitolt tranzakcioban
  5. --> `Forras.feldolgoz` (az EGYETLEN forras-specifikus resz)
  6. `apify_runs.imported_at` + `source_runs`, a feldolgozassal AZONOS
     tranzakcioban

⚠️ HAROM SZABALY, AMI A LEPESEK SORRENDJEBEN VAN KODOLVA

  - A DB-kapcsolat NEM lehet nyitva az Apify-hivas alatt (3. es 4. lepes
    kozott zar). Lasd a `maps.py` 2026-09-06-i javitasat.
  - Az `elokeszit` (lassu, kulso munka: domain-feloldas) a TRANZAKCION KIVUL
    fut. Ha a tranzakcion belul futna, egy visszajatszas ujra kifizetne.
  - A 6. lepes konyvelese ugyanabban a tranzakcioban van, mint az 5. -- ha a
    feldolgozas elszall, a "mar lefutott" jelzes se maradjon ott.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from .. import db, storage
from ..engines import EngineDef
from . import apify


@dataclass
class NyersRekord:
    """Egy kifizetett, mar elmentett scraper-talalat -- ceghez kotes elott."""
    adat: dict[str, Any]
    source_id: Any
    uj_forras: bool
    # Amit tenylegesen elmentettunk (a nyers rekord + `_ingest_context`), es
    # a dedup-kulcs. A `feldolgoz` igy tud ujra menteni -- pl. a feloldas
    # modjaval kiegeszitve -- anelkul, hogy a kontextust ujra kellene epitenie.
    raw: dict[str, Any] = field(default_factory=dict)
    source_url: str = ""
    # Az `elokeszit` ide teheti a lassu kulso munka eredmenyet (pl. a
    # feloldott domaint), hogy a tranzakcion belul mar ne kelljen halozat.
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Lekerdezes:
    """Egy megvasarolando Apify-lekerdezes.

    A payload SZANDEKOSAN nincs itt: azt a `Forras.payload` allitja elo,
    a ciklusban, a MEG HATRALEVO kerettel. Ha elore keszulne, minden
    lekerdezes a teljes keretet kerne, es az utolso tullone rajta.
    """
    term: str
    location: str
    # Forras-specifikus kiegeszites, amit a `payload` hivas megkap
    # (a Mapsnel a `MapsSearch` blokk: sugár, szurok, max_per_search).
    extra: Any = None


@dataclass(frozen=True)
class Forras:
    """Egy Apify-alapu leadforras: mit hivunk, es hogyan olvassuk.

    `source_type`  -- a `sources.source_type` erteke. SZANDEKOSAN parameter
        es nem `engine.key`: a Maps az engine kulcsat irja be
        (`agency_partner`), a Profession egy fix `profession` erteket. A ket
        konvencio elter, es a DB-ben mar mindketto benne van -- egysegesiteni
        migraciot kivanna, nem refaktort.

    `rokon_actorok` -- amiket a dedup UGYANANNAK tekint. A kerdes az, hogy
        "kerestunk mar erre a kifejezesre ezen a telepulesen?", nem az, hogy
        "kereste-e mar EZ AZ ACTOR". Ha actorra szurnenk, egy actorvaltas
        utan minden korabbi lekerdezes ujra lefutna, es ujra kifizetnenk
        ugyanazokat a cegeket.

    `payload`    -- (lekerdezes, maradek_keret) -> dict. A ciklusban hivjuk,
        hogy az utolso lekerdezes se kerjen tobbet a maradek keretnel.

    `feldolgoz`  -- (cur, rekord, resz) -> None. CSAK DB-muveletet vegezzen:
        egy elveszett kapcsolatnal ujrajatsszuk. Halozati hivas ide nem valo.

    `elokeszit`  -- (rekordok) -> None, opcionalis. Itt fut minden lassu,
        kulso munka (domain-feloldas), a tranzakcion KIVUL.

    `kibont`     -- (dataset item-ek) -> rekordok, opcionalis. Nem minden
        actor ad egy-rekord-egy-item szerkezetet: a SERP actor peldaul
        oldalanként ad egy itemet, benne egy `results` tombbel, ES a vegen
        meg egy OSSZESITO itemet is, ami mindent megismetel. Kibontas nelkul
        minden talalat ketszer kerulne be.
    """
    source_type: str
    actor: str
    rokon_actorok: tuple[str, ...]
    id_mezok: tuple[str, ...]
    url_prefix: str
    payload: Callable[[Lekerdezes, int], dict[str, Any]]
    feldolgoz: Callable[[Any, NyersRekord, dict], None]
    elokeszit: Callable[[list[NyersRekord]], None] | None = None
    kibont: Callable[[list[dict[str, Any]]], list[dict[str, Any]]] | None = None
    # ⚠️ KOTEGELT MOD: minden lekerdezes EGY actor-futasban megy.
    #
    # Van actor, amelyik tobb keresest fogad egy hivasban (a `scraperlink`
    # SERP-actor soronkent egyet), es ilyenkor futasonkent EGY inditasi
    # koltseget fizetunk N helyett -- merve: futasonkent 6-18 masodperc
    # inditasi ido, tehat 88 kereses kulon futasban ~25 perc pluszt jelentene.
    #
    # A `szetoszt` bontja vissza a valaszt keresesenkent: enelkul nem lehetne
    # megmondani, melyik talalat melyik kereseshez tartozik -- es a
    # `source_runs` konyveles LEKERDEZES-szintu.
    kotegelt: bool = False
    payload_koteg: Callable[[Sequence["Lekerdezes"], int], dict[str, Any]] | None = None
    szetoszt: Callable[[list[dict[str, Any]]], dict[str, list[dict[str, Any]]]] | None = None


def mar_lefutott(engine_key: str, rokon_actorok: Sequence[str],
                 refresh_days: int, *, fizetett_is: bool = True) -> set[tuple[str, str]]:
    """Mely (kifejezes + telepules) parosokat NE futtassuk ujra.

    KET FORRASBOL all ossze, es mindketto kell:

      `source_runs`  -- a SIKERESEN feldolgozott lekerdezesek. A sor a
          feldolgozas vegen keletkezik, ugyanabban a tranzakcioban, mint a
          ceghez kapcsolas.
      `apify_runs`   -- amiert MAR FIZETTUNK, akkor is, ha a feldolgozas
          elszallt. Enelkul egy elszallt ingest masnap ujra megvenne
          ugyanazt a keresest.

    Merve (2026-09-07, az Apify-szamlan): 'online marketing ugynokseg' @
    Debrecen ot kulon napon kifizetve, Szeged es Pecs HAROMSZOR egy napon --
    mind nulla uj ceggel. Az adat nem veszett el, csak feldolgozatlan
    maradt; azt a `potlas` hozza be, ujra megvenni semmit nem oldana meg.
    """
    kesz = {
        (r["term"], r["location"])
        for r in db.query(
            """
            select term, location from source_runs
             where engine_key = %s and actor = any(%s)
               and (%s = 0 or run_at > now() - make_interval(days => %s))
            """,
            (engine_key, sorted(rokon_actorok), refresh_days, refresh_days))
    }
    if not fizetett_is:
        return kesz
    kesz |= {
        (r["term"], r["location"])
        for r in db.query(
            """
            select term, location from apify_runs
             where engine_key = %s
               and (%s = 0 or started_at > now() - make_interval(days => %s))
            """,
            (engine_key, refresh_days, refresh_days))
    }
    return kesz


def _egy_kereses(forras: Forras, engine: EngineDef, lek: Lekerdezes,
                 items: list[dict[str, Any]], stats: dict[str, int],
                 dataset_id: str | None) -> None:
    """Egy lekerdezes talalatainak feldolgozasa: raw-first -> elokeszit -> ceg.

    A per-lekerdezes es a kotegelt ut EZT hivja -- igy a fizetes-vedelmek
    (raw-first kulon tranzakcio, ujrajatszhato feldolgozas, `source_runs`
    konyveles) egy helyen vannak, es nem csuszhatnak szet.
    """
    # RAW-FIRST: sajat, commitolo tranzakcio. Egy kesobbi upsert-hiba nem
    # gorgetheti vissza a mar kifizetett talalatokat.
    def _mentes(cur: Any) -> list[NyersRekord]:
        ki: list[NyersRekord] = []
        for nyers in items:
            raw = dict(nyers)
            # Az ACTOR es az ENGINE is bekerul: enelkul a `potlas` nem tudna,
            # melyik mezoterkeppel kell olvasnia a nyers rekordot.
            raw["_ingest_context"] = {"term": lek.term, "location": lek.location,
                                      "engine": engine.key, "actor": forras.actor}
            source_url = storage.stable_source_url(
                nyers, forras.url_prefix, forras.id_mezok)
            source_id, uj = storage.save_source(
                cur, forras.source_type, source_url, raw,
                processing_status="discovered")
            ki.append(NyersRekord(adat=nyers, source_id=source_id, uj_forras=uj,
                                  raw=raw, source_url=source_url))
        return ki

    rekordok = db.tranzakcio(_mentes)

    # A LASSU KULSO MUNKA HELYE: tranzakcion kivul, hogy egy visszajatszas ne
    # fizesse ki megegyszer.
    if forras.elokeszit is not None:
        forras.elokeszit(rekordok)

    # Feldolgozas + konyveles, EGY tranzakcioban, ujrajatszhatoan.
    #
    # ⚠️ A SZAMLALOK A TRANZAKCION BELUL KELETKEZNEK, es csak siker utan
    # kerulnek at a `stats`-ba. Ha kozvetlenul a `stats`-ot noveltuk volna,
    # egy ujrajatszott tranzakcio MEGEGYSZER megszamolna ugyanazt a rekordot
    # -- es a riport csendben hazudna.
    def _feldolgozas(cur: Any) -> dict[str, int]:
        resz: dict[str, int] = {"talalat": 0}
        for rekord in rekordok:
            resz["talalat"] += 1
            forras.feldolgoz(cur, rekord, resz)

        if dataset_id:
            cur.execute(
                "update apify_runs set imported_at = now(), items = %s "
                " where dataset_id = %s and imported_at is null",
                (len(items), dataset_id))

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
            (engine.key, forras.actor, lek.term, lek.location,
             len(items), stats.get("uj_ceg", 0) + resz.get("uj_ceg", 0)))
        return resz

    resz = db.tranzakcio(_feldolgozas)
    for kulcs, ertek in resz.items():
        stats[kulcs] = stats.get(kulcs, 0) + ertek


def _apify_run_konyvelo(forras: Forras, engine: EngineDef,
                        lek: Lekerdezes | None, nyom: dict[str, str]):
    """A `run_indult` visszahivas: a FIZETES pillanataban jegyzi fel a futast.

    ⚠️ KOTEGELT MODBAN A `lek` NONE, ES EZ NEM RESZLETKERDES.
    A koteg SOK keresest tartalmaz; ha az elso kereses nevet irnank be, a
    `mar_lefutott` azt az EGY kifejezest "mar kifizetett"-kent zarna ki, a
    tobbi 87-et viszont nem -- vagyis pont az a kereses veszne el, ami
    elsokent allt a sorban.

    Merve (2026-09-11): az elso kotegelt probafutas utan 88 helyett 87
    kereses maradt varakozo allapotban, pedig EGYIK sem futott le
    sikeresen. A NULL `term` nem parosul egyetlen keresokifejezessel sem,
    tehat a koteg egyetlen kereset sem zarja ki.

    A `potlas` ettol mukodokepes marad: az a `dataset_id`-bol dolgozik, es a
    letoltott valaszt a `szetoszt` bontja vissza keresesenkent.
    """
    def _feljegyez(run_id: str, dataset_id: str) -> None:
        nyom["dataset_id"] = dataset_id
        db.execute(
            """
            insert into apify_runs (run_id, dataset_id, actor, engine_key,
                                    term, location)
                 values (%s, %s, %s, %s, %s, %s)
            on conflict (run_id) do nothing
            """,
            (run_id, dataset_id, forras.actor, engine.key,
             lek.term if lek else None, lek.location if lek else None))
    return _feljegyez


def futtat(forras: Forras, engine: EngineDef, lekerdezesek: Sequence[Lekerdezes],
           max_results: int, stats: dict[str, int], *,
           verbose: bool = True) -> dict[str, int]:
    """A hat lepes vegrehajtasa. A `lekerdezesek` MAR ki van szurve.

    A `stats`-ot a hivo adja, mert forrasonkent mas kulcsokat szamol (a Maps
    `kulcs_nelkul`-t, a Profession `domain_nelkul`-t). Ide csak a kozos
    kulcsok kerulnek: `lekerdezes`, `talalat`, `hatralevo`.
    """
    if forras.kotegelt:
        return _futtat_kotegelve(forras, engine, lekerdezesek, max_results,
                                 stats, verbose=verbose)

    # ⚠️ A NULLA KERET "NINCS FELSO HATAR"-T JELENT, NEM "NULLA TALALAT"-OT.
    korlatlan = not max_results
    maradek = max_results if max_results else 10 ** 9

    for i, lek in enumerate(lekerdezesek):
        if not korlatlan and maradek <= 0:
            stats["hatralevo"] = len(lekerdezesek) - i
            break

        futas_nyom: dict[str, str] = {}
        if verbose:
            hol = f" @ {lek.location}" if lek.location else ""
            print(f"\n  kereses: {lek.term!r}{hol}")

        # ⚠️ NINCS NYITOTT DB-KAPCSOLAT EZEN A SORON. Lasd a modul fejlecet.
        items = apify.run_actor(
            forras.actor, forras.payload(lek, maradek), verbose=verbose,
            run_indult=_apify_run_konyvelo(forras, engine, lek, futas_nyom))
        if forras.kibont is not None:
            items = forras.kibont(items)
        stats["lekerdezes"] += 1
        maradek -= len(items)

        _egy_kereses(forras, engine, lek, items, stats,
                     futas_nyom.get("dataset_id"))

    return stats


def _futtat_kotegelve(forras: Forras, engine: EngineDef,
                      lekerdezesek: Sequence[Lekerdezes], max_results: int,
                      stats: dict[str, int], *, verbose: bool = True) -> dict[str, int]:
    """MINDEN lekerdezes EGY actor-futasban.

    ⚠️ MIERT: van actor, amelyik tobb keresest fogad egy hivasban -- a
    `scraperlink` SERP-actor soronkent egyet ("Enter one full search query
    per line. Each line will be treated as a separate search.").

    Kulon futasokban minden kereses ujra megfizeti az INDITASI idot (merve:
    6-18 masodperc), tehat 88 kereses ~25 perc pluszt jelentene. Kotegelve
    egy futas.

    ⚠️ A KONYVELES LEKERDEZES-SZINTU MARAD: a `szetoszt` bontja vissza a
    valaszt keresesenkent, es minden kereses SAJAT `source_runs` sort kap.
    Enelkul egy megszakadt koteg utan nem lehetne tudni, mely keresesek
    futottak le tenylegesen.
    """
    if not lekerdezesek:
        return stats

    futas_nyom: dict[str, str] = {}
    if verbose:
        print(f"\n  {len(lekerdezesek)} kereses EGY futasban:")
        for lek in lekerdezesek[:5]:
            print(f"    - {lek.term}")
        if len(lekerdezesek) > 5:
            print(f"    ... es meg {len(lekerdezesek) - 5}")

    payload_fv = forras.payload_koteg or (
        lambda leks, keret: forras.payload(leks[0], keret))
    items = apify.run_actor(
        forras.actor, payload_fv(lekerdezesek, max_results), verbose=verbose,
        # `None`: a koteg sok keresest fed le -- lasd a fuggveny fejlecet.
        run_indult=_apify_run_konyvelo(forras, engine, None, futas_nyom))

    csoportok = (forras.szetoszt(items) if forras.szetoszt
                 else {lekerdezesek[0].term: items})
    dataset_id = futas_nyom.get("dataset_id")

    for lek in lekerdezesek:
        sajat = csoportok.get(lek.term)
        if sajat is None:
            # ⚠️ NEM KONYVELJUK LE. Ha egy kereses nem kapott valaszt, az NEM
            # "nulla talalat" -- a `source_runs` sor hianya miatt legkozelebb
            # ujra lefut. ("A nem tudom soha nem egyenlo a nincs-csel.")
            if verbose:
                print(f"    ⚠ {lek.term!r}: nem jott ra valasz -- ujra fut majd")
            continue
        stats["lekerdezes"] += 1
        _egy_kereses(forras, engine, lek, sajat, stats, dataset_id)
        # Az `imported_at` mar az elso kereses tranzakciojaban beallt.
        dataset_id = None

    return stats


# ═══════════════════════════════════════════════════════════════════════════
#  POTLAS -- a MAR KIFIZETETT, de fel nem dolgozott adat behozasa
# ═══════════════════════════════════════════════════════════════════════════
#
# KET HELYEN ragadhat be adat, es mindketto UTAN MAR FIZETTUNK:
#
#   1. AZ APIFY-NAL. Az `apify_runs` sor a futas INDULASAKOR keletkezik. Ami
#      ott `imported_at is null`, annak az adata meg a szolgaltatonal all --
#      a letoltese INGYENES, a futasert mar fizettunk.
#   2. A `sources` TABLABAN. A raw-first mentes kulon commitol, mint a ceghez
#      kapcsolas; ha a masodik elszall, a nyers sor `discovered` allapotban
#      marad.
#
# ⚠️ EZ A PARANCS NEM KOLT. Enelkul az "barmikor, kockazat nelkul
# ujrafuttathato" igeret hallgatolagosan penzt kezdene kolteni -- a napi
# lancban, ahol minden nap fut, ez eszrevetlen maradna.


def datasetek_behozasa(forras: Forras, engine: EngineDef,
                       dry: bool = False) -> dict[str, int]:
    """A POTLAS ELSO FAZISA: kifizetett, de le nem toltott datasetek.

    A SORREND KOTOTT: ez tolti fel a `sources` tablat, amibol a masodik fazis
    dolgozik. Forditva a most letoltott adat egy teljes napot varna.
    """
    stats = {"futas": 0, "uj_nyers": 0, "hibas": 0}
    rows = db.query(
        """
        select run_id, dataset_id, term, location, actor
          from apify_runs
         where imported_at is null and engine_key = %s and actor = any(%s)
         order by started_at
        """,
        (engine.key, sorted(forras.rokon_actorok)),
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

        def _mentes(cur: Any, _r: dict = r, _items: list = items) -> int:
            uj = 0
            for nyers in _items:
                raw = dict(nyers)
                raw["_ingest_context"] = {
                    "term": _r["term"], "location": _r["location"],
                    "engine": engine.key, "actor": _r["actor"],
                    "potolt_futasbol": _r["run_id"]}
                _, uj_forras = storage.save_source(
                    cur, forras.source_type,
                    storage.stable_source_url(nyers, forras.url_prefix,
                                              forras.id_mezok),
                    raw, processing_status="discovered")
                uj += int(uj_forras)
            # A futas innentol nem "behozando". A ceghez kapcsolast a MASODIK
            # fazis vegzi -- ugyanaz a kod, ami a felig kiirt ingesteket is
            # helyrehozza, tehat nem duplikaljuk ide.
            cur.execute(
                "update apify_runs set imported_at = now(), items = %s "
                " where run_id = %s", (len(_items), _r["run_id"]))
            return uj

        uj = db.tranzakcio(_mentes)
        stats["futas"] += 1
        stats["uj_nyers"] += uj
        print(f"    ✅ {cimke}: {len(items)} talalat, ebbol {uj} uj")

    if dry:
        print("\n  (--dry: semmit nem toltottunk le)")
    return stats


def potlas(forras: Forras, engine: EngineDef, dry: bool = False,
           cimke: Callable[[dict], str] | None = None) -> dict[str, int]:
    """A NYERSEN MEGVAN, DE CEGHEZ NEM KOTOTT talalatok feldolgozasa.

    A `discovered` allapot pontosan azt jelenti: "nyersen megvan, de meg nem
    dolgoztuk fel". Az `unmatched` mas -- az azt jelenti, hogy MEGNEZTUK, es
    nem volt stabil cegazonositoja; azt nem probaljuk ujra.
    """
    stats = {"talalat": 0, "uj_ceg": 0, "mar_ismert": 0,
             "kulcs_nelkul": 0, "hibas": 0}
    _cimke = cimke or (lambda nyers: str(nyers.get("title") or nyers.get("companyName") or "?"))

    letoltes = datasetek_behozasa(forras, engine, dry=dry)
    stats["letoltott_futas"] = letoltes["futas"]
    stats["letoltes_hibas"] = letoltes["hibas"]

    rows = db.query(
        """
        select id, raw_signal from sources
         where company_id is null
           and source_type = %s
           and processing_status = 'discovered'
         order by detected_at
        """,
        (forras.source_type,),
    )
    if not rows:
        print("  Nincs potolando talalat -- minden nyers rekord ceghez van kotve.")
        return stats

    print(f"  {len(rows)} nyers talalat var feldolgozasra (INGYENES, nincs Apify-hivas)")
    if dry:
        for r in rows[:20]:
            print(f"    - {_cimke(r['raw_signal'] or {})[:60]}")
        if len(rows) > 20:
            print(f"    ... es meg {len(rows) - 20}")
        print("\n  (--dry: semmit nem irtunk)")
        return stats

    rekordok = [
        NyersRekord(adat=r["raw_signal"] or {}, source_id=r["id"], uj_forras=False,
                    raw=r["raw_signal"] or {},
                    source_url=storage.stable_source_url(
                        r["raw_signal"] or {}, forras.url_prefix, forras.id_mezok))
        for r in rows
    ]
    if forras.elokeszit is not None:
        forras.elokeszit(rekordok)

    # ⚠️ REKORDONKENT SAJAT TRANZAKCIO. Ugyanaz a lecke, ami miatt ezek a sorok
    # egyaltalan beragadtak: egyetlen kozos tranzakcioban egy rossz rekord
    # (vagy egy megszakadt kapcsolat) MAGAVAL VINNE a tobbit is. Itt minden
    # sor kulon all vagy bukik.
    for rekord in rekordok:
        stats["talalat"] += 1
        nev = _cimke(rekord.adat)[:46]
        try:
            resz = db.tranzakcio(
                lambda cur, _r=rekord: _egy_rekord(forras, cur, _r))
        except Exception as exc:  # noqa: BLE001
            stats["hibas"] += 1
            print(f"    ✗ {nev:<46} {type(exc).__name__}: {exc}")
            continue
        for kulcs, ertek in resz.items():
            stats[kulcs] = stats.get(kulcs, 0) + ertek
        if resz.get("uj_ceg"):
            print(f"    ✅ {nev:<46} uj ceg")
        elif resz.get("kulcs_nelkul"):
            print(f"    ⚠ {nev:<46} nincs cegazonosito")
        else:
            print(f"    = {nev:<46} (mar ismert)")

    return stats


def _egy_rekord(forras: Forras, cur: Any, rekord: NyersRekord) -> dict[str, int]:
    resz: dict[str, int] = {}
    forras.feldolgoz(cur, rekord, resz)
    return resz
