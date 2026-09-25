#!/usr/bin/env python3
"""A cegnev megszolitasba illesztheto alakja.

    "SZG Egyedi butorgyartas Gyor es kornyeke"  ->  "SZG"
    "Szabo Arnyekolastechnika Budapest"         ->  "Szabo Arnyekolastechnika"
    "Kertepites, Kerttervezes, ontozorendszer"  ->  (nincs nev -> semleges
                                                     megszolitas)

MIERT KELL: a nev SZO SZERINT a level ELSO SORABA kerul ("Tisztelt {nev}!").
A SERP-forras viszont a Google-talalat CIMEBOL veszi, mert az ingest
pillanataban nincs jobb -- es az gyakran kulcsszavakkal teletomott oldalcim.

MIERT NEM ELEG A DETERMINISZTIKUS UT (`enrich.cegnev_a_crawlbol`):
az a `<title>` ELVALASZTOIRA epul ("|", " - ", "·"), plusz a domain-egyezesre
es a jogi formara. Merve 2026-09-15-en, 542 kesz leaden: a rossz nevek
felebol pont az elvalaszto hianyzik, a varosnev pedig hol a nev resze
("Budapest Dental"), hol csak toldalek ("Ugyved Miskolc") -- ezt szabally
nem lehet szetvalasztani. A szoszam sem dont: a javitando "Szabo
Arnyekolastechnika Budapest" harom szo, a HELYES "Kontraszt Web es Video
Studio" ot.

⚠️ EZ ALLITAS A CIMZETTROL, ES AZONNAL LELEPLEZODIK. Ugyanaz a kockazat,
mint a pozicio-cimnel (`pozicio.py`), ezert ugyanaz a harom vedelem:

  1. a modell CSAK ROVIDITHET -- minden kimeneti szonak a bemenetbol kell
     jonnie (`_ervenyes`), kulonben a determinisztikus alak megy;
  2. ha a kimenet ures vagy csak szolgaltatas-szo, NINCS nev -- ilyenkor a
     megszolitas semleges lesz, nem talalunk ki semmit;
  3. a nyers nev megmarad (`companies.name_raw`), tehat egy javitott logika
     ujra nekifuthat az EREDETI szovegnek.

⚠️ A KOLTSEG: egy hivas cegenkent, a BULK modellel (~$0.0002). A `name_raw`
oszlop a gyorsitotar: amit egyszer megtisztitottunk, arra nem hivunk ujra.
"""
from __future__ import annotations

from . import config, db, enrich, labels, llm, normalize, pricing, prompts

# Ennel tobb szo mar nem cegnev, hanem oldalcim -- a modell tulirt.
MAX_SZO = 6

# A modell ezt adja vissza, ha a bemenetben nincs cegnev.
NINCS = "NINCS"

# Szavak, amik ONMAGUKBAN nem cegnevek. Ha a kimenet CSAK ezekbol all, akkor
# a modell egy szolgaltatas-leirast adott vissza nevnek.
#
# ⚠️ AZ `enrich._OLDALCIM_SZAVAK`-KAL EGYUTT hasznaljuk, nem helyette: az a
# navigacios szavakat ismeri ("Rolunk", "Kezdolap"), ez a SZAKMA-neveket.
_SZOLGALTATAS_SZAVAK = {
    "ugyved", "ugyvedi", "iroda", "fogorvos", "fogaszat", "fogaszati",
    "autoszerviz", "szerviz", "kertepites", "kerttervezes", "kertfenntartas",
    "koltoztetes", "fuvarozas", "klimaszereles", "klima", "butorasztalos",
    "asztalos", "butorgyartas", "takaritas", "takarito", "konyveles",
    "konyvelo", "autosiskola", "medence", "medenceepites", "redony",
    "arnyekolastechnika", "arnyekolo", "gyepszonyeg", "ontozorendszer",
    "nyomda", "catering", "varroda", "burkolo", "tetofedo", "komuves",
    "festo", "kazanszerviz", "kolcsonzo", "berles", "szolgaltatas",
    "szolgaltatasok", "vallalkozas", "cegunk", "honlapja", "weboldala",
}


def _szoszurt(szoveg: str) -> list[str]:
    return [sz for sz in normalize.strip_accents((szoveg or "").lower())
            .replace(",", " ").replace("[", " ").replace("]", " ").split() if sz]


def _csak_szolgaltatas(nev: str) -> bool:
    """A kimenet CSAK szakma- vagy oldalcim-szavakbol all-e.

    "Fogorvos" nem cegnev. "Pecsi Ablak" viszont igen -- ott az "ablak" mellett
    all egy tulajdonnev-szeru szo is.
    """
    szavak = [sz for sz in _szoszurt(nev) if len(sz) > 2]
    if not szavak:
        return True
    tiltott = _SZOLGALTATAS_SZAVAK | enrich._OLDALCIM_SZAVAK
    return all(sz in tiltott for sz in szavak)


