#!/usr/bin/env python3
"""Email-sablonok.

EZT A FAJLT KELL ATIRNOD A SAJAT AJANLATODRA. A tobbi modul valtoztatas
nelkul mukodik.

Jelenlegi allapot: az UGYNOKSEGI PARTNER (8.1) kampany szovegei aktivak.
Az integracios terv 2. szakaszaban ezek egy CAMPAIGNS dict-be kerulnek, es
mellejuk jonnek a tobbi kampany sablonjai (dead_dev, ops_pain, ...). Addig
a `cold` / `follow_up_1` / `follow_up_2` nev az ugynoksegi valtozatra mutat.

FIGYELEM a `template` azonositokra: a "cold" / "follow_up_1" / "follow_up_2"
sztringeket NE nevezd at. A sender._stage_of ezekbol vezeti le, hol tart a
szekvencia; atnevezes utan minden korabban megkeresett lead visszaesik egy
fokra es UJRA KAP levelet.

Ket kemenyen megfizetett szabaly van beledrotozva:

1. FAJDALOM ELOSZOR, NE SZOLGALTATAS-LISTA.
   Az elso mondat a CIMZETT problemajarol szoljon, ne rolad. A
   "Bemutatkozom, mi egy X-szel foglalkozo ceg vagyunk" nyito a leggyorsabb
   ut a torlesig.
   (Az ugynoksegi kampanyban egyetlen tagmondat mondja meg, mi vagy -- e
   nelkul a zaro kerdes ertelmezhetetlen. Utana azonnal roluk szol.)

2. NE IGERJ "UTOLSO LEVELET", HA MEG KULDESZ.
   Ha a 2. follow-up azt irja "utoljara irok", a 3. level pedig megis
   megerkezik, a cimzett joggal haragszik meg. Vagy tartsd be, vagy ne igerd.
   (Ez nalunk valos ugyfelpanaszt eredmenyezett, ezert kulon szabaly.)

Minden sablon plain textet ad vissza. NE kuldj HTML-t cold emailben: rontja
a kezbesitest es sablonosnak nez ki.

A LEVELEK SZOVEGE EKEZETES -- ez szandekos elteres a kod-konvenciotol.
A kommentek es a docstringek ASCII-ban maradnak, de a cimzettnek meno
szoveg ekezet nelkul igenytelen es gepies benyomast keltene. Ellenorizve:
az EmailMessage a targyat RFC 2047-tel kodolja, a torzset UTF-8-cal kuldi.
"""
from __future__ import annotations

import config


# A megszolitas VEGERE felkialtojel kerul, tehat a nevrol le kell vagni a sajat
# zaro irasjelet -- kulonben ".!" lesz belole:
#
#     "Illes Holding Zrt."  ->  "Tisztelt Illes Holding Zrt.!"    ROSSZ
#                           ->  "Tisztelt Illes Holding Zrt!"     jo
#
# ⚠️ CSAK A VEGEROL VAGUNK, es csak irasjelet. A nev BELSEJEBEN allo pont a
# nev resze ("Kft. Bt." tipusu osszetett nevek, "e.on", "H.M. Kft"), es a
# levagasa elrontana a nevet.
_ZARO_IRASJEL = ".,;:!?-–—·•"


def _trim_zaro_irasjel(szoveg: str) -> str:
    """A zaro irasjelek levagasa a megszolitashoz.

    ⚠️ CIKLUSBAN, ES FELVALTVA szokozt es irasjelet vagunk. Egyetlen
    `rstrip(irasjelek)` nem eleg: ha szokoz all koztuk ("Ceg Kft. - "), a
    kotojel levagasa utan a szokoznel MEGALL, es a pont bent marad --
    "Tisztelt Ceg Kft.!" lenne belole.

    Ha a nev CSAK irasjelbol allna, ures sztringet ad -- a hivo ilyenkor a
    semleges megszolitasra esik vissza, nem ir ki "Tisztelt !"-t.
    """
    ki = (szoveg or "").rstrip()
    while ki and ki[-1] in _ZARO_IRASJEL:
        ki = ki[:-1].rstrip()
    return ki


# Amit SOSEM szolitunk meg nevkent. Mindharom GEPIESEN felismerheto, es
# mindharom valos eset (2026-09-15, az elso 542 kesz leaden):
#
#   "Kert?p?t?s, Kerttervez?s"  -> karakterkodolasi hiba (U+FFFD)
#   "nyirstop.hu"               -> a domain, nem a ceg neve
#   egy teljes oldalcim          -> tul hosszu ahhoz, hogy nev legyen
#
# ⚠️ EZ A VEGSO HALO, NEM AZ ELSO VEDVONAL. A nevet a scraper tisztitja
# (`leadgen/cegnev.py`, AI + teny-ellenorzes), es ami ott nem lesz
# hasznalhato, az mar URES `company` mezovel erkezik. Ide az kerul, ami
# mindket szuron atcsuszott -- es itt a semleges megszolitas mindig jobb,
# mint egy nevetseges.
_ROSSZ_NEV_JEL = "\ufffd"
_NEV_MAX_HOSSZ = 45


def _hasznalhato_nev(nev: str) -> bool:
    """Megszolithato-e ezzel a nevvel egy idegen ceg."""
    nev = (nev or "").strip()
    if not nev:
        return False
    if _ROSSZ_NEV_JEL in nev:
        return False
    if len(nev) > _NEV_MAX_HOSSZ:
        return False
    # Domain nevkent: "nyirstop.hu", "www.pelda.hu"
    also = nev.lower()
    if " " not in nev and any(also.endswith(v) for v in
                              (".hu", ".com", ".net", ".eu", ".org", ".info")):
        return False
    # ⚠️ CSUPA KISBETU, SZOKOZ NELKUL: "vinczeugyved". Ez a domain torzse,
    # nem egy leirt cegnev -- ember nem igy irja le a sajat ceget. A
    # "Tarkabarkakert" viszont marad: a nagy kezdobetu azt jelenti, hogy
    # valaki NEVKENT irta le.
    #
    # ⚠️ NEM AZT NEZZUK, HOGY EGYEZIK-E A DOMAINNEL. Merve (2026-09-15): az
    # 580 kesz leadbol 334-nek a neve megegyezik a domain torzsevel, es
    # majdnem mind HELYES nev ("RegalDental", "K.O. Autosiskola", "Dr.
    # Zsoldos") -- a ceg neve es a domainje termeszetesen esik egybe.
    # Ugyanaz a lecke, mint a 09-08-i nev-heurisztikanal: az egyezes nem
    # hiba, csak az IRASMOD arulja el a nyers domaint.
    if " " not in nev and nev == also and nev.isalpha():
        return False
    return True


