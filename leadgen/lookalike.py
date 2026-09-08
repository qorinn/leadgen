#!/usr/bin/env python3
"""Lookalike magok: az ops_pain fajdalmaibol iparag + Google-keresesek.

MI EZ: az `ops_pain` engine minden cegnel azonosit egy mukodesi problemat az
allashirdetesbol, idezettel (`opportunity_angles.pain`). Ez a modul abbol
szarmaztatja, hogy MILYEN CEGEKET keressunk, akiknek valoszinuleg hasonlo a
bajuk. A keresest a `sources/serp.py` hajtja vegre.

⚠️ A MAG SZANDEKOSAN STABIL. Az AI kimenete nem determinisztikus: ugyanarra a
fajdalomra holnap mas kifejezes johetne ki. A `source_runs` dedup viszont a
KIFEJEZES SZOVEGERE kulcsol -- egy elmozdult kifejezes uj keresesnek latszana,
es ujra kifizetnenk gyakorlatilag ugyanazokat a cegeket. Ezert a mag egyszer
keletkezik, es utana valtozatlan; az ujraszamolas kimondott dontes
(`--ujraszamol`), nem mellekhatas.

⚠️ AMIT A MAG NEM AD: allitast egy konkret cegrol. A `problema` mezo az
IPARAGROL szol. A cimzett cegerol semmit nem tudunk -- lasd a `serp.py`
fejlecet.
"""
from __future__ import annotations

from . import config, db, llm, prompts

# Ennel bizonytalanabb iparag-besorolasbol nem keresunk. A rossz besorolas
# nem "kicsit rosszabb" talalatokat ad, hanem TELJESEN mas iparagot -- es
# arra koltenenk keresest, crawlt es AI-hivast.
MIN_BIZONYOSSAG = 0.6

# ⚠️ IPARAGAK, AMIKBOL SOHA NEM KERESUNK -- ES EZ NEM IZLES KERDESE.
#
# Eles eset (2026-09-08, az elso mag-keszites): a "Melon HR Technology Kft."
# fajdalmabol az AI a "HR szoftver fejleszto cegek" es a "toborzasi platform
# Magyarorszag" kereseseket szarmaztatta. Ezek a SAJAT VERSENYTARSAINKAT
# talalnak meg: szoftverfejleszto cegeket, akiknek sajat fejlesztoi
# kapacitasuk van.
#
# A kar ketszeres: (1) kifizetjuk a kereset, a crawlt es az AI-hivast olyan
# cegekre, akik biztosan nem lesznek ugyfelek; (2) a legrosszabb esetben
# hideg levelet kuldenenk egy versenytarsnak.
#
# Az engine `exclude_hard`-ja ezt a minositesnel elkapna -- de csak MIUTAN
# mar fizettunk. Itt, a mag szintjen ingyen all meg.
_TILTOTT_IPARAG = (
    "szoftver", "software", "webfejleszt", "alkalmazasfejleszt",
    "applikacio", "it szolgaltat", "informatikai szolgaltat",
    "rendszerintegrator", "digitalis ugynokseg", "marketing ugynokseg",
    "reklamugynokseg", "saas", "platform",
)


def _tiltott_iparag(iparag: str) -> str:
    """Ures sztring, ha az iparag rendben van; kulonben az indok."""
    from .normalize import strip_accents
    lapos = strip_accents(iparag.lower())
    for tiltott in _TILTOTT_IPARAG:
        if tiltott in lapos:
            return f"tiltott iparag ({tiltott}) -- versenytarsakat talalna"
    return ""


def _magok_kellenek(limit: int, ujraszamol: bool) -> list[dict]:
    """A fajdalmak, amikhez meg nincs mag (vagy ujra kell szamolni)."""
    szures = "" if ujraszamol else """
       and not exists (select 1 from lookalike_seeds s
                        where s.company_id = a.company_id and s.pain = a.pain)
    """
    return db.query(f"""
        select a.company_id, a.pain, a.quote,
               c.company_name, c.city, c.industry
          from opportunity_angles a
          join companies c on c.id = a.company_id
         where c.campaign = 'ops_pain' and a.pain is not null
           {szures}
         order by a.score desc nulls last
         limit %s
    """, (limit,))