def _puszta_domain(kapott: str, domain: str) -> bool:
    """A kimenet maga a domain-torzs, szohatar nelkul?"""
    torzs = normalize.strip_accents((domain or "").split(".")[0].lower())
    torzs = torzs.replace("-", "").replace("_", "")
    lapos = "".join(_szoszurt(kapott))
    return bool(torzs) and lapos == torzs and len(kapott.split()) <= 1


def _ervenyes(eredeti: str, kapott: str, domain: str = "") -> bool:
    """A kimenet ELLENORIZHETO tenybol szarmazik-e?

    ⚠️ TENY-ELLENORZES, NEM STILUS. A nev a level elso soraban all; egy
    kitalalt nev azonnal lelepleződik. A feltetel ugyanaz, mint a
    `pozicio._ervenyes`-ben: minden erdemi kimeneti szonak legyen kozos toove
    a bemenet valamelyik szavaval. A magyar toldalekok a szo VEGEN allnak,
    ezert az elso 5 karaktert hasonlitjuk.

    ⚠️ A DOMAIN IS ERVENYES FORRAS, ES EZ MERESBOL JON. Az `arsnatura.hu`
    nyers neve "Kertepites, Kerttervezes, ontozorendszer, kerti to,
    gyepszonyeg" -- vagyis a cimben NINCS nev. A modell "Ars Natura"-t
    valaszolt, amit az elso valtozat elvetett, pedig az a HELYES nev: a
    domainbol olvasta ki. A domain ugyanolyan ellenorizheto teny a cegrol,
    mint a cim, es a determinisztikus ut (`enrich._domainbol_nev`) is ebbol
    dolgozik -- csak szetvalasztani nem tudja a szavakat. Amit a modell
    hozzatesz, az a szohatar, nem az informacio.
    """
    if not kapott or len(kapott.split()) > MAX_SZO:
        return False

    def tovek(szoveg: str) -> set[str]:
        return {sz[:5] for sz in _szoszurt(szoveg) if len(sz) >= 4}

    # A domain torzse osszefuggo szokent ("arsnatura"), tehat RESZSZOKENT
    # keresunk benne -- a szohatart pont a modell teszi bele.
    torzs = normalize.strip_accents((domain or "").split(".")[0].lower())
    torzs = torzs.replace("-", "").replace("_", "")

    be = tovek(eredeti)
    for szo in _szoszurt(kapott):
        if len(szo) >= 4 and szo[:5] in be:
            continue
        if len(szo) < 4 and szo in set(_szoszurt(eredeti)):
            continue            # betuszo a bemenetbol: "SZG", "KN"
        if len(szo) >= 3 and torzs and szo in torzs:
            continue            # a domainbol olvasta ki
        return False
    return bool(_szoszurt(kapott))


def tisztit(nyers: str, domain: str = "", varos: str = "", *,
            verbose: bool = False,
            konyv: pricing.Konyveles | None = None) -> tuple[str, str]:
    """`(tiszta_nev, honnan)`. A `honnan`: 'ai' | 'szabaly' | 'nincs'.

    A `nincs` NEM hiba: azt jelenti, hogy a bemenetben nem volt cegnev. A
    megszolitas ilyenkor semleges lesz -- ez jobb, mint egy kitalalt nev.
    """
    nyers = " ".join((nyers or "").split()).strip()
    if not nyers:
        return "", "nincs"

    tartalek = enrich.cegnev_a_crawlbol("", nyers, domain)
    try:
        # ⚠️ A KERET NEM A VALASZ HOSSZAT MERI. A BULK modell gondolkodo
        # modell: a token-keretbe a BELSO gondolatmenet is beleszamit, es egy
        # hosszabb, kulcsszavas cimnel ("Kertepites, Kerttervezes,
        # ontozorendszer, kerti to, gyepszonyeg") a 100 token elfogyott,
        # mielott a valasz elkezdodott volna. A kimenet tovabbra is nehany szo.
        r = llm.bulk(prompts.CEGNEV_SYSTEM,
                     prompts.cegnev_user(nyers, domain, varos), max_tokens=400)
    except llm.LLMConfigError:
        raise
    except Exception as exc:  # noqa: BLE001
        if verbose:
            print(f"    HIBA ({type(exc).__name__}) -- marad a szabaly-alak")
        return tartalek, "szabaly"

    if konyv is not None:
        konyv.add_result(r)
    kapott = " ".join((r.text or "").split()).strip().strip('"').rstrip(".")

    if kapott.upper().startswith(NINCS):
        return "", "nincs"
    if not _ervenyes(nyers, kapott, domain):
        if verbose:
            print(f"    ⚠ elvetve: {kapott!r} (nem a bemenetbol jon)")
        return tartalek, "szabaly"
    if _csak_szolgaltatas(kapott):
        if verbose:
            print(f"    ⚠ elvetve: {kapott!r} (csak szolgaltatas-szo)")
        return "", "nincs"
    if _puszta_domain(kapott, domain):
        # ⚠️ A MODELL VISSZAADTA A DOMAINT, SZOHATAR NELKUL: "zoldsziget".
        # Ez nem nev, hanem egy webcim -- ekezet nelkul, kisbetuvel. A
        # "Tisztelt zoldsziget!" rosszabb, mint a semleges megszolitas.
        #
        # A SZETVALASZTOTT alak viszont ERTEK: az "Ars Natura" ugyanennek a
        # domainnek a szohatarait teszi helyre, es ugy mar valodi nev. Ezert
        # a szoszam dont, nem maga az egyezes.
        if verbose:
            print(f"    ⚠ elvetve: {kapott!r} (a puszta domain, nem nev)")
        return "", "nincs"
    return kapott, "ai"