def _varos_nelkul(lead: dict) -> str:
    """A cegnev, a VEGEROL levagott varosnevvel.

    "Szabo Arnyekolastechnika Budapest" + city=Budapest -> "Szabo
    Arnyekolastechnika". Ha a levagas utan semmi nem marad, a NYERS nev
    marad -- egy ures megszolitas rosszabb, mint egy toldalekos.
    """
    nev = (lead.get("company") or "").strip()
    varos = (lead.get("city") or "").strip()
    if not nev or not varos:
        return nev
    also, varos_also = nev.lower(), varos.lower()
    if not also.endswith(varos_also) or also == varos_also:
        return nev
    rovid = nev[: -len(varos)].strip(" ,-–—|()[]")
    return rovid or nev


def _greeting(lead: dict) -> str:
    """Formalis megszolitas. Ha nincs biztos nev, NE hagyj "[Nev]" placeholdert.

    Valos incidens: egy sablonbol nyers "Kedves [Nev]!" ment ki, mert a nev
    csak a kep-alairasban volt. Inkabb semleges megszolitas.

    ⚠️ A CEGNEV VEGEROL A VAROS LEKERUL. A Google-talalat cimebol szarmazo
    nevek gyakran helymeghatarozassal vegzodnek ("Szabo Arnyekolastechnika
    Budapest"), ami megszolitaskent idegenul hangzik. A varost NEM listabol
    talaljuk ki: a lead sajat `city` mezojebol jon, tehat csak azt vagjuk le,
    amirol TUDJUK, hogy a kereses varosa volt. A nev ELEJEN allo varos marad
    ("Budapest Dental") -- ott a marka resze.
    """
    name = _trim_zaro_irasjel(lead.get("contact_name") or "")
    company = _trim_zaro_irasjel(_varos_nelkul(lead))
    if name:
        return f"Kedves {name}!"
    if _hasznalhato_nev(company):
        return f"Tisztelt {company}!"
    return "Tisztelt címzett!"


def _greeting_informal(lead: dict) -> str:
    """Szakmai, tegezo megszolitas (ugynoksegek, fejlesztok).

    Ugyanaz a vedelem, mint a _greeting()-nel: nev nelkul semleges tobbes
    szamu megszolitas, soha nem marad nyers placeholder a szovegben.
    """
    name = (lead.get("contact_name") or "").strip()
    if name:
        first = name.split()[-1] if "," not in name else name.split(",")[0]
        first = _trim_zaro_irasjel(first)
        if first:
            return f"Szia {first}!"
    return "Sziasztok!"


def _personalization(lead: dict, fallback: str) -> str:
    """A scraper altal generalt, bizonyitekhoz kotott nyitomondat.

    Ha a mezo ures vagy meg nem letezik (a 2. szakasz elott igy van), a
    sablon a fallback mondatra esik vissza -- soha nem marad ures bekezdes.
    """
    text = (lead.get("personalization") or "").strip()
    return text or fallback


# A magyar hatarozott nevelo a KOVETKEZO SZO kezdohangjahoz igazodik, es a
# pozicio cime leadenkent mas -- ezert nem lehet bedrotozni sem "a"-t, sem
# "a(z)"-t. Az "a(z)" alak urlapszeru; egy szemelyes hangu levelben azonnal
# gepiesnek latszik.
_MAGANHANGZO = set("aáeéiíoóöőuúüűAÁEÉIÍOÓÖŐUÚÜŰ")


def _nevelo(szo: str) -> str:
    first = (szo or "").lstrip("„\"'(")[:1]
    return "az" if first in _MAGANHANGZO else "a"


def _ad_reference(lead: dict, sablon: str, sablon_cim_nelkul: str) -> str:
    """A hirdetes-hivatkozas, amire az `ops_pain` level epul.

    ⚠️ 2026-09-08-ig ez a kampany SZANDEKOSAN nem hivatkozott a hirdetesre
    ("megfigyelt-erzest kelt"). A felhasznalo forditotta meg: az AI-mondat
    nagyon konkret volt a problemarol, de semmi nem mondta meg, MIBOL
    gondoljuk -- ez volt a furcsa benne. A forras megnevezese most a mondat
    alapja, nem a mellektermeke.

    A cim IDEZOJELBEN es RAGOZATLANUL megy: a magyar ragozas ezekre a
    cimekre gepileg nem megbizhato ("Szervizkoordinator / muszaki szerviz
    diszpecser" + "-i"?). A zarojeles kiegeszitest az exportalo oldal mar
    levagta (normalize.pozicio_cim).

    Cim nelkul (kezzel felvett sor, regi leads.csv) a cim nelkuli valtozat
    megy: a forras megnevezese akkor is fontosabb, mint a pontos pozicio.
    """
    cim = (lead.get("lead_position") or "").strip()
    if not cim:
        return sablon_cim_nelkul
    return sablon.format(nevelo=_nevelo(cim), cim=cim)


def _signature_lines(greeting: str) -> str:
    """Alairas a .env-bol. Ami nincs beallitva, az a SORAVAL EGYUTT kimarad.

    Miert nem drotozzuk be: a nev, a cim, a telefonszam es a weboldal
    peldany-specifikus adat. A .env-ben van a helyuk (az nincs commitolva),
    nem egy verziokezelt forrasfajlban.

    A telefonszam es a weboldal 2026-08-21-en kerult be, felhasznaloi kerésre:
    egy elerheto ember levele hitelesebb, mint egy ceg nevtelen megkeresese.
    """
    lines = [
        greeting,
        config.FROM_NAME or "<A TE NEVED>",
        # config.REPLY_TO or "<EMAIL>",
    ]
    if config.SIGNATURE_PHONE:
        lines.append(config.SIGNATURE_PHONE)
    if config.SIGNATURE_URL:
        # Sema nelkul: a levelezok igy is kattinthatova teszik, viszont a
        # "https://" nelkuli alak emberi alairasnak nez ki, nem hirdetesnek.
        lines.append(config.SIGNATURE_URL.replace("https://", "").replace("http://", "").rstrip("/"))
    return "\n".join(lines)


def _signature() -> str:
    return _signature_lines("Üdvözlettel,")


def _signature_informal() -> str:
    return _signature_lines("Üdv,")


