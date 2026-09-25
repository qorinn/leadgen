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

from . import config, db, engines, llm, pricing, prompts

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
    """Ures sztring, ha az iparag rendben van; kulonben az indok.

    Ket kulon okbol tilthatunk, es mindketto MERT esetbol szarmazik:

      1. VERSENYTARS (`_TILTOTT_IPARAG`) -- a "Melon HR Technology"
         fajdalmabol az AI a "HR szoftver fejleszto cegek" kereset adta,
         vagyis a sajat versenytarsainkat (2026-09-08).
      2. NEM CELCSOPORT (`engines.nem_celcsoport`) -- allami intezmeny vagy
         kulso eszkozt igenylo szakma. A magok kozott 2026-09-16-an ott allt
         a "fuvarozas es szallitmanyozas", az "autobuszos szemelyszallitas"
         es a "vagyonvedelmi tavfelugyelet" is; abbol 9 buszos es fuvarozo
         ceget kerestunk meg.

    ⚠️ A MAG SZINTJEN ALLUNK MEG, mert itt meg INGYEN all meg. Egy sorral
    lejjebb mar keresest, crawlt es AI-hivast fizetnenk.
    """
    from .normalize import strip_accents
    lapos = strip_accents(iparag.lower())
    for tiltott in _TILTOTT_IPARAG:
        if tiltott in lapos:
            return f"tiltott iparag ({tiltott}) -- versenytarsakat talalna"
    indok = engines.ops_iparag_nem_relevans(iparag)
    if indok:
        return f"nem celcsoport: {indok}"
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
    """Iparag + keresokifejezesek szarmaztatasa a meglevo fajdalmakbol.

    ⚠️ A MAG TULELI A FORRAS-CEG ALLAPOTAT, ES EZ SZANDEKOS. Az ops_pain ceg
    `hold`-ba kerul, amint a hirdetese lejar -- a belole szarmaztatott iparag
    es keresokifejezesek viszont ettol nem lesznek rosszabbak, es tovabbra is
    ezek termelik a lookalike leadeket. Merve (2026-09-11): a 13 hold-olt
    ops_pain cegbol 11 aktiv mag volt, kozuluk ketto mar 16, illetve 47
    lookalike leadet hozott.

    Ebbol egy uzemeltetesi szabaly kovetkezik: **`hold` allapotu ops_pain ceget
    nem szabad torolni.** A `hold` amugy is kizarja az exportbol -- a torles
    csak annyit tenne hozza, hogy a lookalike kampany elveszitene a motorjat.
    """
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
        # A forrasceg Profession-kategoriaja meg az AI-hivas elott
        # rendelkezesre all. Ha mar ebbol biztos, hogy nem konkret
        # szerviz/rendeles/kivitelezesi kisvallalati folyamat, nem fizetunk
        # iparag- es keresokifejezes-generalasert.
        korai_indok = engines.ops_pain_nem_relevans(
            r["company_name"] or "", r["industry"] or "")
        if korai_indok:
            stats["kihagyva"] += 1
            if verbose:
                print(f"  ⃠ {str(r['company_name'])[:30]:<32} {korai_indok}")
            if not dry:
                _elutasitas_rogzitese(r, "", 0.0, "deterministic-filter",
                                      korai_indok)
            continue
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


# A nyitomondat KOTOTT szerkezete. A `_ervenyes_mondat` ezt ellenorzi.
_MONDAT_ELEJE = "Több "
_MONDAT_KOZEPE = "láttam már"


def _ervenyes_mondat(mondat: str) -> bool:
    """A modell a KERT szerkezetet adta-e vissza?

    ⚠️ MIERT ELLENORIZZUK: ez a mondat SZO SZERINT a level elso bekezdese
    lesz. Ha a modell elteveszti a format (pl. "Onoknel gyakran..."), az
    ALLITAS lesz a cimzettrol -- pontosan az, amit ez a kampany nem tehet
    meg, mert semmit nem tud rola.
    """
    m = " ".join((mondat or "").split())
    if not m.startswith(_MONDAT_ELEJE) or _MONDAT_KOZEPE not in m:
        return False
    if len(m.split()) > 32:
        return False
    # A cimzettre mutato alakok tiltottak.
    lapos = m.lower()
    return not any(t in lapos for t in ("önöknél", "onoknel", "az ön ", "az on ",
                                        "az önök", "cégüknél", "ceguknel"))


