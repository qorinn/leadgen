# Terv — több megszólítási ok a kisvállalkozói kampányhoz

*Készült: 2026-09-11. Státusz: **terv, nincs implementálva**. A megépült rész
leírása: [HOGYAN-HASZNALD.md](../HOGYAN-HASZNALD.md) 20. folyamat.*

---

## Miért van szükség erre

A `web_audit` engine egy Google-keresés **első két találati oldalát** hozza be,
ez keresésenként ~20 cég. A megépült három szög (SEO-hiány, elavult oldal,
hiányzó üzleti funkciók) ebből nem fedi le mindet — és amit nem fed le, azért
**már fizettünk**: a keresésért, a weboldal letöltéséért és a feldolgozásáért.

**Mérés (2026-09-11, 60 már letöltött cég a saját adatbázisunkból):**

| Ha a cég a 2. találati oldalon lenne | Ha az 1. találati oldalon lenne |
|---|---|
| 52 megszólítható, 0 kiesik | 18 megszólítható, **34 kiesik (65%)** |

Egy valódi, 20 találatos keresésnél nagyjából fele-fele az arány, tehát a
becslés: **20 cégből 13–14 megszólítható, 6–7 kiesik.**

⚠️ **A minta torzít:** a mért 60 cég ügynökség és HR-cég, nem a kampány
célcsoportja (helyi kisvállalkozás). A valódi arány az első éles futás után
mérhető — addig ez a szám irány, nem tény.

> **Frissítés (2026-09-14):** a lenti 2. pont helyett a **funkciók szögének
> iparág-tudatos kiszélesítése** valósult meg (`engines.IPARAG_FUNKCIOK`), és
> ez a kiesés nagy részét megoldotta: a 300 szög nélküli cégből **143 vált
> megszólíthatóvá**, a `web_funkciok` kampány 83-ról 224 kész leadre nőtt.
> A lenti sorrend többi pontja változatlanul érvényes; a legnagyobb még
> hiányzó szög a **mért betöltési sebesség** (1. pont).

**Amiért a kiesés nem tragédia:** a cég nem vész el. `scored` állapotba kerül
`audit_no_angle` címkével, minden jelével együtt. Ha egy új szög bekerül, egy
`./leadgen.sh webaudit --all` futás visszahozza őket — **újabb fizetés nélkül**.
Ezért éri meg a szögeket később, egyesével hozzáadni.

---

## A jelöltek, sorrendben

A sorrend három dolgot mérlegel: **mennyibe kerül**, **mennyire bizonyítható**
(vagyis kimondható-e egy levélben anélkül, hogy tévedhetnénk), és **van-e rá
eladható szolgáltatás** a [SZOLGALTATASOK.md](../SZOLGALTATASOK.md) szerint.

### 1. Mért betöltési sebesség  *(PageSpeed Insights API)*

**A jel:** a Google saját API-ja megméri, mennyi idő alatt jelenik meg az oldal
mobilon. Ingyenes, napi 25 000 lekérés.

**Miért ez az első:** ez az egyetlen szög, ami **számot** ad a levélbe, és a
számot nem mi találtuk ki, hanem a Google mérte. „Mobilon 4,2 másodperc, mire
megjelenik az első tartalom" — ezt nem lehet vitatni, és mindenki érti.
Minden cégre értelmezhető, tehát a lefedettséget egy csapásra megemeli.

**Amit eladunk:** felújítás, képoptimalizálás, tárhely-váltás.

**Kockázat:** a mérés ingadozik. Csak akkor szabad kimondani, ha két mérés is
ugyanazt hozza, és csak a küszöb feletti esetekben (pl. 4 másodperc felett).
A szám a levélben **kerekítve**, „nálam most ennyi jött ki" formában.

**Munka:** ~fél nap. Új modul (`leadgen/pagespeed.py`), API-kulcs a `.env`-be,
az eredmény a `companies` egy új oszlopába, cache-sel (nem mérünk újra napi
szinten).

---

### 2. Összehasonlítás azokkal, akik előrébb vannak  *(a már megvett adatból)*

**A jel:** ugyanabból a keresésből **mind a 20 cég oldalát letöltjük**. Tehát
ingyen tudjuk, hogy az előrébb lévőknél mi van meg, ami ennél a cégnél nincs:
időpontfoglalás, kalkulátor, friss blog, strukturált adat.

**Miért erős:** a mondat nem rólunk és nem is róluk szól, hanem a piacról:
*„A keresésben Önök előtt szereplő szervizek közül háromnál van online
időpontfoglalás."* Ez tény, ellenőrizhető, és nem sértő.

⚠️ **Versenytársat névvel soha ne említsünk a levélben.** Számként igen, névvel
nem: a nevesítés uszításnak hat, és a címzett első reakciója az lesz, hogy
honnan tudjuk. A szám elég.

**Amit eladunk:** azt a konkrét funkciót, ami hiányzik.

**Munka:** ~fél nap. Nincs új adat, csak egy lekérdezés a keresésre kulcsolva
(`sources.raw_signal._ingest_context.term`) és a meglévő `audit_signals`
oszlopból egy összesítés.

---