def _unsubscribe(magazo: bool = False) -> str:
    """Kotelezo tajekoztatas a tiltakozas jogarol. Ne rejtsd el, ne tedd
    korulmenyesse -- de ne is hangozzon "leiratkozas-gombnak".

    Az EU-ban a hideg B2B megkereses jogalapja jellemzoen a jogos erdek
    (GDPR 6(1)(f)). A GDPR 21. cikk (4) bekezdese ehhez KULON, ONALLO
    kotelezettseget ir elo: "legkesobb az erintettel valo elso
    kapcsolatfelvetel soran KIFEJEZETTEN fel kell hivni a figyelmet" a
    tiltakozas jogara, "egyertelmuen es minden mas informaciotol
    elkulonitve". Ez akkor is all, ha a cimzett amugy is irhatna valaszt --
    a torveny nem azt kivanja, hogy a jog LETEZZEN, hanem hogy KIMONDVA
    legyen. Ez a mondat tehat nem opcionalis, es nem is helyettesitheto a
    csendes remenyseggel, hogy majd valaki magatol ir egy "stop"-ot.

    2026-09-04-i FELHASZNALOI DONTES: a korabbi kattinthato leiratkozo link
    ("Ha nem szeretnél több levelet, itt tudsz leiratkozni: <URL>") tul
    hivatalosnak, "leiratkozas-gombnak" hatott -- nem annak, mintha egy
    ember irta volna kezzel. Mostantol EGYETLEN valtozat van, mindig
    szoveges, url nelkul: a cimzett egy sima valasszal jelezheti, hogy nem
    aktualis. Ez tovabbra is "kifejezett es elkulonitett" a 21(4) ertelmeben
    -- csak nem link formajaban.

    A DETERMINISZTIKUS FELISMERES EZUTAN IS MUKODIK: a `guards.py`
    UNSUB_PATTERNS mintái ("leiratkoz", "ne küldj", "stop" stb.) a
    CIMZETT valaszan illeszkednek, nem a mi mondatunkon -- ez a valtoztatas
    nem befolyasolja. Ami valtozik: a link hianyaban a felismeres a
    postafiok-olvasasra (guards) es a 6. szakasz AI-osztalyozojara tamaszkodik,
    nem az azonnali adatbazis-irasra, amit a token-alapu link adott volna.
    """
    # A magazo kampanyokban (dead_dev) a tegezo mondat kirivo lenne.
    if magazo:
        return "Ha most nem aktuális, kérem, jelezze, és természetesen tiszteletben tartom a döntését."
    return "Ha most nem aktuális, röviden jelezzetek vissza, és nem kereslek többet."


# ─── Ugynoksegi partner kampany (8.1) ──────────────────────────────────────
# Hangnem: kollegialis, nem ertekesitoi. Ez NEM ugyfelszerzes, hanem
# partnerkereses. Mindharom level KERDESSEL zarul, nem ajanlattal: egy
# kerdesre konnyu valaszolni, egy ajanlatra donteni kell.

def agency_cold(lead: dict) -> dict:
    """1. level. Egy tagmondat rolad, utana rolunk, a vegen egy kerdes.

    A mondatok kotoszoval es gondolatjellel fuznek ossze (nem kulon
    bekezdesenkent kijelentes), mert ember igy ir egy idegennek -- a
    felsorolas-szeru, izolalt mondatok a leggyorsabb ut a robot-benyomashoz.
    """
    body = f"""{_greeting_informal(lead)}

Szoftverfejlesztő vagyok, és gyakran ügynökségek mögött dolgozom alvállalkozóként. Ők viszik a stratégiát, a hirdetést, a kreatívot, én meg a kódot.

{_personalization(lead, "Körülnéztem nálatok, és úgy látom a hirdetéskezelés meg a stratégia a fő erősségetek, de a fejlesztést nem találtam a szolgáltatások közt.")}

Ezért csak rá szeretnék kérdezni, hogy van-e olyan fejlesztő partneretek, akit be tudtok vonni, ha egy ügyfélnek szoftverre is szüksége van, mint például weboldal, alkalmazás vagy automatizált rendszerek?

{_unsubscribe()}

{_signature_informal()}"""
    return {"subject": "Gyors kérdés a fejlesztésről", "body": body, "template": "cold"}


def agency_follow_up_1(lead: dict) -> dict:
    """2. level, az eredeti utan FU1_DELAY_DAYS nappal.

    ONALLO level: NE hivatkozz az elozore ("ahogy irtam"), mert a cimzett
    tobbnyire NEM latta (spam, szures). Ugy fogalmazz, mintha ez lenne az elso
    -- ezert van ujra bemutatkozas, nem "megint en vagyok" nyitas.
    Uj szog: nem a partner LETE a kerdes, hanem a kapacitasa. Szemelyes
    megfigyeleskent fogalmazva ("azt latom"), nem "nem X, hanem Y" ellentetpar
    -- az utobbi tipikus copywriter-minta, nem elo beszed.
    """
    body = f"""{_greeting_informal(lead)}

Szoftverfejlesztőként azt látom, hogy ügynökségeknél általában nem a fejlesztő partner hiánya a gond, hanem amikor jön egy projekt, a meglévő fejlsztő épp foglalt.

Nálatok is előfordul ez?

{_unsubscribe()}

{_signature_informal()}"""
    return {"subject": "Gyors kérdés a fejlesztésről", "body": body, "template": "follow_up_1"}


def agency_follow_up_2(lead: dict) -> dict:
    """3. level, az EREDETI utan FU2_DELAY_DAYS nappal.

    Ez a szekvencia utolso darabja. FIGYELEM: ha kesobb megis kuldesz
    utankovetest, akkor ITT NE IRD, hogy "utoljara irok". A jelenlegi szoveg
    szandekosan nem igeri ezt.

    Hasznos gondolat ellenszolgaltatas nelkul: valami, amit akkor is
    hasznalhat, ha sosem lesz belole kozos munka. Ez az, ami valaszt hoz.

    Humanizalasi javitas (2026-09-04): a korabbi zaromondat ("azzal tobbet
    nyertek, mint barmelyik technikai dontessel") altalanos tanulsagkent
    hangzott -- pontosan az a fajta "es ez azt jelenti, hogy..." lezaras, ami
    egy AI-irt szoveget lelepez. Cserelve egyszeru, konkret javaslatra.
    """
    body = f"""{_greeting_informal(lead)}

Fejlesztőként a legtöbb csúszást ügynökségi projekteknél nem is a kód okozza, hanem hogy a tartalom — szövegek, képek, adatok — mindig később készül el, mint maga a felület.

Egy dolog szokott ezen sokat segíteni: már a projekt elején kérni egy konkrét listát a hiányzó tartalmakról, határidővel.

Ha valaha aktuális lesz egy fejlesztő partner, szóljatok nyugodtan.

{_unsubscribe()}

{_signature_informal()}"""
    return {"subject": "Amikor nem a kód csúsztat", "body": body, "template": "follow_up_2"}