def magok_keszitese(limit: int = 20, dry: bool = False, verbose: bool = True,
                    ujraszamol: bool = False) -> dict:
    """Iparag + keresokifejezesek szarmaztatasa a meglevo fajdalmakbol."""
    stats = {"vizsgalt": 0, "uj_mag": 0, "kihagyva": 0, "hiba": 0,
             "keresesek": 0}
    rows = _magok_kellenek(limit, ujraszamol)
    if not rows:
        if verbose:
            print("Nincs uj fajdalom, amibol magot lehetne csinalni.")
            print("  Uj hirdetesek: ./leadgen.sh ingest ops-pain")
            print("  Ujraszamolas : --ujraszamol (KIMONDOTT dontes)")
        return stats

    model = config.LLM_BULK_MODEL
    if verbose:
        print(f"{len(rows)} fajdalom feldolgozasa (modell: {model})"
              + ("   [SZARAZ -- nem irok]" if dry else ""))

    for r in rows:
        stats["vizsgalt"] += 1
        user = prompts.lookalike_seed_user(
            cegnev=r["company_name"] or "", telepules=r["city"] or "",
            kategoria=r["industry"] or "", pain=r["pain"] or "",
            idezet=str(r["quote"] or ""))
        try:
            data, _ = llm.json_call(model, prompts.LOOKALIKE_SEED_SYSTEM, user,
                                    max_tokens=1200)
        except llm.LLMConfigError:
            raise                       # kulcs hianyzik -> alljon meg
        except Exception as exc:        # noqa: BLE001
            stats["hiba"] += 1
            if verbose:
                print(f"  HIBA {str(r['company_name'])[:28]}: {str(exc)[:60]}")
            continue

        iparag = str(data.get("iparag") or "").strip()
        keresesek = [str(k).strip() for k in (data.get("keresesek") or [])
                     if str(k).strip()]
        try:
            bizonyossag = float(data.get("bizonyossag") or 0)
        except (TypeError, ValueError):
            bizonyossag = 0.0

        # HAROM KAPU, es mindharom KULON okbol van:
        indok = ""
        if not iparag or not keresesek:
            indok = "nincs iparag vagy kereses"
        elif bizonyossag < MIN_BIZONYOSSAG:
            # Rossz besorolas = teljesen mas iparag, nem "kicsit rosszabb".
            indok = f"bizonytalan besorolas ({bizonyossag:.2f})"
        elif _tiltott_iparag(iparag):
            indok = _tiltott_iparag(iparag)
        elif data.get("kkv") is False:
            # Nagyvallalat/allami szervezet fajdalmabol nagyvallalatokat
            # keresnenk -- nem ok a celkozonseg.
            indok = "nem KKV (a hasonlo cegek sem lennenek azok)"

        if indok:
            stats["kihagyva"] += 1
            if verbose:
                print(f"  ⃠ {str(r['company_name'])[:30]:<32} {indok}")
            if not dry:
                # ⚠️ AZ ELUTASITAS IS DONTES, ES NYOMOT KELL HAGYNIA.
                #
                # Merve (2026-09-08, az elso ket futas): az elso kor 8
                # fajdalmat utasitott el, a masodik UGYANAZT A 8-AT ujra
                # feldolgozta -- mert csak a sikeres magok mentodtek. Igy
                # minden napi lanc ujra kifizetne ugyanazokat az AI-hivasokat,
                # es a lepes egyre lassabb lenne (merve: 20 hivas > 2 perc).
                _elutasitas_rogzitese(r, iparag, bizonyossag, model, indok)
            continue

        if verbose:
            print(f"  ✅ {str(r['company_name'])[:30]:<32} {iparag[:38]}")
            for k in keresesek:
                print(f"       - {k}")
        if dry:
            stats["uj_mag"] += 1
            stats["keresesek"] += len(keresesek)
            continue

        db.execute("""
            insert into lookalike_seeds (company_id, pain, iparag, problema,
                                         keresesek, bizonyossag, model)
                 values (%s, %s, %s, %s, %s::jsonb, %s, %s)
            on conflict (company_id, pain) do update
                    set iparag = excluded.iparag,
                        problema = excluded.problema,
                        keresesek = excluded.keresesek,
                        bizonyossag = excluded.bizonyossag,
                        model = excluded.model,
                        updated_at = now()
        """, (r["company_id"], r["pain"], iparag,
              str(data.get("problema_altalanos") or ""),
              db.Json(keresesek), bizonyossag, model))
        stats["uj_mag"] += 1
        stats["keresesek"] += len(keresesek)

    if verbose:
        print(f"\n  vizsgalt={stats['vizsgalt']}  uj mag={stats['uj_mag']}  "
              f"kihagyva={stats['kihagyva']}  hiba={stats['hiba']}")
        if stats["uj_mag"] and not dry:
            print(f"  {stats['keresesek']} keresokifejezes all keszen:")
            print("    ./leadgen.sh ingest lookalike")
    return stats