# ⚠️ A JOGI FORMA A LEGEROSEBB JEL: ahol ott van, a nev szinte biztosan nev,
# es nem kell ra AI-hivast kolteni.
def erdemes_tisztitani(nev: str) -> bool:
    """Kell-e AI ehhez a nevhez. Bo szures: az ar egy hivas, a kar egy level."""
    nev = (nev or "").strip()
    if not nev:
        return False
    if enrich._van_jogi_forma(nev):
        return False
    if "�" in nev:
        return True                      # karakterkodolasi hiba
    if "," in nev or "[" in nev:
        return True                      # kulcsszo-lista
    if len(nev.split()) >= 3:
        return True                      # tobbszavas oldalcim gyanuja
    return _csak_szolgaltatas(nev)


# A cimke, ami azt jelenti: EBBOL A NEVBOL NEM LESZ MEGSZOLITAS.
CIMKE_NINCS_NEV = "nev_nem_hasznalhato"
CIMKE_NEV_UTKOZES = "cegnev_egyezes"


def _atvezet(company_id, regi: str, uj: str) -> bool:
    """A tisztitott nev atvezetese.

    ⚠️ A NEVET SOSEM NULLAZZUK -- KET OKBOL, ES MINDKETTO ELESBEN DERULT KI
    (2026-09-15):

      1. A `companies_has_key` megszoritas (001-es migracio) szerint kulcs
         nelkuli ceg nem letezhet: akinek nincs domainje es adoszama, annak a
         `name_key` az EGYETLEN azonositoja. A nullazas ott azonnal elszall --
         a futas kozepen, a mar feldolgozott cegeket ott hagyva.
      2. A nev a RIPORTBAN es az emberi atnezesben is kell. Ha kiuritjuk, a
         felhasznalo egy nevtelen sort lat, es nem tudja eldonteni, mi az.

    Helyette CIMKET kapnak: a DB tudja a legjobb ismert nevet, az EXPORT
    pedig ures `company` mezot ir a `leads.csv`-be -- igy a level semleges
    megszolitassal indul. Ketto kulon kerdes: mit TUDUNK a cegrol, es mit
    MONDUNK neki.
    """
    with db.connect() as conn, conn.cursor() as cur:
        if uj:
            uj_kulcs = normalize.normalize_company_name(uj)
            # A nev+varos csak domain nelkuli cegnel fallback kulcs. Egy
            # tisztitas azonban ket, korabban kulon felvitt rekordot ugyanoda
            # vihet. Ilyenkor NEM olvasztunk ossze automatikusan: lehet, hogy
            # a ket rekordhoz mar kulon forras, kontakt vagy kikuldes tartozik.
            # A jeloltet lezarjuk (name_raw gyorsitotar), es audit-cimket
            # kap; igy a napi lanc nem all meg es nem fizetunk ujra erte.
            cur.execute(
                """select masik.id
                     from companies sajat
                     join companies masik
                       on masik.id <> sajat.id
                      and masik.normalized_domain is null
                      and masik.name_key = %s
                      and masik.city = sajat.city
                    where sajat.id = %s
                    for update of masik""",
                (uj_kulcs, company_id),
            )
            utkozo = cur.fetchone()
            if utkozo:
                cur.execute(
                    "update companies set name_raw = coalesce(name_raw, company_name) "
                    " where id = %s",
                    (company_id,),
                )
                labels.set_label(cur, company_id, CIMKE_NEV_UTKOZES, {
                    "cel_company_id": str(utkozo["id"]),
                    "javasolt_nev": uj,
                    "nyers_nev": (regi or "")[:200],
                })
                return False
            cur.execute(
                """update companies
                      set name_raw = coalesce(name_raw, company_name),
                          company_name = %s, name_key = %s
                    where id = %s""",
                (uj, uj_kulcs, company_id))
            labels.clear_label(cur, company_id, CIMKE_NINCS_NEV)
            labels.clear_label(cur, company_id, CIMKE_NEV_UTKOZES)
        else:
            cur.execute(
                "update companies set name_raw = coalesce(name_raw, company_name) "
                " where id = %s", (company_id,))
            labels.set_label(cur, company_id, CIMKE_NINCS_NEV,
                             {"nyers": (regi or "")[:200]})
        return True