# ─── Kampanyok ─────────────────────────────────────────────────────────────
# A terv "Offer arbitration" fejezete szerint egy ceg EGYETLEN kampanyba kerul,
# es engine-enkent mas a CTA. A sender.build_plan a lead `campaign` mezoje
# alapjan valaszt innen sablonkeszletet.
#
# FONTOS: minden kampany ugyanazt a harom `template` azonositot adja vissza
# ("cold" / "follow_up_1" / "follow_up_2"), mert a sender._stage_of ezekbol
# vezeti le a szekvencia-fokot. Ez helyes: egy cim egy kampanyhoz tartozik,
# tehat nincs utkozes. Uj kampanyhoz UJ FUGGVENYEK kellenek, nem uj azonositok.
#
# Uj kampany felvetele: irj harom fuggvenyt, es vedd fel ide egy sorral.
# ═══════════════════════════════════════════════════════════════════════════
# HALOTT FEJLESZTO kampany (8.2)  --  ⚠️ VAZLAT, A SZOVEGET A FELHASZNALO IRJA
#
# A szoveg a SCRAPER-PLAN.md 8.2 fejezetenek javaslatabol indul. NE kuldd ki
# addig, amig el nem olvastad es at nem irtad a sajat hangodra.
#
# MIERT MAS EZ, MINT AZ UGYNOKSEGI KAMPANY:
# ott partnert keresel (kollegialis, tegezo), itt egy KKV-t szolitasz meg,
# akinek problemaja van (magazo, tisztelettudo). Ugyanaz a sablon nem mukodik
# mindketto helyett -- ezert van kulon kampany.
#
# A `personalization` mezobe a scraper a fejleszto nevet tartalmazo mondatot
# irja (pl. "a weboldalukat annak idejen az Infiniteq keszitette").
#
# ⚠️ A LEGFONTOSABB: ebben a kampanyban a level SZO SZERINT tartalmazza egy
# masik ceg nevet. Ha az felismeres teved, az nem apro pontatlansag, hanem
# kinos. Ezert a 8.2 enrichment minden DEAD talalatat EMBER nezi at:
#     ./leadgen.sh report --signal dead_dev
# ═══════════════════════════════════════════════════════════════════════════

def deadev_cold(lead: dict) -> dict:
    """1. level. Kerdessel zarul, nem ajanlattal -- hogy a cimzett
    elgondolkodjon, ne vedekezzen."""
    body = f"""{_greeting(lead)}

Szoftver és webfejlesztő vagyok, és {_personalization(lead, "feltűnt, hogy a weboldalukat annak idején egy másik cég készítette, amely úgy tűnik, azóta már nem elérhető")}.

Kihez fordulnak most, ha valamit módosítani kell az oldalon, vagy elromlik valami?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Weboldal karbantartása", "body": body,
            "template": "cold"}


def deadev_follow_up_1(lead: dict) -> dict:
    """2. level. ONALLO -- ne hivatkozz az elozore, a cimzett tobbnyire
    NEM latta.

    Humanizalasi javitas (2026-09-04): a korabbi "Nem surgetni szeretnem --
    csak jelezni" egy tagado-fragmentumos nyitas volt, ami szo szerint
    (mas-mas szoveggel) 3 masik sablonban is megjelent a fajlban -- ez
    gepi ismetlodesi minta, nem tudatos stilus. Egyenes allitasra cserelve.
    """
    body = f"""{_greeting(lead)}

Weboldal-karbantartással és -fejlesztéssel foglalkozom, és időnként megkeresek cégeket, akiknek nincs jelenleg fejlesztő partnerük.

Ha egyszer elakadnak valamiben az oldalon, jó, ha van kihez fordulni.

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Weboldal karbantartás", "body": body,
            "template": "follow_up_1"}


def deadev_follow_up_2(lead: dict) -> dict:
    """3. level. NEM igerunk "utoljara irok"-ot, ha megis irnank -- ez
    valos ugyfelpanaszt eredmenyezett korabban.

    Humanizalasi javitas (2026-09-04): a "Utolso kerdes a temaban" nyitas
    betuszerint 3 kulonbozo kampanyban ismetlodott -- lasd ops_pain_follow_up_2
    es webshop_follow_up_2. Itt raviditve, a masik kettonel mas megfogalmazassal,
    hogy ne egyetlen fordulat szoljon mindharom kampanybol.
    """
    body = f"""{_greeting(lead)}

Egy utolsó kérdés: van most valaki, aki a weboldalukat kezeli?

Ha van, hagyják nyugodtan figyelmen kívül ezt a levelet. Ha nincs, szívesen ránézek egyszer.

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Van most fejlesztőjük?", "body": body,
            "template": "follow_up_2"}


# ═══════════════════════════════════════════════════════════════════════════
# OPERATIONAL PAIN kampany  --  ⚠️ VAZLAT, A SZOVEGET A FELHASZNALO IRJA
#
# Cimzett: egy KKV, aki olyan poziciót hirdet, aminek a munkakore nagyreszt
# adminisztracio es koordinacio (szervizkoordinator, diszpecser). A jel az,
# hogy naluk valoszinuleg Excelben es papiron megy a munka.
#
# ⚠️ A `personalization` mezoben itt AI-GENERALT mondat all, ami a hirdetes
# egy SZO SZERINTI idezetebol keszult (evidence grounding). Ha az idezet nem
# volt ellenorizheto, a mezo URES -> a sablon sajat, altalanos mondatara esik
# vissza. A level ilyenkor gyengebb, de SOSEM teves.
#
# HANGNEM: magazo. Nem partnert keresunk (mint az ugynoksegi kampanyban),
# hanem egy cegvezetot szolitunk meg, akinek problemaja van.
#
# ⚠️ A TARGYAK SZANDEKOSAN SEMLEGESEK ES HIVATALOSAK (felhasznaloi dontes,
# 2026-09-09). Fonevi szerkezet, ige es kerdojel nelkul -- ugy neznek ki, mint
# egy iratcim, nem mint egy marketing-hook:
#
#     cold          Munkafolyamatok szoftveres tamogatasa
#     follow_up_1   Ismetlodo adminisztrativ feladatok
#     follow_up_2   Manualis folyamatok automatizalasa
#
# NE "javitsd" oket kerdesre vagy toredek-mondatra ("Ami most Excelben van").
# B2B-ben a hivatalos regiszter a cel, nem a kivancsisagkeltes. A harom targy
# egymastol is kulonbozik: ugyanaz a cimzett kapja mindharmat, nehany nap
# kulonbseggel.
#
# NE HIVATKOZZ AZ ALLASHIRDETESRE NYERSEN. A "lattam, hogy hirdettek egy
# allast" mondat megfigyelt-erzest kelt. A personalization mondat a
# FELADATOKROL szol, nem arrol, hogy figyeljuk oket.
# ═══════════════════════════════════════════════════════════════════════════

def ops_pain_cold(lead: dict) -> dict:
    """1. level. Kerdessel zarul, nem ajanlattal."""
    hivatkozas = _ad_reference(
        lead,
        'A profession.hu-n láttam {nevelo} {cim} pozícióra kiírt hirdetésüket.',
        "A profession.hu-n láttam az egyik álláshirdetésüket.")
    body = f"""{_greeting(lead)}

