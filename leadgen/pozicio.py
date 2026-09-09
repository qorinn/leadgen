#!/usr/bin/env python3
"""A hirdetes cimenek levelbe illesztheto alakja.

    "Szerviz Munkafelvevo"  ->  "szerviz munkafelvevő"

MIERT KELL: az `ops_pain` level SZO SZERINT hivatkozik a cimre --
"A profession.hu-n lattam a {cim} poziciora kiirt hirdetesuket." A
hirdetesek cimei viszont ugy vannak irva, ahogy egy allasportalon szoktak:
nagybetuvel, helynevvel, muszakkal, perjeles felsorolassal. Mondat kozepen
ez tulajdonnevnek latszik, es lerontja a level termeszetes hangvetelet.

MIERT AI, ES MIERT NEM SIMA SZABALY (merve 66 valodi cimen, 2026-09-09):
a determinisztikus kisbetusites a TULAJDONNEVEKET is elrontja ("Dutch
Speaking..." -> "dutch speaking...", "Ujpesten" -> "ujpesten"), a helyszin
es a muszak pedig csak akkor vaghato le szaballyal, ha kotojel valasztja el
-- a "Diszpecser diakmunka Ujpesten" eseten nem.

⚠️ EZ ALLITAS A CIMZETTROL. Ha a modell mas poziciot ad vissza, a level egy
nem letezo hirdetesre hivatkozik. Ezert minden kimenetet ELLENORZUNK
(`_ervenyes`), es bukas eseten a determinisztikus alakra esunk vissza --
az legfeljebb csunya, de sosem hamis.

⚠️ A KOLTSEG GYAKORLATILAG NULLA, mert a CIMRE gyorsitotarazunk, nem a
cegre: ugyanaz a cim tobb hirdetesben is elofordul ("Diszpecser" tizszer),
es egy mar atalakitott cimre nem hivunk ujra modellt.
"""
from __future__ import annotations

import re

from . import config, db, llm, normalize, pricing, prompts

# A `sources.raw_signal` mezoje, ahova az atalakitott cim kerul. Ugyanaz a
# minta, mint a `domain_resolution`-nel: sajat, szarmaztatott mezo a nyers
# payload mellett.
MEZO = "title_clean"

# Ennel tobb szo mar nem cim, hanem mondat -- a modell tulirt.
MAX_SZO = 5


def determinisztikus(cim: str) -> str:
    """AI nelkuli tartalek. Csunyabb, de SOSEM hamis."""
    c = normalize.pozicio_cim(cim)
    c = c.split("/")[0].strip()
    c = re.split(r"\s[-–—]\s", c)[0].strip()
    return c


def kisbetusit(cim: str) -> str:
    """A kezdo nagybetu javitasa -- AI-hivas NELKUL.

    A modell tobbnyire kisbetuvel kezd, de nem mindig: merve 66 valodi cimen
    (2026-09-09) 7 maradt nagybetus, es ebbol 5 HELYESEN ("BULK logisztikai
    koordinator", "IT Help Desk munkatars", "Norwegian Speaking...").

    A szabaly, ami mind a 7-et helyesen kezeli: akkor kisbetusitunk, ha a
    kimenet TOBBI resze mar csupa kisbetu, ES az elso szo nem betuszo. Ha
    barhol mashol nagybetu all, az tulajdonnev vagy angol cim -- ahhoz nem
    nyulunk.
    """
    if not cim or not cim[0].isupper():
        return cim
    elso, _, tobbi = cim.partition(" ")
    if elso.isupper():          # betuszo: IT, BULK, POS
        return cim
    if any(ch.isupper() for ch in tobbi):   # tulajdonnev vagy angol cim
        return cim
    return cim[0].lower() + cim[1:]


def _ervenyes(eredeti: str, kapott: str) -> bool:
    """A kimenet a BEMENETBOL szarmazik-e?

    ⚠️ EZ NEM STILUS-ELLENORZES, HANEM TENY-ELLENORZES. A cim allitaskent
    kerul a levelbe ("lattam a ... poziciora kiirt hirdetesuket"), tehat egy
    kitalalt pozicio hamis allitas lenne.

    A feltetel: a kimenet minden erdemi szavanak legyen kozos toove a
    bemenet valamelyik szavaval. Ragozas es kis/nagybetu nem szamit, ezert
    az elso 5 karaktert hasonlitjuk -- a magyar toldalekok a szo VEGEN
    allnak.
    """
    if not kapott or len(kapott.split()) > MAX_SZO:
        return False

    def tovek(szoveg: str) -> set[str]:
        szavak = normalize.strip_accents(szoveg.lower()).split()
        return {sz[:5] for sz in szavak if len(sz) >= 4}

    be, ki = tovek(eredeti), tovek(kapott)
    if not ki:
        return False
    # MINDEN erdemi kimeneti szo a bemenetbol jojjon.
    return ki <= be


