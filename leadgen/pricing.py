#!/usr/bin/env python3
"""Modell-arak es koltsegszamitas.

MIERT SZAMOLUNK MI, ES NEM A SZOLGALTATO DASHBOARDJARA HAGYATKOZUNK
(felhasznaloi keres, 2026-08-22):

  1. A dashboard LASSAN FRISSUL -- egy teszt utan percekig/orakig nem latszik.
  2. OSSZEVONJA A MODELLEKET. Egy bake-off pont arrol szol, hogy ket modellt
     hasonlitunk ossze; ha a szamla egyben latszik, a merés ertelmetlen.

Ezert MINDEN hivas utan sajat tokenszamot es sajat koltseget vezetunk, es a
riportok modellenkent bontva mutatjak.

⚠️ EZ BECSLES, NEM SZAMLA. Az itteni arak kezzel karbantartott tablabol
jonnek. Ha egy modell arat valtoztat, vagy uj modellt hasznalsz, a szam
elcsuszik -- ezert van minden sornal a forras es a datum, es ezert irja ki a
riport, hogy "szamitott". A vegso igazsag mindig a szolgaltato szamlaja.

AMIT AZ ARAK NEM TARTALMAZNAK: a nagyon hosszu promptok felarat (az OpenAI
272K token felett 2x input / 1.5x output arat szamol), es a cache-iras
1.25x felarat. A mi promptjaink nagysagrendekkel rovidebbek, tehat ez a
gyakorlatban nem szamit -- de ha valaha hosszu dokumentumokat kuldenenk,
ezt a modult kell bovíteni.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# (input $/1M, output $/1M, cached input $/1M vagy None)
#
# FORRAS ES DATUM soronkent -- enelkul fel ev mulva senki nem tudna, honnan
# jott a szam, es hogy elavult-e.
ARAK: dict[str, tuple[float, float, float | None]] = {
    # developers.openai.com/api/docs/models/gpt-5.6-luna  (ellenorizve 2026-08-22)
    "gpt-5.6-luna": (0.20, 1.20, 0.02),
    # A Claude-arak a claude-api referenciabol (cache: 2026-06-24).
    "claude-haiku-4-5": (1.00, 5.00, None),
    "claude-sonnet-5": (3.00, 15.00, None),
    "claude-opus-5": (5.00, 25.00, None),
    # Terv-tablazatbol, NEM ellenorzott friss forrasbol -- ha ezeket
    # hasznalod, ellenorizd az arat.
    "gemini-2.5-flash-lite": (0.10, 0.40, None),
}

# Anthropicnal a cache-olvasas ~0.1x az input ar, ha nincs kulon megadva.
_CACHE_SZORZO = 0.1

# ─── Apify (nem LLM, de ugyanaz a szabaly: egy helyen alljon a szam) ───────
#
# MIERT ITT: ezeket a szamokat a `report`, a `maps.py`, a `profession.py` es a
# webes felulet KOLTSEG-MEGEROSITO parbeszede is kiirja. Negy helyen kezzel
# karbantartva elobb-utobb elcsusznanak egymastol, es a felulet mast igerne,
# mint amit a CLI ugyanarra a futasra mond (WEBUI-TERV.md F6:
# "ne talalj ki szamot").
#
# ⚠️ AZ APIFY ARAI SAVOSAK (FREE / BRONZE / ... / DIAMOND), es a fiok
# elofizetesetol fuggnek. Az itteni szamok a FREE savra ervenyesek -- ez a
# mai allapot. Ha valaha fizetos csomagra valtasz, ezek CSOKKENNEK, es akkor
# ezt a tablazatot frissiteni kell. Soha ne talalj ki erteket: ha egy actor
# nincs a tablaban, a `maps_talalat_usd` None-t ad, es a hivo azt irja ki,
# hogy az ar ismeretlen -- ugyanaz a szabaly, mint az LLM-modelleknel.
#
# A Google Maps talalat ara ACTORONKENT kulonbozik, nagysagrendekkel.
# MERVE 2026-09-06 (bake-off: ugyanaz a lekerdezes, Pecs, 20-as plafon):
#
#   compass/crawler-google-places    $0.006 / hely  (0.004 alapdij
#                                    + 2 x 0.001 a `withWebsite` es a
#                                    `skipClosedPlaces` szurore)
#   kaix/google-maps-places-scraper  $0.00008 / hely (nincs kulon szuro-dij)
#
# A compass szuro-felara azert szerepel kulon, mert a mert futas ezt
# igazolta: 20 hely szurokkel $0.1202, szurok nelkul $0.0802.
APIFY_MAPS_ARAK: dict[str, float] = {
    "compass/crawler-google-places": 0.006,
    "kaix/google-maps-places-scraper": 0.00008,
}

# A Profession.hu scraper es a domain-feloldas Google Search lepese. Ezek NEM
# a Maps arai -- kulon actorok, kulon dijszabas (ellenorizve 2026-08-22).
APIFY_TALALAT_USD = 0.005

# A SERP (Google kereses) actorok ara KERESESENKENT. Ugyanaz a minta, mint az
# `APIFY_MAPS_ARAK`-nal: az actor a `.env`-bol jon, tehat egy fix szam a
# becslesben CSENDBEN HAZUDNA.
#
# ⚠️ ELES PELDA (2026-09-14): a `serp.ingest --dry` bedrotozott $0.0005-tel
# szamolt (a scraperlink ara), kozben a `SERP_ACTOR` mar az Apify sajatjara
# volt allitva -- vagyis a becsles KILENCSZER kevesebbet mutatott a
# valosagnal. 136 keresesnel ez $0,07 helyett $0,61.
APIFY_SERP_ARAK: dict[str, float] = {
    "apify/google-search-scraper": 0.0045,
    "scraperlink/google-search-results-serp-scraper": 0.0005,
}


def serp_kereses_usd(actor: str) -> float | None:
    """Egy Google-kereses ara az adott actornal. None, ha ismeretlen actor."""
    return APIFY_SERP_ARAK.get(actor)


def maps_talalat_usd(actor: str) -> float | None:
    """Egy Google Maps talalat ara az adott actornal. None, ha ismeretlen.

    A None SZANDEKOS, ugyanaz az elv, mint a `cost_usd`-nal: ismeretlen
    actornal nem talalunk ki arat, hanem a hivo kiirja, hogy nem tudjuk.
    """
    return APIFY_MAPS_ARAK.get(actor)


def ismeretlen(model: str) -> bool:
    return model not in ARAK


def cost_usd(model: str, input_tokens: int, output_tokens: int,
             cached_tokens: int = 0) -> float | None:
    """Egy hivas becsult koltsege. None, ha a modell ara ismeretlen.

    A None SZANDEKOS: ha nem tudjuk az arat, NEM talalunk ki egy szamot.
    A riport ilyenkor kiirja a tokeneket es azt, hogy az ar ismeretlen --
    abbol a felhasznalo maga tud szamolni.
    """
    if ismeretlen(model):
        return None
    be, ki, cache = ARAK[model]
    cache_ar = cache if cache is not None else be * _CACHE_SZORZO
    # A cache-elt tokenek NEM szamitanak bele a teljes arba: azokat kulon,
    # olcsobban szamoljuk.
    friss_be = max(0, (input_tokens or 0) - (cached_tokens or 0))
    return (friss_be * be + (cached_tokens or 0) * cache_ar
            + (output_tokens or 0) * ki) / 1_000_000


@dataclass
class Konyveles:
    """Modellenkenti tokenszam es koltseg egy futason belul.

    A `hivasok` szamot is vezetjuk: abbol derul ki, ha egy retry vagy egy
    ujraprobalas tobbszor hivott, mint amennyit vartunk.
    """
    tetelek: dict[str, dict] = field(default_factory=dict)

    def add(self, model: str, input_tokens: int, output_tokens: int,
            cached_tokens: int = 0) -> None:
        t = self.tetelek.setdefault(model, {
            "hivasok": 0, "be": 0, "ki": 0, "cache": 0})
        t["hivasok"] += 1
        t["be"] += input_tokens or 0
        t["ki"] += output_tokens or 0
        t["cache"] += cached_tokens or 0

    def add_result(self, result) -> None:
        """Kenyelmi valtozat egy llm.LLMResult-hoz."""
        self.add(result.model, result.input_tokens,
                 result.output_tokens, result.cached_tokens)

    def koltseg(self, model: str) -> float | None:
        t = self.tetelek.get(model)
        if not t:
            return None
        return cost_usd(model, t["be"], t["ki"], t["cache"])

    @property
    def osszes_koltseg(self) -> float:
        """A ISMERT aru modellek osszege. Az ismeretlenek kimaradnak --
        ezert irja ki a riport oket kulon."""
        return sum(k for m in self.tetelek
                   if (k := self.koltseg(m)) is not None)

    @property
    def ismeretlen_arak(self) -> list[str]:
        return sorted(m for m in self.tetelek if ismeretlen(m))

    def riport(self, cim: str = "TOKENEK ES KOLTSEG") -> None:
        if not self.tetelek:
            return
        print(f"\n{cim}")
        print(f"  {'modell':<24} {'hívás':>6} {'be':>9} {'ki':>8} "
              f"{'cache':>7} {'$ (számított)':>15}")
        print("  " + "-" * 74)
        for model in sorted(self.tetelek):
            t = self.tetelek[model]
            k = self.koltseg(model)
            ar = f"${k:.6f}" if k is not None else "ISMERETLEN AR"
            print(f"  {model:<24} {t['hivasok']:>6} {t['be']:>9,} {t['ki']:>8,} "
                  f"{t['cache']:>7,} {ar:>15}")
        print("  " + "-" * 74)
        print(f"  {'OSSZESEN':<24} {'':<6} {'':<9} {'':<8} {'':<7} "
              f"${self.osszes_koltseg:.6f}".replace(",", " "))

        if self.ismeretlen_arak:
            print(f"\n  ⚠ Ismeretlen aru modell: {', '.join(self.ismeretlen_arak)}")
            print("    A tokenszam pontos, az ar nem szerepel a leadgen/pricing.py")
            print("    tablajaban -- szamold ki a szolgaltato arlistajabol.")

        print("\n  (Sajat szamitas, NEM a szolgaltato szamlaja. A dashboard")
        print("   lassan frissul es osszevonja a modelleket -- ezert szamolunk.)")