{hivatkozas} {_personalization(lead, "A leírás alapján sok kézi adminisztráció tartozik ehhez a munkakörhöz.")}

Egyedi belső rendszereket fejlesztek leginkább kis- és középvállalatoknak, pontosan az ilyen kézi, több helyen vezetett folyamatok kiváltására.

Nagyjából mennyi idő megy el naponta ezekre a feladatokra?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Munkafolyamatok szoftveres támogatása", "body": body,
            "template": "cold"}


def ops_pain_follow_up_1(lead: dict) -> dict:
    """2. level. ONALLO -- a cimzett tobbnyire NEM latta az elsot.

    Humanizalasi javitas (2026-09-04): "Nem egy nagy projektre gondolok."
    tagado-fragmentumos kulon mondat volt -- ugyanaz a minta, mint a
    deadev_follow_up_1 es webshop_follow_up_1 korabbi valtozataban. Egybefuzve
    a kovetkezo mondattal, tagadas nelkul.
    """
    hivatkozas = _ad_reference(
        lead,
        'A profession.hu-n láttam, hogy {nevelo} „{cim}" pozícióra keresnek munkatársat.',
        "A profession.hu-n láttam az egyik álláshirdetésüket.")
    body = f"""{_greeting(lead)}

{hivatkozas}

Sok cégnél vannak olyan napi feladatok, amiket még mindig kézzel végeznek: Excel-táblák vezetése, adatok másolgatása, ügyfelek nyomon követése vagy különböző adminisztrációs feladatok.

Ezek közül sok automatizálható vagy egy egyszerű belső rendszerrel kiváltható, és már egyetlen folyamat rendbetétele is sok időt spórolhat.

Van Önöknél olyan visszatérő feladat, amire úgy érzi, hogy feleslegesen sok idő megy el?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Ismétlődő adminisztratív feladatok", "body": body,
            "template": "follow_up_1"}


def ops_pain_follow_up_2(lead: dict) -> dict:
    """3. level. NEM igerunk "utoljara irok"-ot."""
    body = f"""{_greeting(lead)}

Még egy kérdés a témában: van Önöknél olyan visszatérő adminisztráció vagy manuális feladat, amit szívesen automatizálnának akár AI használatával, vagy nélküle?

Akár egy egészen apró dologra is gondolok, ami nap mint nap feleslegesen viszi az időt.

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Manuális folyamatok automatizálása", "body": body,
            "template": "follow_up_2"}


# ═══════════════════════════════════════════════════════════════════════════
# WEBSHOP KINOVES kampany (8.3)  --  ⚠️ VAZLAT, A SZOVEGET A FELHASZNALO IRJA
#
# Cimzett: egy ceg, akinek a webshopja DOBOZOS platformon fut (Shoprenter,
# Unas, Shopify, Wix, WooCommerce), es az arbevetele mar akkora, hogy
# valoszinuleg utkozik a platform korlataiba.
#
# ⚠️ A TERV KIFEJEZETT FIGYELMEZTETESE: "Ne mondd, hogy rossz a platformjuk."
# Sokan tudatosan es elegedetten hasznaljak, es gyakran igazuk is van. A
# tamadas azonnal vedekezest valt ki. Ezert:
#
#   - nem migraciot ajanlunk, hanem a KONKRET KORLATRA kerdezunk ra
#   - a pitch KIEGESZITES, nem csere (kisebb elkotelezodes -> konnyebb igen)
#
# ⚠️ ES AMI SOHA NEM KERULHET A LEVELBE: AZ ARBEVETEL. A szam a mi
# rangsorolasunk bemenete. Leirva azt uzenne, hogy a cimzett penzugyi
# adatait bogaraszszuk -- ez a leggyorsabb ut a torles gombhoz. A
# personalization mondat ezert csak a PLATFORMOT emliti, a merethez pedig
# altalanositva nyulunk ("ilyen forgalomnal").
# ═══════════════════════════════════════════════════════════════════════════

def webshop_cold(lead: dict) -> dict:
    """1. level. Kerdessel zarul, nem ajanlattal."""
    body = f"""{_greeting(lead)}

Egyedi webes rendszereket fejlesztek kis- és középvállalatoknak.

{_personalization(lead, "Láttam, hogy dobozos platformon fut a webshopjuk.")}

Ilyen forgalomnál a leggyakoribb, hogy az egyedi árazás vagy a rendszerek közti integráció kezd szűk keresztmetszet lenni.

Önöknél ez okoz most fejfájást, vagy megoldották valahogy?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Egyedi árazás és integráció", "body": body,
            "template": "cold"}


def webshop_follow_up_1(lead: dict) -> dict:
    """2. level. ONALLO -- a cimzett tobbnyire NEM latta az elsot.

    Humanizalasi javitas (2026-09-04): "Nem platformcseret jelent." kulon
    tagado-fragmentum volt -- ugyanaz az ismetlodo minta, mint a masik ket
    kampany korabbi valtozataban. A reassurance most a kovetkezo mondatba
    olvad, tagadas nelkul.
    """
    body = f"""{_greeting(lead)}

Webshopok mellé építek olyan kiegészítő rendszereket, amiket a platform maga nem tud: egyedi B2B árazás, készlet- és számlázó integráció, viszonteladói felület.

A meglévő webshop marad, csak mellé kerül, ami hiányzik belőle.

Van most ilyen igény Önöknél?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Ami a platformból hiányzik", "body": body,
            "template": "follow_up_1"}