def normalizal(cim: str, *, verbose: bool = False,
               konyv: pricing.Konyveles | None = None) -> tuple[str, str]:
    """`(atalakitott_cim, honnan)`. A `honnan`: 'ai' | 'cache' | 'szabaly'.

    A `konyv` a token-konyveles (CLAUDE.md: "Minden LLM-hivas tokenjeit MI
    szamoljuk" -- a szolgaltato dashboardja lassan frissul es osszevonja a
    modelleket).
    """
    nyers = (cim or "").strip()
    if not nyers:
        return "", "szabaly"

    # 1. GYORSITOTAR: ugyanezt a cimet mar atalakitottuk egy masik hirdetesnel.
    volt = db.query("""
        select distinct s.raw_signal->>%s as tiszta
          from sources s
         where s.source_type = 'profession'
           and s.raw_signal->>'title' = %s
           and coalesce(s.raw_signal->>%s, '') <> ''
         limit 1
    """, (MEZO, nyers, MEZO))
    if volt:
        return volt[0]["tiszta"], "cache"

    tartalek = determinisztikus(nyers)
    try:
        r = llm.bulk(prompts.POZICIO_CIM_SYSTEM,
                     prompts.pozicio_cim_user(nyers), max_tokens=200)
    except llm.LLMConfigError:
        raise
    except Exception as exc:  # noqa: BLE001
        if verbose:
            print(f"    HIBA ({type(exc).__name__}) -- marad a szabaly-alak")
        return tartalek, "szabaly"

    if konyv is not None:
        konyv.add_result(r)
    kapott = " ".join((r.text or "").split()).strip().strip('"').rstrip(".")
    if not _ervenyes(nyers, kapott):
        if verbose:
            print(f"    ⚠ elvetve: {kapott!r} (nem a bemenetbol jon)")
        return kisbetusit(tartalek), "szabaly"
    return kisbetusit(kapott), "ai"


def feldolgoz(limit: int = 100, dry: bool = False, verbose: bool = True) -> dict:
    """Minden profession-forras cimenek atalakitasa, amelyiknek meg nincs."""
    stats = {"vizsgalt": 0, "ai": 0, "cache": 0, "szabaly": 0}
    konyv = pricing.Konyveles()
    rows = db.query("""
        select s.id, s.raw_signal->>'title' as cim
          from sources s
         where s.source_type = 'profession'
           and coalesce(s.raw_signal->>'title', '') <> ''
           and coalesce(s.raw_signal->>%s, '') = ''
         order by s.detected_at desc
         limit %s
    """, (MEZO, limit))

    if not rows:
        if verbose:
            print("  Minden hirdetes-cim at van alakitva.")
        return stats

    if verbose:
        print(f"{len(rows)} hirdetes-cim atalakitasa (modell: {config.LLM_BULK_MODEL})"
              + ("   [SZARAZ -- nem irok]" if dry else ""))

    for r in rows:
        stats["vizsgalt"] += 1
        uj, honnan = normalizal(r["cim"], verbose=verbose, konyv=konyv)
        stats[honnan] += 1
        if verbose:
            print(f"  [{honnan:<7}] {r['cim'][:44]:<46} -> {uj[:40]}")
        if dry or not uj:
            continue
        db.execute(
            "update sources set raw_signal = jsonb_set(raw_signal, %s, to_jsonb(%s::text)) "
            " where id = %s", ([MEZO], uj, r["id"]))

    if verbose:
        print(f"\n  vizsgalt={stats['vizsgalt']}  AI-hivas={stats['ai']}  "
              f"cache={stats['cache']}  szabaly={stats['szabaly']}")
        konyv.riport("TOKENEK ES KOLTSEG (ez a futas)")
    stats["usd"] = konyv.osszes_koltseg
    return stats
