#!/usr/bin/env python3
"""Lead engine-ek: MIT keresunk, es mi alapjan dontjuk el, hogy jo-e.

═══ EZ A FAJL AZ, AMIT UJ IPARAGHOZ SZERKESZTENI KELL ═══════════════════════

A tervezes vezerelve: az iparag ADAT, nem KOD. Egy uj vertikum felvetele =
egy uj EngineDef blokk itt, plusz a hozza tartozo email-sablonok a
templates.py-ban. A scrapeles, az enrichment, a minosites, az export es a
feedback logikaja VALTOZATLAN marad -- azok forrastol es iparagtol fuggetlenek.

Ami engine-enkent kulonbozik:
  - milyen kifejezesekre keresunk (Google Maps)
  - milyen kulcsszo kell a weboldalon ahhoz, hogy jo lead legyen
  - milyen kulcsszo ZARJA KI (es a kizaras versenytarsat jelent-e)
  - milyen kampany (= melyik sablonkeszlet) rendereli a levelet
  - hogyan all elo a szemelyre szabott mondat

Ami NEM kulonbozik: minden mas.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .normalize import strip_accents


def fold(text: str) -> str:
    """Kisbetusites + ekezet-eltavolitas. Minden kulcsszo-illesztes ezen fut.

    A magyar weboldalak ekezetesek, a kulcsszolistak viszont ASCII-ban
    olvashatobbak es kevesbe elgepelhetok. (Ugyanaz a hiba, amit a kuldo
    guards.py-jaban is javitani kellett.)
    """
    return strip_accents((text or "").lower())


# ─── Minosites ─────────────────────────────────────────────────────────────

@dataclass
class QualifyResult:
    ok: bool
    reason: str                       # miert nem, ha nem
    hits: list[str] = field(default_factory=list)        # mely kulcsszavak talaltak
    blockers: list[str] = field(default_factory=list)    # mely kizaro szavak talaltak
    is_competitor: bool = False       # ha igen -> suppression, reason='competitor'
    needs_review: bool = False        # gyenge jel -> ember dontson, ne dobjuk el


@dataclass(frozen=True)
class Qualifier:
    """Kulcsszo-alapu minosites. SZANDEKOSAN NEM AI.

    A terv "Ami NEM igenyel AI-t" fejezete ezt kifejezetten kimondja: az
    ugynokseg-kvalifikacio kulcsszoegyezes. Determinisztikus, ingyenes es
    hibatlan -- ha AI-t hivnank ra, penzt fizetnenk azert, hogy a megbizhato
    lepesunkbe hibalehetoseget epitsunk.
    """
    require_any: tuple[str, ...]
    # ERROS kizaro jel: egyertelmuen sajat fejlesztesi kapacitasra utal.
    # Ezek azonnal versenytars-suppressionbe visznek.
    exclude_hard: tuple[str, ...] = ()
    # GYENGE kizaro jel: gyakran elofordul ugyfel-referenciaban, blogcikkben,
    # vagy kiszervezett szolgaltataskent. Ezek NEM zarnak ki automatikusan,
    # hanem emberi atnezesre allitjak a ceget (`review` statusz).
    exclude_soft: tuple[str, ...] = ()
    exclude_means_competitor: bool = True
    min_hits: int = 1

    def check(self, text: str, strong_context: str = "") -> QualifyResult:
        """`strong_context`: a weboldal cime, meta leirasa es a menu szovege.

        MIERT KULON: egy gyenge kulcsszo (pl. "weboldal keszites") teljesen mast
        jelent aszerint, hogy HOL all. Ha egy ugyfel-velemenyben, az nem az o
        szolgaltatasuk. Ha viszont a CIMBEN vagy a MENUBEN, akkor gyakorlatilag
        biztosan az -- oda a ceg a sajat ajanlatat irja.
        Valos pelda: "aMarketingese Marketing Ugynokseg I PPC hirdeteskezeles,
        Keresomarketing, SEO, weboldal keszites" -- ez a <title>, tehat sajat
        szolgaltatas, nem kell emberi dontes.
        """
        folded = fold(text)
        eros = fold(strong_context)
        hits = [k for k in self.require_any if fold(k) in folded]
        hard = [k for k in self.exclude_hard if fold(k) in folded]
        soft = [k for k in self.exclude_soft if fold(k) in folded]

        # A cimben/menuben allo gyenge jel EROS jelle lep elo.
        cimben = [k for k in soft if fold(k) in eros]
        if cimben:
            hard = hard + cimben
            soft = [k for k in soft if k not in cimben]

        if hard:
            return QualifyResult(
                ok=False,
                reason="sajat fejlesztesi szolgaltatas (stack vagy cim/menu talalat)",
                hits=hits, blockers=hard,
                is_competitor=self.exclude_means_competitor,
            )
        if soft and len(hits) >= self.min_hits:
            return QualifyResult(
                ok=False,
                reason="gyenge kizaro jel -- emberi dontes kell",
                hits=hits, blockers=soft,
                needs_review=True,
            )
        if soft:
            return QualifyResult(
                ok=False, reason="kizaro kulcsszo, es nincs eleg marketing-jel",
                hits=hits, blockers=soft,
                is_competitor=self.exclude_means_competitor,
            )
        if len(hits) < self.min_hits:
            return QualifyResult(
                ok=False,
                reason=f"nincs meg a szukseges {self.min_hits} kulcsszo",
                hits=hits,
            )
        return QualifyResult(ok=True, reason="", hits=hits)


# ─── Forras-definicio ──────────────────────────────────────────────────────

@dataclass(frozen=True)
class MapsSearch:
    """Egy Google Maps lekerdezes. Tobb is tartozhat egy engine-hez.

    MIERT TELEPULESENKENT ES NEM ORSZAGOSAN (merve 2026-08-21):
    a `countryCode: hu` orszagos kereses NEM az orszag legjobb cegeit adja
    vissza, hanem az orszag FOLDRAJZI KOZEPPONTJA koruli talalatokat. Egy
    25 elemu teszt eredmenye: 10 Kecskemet, 2 Dunaujvaros, 1 Budapest, es
    olyan falvak, mint Ballószög, Orgovány, Tiszakécske. Vagyis pont a
    celcsoporton kivuli mikrovallalkozasok.

    Telepulesenkent haladva viszont te dontod el a SORRENDET: eloszor
    Budapest, ahol a 3-30 fos ugynoksegek tobbsege van, es csak utana a
    kisebb varosok. Ez dragabb lekerdezesenkent, de olcsobb HASZNALHATO
    LEADENKENT -- es a folytatolagos ingest miatt egyik lekerdezes sem fut le
    ketszer.
    """
    terms: tuple[str, ...]
    locations: tuple[str, ...]
    max_per_search: int = 50
    # Mekkora korben keressen a telepules kozeppontja korul.
    #
    # CSAK AZOKNAK AZ ACTOROKNAK SZAMIT, amik sugar szerint keresnek (ma: a
    # `kaix`). A `compass` nem hasznalja -- az a `locationQuery` szoveget adja
    # at a Google-nek, es a hatart a Google huzza meg.
    #
    # MIERT 10 KM (merve 2026-09-06): a kaix alapertelmezese 50 km, es azzal
    # a pecsi kereses Kaposvart, Dombovart, Komlot es egy horvat ugynokseget
    # is behozott -- 20 talalatbol csak 13 volt pecsi. 8 km-rel 19/20 lett.
    # Budapesten a sugar alig szamit (8/15/25 km mind 48/50 budapestit adott),
    # tehat a szuk ertek ott sem veszit semmit. A 10 km a ket meres kozotti
    # biztonsagos kozep: a magyar megyeszekhelyek belterulete belefer.
    #
    # MIERT NEM MINDEGY: a telepulesenkenti haladas az egesz ingest
    # konyvelesenek az alapja (`source_runs` term+location parosok). Ha egy
    # lekerdezes atszivarog a szomszed varosba, azok a cegek ugy kerulnek be,
    # mintha ehhez a telepuleshez tartoznanak -- es a sajat varosuk
    # lekerdezese kesobb "mar lefutottnak" fogja hinni magat.
    radius_km: int = 10
    # Csak olyan cegek, akiknek VAN weboldala. Akinek nincs, azt nem tudjuk
    # sem enrichmentelni, sem minositeni -- tehat kifizetnenk egy hasznalhatatlan
    # talalatot. Ugynoksegeknel ez csak ~2% (szinte mindnek van oldala), de
    # pl. kivitelezoknel vagy szervizeknel sokkal tobb.
    #
    # ⚠️ EZ KOLTSEG-KAPCSOLO, NEM ADATMINOSEGI SZABALY -- es csak azoknal az
    # actoroknal hat, amelyek a FORRASNAL tudnak szurni (ma: a `compass`).
    # A `kaix` nem ismer ilyen szurot, es a weboldal nelkuli helyek ott is
    # bekerulnek. Ez NEM baj: a `pipeline` az ilyen ceget `status='error'` +
    # `domain_missing` cimkevel felteszi a polcra, nem dobja el (a megorzo
    # leadmodell szerint) -- es a kaixnal a talalat ara ugyis elhanyagolhato.
    # A compassnal viszont a szuro maga is penzbe kerul (+$0.001/talalat),
    # tehat ott merlegelni kell: ugynoksegeknel a szuro TOBBE kerult, mint
    # amennyi haszontalan talalatot megsporolt (merve 2026-09-06).
    only_with_website: bool = True


@dataclass(frozen=True)
class SerpSearch:
    """Egy Google-kereses csoport: kifejezesek x telepulesek.

    MIERT NEM UGYANAZ, MINT A `MapsSearch`: a Maps API-ja kulon mezoben kapja
    a helyet (es sugarat szamol korulotte), a Google-kereses viszont EGY
    szoveget kap -- a telepules a keresokifejezes RESZE ("autoszerviz
    Debrecen"). A ketto ezert nem vonhato ossze.

    ⚠️ A SORREND SZAMIT, ES A TELEPULES A KULSO CIKLUS. A napi lanc
    koltsegkerete naponta nehany keresest enged, tehat a lista ELEJE fut le
    eloszor. Telepulesenkent haladva egy varos vegigkeresese osszefuggo
    halmazt ad; kifejezesenkent haladva minden varosbol lenne egy-ket ceg, es
    egyik varos sem lenne kesz.

    A `source_runs` dedup a kifejezes SZOVEGERE kulcsol, tehat ezek a
    sztringek gyakorlatilag allandoak: egy atfogalmazott kifejezes UJ
    keresesnek latszik, es ujra kifizetjuk gyakorlatilag ugyanazokat a
    cegeket. Bovitsd a listat, de a meglevo elemeket ne ird at.
    """
    terms: tuple[str, ...]
    locations: tuple[str, ...] = ()

    def kifejezesek(self) -> tuple[str, ...]:
        if not self.locations:
            return tuple(self.terms)
        return tuple(f"{t} {hely}" for hely in self.locations for t in self.terms)


@dataclass(frozen=True)
class EngineDef:
    key: str                 # belso azonosito, ez kerul a sources.source_type-ba
    label: str               # emberi nev a riportokban
    campaign: str            # melyik templates.py sablonkeszlet rendereli
    best_offer: str          # website | webapp | mobile | partner
    qualifier: Qualifier
    personalization: Callable[[QualifyResult, dict], str]
    maps_searches: tuple[MapsSearch, ...] = ()
    # Google-keresesek (`sources/serp.py`). Az `ops_lookalike`-nal SZANDEKOSAN
    # ures: ott a kifejezesek nem itt allnak, hanem az `ops_pain` cegek
    # fajdalmaibol szarmaznak (`lookalike.keresesek()`).
    serp_searches: tuple[SerpSearch, ...] = ()
    base_score: int = 20     # signal_score alapertek, ha bekerul
    enabled: bool = True
    # ⚠️ HA IGAZ, SZEMELYRE SZABAS NELKUL NEM MEHET KI LEVEL.
    #
    # A legtobb kampanynal a sablon tartalek-mondata bőven eleg: az `ops_pain`
    # level a hirdetesre hivatkozik, az `agency_partner` a szolgaltatasaikra.
    # Az `ops_lookalike`-nal viszont az IPARAGI MONDAT AZ EGYETLEN
    # relevancia-jel -- nelkule a level teljesen generikus hideg email, ami
    # semmit nem mond a cimzett szakmajarol.
    #
    # Merve (2026-09-10): 33 `ready` leadbol 13 igy allt. A felhasznalo
    # dontese, hogy azok ne menjenek ki, hanem emberi atnezesre varjanak.
    personalization_kotelezo: bool = False

    # ⚠️ HA KI VAN TOLTVE, A KOZOS `qualify` NEM FUTTATHATO ERRE AZ ENGINE-RE.
    #
    # A `pipeline.run_qualify` egyetlen kampanyra szur (`where c.campaign =
    # engine.campaign`), es a minosites vegen `ready`-t ir. A `web_audit`
    # viszont HAROM kampany kozott oszt (`seo_gap` / `web_modern` /
    # `web_funkciok`), es a szog dontese maga A minosites -- a ketto nem
    # valaszthato szet.
    #
    # A mezo erteke annak a parancsnak a neve, ami helyette minosit. E nelkul
    # egy `qualify --engine web_audit` CSENDBEN rossz eredmenyt adna: minden
    # ceg `ready` lenne, a placeholder kampannyal es ures nyitomondattal.
    sajat_minosites: str = ""


# ═══════════════════════════════════════════════════════════════════════════
#  KIKET NEM KERESUNK MEG  --  felhasznaloi dontes, 2026-09-16
# ═══════════════════════════════════════════════════════════════════════════
#
# A dontes szo szerint: "nem akarok ilyen nagyvallalatoknak es allami cegeknek
# irni, inkabb csak casualabb vallalkozasoknak, es olyanokat celozni mint akik
# a web_funkciok, web_modern, seo_gap kampanyokban vannak".
#
# ⚠️ MIERT KELL EZ EGY KULON TABLA, ES MIERT NEM AZ ENGINE `exclude_hard`-ja:
# az `OPS_PAIN.qualifier` SOHA NEM FUT LE. A `pipeline.run_qualify` csak az
# `agency_partner` es az `ops_lookalike` utjan hivodik; az `ops_pain` cegeirol
# a `score.py` dont (AI + grounding), kulcsszo-szures nelkul. Aki a szigoritast
# az `_OPS_PAIN_EXCLUDE` listaba irja, az CSENDBEN semmit nem er el.
#
# Ezert a kapu ott van, ahol a PENZ elmegy: az ingestnel
# (`profession._ceghez_kapcsol`), meg a domain-feloldas es az AI-hivas elott.

# ─── 1. ALLAMI ES KOZINTEZMENY -- KEMENY KIZARAS ───────────────────────────
#
# Valos talalatok (2026-09-15, az ops_pain kikuldott listajan):
#   "Budapesti Muszaki es Gazdasagtudomanyi Egyetem"  <- az orszag legnagyobb
#                                                        muszaki egyeteme
#   "Budavari Varosuzemeltetesi Kft."                 <- onkormanyzati ceg
#   "MVM ERBE Zrt."                                   <- allami energiacsoport
#
# Ezeknel nem csak a meret a baj: kozbeszerzes ala esnek, a dontes hosszu, es
# a hangnem is mas. Egy egyszemelyes fejlesztonek nem ez a piaca.
ALLAMI_KOZINTEZMENY = (
    "egyetem", "foiskola", "tanszek", "akademia", "kollegium",
    "onkormanyzat", "polgarmesteri", "varosuzemelt", "telepulesuzemelt",
    "miniszterium", "kormanyhivatal", "tankerulet", "jarasi hivatal",
    "korhaz", "szakrendelo intezet", "intezmeny", "kozintezmeny",
    "kozalapitvany", "nonprofit kft", "nkft", "allami",
    "vizmuvek", "kozszolgaltato", "kozuti kezelo", "vasut", "magyar posta",
)

# ─── 2. KULSO ESZKOZT IGENYEL -- KEMENY KIZARAS ────────────────────────────
#
# A dontes szo szerint: "itt kulso eszkozok bevonasara is szukseg lehet az
# egyszeru szoftverfejlesztesen kivul, mint peldaul nyomkovetes stb... Az
# ilyen dolgok amelyek kulso eszkozoket is igenyelnek nem az en ligam".
#
# Valos talalatok: a lookalike kampany 29 megkeresett cegebol 9 buszos vagy
# fuvarozo volt (JamborBusz, Komaromi Busz, TihiBusz, Cezar Tours, Transit
# 2000, R-Teambus, Yellow Travel, Adriatransport, Fador), tovabbi 5 pedig
# mezogazdasagi gepkereskedo. Az aktiv lookalike magok kozott ott all a
# "vagyonvedelmi tavfelugyelet" es a "riaszto- es tuzjelzo rendszerek" is --
# azok riasztokozpontot, kamerat, SIM-es atjelzot jelentenek.
#
# A hatar nem a ceg merete, hanem a PROJEKT TERMESZETE: ahol a megoldashoz
# hardver (nyomkoveto, RFID, PLC, riaszto, merleg) is kell, ott a szoftver
# csak a feladat egy resze.
KULSO_ESZKOZT_IGENYEL = (
    # ⚠️ "fuvar" ES NEM "fuvaroz": a "fuvarszervezes" es a "fuvarozasszervezes"
    # kulonben atcsuszik. Ugyanez az "aruszallit"-nal (merve a magokon,
    # 2026-09-16: a "kozuti aruszallitas es fuvarszervezes" mag atment).
    "fuvar", "aruszallit", "szallitmanyoz", "logisztik", "spedic", "kamion",
    "szemelyszallit", "busz", "taxi", "cargo", "transport",
    "futarszolgalat", "csomagszallit", "automentes",
    "flottakezel", "jarmukovet", "nyomkovet", "telematik", "gps-alapu",
    "vagyonvedelem", "vagyonvedelmi", "tavfelugyelet", "riaszto",
    "alarm", "tuzjelzo", "kamerarendszer", "beleptetorendszer",
    "orzes-vedelem", "biztonsagi szolgalat",
    "mezogazdasagi gep", "gepkereskedelem", "gepszerviz",
    "ipari automatizal", "gyartosor", "plc", "scada", "rfid",
    # ⚠️ ANGOL ALAKOK IS KELLENEK: a magyar cegnevek fele angolul irja le
    # magat. Valos talalat: "No Limit Logistics Kft." -- a "logisztik" nem
    # fogja meg, a "logistics" igen.
    "logistics", "freight", "shipping", "courier", "spedition", "security",
)

# ─── 3. NAGYVALLALAT-JELEK -- CIMKE, NEM KIZARAS ───────────────────────────
#
# ⚠️ EZ SZANDEKOSAN PUHA JEL. A dontes masik fele: "Nem kell teljesen
# kisvallalkozasra szukiteni, de az lenne az elsodleges." Egy Zrt. vagy egy
# cegcsoport lehet 20 fos is -- arbevetel-adatunk pedig nincs (a `financials`
# kezi import, es egyetlen web_audit cegnel sincs kitoltve).
#
# Ezert ezek CIMKET adnak (`nagy_ceg_gyanu`), nem zarnak ki: latszanak a
# riportban es az atnezesnel, de a lead bent marad.
NAGYVALLALAT_JELEK = (
    "holding", "cegcsoport", "csoport tagja", "group", "nemzetkozi",
    "multinacionalis", "leanyvallalat", "franchise", "halozatunk",
    "tobb orszagban", "shared service", "ssc",
)

# Az ops kampanyoknal a meret mar nem csak cimke. A Profession-forras
# szerkezetileg sok nagy munkaltatot hoz, ezert itt csak olyan eros jeleket
# hasznalunk, amelyeknel inkabb elveszitunk egy ritka jo leadet, mintsem
# corporate listat epitsunk. A sima "Kft." nem meretjel; a Zrt./Nyrt. igen.
OPS_NEM_KISVALLALKOZAS = (
    " zrt", " nyrt", "holding", "cegcsoport", "company group",
    "multinacionalis", "nemzetkozi vallalat", "shared service", " ssc",
    "uzleti tamogato kozpont", "bank", "biztosito", "biztositas",
    "broker", "telekommunikacio", "legitarsasag", "repuloter",
    "aruhazlanc", "uzletlanc", "orszagos halozat",
)

# Engedelyezo lista az ops lookalike magokhoz. Nem eleg, hogy egy iparag nem
# tiltott: fizetos Google-kereses csak olyan helyi szolgaltato vertikumra
# indulhat, amelyhez egy egyszeru ugyfel-, rendeles-, idopont- vagy
# munkalapkezelo webalkalmazas realisan illik.
OPS_KKV_IPARAG_JELEK = (
    "autoszerviz", "gepjarmujav", "gumiszerviz", "karosszeria",
    "szerviz", "javito", "javitas", "karbantart",
    "epitoipari kivitelez", "kivitelezo", "epuletgepesz", "klima",
    "villanyszerel", "vizszerel", "kemeny", "nyilaszaro",
    "kert", "takarit", "nyomda",
    "cukrasz", "kavehaz", "etterem", "vendeglatas",
    "fogasz", "maganegeszseg", "allatorvos", "szepseg",
    "konyvel", "ugyved", "ingatlan",
)

# A Profession-hirdetesbol mar az Apify-talalat beerkezese utan, de minden
# tovabbi fizetos lepes (domainfeloldas, crawl, AI) elott eldontheto, hogy a
# szerep konkret operativ szolgaltatasi folyamatot jelez-e. A generikus
# admin/recepcios/ugyfelszolgalati kereseket ezert nem futtatjuk tovabb.
OPS_PAIN_RELEVANCIA_JELEK = (
    "szerviz", "munkafelvevo", "rendelesfelvevo", "karbantart",
    "javitas", "javito", "szerelo", "kivitelez", "munkalap",
)


def nem_celcsoport(*szovegek: str, csak_kisvallalkozas: bool = False) -> str:
    """Ures sztring, ha megkereshetjuk; kulonben az INDOK.

    Alapesetben ket KEMENY kategoriat nez (allami/kozintezmeny, kulso eszkozt
    igenylo szakma). A `csak_kisvallalkozas=True` az ops kampanyok eros
    nagyvallalati jeleit is kizarja; mas engine-eknel ezek tovabbra is csak
    cimket adnak.
    """
    lapos = fold(" ".join(sz for sz in szovegek if sz))
    if not lapos.strip():
        return ""
    for szo in ALLAMI_KOZINTEZMENY:
        if fold(szo) in lapos:
            return f"allami/kozintezmeny ({szo})"
    for szo in KULSO_ESZKOZT_IGENYEL:
        if fold(szo) in lapos:
            return f"kulso eszkozt igenylo szakma ({szo})"
    if csak_kisvallalkozas:
        # A jogi forma ele szokoz kerul, igy a "zrt" nem illeszkedik egy
        # hosszabb szo kozepere. A tobbi elem onmagaban is eros szervezeti
        # vagy iparagi jel.
        keretezett = f" {lapos} "
        for szo in OPS_NEM_KISVALLALKOZAS:
            if fold(szo) in keretezett:
                return f"nem kisvallalkozas ({szo.strip()})"
    return ""


def ops_pain_nem_relevans(*szovegek: str) -> str:
    """Ures, ha konkret kisvallalati operativ folyamatot jelez a hirdetes."""
    indok = nem_celcsoport(*szovegek, csak_kisvallalkozas=True)
    if indok:
        return indok
    lapos = fold(" ".join(sz for sz in szovegek if sz))
    if not any(fold(jel) in lapos for jel in OPS_PAIN_RELEVANCIA_JELEK):
        return "nincs konkret szerviz/rendeles/kivitelezesi folyamat"
    return ""


def ops_iparag_nem_relevans(iparag: str) -> str:
    """Engedelyezo listas kapu a fizetos lookalike-kereses ele."""
    indok = nem_celcsoport(iparag, csak_kisvallalkozas=True)
    if indok:
        return indok
    lapos = fold(iparag)
    if not any(fold(jel) in lapos for jel in OPS_KKV_IPARAG_JELEK):
        return "nem engedelyezett kisvallalati szolgaltato iparag"
    return ""


def nagy_ceg_jel(*szovegek: str) -> str:
    """A nagyvallalat-gyanu jele, ha van. CIMKEHEZ, nem kizarashoz."""
    lapos = fold(" ".join(sz for sz in szovegek if sz))
    return next((sz for sz in NAGYVALLALAT_JELEK if fold(sz) in lapos), "")


# ═══════════════════════════════════════════════════════════════════════════
#  1. UGYNOKSEGI PARTNER  (SCRAPER-PLAN 8.1)
# ═══════════════════════════════════════════════════════════════════════════
# Ez NEM vegfelhasznalo ceget keres, hanem partnert: marketingugynoksegeket,
# akiknek van ugyfeluk fejlesztesi igennyel, de sajat fejlesztojuk nincs.
# 1 lead -> N projekt, es nem kell keresletet teremteni.

_AGENCY_REQUIRE = (
    "ppc", "google ads", "meta ads", "facebook hirdet", "hirdeteskezel",
    "kozossegi media", "social media", "seo", "keresooptimalizal",
    "tartalommarketing", "content marketing", "branding", "arculat",
    "marketing strategia", "marketingstrategia", "kreativ", "kampany",
    "online marketing", "digitalis marketing", "email marketing",
)

# EROS jel: sajat fejlesztoi kapacitas, technologiai stack. Ezek gyakorlatilag
# sosem fordulnak elo veletlenul egy tisztan marketinges oldalon.
_AGENCY_EXCLUDE_HARD = (
    "egyedi fejlesztes", "szoftverfejlesztes", "applikaciofejlesztes",
    "alkalmazasfejlesztes", "mobilfejlesztes", "rendszerfejlesztes",
    "fejleszto csapat", "fejlesztocsapat", "sajat fejleszto",
    "fejlesztoink", "programozoink", "egyedi szoftver",
    "react", "laravel", "node.js", "symfony", "vue.js", "angular",
    "flutter", "kotlin", "swift",
)

# GYENGE jel: gyakran szerepel ugyfel-referenciaban, blogcikkben, vagy
# kiszervezett szolgaltataskent -- vagyis attol meg lehet jo partner.
# Merve: a plus-kreativ.hu-nal a "webfejlesztesi feladatokat" egy UGYFEL
# velemenyeben szerepelt, nem a szolgaltatasaik kozott.
_AGENCY_EXCLUDE_SOFT = (
    "webfejlesztes", "weboldal fejlesztes", "weboldal keszites",
    "webshop keszites", "honlapkeszites", "webdesign",
)


def _agency_personalization(q: QualifyResult, extract: dict) -> str:
    """Tenyszeru mondat a minositesbol. AI NELKUL, ezert nem tud hallucinalni.

    A mondat csak olyan szolgaltatasra utal, amit SZO SZERINT megtalaltunk a
    weboldalukon -- ez maga az evidence grounding, csak ingyen.
    """
    szep = {
        "ppc": "a PPC", "google ads": "a Google Ads", "meta ads": "a Meta Ads",
        "seo": "a SEO", "keresooptimalizal": "a keresőoptimalizálás",
        "kozossegi media": "a közösségi média", "social media": "a közösségi média",
        "tartalommarketing": "a tartalommarketing", "content marketing": "a tartalommarketing",
        "branding": "a branding", "arculat": "az arculattervezés",
        "marketing strategia": "a stratégia", "marketingstrategia": "a stratégia",
        "kreativ": "a kreatív munka", "hirdeteskezel": "a hirdetéskezelés",
        "email marketing": "az email marketing", "kampany": "a kampánykezelés",
    }
    nevek = []
    for h in q.hits:
        n = szep.get(h)
        if n and n not in nevek:
            nevek.append(n)
        if len(nevek) == 2:
            break
    if len(nevek) == 2:
        mit = f"{nevek[0]} és {nevek[1]}"
    elif nevek:
        mit = nevek[0]
    else:
        mit = "a marketing"
    return (f"Körülnéztem nálatok, és {mit} a fő erősségetek — "
            "fejlesztést viszont nem láttam a szolgáltatások közt.")


AGENCY_PARTNER = EngineDef(
    key="agency_partner",
    label="Ügynökségi partner (8.1)",
    campaign="agency_partner",
    best_offer="partner",
    base_score=40,
    qualifier=Qualifier(
        require_any=_AGENCY_REQUIRE,
        exclude_hard=_AGENCY_EXCLUDE_HARD,
        exclude_soft=_AGENCY_EXCLUDE_SOFT,
        exclude_means_competitor=True,
        min_hits=1,
    ),
    personalization=_agency_personalization,
    maps_searches=(
        MapsSearch(
            terms=("marketing ügynökség", "online marketing ügynökség",
                   "reklámügynökség", "PPC ügynökség", "SEO ügynökség",
                   "digitális ügynökség"),
            locations=("Budapest, Hungary", "Debrecen, Hungary",
                       "Szeged, Hungary", "Pécs, Hungary", "Győr, Hungary"),
            max_per_search=50,
        ),
    ),
)


# ═══════════════════════════════════════════════════════════════════════════
#  PELDA: IGY VESZEL FEL EGY UJ IPARAGAT
# ═══════════════════════════════════════════════════════════════════════════
# Ez a definicio KESZ, de `enabled=False`, tehat nem fut. Amikor kell, allitsd
# True-ra, es ird meg hozza a sablonokat a templates.py-ban
# (CAMPAIGNS["field_service"] = (cold, follow_up_1, follow_up_2)).
#
# Semmi mas nem valtozik: az enrichment, a minosites, az export es a feedback
# ugyanaz marad. Ez a lenyeg -- az iparag adat, nem kod.

def _field_service_personalization(q: QualifyResult, extract: dict) -> str:
    return ("Körülnéztem nálatok, és úgy láttam, hogy "
            f"{q.hits[0] if q.hits else 'a szolgáltatás'} a fő profilotok.")


FIELD_SERVICE = EngineDef(
    key="field_service",
    label="Terepi szerviz / kivitelező (1. engine, PELDA)",
    campaign="field_service",
    best_offer="webapp",
    base_score=30,
    enabled=False,                      # ← ITT KAPCSOLD BE
    qualifier=Qualifier(
        require_any=("szerviz", "karbantartas", "kivitelezes", "telepites",
                     "javitas", "klima", "napelem", "gepeszet"),
        # Itt a kizaras NEM versenytarsat jelent, csak azt, hogy nem fit --
        # ezert exclude_means_competitor=False.
        exclude_hard=("aruhaz", "webshop", "kiskereskedelem"),
        exclude_means_competitor=False,
    ),
    personalization=_field_service_personalization,
    maps_searches=(
        MapsSearch(
            terms=("klímaszerelés", "napelem telepítés", "épületgépészet"),
            locations=("Budapest, Hungary",),
            max_per_search=50,
        ),
    ),
)


# ═══════════════════════════════════════════════════════════════════════════
#  3. OPERATIONAL PAIN  (SCRAPER-PLAN 1. engine)  -- allashirdetes-alapu
# ═══════════════════════════════════════════════════════════════════════════
# Ez az EGYETLEN engine, ami nem weboldalrol indul, hanem ALLASHIRDETESBOL.
# A gondolat: ha egy ceg olyan pozíciót hirdet, aminek a munkakore nagyreszt
# adminisztracio es koordinacio, akkor ott egy belso webalkalmazas valodi
# problemat oldana meg.
#
# MIERT MAS A MINOSITES ITT: a tobbi engine a ceg WEBOLDALAN keres kulcsszot.
# Itt a HIRDETES SZOVEGE a bizonyitek -- azt a `sources.raw_signal`-bol
# olvassuk, nem a crawlbol. A `Qualifier` ugyanaz marad, csak mas szoveget kap.
#
# ⚠️ A VEGSO MINOSITES A 10. SZAKASZ AI-CLASSIFIERE LESZ. Az itteni
# kulcsszavak ELOSZURESRE valok: olcson kidobjak a nyilvanvaloan rossz
# talalatokat, mielott egy fizetos LLM-hivast koltenenk rajuk.

# ⚠️ A KERESOKIFEJEZESEK 2026-09-16-AN ATIRODTAK -- EZ A CELZAS FO KAPCSOLOJA.
#
# A terv eredeti szavai a DISZPECSER-vilagbol jottek ("diszpecser",
# "munkairanyito", "logisztikai koordinator"), es pontosan azt hoztak, amit a
# felhasznalo nem akar: fuvarozokat, buszos cegeket, vagyonvedelmi
# tavfelugyeletet. Merve a kikuldott listan (2026-09-15): a 26 ops_pain
# cegbol 8 szallitmanyozo vagy logisztikai, 3 allami/onkormanyzati.
#
# Az uj szavak IRODAI, ADMINISZTRATIV munkakorok, amiket egy KIS ceg hirdet
# meg -- ott a fajdalom idopont, arajanlat, szamlazas es ugyfelkoveto, vagyis
# pontosan az, amit egy egyszeru webes rendszer (iranyitopult, CRM, portal)
# kivalt. Ugyanaz a celcsoport, mint a `web_audit` kampanyoke.
#
# ⚠️ EGY KIFEJEZES TORLESE NEM AD VISSZA SEMMIT: amiert mar fizettunk, az
# `apify_runs`-ban marad. A torolt kifejezes egyszeruen nem fut tobbe.
_OPS_PAIN_SEARCHES = (
    "szerviz munkafelvevő",
    "szervizkoordinátor",
    "rendelésfelvevő",
)

# A FAJDALOM jelei a hirdetes szovegeben. Merve a valos adaton (2026-08-22,
# Palla Autojavito Kft.): "Munkalapok felvetele, kezelese es nyomon kovetese",
# "Kapcsolattartas a szerelokkel", "adminisztracio elvegzese" -- ezek szo
# szerint ott vannak egy tipikus hirdetesben.
_OPS_PAIN_REQUIRE = (
    "excel", "tablazat", "munkalap", "adminisztracio", "adminisztrativ",
    "nyilvantartas", "koordinal", "koordinacio", "utemez", "beoszt",
    "diszpecs", "munkairanyit", "kapcsolattartas a szerel",
    "megrendelesek kezelese", "kezi adatbevitel", "papir alapu",
    "tobb telephely", "logisztik",
)

# ⚠️ EZ A LISTA MA NEM FUT LE. Az `OPS_PAIN.qualifier`-t senki nem hivja: a
# `pipeline.run_qualify` csak az `agency_partner` es az `ops_lookalike` utjan
# hivodik, az ops_pain cegeirol pedig a `score.py` dont (AI + grounding).
#
# A CELCSOPORT-SZURES EZERT NEM IDE KERULT (2026-09-16), hanem az ingestbe:
# `engines.nem_celcsoport()` + `profession._ceghez_kapcsol`. Aki ide irja,
# az csendben semmit nem er el. A lista azert marad meg, mert a
# `run_qualify` barmikor bekothetove valhat -- de ne ebben bizz.
_OPS_PAIN_EXCLUDE = (
    # Sajat IT/fejlesztoi kapacitas -> nem nekunk valo
    "szoftverfejleszto", "programozo", "rendszergazda", "it osztaly",
    "fejlesztoi csapat", "sajat it",
    # Tul nagy szervezet -> nem KKV
    "multinacionalis", "globalis vallalat", "shared service",
)


def _ops_pain_personalization(q: QualifyResult, row: dict) -> str:
    """VAZLAT -- a 10. szakasz AI-ja fogja megirni a valodi mondatot.

    Addig is legyen valami, ami TENYSZERU es a hirdetes szavaira epul:
    ha a kulcsszo nem a hirdetesben volt, ne allitsuk, hogy ott volt.
    """
    jelek = [h for h in q.hits[:2]]
    if not jelek:
        return ""
    return (f"Láttam a {row.get('city') or 'a'} álláshirdetésüket — a leírásban "
            f"a {' és a '.join(jelek)} is szerepel a feladatok közt.")


OPS_PAIN = EngineDef(
    key="ops_pain",
    label="Operational Pain (állashirdetés-alapú)",
    campaign="ops_pain",
    best_offer="webapp",
    base_score=40,          # a terv legerosebb engine-je
    # 2026-09-21-EN UJRA BEKAPCSOLVA, SZIGORU KKV-KAPUVAL.
    #
    # Szo szerint: "tul nagy cegek vannak az ops_ kampanyokban es nem
    # szeretnek ilyen corporate bs-be belekerulni". Az allashirdetest fizeto
    # ceg definicio szerint nagyobb, mint a `web_audit` celcsoportja (helyi
    # kisvallalkozas), tehat ez a forras szerkezetileg hozza a nagy cegeket.
    #
    # AMIT A KIKAPCSOLAS JELENT (2026-09-14 ota): az `engines.get()` elzarja
    # a kezi parancsokat, ES a napi lanc is kihagyja a hozza tartozo
    # lepeseket (`schedule._ENGINE_LEPESEK`) -- koztuk a fizetoseket:
    # Profession-ingest, domain-feloldas, `score` (AI), `pozicio-cimek` (AI).
    #
    # A visszakapcsolas feltetele teljesult: a keresesi lista mar csak konkret
    # operativ szerepeket tartalmaz, a Profession-forras pedig a domain-
    # feloldas elott futtatja a kisvallalati relevancia-kaput.
    enabled=True,
    qualifier=Qualifier(
        require_any=_OPS_PAIN_REQUIRE,
        exclude_hard=_OPS_PAIN_EXCLUDE,
        exclude_means_competitor=False,
    ),
    personalization=_ops_pain_personalization,
    # Nincs maps_searches: ez a forras a Profession.hu, nem a Google Maps.
    # A Maps csak a DOMAIN FELOLDASARA jon kepbe (lasd sources/profession.py).
)


# ═══════════════════════════════════════════════════════════════════════════
#  4. OPS LOOKALIKE  -- az ops_pain fajdalmabol hasonlo cegek
# ═══════════════════════════════════════════════════════════════════════════
# A gondolat (felhasznaloi otlet, 2026-09-08): az `ops_pain` mar AZONOSITOTT
# egy mukodesi problemat egy cegnel, az allashirdetesbol, idezettel. Ez az
# engine megkeresi azokat a cegeket, AKIK UGYANAZT CSINALJAK -- feltetelezve,
# hogy hasonlo a bajuk. Forras: Google kereses (`sources/serp.py`).
#
# ⚠️⚠️ AMIBEN EZ MINDEN MAS ENGINE-TOL KULONBOZIK ⚠️⚠️
#
# Minden mas engine BIZONYITEKBOL indul: a Maps-nel a ceg sajat weboldala,
# az ops_pain-nel a sajat allashirdetese. Itt NINCS bizonyitek a cegrol --
# csak annyit tudunk, hogy ugyanabban a szakmaban van, mint egy masik ceg,
# akinek ismerjuk a fajdalmat.
#
#     A FELTETELEZES CELOZ, NEM ALLIT.
#
# A levelben a fajdalom-hipotezis csak a celzast vezérli (a cimzett nem
# latja); a szemelyre szabott mondat a ceg SAJAT WEBOLDALABOL idez. Ezert kap
# ez az engine kulon kampanyt es kulon sablonokat: az `ops_pain` sablonjai a
# hirdetesre hivatkoznak, ami itt NEM LETEZIK.
#
# ⚠️ A `base_score` SZANDEKOSAN ALACSONYABB az ops_pain 40-enel: ez gyengebb
# jel. Egy feltetelezes nem er annyit, mint egy idezet.

_LOOKALIKE_EXCLUDE = (
    # Sajat IT/fejlesztoi kapacitas -> nem nekunk valo
    "szoftverfejleszto", "sajat fejlesztoi csapat", "it osztaly",
    # Tul nagy szervezet -> nem KKV
    "multinacionalis", "globalis vallalat", "shared service",
    # ⚠️ PORTAL, HIROLDAL, KATALOGUS -- EZ A FORRAS SPECIFIKUS BAJA.
    #
    # A Google talalati lista nem csak cegeket ad. Az olcso eloszures
    # (`serp._ceg_e`) a tiltolistat es a melyen linkelt aloldalakat fogja
    # meg, de egy hircikk a sajat domainjen atmegy rajta. Merve a 35
    # osszekapcsolt cegen (2026-09-08): "Ezt is megertuk: indul a magyar..."
    # (cikk) es "Gepipar.sLink.hu" (portal) is bekerult.
    #
    # Ezek NEM versenytarsak (`exclude_means_competitor=False`), tehat nem
    # suppressionbe mennek, hanem `scored` allapotba -- a polcra. Ha egy
    # tevedesbol kizart ceg megis jo lead, kesobb visszahozhato.
    "hirdessen nalunk", "mediaajanlat", "cegkereso", "cegadatbazis",
    "aprohirdetes", "hirdetesfeladas", "hirdetes feladasa", "allasportal",
    "szerkesztoseg", "foszerkeszto", "regisztralja ceget", "ceglista",
)

# GYENGE jel: emberi dontesre visz (`review`), nem zar ki. Ezek egy VALODI
# ceg oldalan is elofordulhatnak (pl. sajat hirek rovat), de egyben a
# portalok tipikus szavai is.
_LOOKALIKE_EXCLUDE_SOFT = (
    "hirportal", "magazin", "blogbejegyzesek", "rovatok",
)


def _lookalike_personalization(q: QualifyResult, row: dict) -> str:
    """Az IPARAGI mondat, amit a `lookalike_seeds.problema` tarol.

    ⚠️ EZ A MONDAT AZ IPARAGROL SZOL, NEM A CIMZETTROL. A fajdalmat egy MASIK
    ceg allashirdetesebol ismerjük; errol a cegrol semmit nem tudunk. A
    mondat ezert altalanos ervenyu megfogalmazasban keszul (lasd a
    `prompts.LOOKALIKE_SEED_SYSTEM` "problema_altalanos" mezojet), es a
    sablon is igy hasznalja.

    ⚠️ AZ ERTEKET A `pipeline.run_qualify` INJEKTALJA a `raw` dictbe. A
    fuggveny szignaturaja `(QualifyResult, dict)` -- nincs DB-hozzaferese,
    es nem is lehet: a minosites determinisztikus es ingyenes lepes.

    Ha nincs parositott mag (pl. a kereses egy azota kikapcsolt magbol jott),
    ures sztringet ad -- a sablon ilyenkor a sajat, altalanos tartalek-
    mondatara esik vissza. A level gyengebb lesz, de SOSEM teves.
    """
    return (row.get("_lookalike_problema") or "").strip()


OPS_LOOKALIKE = EngineDef(
    key="ops_lookalike",
    label="Ops Lookalike (hasonlo cegek az ops_pain fajdalmabol)",
    campaign="ops_lookalike",
    best_offer="webapp",
    base_score=25,          # gyengebb jel, mint az ops_pain 40-e
    personalization_kotelezo=True,
    # BEKAPCSOLVA 2026-09-08, KIFEJEZETTEN GYUJTESRE. A felhasznaloi dontes
    # szo szerint: "az enginet bekapcsolhatod, hogy holnap mar scrapeljen,
    # gyujtson, es lassuk, ha hibara fut - a kuldesbe meg nem kell hozzaadni
    # az eredmenyeket".
    #
    # 2026-09-21-EN UJRA BEKAPCSOLVA, az `ops_pain`-nel egyutt.
    #
    # Ez az engine az `ops_pain` fajdalmaibol szarmaztat kereseseket, tehat
    # ugyanabba a meretsavba talal bele -- a forras-ceg nagy, a hasonlo ceg
    # is az lesz. A magok (`lookalike_seeds`) es a 316 mar begyujtott lead
    # MEGMARAD: `hold` allapotba kerulnek, nem torlodnek.
    #
    # ⚠️ AZ `enabled` KET DOLGOT ZAR, ES EGYET NEM. Zarja az
    # `engines.get()`-et (kezi parancsok) es a napi lanc lepeseit
    # (`schedule._ENGINE_LEPESEK`: kereses, `lookalike-seeds`,
    # `lookalike-mondatok` -- ebbol harom FIZETOS). NEM zarja a kuldest: azt
    # a `contract.APPROVED_CAMPAIGNS` donti el. A regi, tul tag magokat a
    # `lookalike.keresesek()` kiszuri, nem indit rajuk fizetos keresest.
    enabled=True,
    qualifier=Qualifier(
        # Az ELOSZURES: olyan jeleket keresunk a ceg sajat weboldalan, amik
        # mukodesi osszetettsegre utalnak. NEM a fajdalom bizonyiteka -- csak
        # annyit mond, hogy erdemes rajuk AI-hivast kolteni.
        require_any=("szerviz", "karbantartas", "telephely", "flotta",
                     "diszpecser", "megrendeles", "idopontfoglalas",
                     "ugyfelszolgalat", "logisztika", "szallitas",
                     "munkalap", "kiszallas", "javitas"),
        exclude_hard=_LOOKALIKE_EXCLUDE,
        exclude_soft=_LOOKALIKE_EXCLUDE_SOFT,
        # ⚠️ FALSE: a kizart talalat itt NEM versenytars, csak "nem fit"
        # (portal, cikk, tul nagy ceg). Suppression helyett `scored` -- a
        # polcra kerul, es kesobb visszahozhato.
        exclude_means_competitor=False,
    ),
    personalization=_lookalike_personalization,
    # Nincs maps_searches: a forras a Google kereses, nem a Maps. A
    # keresokifejezesek NEM itt vannak bedrotozva, hanem az `ops_pain` cegek
    # mar kinyert fajdalmaibol szarmaznak -- lasd `leadgen/lookalike.py`.
)


# ═══════════════════════════════════════════════════════════════════════════
#  5. WEB AUDIT  --  SEO-hiany / elavult oldal / hianyzo uzleti funkciok
# ═══════════════════════════════════════════════════════════════════════════
# Celcsoport: KISVALLALKOZAS, akinek van weboldala, es abbol el is akar egy
# kicsit tobbet kihozni. Nem nagy rendszert adunk el, hanem egyszeru, olcson
# megterulo dolgokat: keresobeli lathatosag, modern oldal, ajanlatkero urlap,
# arkalkulator.
#
# FORRAS: Google-kereses, a talalati lista ELSO KET OLDALA (`sources/serp.py`,
# `TALALAT_KERESESENKENT = 20`). A kereses maga a leadforras ES a bizonyitek
# egyik fele: aki a 2. oldalon all a sajat szakmajara, arrol BIZONYITHATO,
# hogy a keresoben nem lathato.
#
# ⚠️ MIERT HAROM KAMPANY EGY ENGINE-BEN -- ES MIERT NEM HAROM ENGINE:
#
# Egy talalati oldalpar ~20 ceg. Ha csak a 2. oldal SEO-hianyat arulnank, a
# tobbi 10-15 ceget kidobnank, pedig mar kifizettuk a keresest, a crawlt es
# az idot. A HAROM SZOG UGYANABBOL A LETOLTOTT HTML-BOL dol el, nulla plusz
# koltseggel -- a kerdes nem az, hogy "jo lead-e", hanem hogy "MIVEL lehet
# megkeresni".
#
# A szog dontese ITT maga A MINOSITES (ezert `sajat_minosites`): a
# `pipeline.run_qualify` egyetlen kampanyra szur es egyetlen kimenetet ismer,
# ez viszont harom kampany kozott oszt. A logika a `leadgen/webaudit.py`-ban
# van; ez a blokk csak az ADAT.
#
# ⚠️ AI NINCS BENNE, ES EZ TUDATOS DONTES. Minden jel a letoltott HTML-bol
# MERHETO teny (hianyzo viewport meta, copyright ev, urlap megleteé, talalati
# helyezes). Egy AI-besorolas ugyanezt a dontest hozna, csak fizetve, lassabban
# es hallucinacio-kockazattal -- ugyanaz az indok, amit a `Qualifier`
# docstringje mond ki. A besorolas MERHETO helyessege a tesztekben all
# (`tests/test_webaudit.py`), nem egy modell hangulataban.

# A HAROM SZOG -> a kampany, ami rendereli. A `webaudit.py` ezt hasznalja;
# a placeholder (`web_audit`) sosem rendereli level -- lasd az EngineDef-et.
WEB_AUDIT_KAMPANYOK = {
    "seo": "seo_gap",
    "modern": "web_modern",
    "funkciok": "web_funkciok",
}

# ⚠️ VERSENYTARS. Aki ezt arulja, annak a SAJAT szakmajat adnank el -- es a
# level nem kinos, hanem nevetseges lenne. A Google-talalatok kozt ezek
# biztosan elofordulnak: egy "weboldal keszites Debrecen" tipusu oldal
# pontosan ugyanarra a varosnevre optimalizal, mint a celcsoportunk.
#
# Ezek `exclude_hard`-ok, tehat suppressionbe visznek (`competitor`) -- ez az
# egyetlen hely, ahol a megorzo leadmodell szerint is szabad veglegesen
# kizarni (CLAUDE.md: "bizonyithato kozvetlen versenytars").
_WEB_AUDIT_VERSENYTARS = (
    "weboldal keszites", "weboldalkeszites", "honlapkeszites", "honlap keszites",
    "weboldal fejlesztes", "webfejlesztes", "webshop keszites",
    "webaruhaz keszites", "webdesign", "web design", "webstudio",
    "keresooptimalizalas", "keresooptimalizalt", "seo szolgaltatas",
    "seo szakerto", "seo audit", "seo optimalizalas", "linkepites",
    "online marketing ugynokseg", "digitalis ugynokseg", "reklamugynokseg",
    "marketing ugynokseg", "google ads kezeles", "hirdeteskezeles",
    "szoftverfejlesztes", "alkalmazasfejlesztes", "applikaciofejlesztes",
    "egyedi szoftver", "tarhely szolgaltatas", "domain regisztracio",
)

# ⚠️ NEM CEG (portal, hiroldal, katalogus, intezmeny) -- ES EZ NEM
# VERSENYTARS-KIZARAS.
#
# A Google talalati lista nem csak cegeket ad. Az olcso eloszures
# (`serp._ceg_e`) a tiltolistat es a melyen linkelt aloldalakat fogja meg, de
# egy hiroldal vagy egy onkormanyzati oldal a sajat domainjen atmegy rajta.
#
# MIERT NEM `exclude_soft`: a `Qualifier.check` a cimben/menuben allo gyenge
# jelet EROS jelle lepteti elo, es onnan a `exclude_means_competitor` miatt
# `competitor` suppression lenne belole. Egy hirportal viszont NEM
# versenytars -- a megorzo leadmodell szerint ilyenkor `scored` jar (polc),
# nem vegleges tiltas. A `webaudit.py` ezert kulon, a CIM/MENU szovegen
# nezi ezt a listat.
WEB_AUDIT_NEM_CEG = (
    "hirportal", "hiroldal", "mediaajanlat", "hirdessen nalunk",
    "cegkereso", "cegadatbazis", "ceglista", "aprohirdetes", "allasportal",
    "szerkesztoseg", "foszerkeszto", "impresszum: szerkeszto",
    "onkormanyzat", "polgarmesteri hivatal", "tankerulet", "jaras hivatal",
    "wikipedia", "arosszehasonlito", "arukereso",
)

# A KERESESEK. ⚠️ A LISTA ELEJE FUT LE ELOSZOR, es a napi keret naponta
# nehany keresest enged -- tehat a sorrend a PRIORITAS.
#
# MIERT EZEK A SZAKMAK: olyan kisvallalkozasok, ahol (1) a weboldal tenyleg
# ugyfelet hoz, (2) van nehany szazezer forintnyi fejlesztesi kerete, es
# (3) a keresoben valodi verseny van -- tehat a 2. oldal tenyleg veszteseg.
# Ahol az ugyfel ugyis ajanlasbol jon, ott a SEO-erv nem all meg.
#
# ⚠️ ITT NINCS SZOFTVER/UGYNOKSEG/WEBFEJLESZTES SZAKMA, es ez nem veletlen:
# ugyanaz a hiba, mint a `lookalike._TILTOTT_IPARAG`-nal -- a sajat
# versenytarsainkra koltenenk keresest, crawlt es idot.
#
# ⚠️ A MEGLEVO KIFEJEZESEKET NE IRD AT, CSAK BOVITSD A LISTAT. A `source_runs`
# dedup a kifejezes SZOVEGERE kulcsol: egy atfogalmazott kifejezes UJ
# keresesnek latszik, es ujra kifizetjuk gyakorlatilag ugyanazokat a cegeket.
WEB_AUDIT_VAROSOK = (
    "Budapest", "Debrecen", "Szeged", "Pécs",
    "Győr", "Miskolc", "Nyíregyháza", "Kecskemét",
    "Székesfehérvár", "Szombathely", "Szolnok", "Tatabánya",
    "Kaposvár", "Békéscsaba", "Zalaegerszeg", "Eger",
    "Veszprém", "Sopron", "Érd", "Dunaújváros",
    "Hódmezővásárhely", "Nagykanizsa", "Siófok", "Keszthely",
)

WEB_AUDIT_SEARCHES = (
    SerpSearch(
        terms=(
            "autószerviz", "fogászat", "ügyvédi iroda", "könyvelő iroda",
            "kertépítés", "klímaszerelés", "bútorasztalos", "költöztetés",
            "redőny és árnyékoló", "medenceépítés", "takarítócég",
            "autósiskola",
        ),
        locations=WEB_AUDIT_VAROSOK,
    ),
    # ─── BERLES ES KOLCSONZES (felhasznaloi valasztas, 2026-09-14) ────────
    # Itt a foglalasi rendszer es a keszlet-nyilvantartas TERMESZETES eladas,
    # nem ramenos pitch: aki gepet ad berbe, annak a szabad idopont es a
    # darabszam a napi problemaja. Ezek tipikusan 3-15 fos cegek.
    SerpSearch(
        terms=(
            # ⚠️ A "buszberles" KIKERULT (2026-09-16, felhasznaloi dontes):
            # a buszos cegeknel a valodi igeny nyomkovetes es flottakezeles,
            # amihez kulso eszkoz kell. A `nem_celcsoport` amugy is kizarna.
            # A kifejezes sosem futott le, tehat nem veszett ra penz.
            "szerszámkölcsönző", "gépkölcsönző", "sátorbérlés",
            "rendezvénytechnika bérlés", "utánfutó kölcsönző",
            "tárolóbérlés",
        ),
        locations=WEB_AUDIT_VAROSOK,
    ),
    # ─── RENDEZVENY ES ELLATAS ───────────────────────────────────────────
    # A rendelesfelvetel es az arajanlat-keszites megy a legtobbszor kezzel.
    SerpSearch(
        terms=("catering", "rendezvényszervező", "nyomda", "varroda"),
        locations=WEB_AUDIT_VAROSOK,
    ),
    # ─── SZAKIPARI KIVITELEZOK ───────────────────────────────────────────
    # ⚠️ SZANDEKOSAN A LISTA VEGEN: ez a legnagyobb volumenu, de a
    # leggyengebb illeszkedesu csomag. Sok kozottuk az egyszemelyes
    # vallalkozas, akinek nincs kerete rendszerre -- a sorrend miatt csak
    # akkor kerulnek sorra, ha a jobb csomagok mar lefutottak.
    SerpSearch(
        terms=(
            "burkoló", "tetőfedő", "nyílászáró beépítés", "kőműves",
            "festő mázoló", "kazánszerviz",
        ),
        locations=WEB_AUDIT_VAROSOK,
    ),
)


# ═══ IPARAG -> MELYIK ONLINE FUNKCIO HIANYA SZAMIT ITT ═════════════════════
#
# ⚠️ EZ A TABLA DONTI EL, MIROL SZOL A LEVEL -- ES AZT IS, HOGY EGYALTALAN
# MEGY-E LEVEL.
#
# A `webaudit` harom funkcio hianyat meri (ajanlatkero, kalkulator,
# idopontfoglalas), de a harom NEM egyforman relevans. Egy ugyvedi irodanal az
# "arkalkulator hianya" nevetseges nyitomondat; egy koltoztetonel viszont pont
# az a horog. Ezert nem a hianyok SZAMA dont, hanem az, hogy az adott
# szakmaban ERTELMES-e a hiany.
#
# Merve (2026-09-14, a 300 szog nelkuli cegen): iparag-tudatos kapuval 143 ceg
# valik megszolithatova, 67 pedig helyesen marad a polcon, mert nala minden
# RELEVANS funkcio megvan. Kulonbsegtetel nelkul mind a 226 kapna levelet --
# koztuk sok olyan, akinek a levele erolteteten hangzana.
#
# A SORREND PRIORITAS: a level azt a funkciot nevezi meg, ami a listaban
# elobb all es hianyzik.
#
# Ismeretlen iparagnal (pl. egy regi lookalike-keresesbol bekerult ceg) a
# tabla nem dont: ott marad a szigoru alapeset, vagyis csak a TELJESEN
# hianyzo urlap nyit szoget.
IPARAG_FUNKCIOK: dict[str, tuple[str, ...]] = {
    # idopont-vezerelt szakmak
    "autószerviz": ("foglalas", "ajanlatkero"),
    "fogászat": ("foglalas",),
    "autósiskola": ("foglalas", "ajanlatkero"),
    "kazánszerviz": ("foglalas", "ajanlatkero"),
    # ahol az ar nagysagrendje a kerdes
    "költöztetés": ("kalkulator", "ajanlatkero"),
    "klímaszerelés": ("kalkulator", "ajanlatkero"),
    "medenceépítés": ("kalkulator", "ajanlatkero"),
    "redőny és árnyékoló": ("kalkulator", "ajanlatkero"),
    "takarítócég": ("kalkulator", "ajanlatkero"),
    "nyílászáró beépítés": ("kalkulator", "ajanlatkero"),
    "burkoló": ("kalkulator", "ajanlatkero"),
    "tetőfedő": ("kalkulator", "ajanlatkero"),
    "kőműves": ("kalkulator", "ajanlatkero"),
    "festő mázoló": ("kalkulator", "ajanlatkero"),
    # ahol a munka egyedi, tehat elobb beszelni kell rola
    "kertépítés": ("ajanlatkero", "kalkulator"),
    "bútorasztalos": ("ajanlatkero",),
    "könyvelő iroda": ("ajanlatkero",),
    "ügyvédi iroda": ("ajanlatkero",),
    "varroda": ("ajanlatkero",),
    "nyomda": ("ajanlatkero", "kalkulator"),
    "catering": ("ajanlatkero", "kalkulator"),
    "rendezvényszervező": ("ajanlatkero",),
    # berles: a SZABAD IDOPONT a termek, tehat a foglalas az elso
    "szerszámkölcsönző": ("foglalas", "ajanlatkero"),
    "gépkölcsönző": ("foglalas", "ajanlatkero"),
    "sátorbérlés": ("foglalas", "ajanlatkero"),
    "rendezvénytechnika bérlés": ("foglalas", "ajanlatkero"),
    "buszbérlés": ("foglalas", "ajanlatkero"),
    "utánfutó kölcsönző": ("foglalas", "ajanlatkero"),
    "tárolóbérlés": ("foglalas", "ajanlatkero"),
}


def iparag_a_kifejezesbol(term: str) -> str:
    """Melyik szakmara kerestunk. Ures sztring, ha nem ismerjuk fel.

    A keresokifejezes alakja `"<szakma> <varos>"`, mert MI allitottuk ossze
    (`SerpSearch.kifejezesek()`), tehat nem kell talalgatni: a leghosszabb
    illeszkedo szakma-nev nyer. A hosszusag szerinti sorrend azert kell, hogy a
    "redőny és árnyékoló" ne akadjon el egy rovidebb, vele kezdodo neven.
    """
    lapos = fold(term or "").strip()
    if not lapos:
        return ""
    for szakma in sorted(IPARAG_FUNKCIOK, key=len, reverse=True):
        if lapos.startswith(fold(szakma)):
            return szakma
    return ""


def _web_audit_personalization(q: QualifyResult, row: dict) -> str:
    """A nyitomondatot a `webaudit.py` allitja elo, nem ez a fuggveny.

    MIERT URES: a mondat a MEGTALALT JELEKBOL szuletik (hanyadik talalati
    oldal, melyik kifejezesre, mi hianyzik az oldalrol) -- azokat viszont
    csak a letoltott HTML es a SERP-helyezes egyutt adja, amihez ennek a
    visszahivasnak nincs hozzaferese (`(QualifyResult, dict)`, DB nelkul).

    A mezo azert van kitoltve, mert az `EngineDef` megkoveteli. Ha valaki
    megis a kozos `qualify`-t futtatna erre az engine-re, a `sajat_minosites`
    mezo miatt beszedes hibat kap -- nem ures mondatot.
    """
    return (row.get("_audit_mondat") or "").strip()


WEB_AUDIT = EngineDef(
    key="web_audit",
    label="Weboldal-audit (SEO / modernizalas / uzleti funkciok)",
    # ⚠️ EZ PLACEHOLDER KAMPANY, ES SOSEM RENDEREL LEVELET. Az ingest ezt irja
    # be, a `webaudit.py` pedig lecsereli a nyertes szog kampanyara
    # (`WEB_AUDIT_KAMPANYOK`). Aki meg nem ment at az auditon, ebben all --
    # igy a riportban LATSZIK, hany ceg var meg besorolasra.
    #
    # Nincs a `templates.CAMPAIGNS`-ben es nincs az `APPROVED_CAMPAIGNS`-ben
    # sem, tehat ha valahogy mégis exportra kerulne, az export megallitja.
    campaign="web_audit",
    best_offer="website",
    # Gyengebb jel, mint az `ops_pain` (40) idezett fajdalma, de erosebb, mint
    # a `ops_lookalike` (25) feltetelezese: itt a ceg SAJAT oldalarol merunk.
    base_score=30,
    enabled=True,
    # A minositest a `webaudit.py` vegzi -- lasd a mezo kommentjet.
    sajat_minosites="webaudit",
    qualifier=Qualifier(
        # ⚠️ URES, ES `min_hits=0`: nincs olyan kulcsszo, amit egy
        # kisvallalkozas oldalan MEG KELL talalni. Barmelyik szakma jo lehet;
        # a kerdes csak az, hogy van-e megszolithato problema (azt a
        # `webaudit.py` meri). A qualifier itt KIZAROLAG versenytars-kaput ad.
        require_any=(),
        min_hits=0,
        exclude_hard=_WEB_AUDIT_VERSENYTARS,
        exclude_means_competitor=True,
    ),
    personalization=_web_audit_personalization,
    serp_searches=WEB_AUDIT_SEARCHES,
)


def serp_kifejezesek(engine: EngineDef) -> tuple[str, ...]:
    """Az engine osszes Google-keresese, sorrendben, ismetles nelkul."""
    ki: list[str] = []
    for keres in engine.serp_searches:
        for kif in keres.kifejezesek():
            if kif not in ki:
                ki.append(kif)
    return tuple(ki)


# ─── Nyilvantartas ─────────────────────────────────────────────────────────

ALL_ENGINES: dict[str, EngineDef] = {
    e.key: e for e in (AGENCY_PARTNER, FIELD_SERVICE, OPS_PAIN,
                       OPS_LOOKALIKE, WEB_AUDIT)
}


def get(key: str) -> EngineDef:
    engine = ALL_ENGINES.get(key)
    if engine is None:
        elerheto = ", ".join(sorted(ALL_ENGINES))
        raise SystemExit(f"HIBA: ismeretlen engine: {key!r}\n  Elerheto: {elerheto}")
    if not engine.enabled:
        raise SystemExit(
            f"HIBA: a(z) {key!r} engine ki van kapcsolva (enabled=False).\n"
            "  Bekapcsolas: leadgen/engines.py, es ird meg hozza a sablonokat\n"
            "  a cold-email-starter/templates.py CAMPAIGNS dict-jeben."
        )
    return engine