def webshop_follow_up_2(lead: dict) -> dict:
    """3. level. NEM igerunk "utoljara irok"-ot.

    Humanizalasi javitas (2026-09-04): a nyitas "Egy dolog meg"-re valtozott,
    hogy ne az "Utolso kerdes a temaban" harmadik szo szerinti eloforduljon
    -- lasd deadev_follow_up_2 es ops_pain_follow_up_2.
    """
    body = f"""{_greeting(lead)}

Egy dolog még: van olyan folyamat a webshop körül, amit most kézzel oldanak meg, mert a platform nem tudja?

Ha nincs, akkor jól működik, ami van — ez is egy válasz.

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Amit kézzel oldanak meg", "body": body,
            "template": "follow_up_2"}


# ═══════════════════════════════════════════════════════════════════════════
# OPS LOOKALIKE kampany  --  ⚠️⚠️ VAZLAT, A SZOVEGET A FELHASZNALO IRJA
#
# Cimzett: egy KKV, akit AZERT talaltunk meg, mert ugyanabban a szakmaban
# van, mint egy masik ceg, akinek ISMERJUK a mukodesi problemajat (az
# `ops_pain` allashirdetesebol).
#
# ⚠️⚠️ AMIBEN EZ A KAMPANY MINDEN MASTOL KULONBOZIK -- OLVASD EL, MIELOTT
# ATIROD A SZOVEGET:
#
#     ERROL A CEGROL SEMMIT NEM TUDUNK.
#
# Az `ops_pain` levele hivatkozhat a hirdetesukre, mert az RoLUK szol. A
# `dead_dev` hivatkozhat a fejlesztojukre, mert azt a sajat oldalukon
# talaltuk. ITT NINCS ILYEN. A fajdalom egy MASIK ceg hirdetesebol szarmazo
# FELTETELEZES.
#
# EBBOL HAROM SZABALY KOVETKEZIK A SZOVEGRE:
#
#   1. SOHA NE ALLITSD, HOGY NALUK EZ A PROBLEMA VAN. Tilos: "Onoknel
#      biztosan kezzel megy a diszpecseles." Ez tipp, tenykent eladva -- es
#      ha nem talal, a hatas nem semleges, hanem NEGATIV: a cimzett azonnal
#      latja, hogy gepi.
#
#   2. A SZAKMAI MEGFIGYELES ALTALANOSKENT MONDHATO KI. Ez igaz allitas, es
#      megis relevans: "Sok hasonlo profilu cegnel latom, hogy..." A cimzett
#      maga donti el, hogy ra igaz-e.
#
#   3. A SZEMELYES RESZ CSAK A SAJAT WEBOLDALUKBOL JOHET. Ezt a
#      `personalization` mezo hozza majd (AI + evidence grounding, mint a
#      tobbi kampanynal). AMIG AZ NINCS KESZ, minden level a lenti tartalek-
#      mondatra esik vissza -- ezert kell, hogy az onmagaban is megalljon.
#
# HANGNEM: magazo. Cegvezetot szolitunk meg, nem szakmai partnert.
#
# ⚠️ NE HIVATKOZZ ARRA, HOGY "RATALALTUNK" VAGY "KERESTUNK". A "rakerestem
# az onok szakmajara" mondat megfigyelt-erzest kelt, es raadasul elarulja,
# hogy semmi konkretat nem tudunk roluk.
# ═══════════════════════════════════════════════════════════════════════════

def lookalike_cold(lead: dict) -> dict:
    """1. level. Kerdessel zarul, nem ajanlattal.

    ⚠️ A tartalek-mondat SZANDEKOSAN altalanos ervenyu ("sok cegnel"), nem
    allitas a cimzettrol. Ez a mondat megy ki mindaddig, amig a
    `personalization` AI-mondat el nem keszul.

    # {_personalization(lead, "Több kis- és középvállalatnál láttam már, hogy gyakran olyan feladatok viszik el a napot, amelyek könnyen rendszerbe vihetők, vagy automatizálhatók és nincs szükség kézi feldolgozásra.")}
    """
    body = f"""{_greeting(lead)}

{_personalization(lead, "Több kis- és középvállalatnál láttam már, hogy a napi feladatok közé gyakran ismétlődő folyamatok vagy egyszerűen automatizálható lépések is bekerülnek.")}

Egyedi belső rendszereket fejlesztek leginkább kis- és középvállalatoknak, pontosan az ilyen kézi, több helyen vezetett folyamatok kiváltására.

Nagyjából mennyi idő megy el naponta ezekre a feladatokra?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Munkafolyamatok szoftveres támogatása", "body": body,
            "template": "cold"}


def lookalike_follow_up_1(lead: dict) -> dict:
    """2. level. ONALLO -- a cimzett tobbnyire NEM latta az elsot.

    ⚠️ SZERKEZETILEG MASKENT EPUL FEL, mint az elso: ott megfigyeles ->
    bemutatkozas -> kerdes, itt pelda -> kovetkezmeny -> kerdes. A 2026-09-04-i
    humanizalasi tanulsag szerint az ismetlodo mondatszerkezet az, ami
    gepiesse tesz egy sorozatot, nem a szohasznalat.
    """
    body = f"""{_greeting(lead)}

A legtöbb cégnél nem egy nagy rendszer hiányzik, hanem három-négy apróság: egy táblázat, amit ketten vezetnek, egy e-mail-fiók, amiből kézzel másolnak át adatokat, és egy határidő, amit valakinek fejben kell tartania.

Külön-külön mindegyik elviselhető. Együtt viszont ezek adják a napi zűrzavart, és ezek azok, amiket a leggyorsabban ki lehet váltani.

Van Önöknél ilyen visszatérő feladat, amire úgy érzi, feleslegesen sok idő megy el?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Három apróság, ami együtt sok", "body": body,
            "template": "follow_up_1"}


def lookalike_follow_up_2(lead: dict) -> dict:
    """3. level. Rovid. NEM igerunk "utoljara irok"-ot.

    ⚠️ A MASODIK BEKEZDES NEM ISMETELHETI A LEIRATKOZO SORT. Az elso valtozat
    "ha most nem aktualis, hagyja figyelmen kivul" volt -- az `_unsubscribe()`
    viszont mar kiirja, hogy "Amennyiben ez most nem aktualis, jelezzen vissza
    roviden". A ketto egymas utan ugyanazt mondta ketszer, ket bekezdesben.
    A sablonokat EGYUTT kell nezni a kozos elemekkel, nem onmagukban.
    """
    body = f"""{_greeting(lead)}

Egy utolsó kérdés: van most olyan visszatérő folyamat Önöknél, aminek a rendbetétele érezhetően könnyítene a napi munkán?

Ha van, szívesen ránézek egyszer, és megmondom, mennyi munka lenne.

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Van most ilyen folyamat?", "body": body,
            "template": "follow_up_2"}