def _elutasitas_rogzitese(r: dict, iparag: str, bizonyossag: float,
                          model: str, indok: str) -> None:
    """Ures, inaktiv mag az indokkal -- hogy ne dontsuk el megegyszer."""
    db.execute("""
        insert into lookalike_seeds (company_id, pain, iparag, keresesek,
                                     bizonyossag, model, aktiv, indok)
             values (%s, %s, %s, '[]'::jsonb, %s, %s, false, %s)
        on conflict (company_id, pain) do update
                set iparag = excluded.iparag,
                    bizonyossag = excluded.bizonyossag,
                    model = excluded.model,
                    aktiv = false,
                    indok = excluded.indok,
                    updated_at = now()
    """, (r["company_id"], r["pain"], iparag or None, bizonyossag, model, indok))


def keresesek(limit: int = 0) -> list[str]:
    """Az AKTIV magok osszes keresokifejezese, ismetlodes nelkul.

    A `serp.ingest` maga szuri ki, amit mar lefuttatott (`source_runs`), ezert
    itt nyugodtan visszaadhatjuk az egeszet -- a keret (`--max-results`) a
    koltsegfek.
    """
    rows = db.query("""
        select keresesek from lookalike_seeds
         where aktiv and jsonb_array_length(keresesek) > 0
         order by created_at
    """)
    ki: list[str] = []
    latott: set[str] = set()
    for r in rows:
        for k in r["keresesek"] or []:
            kulcs = str(k).strip()
            if kulcs and kulcs.lower() not in latott:
                latott.add(kulcs.lower())
                ki.append(kulcs)
    return ki[:limit] if limit else ki


def magok_riport() -> None:
    """Mi all keszen, es melyik fajdalombol."""
    rows = db.query("""
        select s.iparag, s.bizonyossag, s.keresesek, s.aktiv, s.pain,
               c.company_name
          from lookalike_seeds s
          left join companies c on c.id = s.company_id
         order by s.aktiv desc, s.created_at
    """)
    if not rows:
        print("Meg nincs egyetlen lookalike mag sem.")
        print("  Keszites: ./leadgen.sh lookalike seeds")
        return
    print(f"LOOKALIKE MAGOK ({len(rows)})\n")
    for r in rows:
        jel = "  " if r["aktiv"] else "⃠ "
        print(f"{jel}{str(r['iparag'])[:44]:<46} "
              f"(biztos={float(r['bizonyossag'] or 0):.2f})")
        print(f"    forras : {str(r['company_name'])[:36]} -- {str(r['pain'])[:44]}")
        for k in r["keresesek"] or []:
            print(f"    keres  : {k}")
        print()