def mondatok_frissitese(limit: int = 100, dry: bool = False,
                        verbose: bool = True, ujra: bool = False) -> dict:
    """CSAK a nyitomondatot (`problema`) generalja ujra, a MEGLEVO magokra.

    ⚠️ A KERESOKIFEJEZESEKHEZ NEM NYUL, ES EZ A LENYEG. A teljes
    ujraszamolas (`magok_keszitese --ujraszamol`) a `keresesek` mezot is
    ujrairna, azok pedig elmozdulnanak -- a `source_runs` dedup a KIFEJEZES
    SZOVEGERE kulcsol, tehat egy elmozdult kifejezes uj keresesnek latszana,
    es UJRA KIFIZETNENK gyakorlatilag ugyanazokat a cegeket.

    Ez a fuggveny ezert celzott: a mondat valtozik, a kereses marad.
    """
    stats = {"vizsgalt": 0, "frissitve": 0, "elvetve": 0, "hiba": 0}
    konyv = pricing.Konyveles()
    # ⚠️ AMI MAR AZ UJ FORMABAN VAN, AZT KIHAGYJUK. E nelkul minden futas
    # ujra kifizetne az OSSZES mag mondatat -- a `--ujra` kapcsolo teszi
    # kimondott dontesse, ha megis kell.
    szures = "" if ujra else f"""
       and coalesce(problema, '') not like '{_MONDAT_ELEJE}%%{_MONDAT_KOZEPE}%%'
    """
    rows = db.query(f"""
        select id, iparag, problema, pain from lookalike_seeds
         where aktiv and coalesce(iparag, '') <> ''
           {szures}
         order by created_at limit %s
    """, (limit,))
    if not rows:
        if verbose:
            print("  Nincs aktiv mag.")
        return stats

    model = config.LLM_BULK_MODEL
    if verbose:
        print(f"{len(rows)} mag nyitomondatanak frissitese (modell: {model})"
              + ("   [SZARAZ -- nem irok]" if dry else ""))

    for r in rows:
        stats["vizsgalt"] += 1
        # A regi, most mar nem engedelyezett magokra nyitomondatot sem
        # generalunk. Kulonben ugyan a Google-keresest megfogna a kapu, de
        # az azt megelozo napi AI-hivasra tovabbra is koltenenk.
        if _tiltott_iparag(str(r["iparag"] or "")):
            stats["elvetve"] += 1
            continue
        user = (f"Iparag: {r['iparag']}\n"
                f"Jellemzo problema: {r['problema'] or r['pain'] or ''}")
        try:
            # 1000, nem 300: a reasoning-modellek (gpt-5.6-*) a BELSO
            # gondolkodasra is a KIMENETI keretbol fogyasztanak. Merve
            # (2026-09-10): 300-zal 39-bol 5 valasz csonka lett. Ugyanaz a
            # csapda, amit a `score._personalization` mar dokumental. A
            # magasabb plafon nem kerul semmibe -- csak a TENYLEG hasznalt
            # token szamlazodik.
            res = llm.bulk(prompts.LOOKALIKE_MONDAT_SYSTEM, user, max_tokens=1000)
            konyv.add_result(res)
        except llm.LLMConfigError:
            raise
        except Exception as exc:  # noqa: BLE001
            stats["hiba"] += 1
            if verbose:
                print(f"  HIBA {str(r['iparag'])[:30]}: {str(exc)[:50]}")
            continue

        mondat = " ".join((res.text or "").split()).strip().strip('"')
        if not _ervenyes_mondat(mondat):
            stats["elvetve"] += 1
            if verbose:
                print(f"  ⚠ elvetve [{str(r['iparag'])[:26]}]: {mondat[:60]}")
            continue

        if verbose:
            print(f"  ✅ {str(r['iparag'])[:30]:<32} {mondat[:64]}")
        stats["frissitve"] += 1
        if not dry:
            db.execute("update lookalike_seeds set problema = %s, updated_at = now() "
                       " where id = %s", (mondat, r["id"]))

    if verbose:
        print(f"\n  vizsgalt={stats['vizsgalt']}  frissitve={stats['frissitve']}  "
              f"elvetve={stats['elvetve']}  hiba={stats['hiba']}")
        konyv.riport("TOKENEK ES KOLTSEG (ez a futas)")
    return stats


def keresesek(limit: int = 0) -> list[str]:
    """Az AKTIV magok osszes keresokifejezese, ismetlodes nelkul.

    A `serp.ingest` maga szuri ki, amit mar lefuttatott (`source_runs`), ezert
    itt nyugodtan visszaadhatjuk az egeszet -- a keret (`--max-results`) a
    koltsegfek.
    """
    rows = db.query("""
        select iparag, keresesek from lookalike_seeds
         where aktiv and jsonb_array_length(keresesek) > 0
         order by created_at
    """)
    ki: list[str] = []
    latott: set[str] = set()
    for r in rows:
        # A regi magok a szigoritas elott keletkeztek. Nem modositjuk vagy
        # toroljuk oket, de fizetos keresest csak a mostani engedelyezo
        # listan atmeno iparag indithat.
        if _tiltott_iparag(str(r["iparag"] or "")):
            continue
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