# ═══════════════════════════════════════════════════════════════════════════
# WEBOLDAL-AUDIT: HAROM KAMPANY  --  ⚠️ VAZLAT, A SZOVEGET A FELHASZNALO IRJA
#
# Cimzett: KISVALLALKOZO, akinek van weboldala. Google-keresessel talaltuk meg
# (a sajat szakmajara, a sajat varosaban), es a MAR LETOLTOTT oldalabol mertuk
# meg, mi a baja vele (`leadgen/webaudit.py`).
#
# Harom kulon sablonkeszlet, mert harom kulon problemarol van szo:
#
#   seo_gap       a 2. (vagy hatrabbi) talalati oldalon all a sajat szakmajara
#   web_modern    elavult az oldal (nem mobilbarat, regi rendszer, Flash...)
#   web_funkciok  nincs rajta ajanlatkero / kalkulator / idopontfoglalas
#
# ⚠️ NEGY SZABALY, AMI MINDHAROMRA VONATKOZIK -- ATIRASKOR IS TARTSD MEG:
#
# 1. A NYITOMONDAT MERT TENY, NEM VELEMENY. A `personalization` mezot a
#    `webaudit.py` allitja elo, es minden alakja visszakereshetо a
#    `companies.audit_evidence` mezoben. NE ird at ugy, hogy allitas legyen
#    belole ("rossz a SEO-juk") -- a mert teny a level egyetlen hitele.
#
# 2. "NEM TALALTAM", SOHA NEM "NINCS". A hianyt (urlap, kalkulator) csak
#    arrol mondhatjuk ki, AMIT LATTUNK: az urlap lehet JS-bol betoltve vagy
#    egy be nem jart aloldalon. Ha a cimzett tudja, hogy van neki, a "nem
#    talaltam" meg mindig igaz mondat -- a "nincs" viszont hazugsag, es
#    ezzel az egesz level hitelet viszi.
#
# 3. NE IGERJ HELYEZEST. "Elso oldalra viszem" -- ezt senki nem tudja
#    garantalni, es a cimzett mar hallotta tizszer. A SEO-levelben az
#    allitas az, hogy MA hol all, nem az, hogy hol lesz.
#
# 4. NE MINOSITSD AZ OLDALT. "Regimodi", "csunya", "elavult" -- ezek
#    tamadasok, es vedekezest valtanak ki (ugyanaz a lecke, mint a 8.3
#    webshop-kampanynal: "Ne mondd, hogy rossz a platformjuk"). A tenyt
#    mondd ki (telefonon kicsinyitve jelenik meg), a kovetkeztetest bizd ra.
#
# 5. ⚠️ A SEO-LEVEL FELMEREST AJANL, NEM SEO-SZOLGALTATAST. A
#    SZOLGALTATASOK.md kimondott korlatja: "keresooptimalizalas AZ ALTALAM
#    KESZITETT weboldalakhoz", es "tovabbi SEO-modositas csak elozetes
#    technikai felmeres utan vallalhato". Egy IDEGEN oldalra igert SEO tehat
#    TEVES IGERET lenne -- ezert a `seo_gap` level a 2. oldali helyezest
#    BIZONYITEKKENT hasznalja, az ajanlata viszont a felmeres (es azon at a
#    felujitas), nem maga a SEO-munka. Ezt atirasnal is tartsd meg.
#
# HANGNEM: magazo. Cegvezetot / egyeni vallalkozot szolitunk meg, nem
# szakmai partnert (az `agency_partner` az egyetlen tegezo kampany).
# ═══════════════════════════════════════════════════════════════════════════

def seo_cold(lead: dict) -> dict:
    """1. level. A tartalek-mondat SZANDEKOSAN nem hivatkozik keresesre.

    Ha a `personalization` mezo ures (kezzel felvett sor, regi leads.csv),
    nem allithatjuk, hogy a 2. oldalon vannak -- azt a mondatot a mert
    helyezes alapozza meg. Ilyenkor altalanos, de igaz mondat megy ki.
    """
    body = f"""{_greeting(lead)}

{_personalization(lead, "A legtöbb helyi vállalkozásnál a keresőből jönne a legolcsóbb érdeklődő, mégis ez az a csatorna, ami a leghamarabb marad magára.")}

Weboldalakat fejlesztek vállalkozásoknak, és ennek részeként mindig megnézem, min múlik egy oldal keresési helyezése. Sokszor néhány konkrét, javítható dolgon.

Fontos Önöknek, hogy a keresőből is érkezzen megkeresés, vagy jelenleg máshonnan jönnek az ügyfelek?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "A keresőtalálatok között", "body": body,
            "template": "cold"}


def seo_follow_up_1(lead: dict) -> dict:
    """2. level. ONALLO -- a cimzett tobbnyire NEM latta az elsot.

    ⚠️ MASKEPP EPUL FEL, mint az elso (megfigyeles -> ajanlat -> kerdes):
    itt pelda -> kovetkezmeny -> kerdes. Az ismetlodo mondatszerkezet az, ami
    gepiesse tesz egy sorozatot (2026-09-04-i tanulsag).
    """
    body = f"""{_greeting(lead)}

Aki a szolgáltatásukat keresi, jellemzően az első öt-hat találatból választ. A második oldalra nagyon kevesen lapoznak át, így az ott szereplő vállalkozások jórészt csak azoktól kapnak megkeresést, akik név szerint rájuk keresnek.

A különbség sokszor nem a hirdetési kereten múlik, hanem azon, hogy az oldal mennyire érthető a kereső számára: mi a címe, mi szerepel rajta, és megtalálható-e egyáltalán az összes szolgáltatásuk.

Megnézzem egyszer, hogy Önöknél min múlik?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Miért nem jönnek a keresőből", "body": body,
            "template": "follow_up_1"}


def modern_cold(lead: dict) -> dict:
    """1. level. ⚠️ A TENY MEGY KI, A MINOSITES NEM.

    A nyitomondat azt mondja el, amit a latogato LAT (telefonon kicsinyitve
    jelenik meg), nem azt, hogy az oldal regi vagy csunya.
    """
    body = f"""{_greeting(lead)}

{_personalization(lead, "A legtöbb érdeklődő ma telefonról nyitja meg először egy vállalkozás oldalát.")}

Weboldalakat fejlesztek vállalkozásoknak. Ilyen esetben először mindig azt érdemes megnézni, hogy a meglévő oldal javítható-e ésszerűen, vagy már egy nagyobb átdolgozás lenne célszerűbb.

Volt már szó Önöknél arról, hogy az oldalt megújítsák?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Az oldaluk telefonon", "body": body,
            "template": "cold"}


def modern_follow_up_1(lead: dict) -> dict:
    """2. level. ONALLO. Szerkezet: pelda -> kovetkezmeny -> kerdes."""
    body = f"""{_greeting(lead)}

Egy régebbi oldalnál ritkán a kinézet az első probléma. Előbb jön, hogy telefonon nehéz rajta bármit elolvasni, hogy a böngésző nem biztonságosnak jelöli, vagy hogy a tartalmat már senki nem tudja frissíteni rajta.

A látogató ebből annyit lát, hogy nem érdemes tovább olvasni, és visszalép a találatokhoz.

Van most olyan része az oldalnak, ami Önöket is zavarja?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Amit a látogató lát", "body": body,
            "template": "follow_up_1"}