### 3. Nem méri, mi történik az oldalán  *(analitika hiánya)*

**A jel:** a letöltött HTML-ben nincs Google Analytics, Tag Manager, Search
Console-igazolás vagy Meta pixel.

**A mondat:** *„Az oldalukon nem találtam mérést, tehát ma nem látszik, hányan
nyitják meg és honnan érkeznek."* Ez hiány-állítás, tehát „nem találtam"
alakban megy — ugyanaz a szabály, mint a hiányzó űrlapnál.

**Amit eladunk:** mérés bekötése és havi riport. Kis munka, alacsony belépő,
jó első projekt — és utána van miről beszélni.

**Munka:** ~2 óra. Egy új jel a `webaudit.py`-ban, saját kampánnyal.

---

### 4. Évek óta nem frissült a tartalom  *(és ez ILLESZKEDIK a korláthoz)*

**A jel:** van blog vagy hírek rovat, de a legfrissebb dátum 2+ éves.

**Miért fontos ez pont itt:** a `SZOLGALTATASOK.md` szerint SEO-t csak saját
készítésű oldalhoz vállalunk — **egyetlen kivétellel**: a Soro és AutoSEO
blogrendszer „más technológiával készült weboldalakhoz is" beköthető. Ez
tehát az egyetlen szög, ahol idegen oldalra is van azonnal eladható,
SEO-jellegű termék.

**Munka:** ~3 óra. Dátumok kinyerése a letöltött oldalakból (a `time` elem,
a JSON-LD `datePublished`, és a magyar dátumformátumok).

---

### 5. Hiányos Google cégprofil  *(Maps-adat, fizetős)*

**A jel:** nincs cégprofil, vagy van, de nincs benne weboldal-link,
nyitvatartás vagy fotó. Helyi keresésnél ez gyakran többet ér, mint maga az
oldal.

**Miért csak az ötödik:** ehhez Maps-lekérdezés kell (fizetős), és a
javítás nagy részét a cég maga is elvégzi tíz perc alatt. Jó beszélgetésindító,
de gyenge projekt.

**Munka:** ~fél nap, plusz futásonkénti költség.

---

### 6. Törött linkek és hiányzó képek

**A jel:** a letöltött oldal linkjeit végigkérdezzük (HEAD kérés), és
megnézzük, melyik ad 404-et.

**Miért jó:** a legkonkrétabb lehetséges nyitómondat (*„a Szolgáltatások
oldalról két link nem működik"*), és azonnal ellenőrizhető.

**Miért nem előrébb:** lassú (oldalanként sok kérés), és udvariatlan a cél
szerverrel szemben. Csak kis mennyiségben, késleltetéssel szabad.

---

### 7. Hiányzó jogi oldalak  *(adatkezelési tájékoztató, impresszum)*

**A jel:** nincs link adatkezelési tájékoztatóra vagy impresszumra.

⚠️ **Ezt a szöget csak nagyon óvatosan szabad használni, és lehet, hogy
egyáltalán nem.** A „hiányzik egy kötelező tartalom" mondat fenyegetésként
hangzik, akkor is, ha nem annak szánjuk — bírságot, hatóságot említeni pedig
tilos. Ha mégis bekerül: egy mellékmondat lehet egy másik szögű levélben,
nem önálló kampány.

---

### 8. Amivel a kampány kiszélesíthető, ha kell

- **Nincs saját domainű e-mail-címük** (a kapcsolat oldalon freemail cím áll).
  Kicsi, de nagyon konkrét, és ma is látjuk az adatban.
- **Nincs `tel:` link vagy térkép** — mobilon ez közvetlen elveszett hívás.
- **Egyoldalas oldal** (nincs aloldal, kevés szöveg) — bővítés.
- **Nincs referencia, galéria vagy árinformáció** — bizalomépítés.
- **Domain lejárata közeleg** (WHOIS) — időzített, figyelemfelkeltő.
- **Nincs egyáltalán weboldaluk** (ma `domain_missing` címkével a polcon). Ez
  lenne a legnagyobb piac, de **nincs hozzá e-mail-címünk** — a Maps telefont
  ad, nem címet. Külön problémakör, nem ennek a kampánynak a folytatása.

---

## Amit szándékosan NEM tervezünk

**AI-besorolás a szögek közé.** Felmerült, és megvizsgáltuk: minden jel, amin
a döntés múlik, mérhető tény a letöltött oldalból. Egy nyelvi modell ugyanezt
a döntést hozná, csak pénzért, lassabban, és néha másképp ugyanarra a
bemenetre. A besorolás helyessége így tesztsorokban áll
(`tests/test_webaudit.py`), nem egy modell aznapi formájában.

**Akkor lenne értelme az AI-nak,** ha a döntéshez a szöveg *jelentését* kellene
érteni — például ha a cég iparágából kellene kitalálni, melyik funkció hiánya
fáj neki igazán (egy ügyvédi irodánál nem az időpontfoglalás). Ez a 2. szög
(összehasonlítás) után merül fel újra, mert az adja meg hozzá az alapot.

**Ígéret a helyezésre.** Sem a levélben, sem a szögben. A helyezés tény, amit
mértünk; a jövője nem a miénk.