def feldolgoz(campaign: str = "", limit: int = 0, dry: bool = False,
              verbose: bool = True) -> dict:
    """A meg nem tisztitott cegnevek atalakitasa.

    ⚠️ A `name_raw` A GYORSITOTAR: ami ki van toltve, azt mar megnezte ez a
    lepes -- ujra nem fizetunk erte. A `--limit 0` MINDET jelenti.
    """
    stats = {"vizsgalt": 0, "ai": 0, "szabaly": 0, "nincs": 0,
             "valtozatlan": 0, "nev_utkozes": 0}
    szures = "and c.campaign = %(kampany)s" if campaign else ""
    korlat = "limit %(limit)s" if limit else ""
    rows = db.query(f"""
        select c.id, c.company_name, c.normalized_domain, c.city
          from companies c
         where c.name_raw is null
           and coalesce(c.company_name, '') <> ''
           and c.status not in ('sent', 'replied', 'done')
           {szures}
         order by c.status, c.signal_score desc nulls last
         {korlat}
    """, {"kampany": campaign, "limit": limit})

    jeloltek = [r for r in rows if erdemes_tisztitani(r["company_name"])]
    if verbose:
        print(f"{len(rows)} meg nem vizsgalt nev, ebbol {len(jeloltek)} "
              f"szorul tisztitasra (modell: {config.LLM_BULK_MODEL})"
              + ("   [SZARAZ -- nem irok]" if dry else ""))

    # ⚠️ A SZARAZ FUTAS NEM HIV MODELLT. A `--dry` igerete az egesz repoban
    # az, hogy NEM KOLT (lasd az `ingest --dry`-t) -- egy AI-lepesnel ez csak
    # ugy tarthato, ha a jelolteket listazza, de nem dolgozza fel oket.
    if dry:
        for r in jeloltek:
            stats["vizsgalt"] += 1
            if verbose:
                print(f"  tisztitana: {r['company_name'][:60]}")
        if verbose:
            print(f"\n  {len(jeloltek)} AI-hivas lenne, "
                  f"~${len(jeloltek) * 0.0002:.4f}. Ez NEM koltott.")
        return stats

    konyv = pricing.Konyveles()
    for r in jeloltek:
        stats["vizsgalt"] += 1
        uj, honnan = tisztit(r["company_name"], r["normalized_domain"] or "",
                             r["city"] or "", verbose=verbose, konyv=konyv)
        stats[honnan] = stats.get(honnan, 0) + 1
        if uj == r["company_name"]:
            stats["valtozatlan"] += 1
        if verbose:
            nyil = "->" if uj else "-> (semleges megszolitas)"
            print(f"  [{honnan:<7}] {r['company_name'][:40]:<42} {nyil} {uj}")
        if not _atvezet(r["id"], r["company_name"], uj):
            stats["nev_utkozes"] += 1

    # ⚠️ AMIT NEM KELLETT TISZTITANI, AZT IS MEGJELOLJUK -- kulonben minden
    # futas ujra vegignezne oket, es a "meg nem vizsgalt" szam sosem fogyna.
    if not dry:
        jo = [r["id"] for r in rows if r not in jeloltek]
        if jo:
            db.execute("update companies set name_raw = company_name "
                       " where id = any(%s)", (jo,))

    if verbose:
        print(f"\n  vizsgalt={stats['vizsgalt']}  AI={stats['ai']}  "
              f"szabaly={stats['szabaly']}  nev nelkul={stats['nincs']}  "
              f"nev-utkozes={stats['nev_utkozes']}")
        konyv.riport("TOKENEK ES KOLTSEG (ez a futas)")
    stats["usd"] = konyv.osszes_koltseg
    return stats