def funkciok_cold(lead: dict) -> dict:
    """1. level. ⚠️ A HIANY "NEM TALALTAM" ALAKBAN -- lasd a fejlec 2. pontjat.

    ⚠️ AZ AJANLAT 2026-09-14 OTA TAGABB. A korabbi szoveg azt irta, hogy "nem
    nagy rendszert, hanem azt az egy-ket lepest" -- ez TEVES allitas volt az
    ajanlatrol. A felhasznalo KISVALLALKOZASNAK nagyobb rendszert is keszit;
    az `ops_` kampanyokat nem a rendszer-fejlesztes miatt zarta le, hanem mert
    a kozep- es nagyvallalati kor nem erdekli.
    """
    body = f"""{_greeting(lead)}

{_personalization(lead, "Ma már az érdeklődők nagy része továbbmegy a következő találatra, ha nem tud azonnal elintézni valamit az oldalon.")}

Webes rendszereket, alkalmazásokat és automatizációkat fejlesztek vállalkozásoknak. Van, hogy ez egy ajánlatkérő űrlap vagy árkalkulátor, máskor készletnyilvántartó rendszer, ügyfélportál vagy az ismétlődő adminisztráció automatikus elvégzése. Igény esetén akár AI automatizálással is.

Lenne olyan munkafolyamat, amit szívesen egyszerűsítenének vagy automatizálnának?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Munkafolyamatok szoftveres támogatása", "body": body,
            "template": "cold"}


def funkciok_follow_up_1(lead: dict) -> dict:
    """2. level. ONALLO -- a cimzett tobbnyire NEM latta az elsot.

    ⚠️ SZERKEZETILEG MASKENT EPUL FEL, mint az elso (megfigyeles -> ajanlat ->
    kerdes): itt pelda -> kovetkezmeny -> kerdes. Az ismetlodo mondatszerkezet
    az, ami gepiesse tesz egy sorozatot (2026-09-04-i tanulsag).
    """
    body = f"""{_greeting(lead)}

Egy ajánlatkérő vagy foglalási felület általában nem azért éri meg, mert szebb, hanem mert kevesebb telefonhívást jelent. Az érdeklődő előre megadja, amit tudni kell róla, és csak az keresi meg Önöket, akinek belefér.

Ugyanez igaz a nagyobb rendszerekre is: ha a megrendeléseket, az időpontokat vagy a készletet ma több helyen vezetik, azt egy közös felület ki tudja váltani.

Van olyan adat Önöknél, amit naponta többször kell kikeresni vagy átmásolni?

{_unsubscribe(magazo=True)}

{_signature()}"""
    return {"subject": "Kevesebb telefon", "body": body,
            "template": "follow_up_1"}


CAMPAIGNS: dict[str, tuple] = {
    "agency_partner": (agency_cold, agency_follow_up_1, agency_follow_up_2),
    # ⚠️ VAZLAT -- a szoveget a felhasznalo irja at, mielott elesbe menne.
    "dead_dev": (deadev_cold, deadev_follow_up_1, deadev_follow_up_2),
    "ops_pain": (ops_pain_cold, ops_pain_follow_up_1, ops_pain_follow_up_2),
    "webshop_growth": (webshop_cold, webshop_follow_up_1, webshop_follow_up_2),
    # ⚠️ VAZLAT -- a szoveget a felhasznalo irja at, mielott elesbe menne.
    # A kampany EZERT nincs a contract.APPROVED_CAMPAIGNS-ben.
    "ops_lookalike": (lookalike_cold, lookalike_follow_up_1,
                      lookalike_follow_up_2),
    # ⚠️ VAZLAT MINDHAROM -- a szoveget a felhasznalo irja at, mielott elesbe
    # menne. EZERT nincsenek benne a contract.APPROVED_CAMPAIGNS listaban.
    #
    # A `web_audit` engine placeholder kampanya (`web_audit`) SZANDEKOSAN
    # nincs itt: az csak azt jeloli, hogy a ceg meg nem ment at az auditon.
    # Level sosem rendereldik belole.
    #
    # ⚠️ EZ A HAROM KAMPANY KET SABLONBOL ALL, NEM HAROMBOL -- felhasznaloi
    # dontes (2026-09-14): "az uj kampanyokban csak 1 followup legyen".
    #
    # A `templates.LADDER` 2026-09-10 ota amugy is ket foku, tehat harmadik
    # level EGYIK kampanybol sem megy ki. A kulonbseg: a REGI kampanyoknal a
    # harmadik sablon SZANDEKOSAN bent maradt (a mar kikuldott harmadik
    # levelek nyoma igy ertelmezheto), az UJAKNAL viszont sosem ment ki ilyen
    # level -- ott a sablon csak felreertes forrasa lenne.
    "seo_gap": (seo_cold, seo_follow_up_1),
    "web_modern": (modern_cold, modern_follow_up_1),
    "web_funkciok": (funkciok_cold, funkciok_follow_up_1),
}

DEFAULT_CAMPAIGN = "agency_partner"


def for_campaign(name: str | None) -> tuple:
    """(cold, follow_up_1, follow_up_2) az adott kampanyhoz.

    Ismeretlen vagy ures ertek eseten a DEFAULT_CAMPAIGN-re esik vissza --
    NEM dob hibat. Indok: egy elgepelt kampanynev miatt ne alljon meg a
    kikuldes, es ne maradjon ki egy lead. A visszaeses a naploban latszik
    (a sender kiirja, melyik sablont hasznalja).
    """
    return CAMPAIGNS.get((name or "").strip(), CAMPAIGNS[DEFAULT_CAMPAIGN])


# Visszafele kompatibilitas: a modul szintu nevek az alapertelmezett kampanyra
# mutatnak, hogy a LADDER es barmely kulso hivas valtozatlanul mukodjon.
cold, follow_up_1, follow_up_2 = CAMPAIGNS[DEFAULT_CAMPAIGN]


# A letra sorrendje. Uj fokot ide vegy fel, es allitsd be a napokat a
# config.py-ban. Minden fok az EREDETI cold datumatol szamit.
#
# !! A HARMADIK LEVEL 2026-09-10 OTA NEM MEGY KI (felhasznaloi dontes).
#
# A SZOVEGE SZANDEKOSAN BENT MARAD (`follow_up_2`, `CAMPAIGNS`): a
# visszakapcsolas igy egyetlen sor, es a mar KIKULDOTT harmadik levelek
# nyoma sem valik ertelmezhetetlenne. A `sender._stage_of` ugyanis a
# `sent.csv` `template` mezoibol vezeti le a fokot, es tovabbra is
# felismeri a `follow_up_2`-t -- aki mar megkapta, "done" marad.
#
# AKI MOST FOLYAMATBAN VAN:
#   cold fokon        -> kap meg egy follow_up_1-et, aztan vege
#   follow_up_1 fokon -> nem kap tobbet (nincs kovetkezo fok a letran)
#   follow_up_2 fokon -> mar eddig is "done" volt
#
# Ez tehat NEM igenyel adatmigraciot: a letra rovidulese magatol hat.
LADDER = [
    ("cold", 0, cold),
    ("follow_up_1", config.FU1_DELAY_DAYS, follow_up_1),
]
