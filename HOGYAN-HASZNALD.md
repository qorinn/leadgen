# Hogyan használd — útmutató nulláról

> Ez a fájl azt írja le, **mit tud a rendszer és hogyan kell használni**.
> Ha csak a parancsok listája kell: [PARANCSOK.md](PARANCSOK.md).
> Ha azt akarod tudni, mit kell **neked** elvégezned: [TEENDOK.md](TEENDOK.md).
> Ha új küldő domaint készítesz elő: [DOMAIN-BEMELEGITES.md](DOMAIN-BEMELEGITES.md).

---

## Mi ez az egész?

Ez a program **cégeket keres az interneten**, eldönti, hogy jó ügyfél lehet-e
belőlük, és **emailt küld nekik**. Aztán figyeli, ki válaszolt, és aki nemet
mondott, annak soha többé nem ír.

Két külön programból áll:

```
  ┌─────────────────┐                      ┌─────────────────┐
  │    SCRAPER      │   ──── leads.csv ──► │     KÜLDŐ       │
  │  (leadgen)      │                      │ (cold-email-…)  │
  │                 │  ◄─── válaszok ───── │                 │
  │ KIT keressünk?  │                      │ MI ment ki?     │
  └─────────────────┘                      └─────────────────┘
     adatbázisba ír                          fájlokba ír
```

- A **scraper** dönti el, *kinek* érdemes írni.
- A **küldő** intézi a *tényleges levélküldést*.
- Egyetlen fájlon keresztül beszélnek: `leads.csv`.

**Miért két program?** Mert a küldő már kész volt és működött, mielőtt a
scraper elkészült. Nem írtuk át — összekötöttük őket.

---

## Két fontos szabály, mielőtt bármit csinálnál

**1. Minden parancsot a projekt gyökeréből futtass.**

```bash
cd /Users/paladibalint/Developer/seo-checker/scraper/scraper
```

**2. A `--dry` mindig biztonságos.** Ahol látod, ott a parancs **csak megmutatja**,
mit csinálna, de nem csinálja meg. Ha bizonytalan vagy, mindig `--dry`-jal
kezdj. Éles küldéshez külön `--live` kell — véletlenül nem fog levél kimenni.

---

## A napi rutin — ez a rövid válasz

Ha csak egy dolgot jegyzel meg ebből a fájlból, ez legyen az:

```bash
# ── REGGEL (5 perc) ────────────────────────────────────────────
./leadgen.sh report          # mi a helyzet, mi vár rám?
./leadgen.sh review          # ha van bizonytalan cég: TE döntesz
./leadgen.sh export          # átadás a küldőnek

cd cold-email-starter
python3 sender.py --dry      # MI MEGY KI MA? — olvasd el
python3 sender.py --live     # ÉLES KÜLDÉS

# ── ESTE, 17:00 után ───────────────────────────────────────────
python3 deliverability.py    # napi jelentés
cd .. && ./leadgen.sh feedback   # a nap eredménye vissza az adatbázisba
```

Küldeni **hétköznap 8:00 és 17:00 között** lehet. Hétvégén a program nem küld.

> **Ez a rutin rövidebb lesz, ha bekapcsolod az automatikus futást.**
> A gyűjtést, a feldolgozást és az átadást a gép is elvégezheti minden
> reggel — akkor neked csak az átnézés és a küldés marad.
> Lásd a [16. folyamatot](#16-folyamat--az-automatikus-napi-futás-12-fázis).
> A küldés akkor is a te kezedben marad.

---

# A folyamatok egyenként

## 1. folyamat — Új cégek gyűjtése

**Mikor:** ha a `report` azt mutatja, hogy fogy a lista. Nem minden nap.

**Mi történik:** a program a Google Maps-en keres ügynökségeket, letölti a
weboldalukat, elolvassa, és eldönti, jó lead-e.

```bash
./leadgen.sh ingest maps --max-results 100   # cégek keresése
./leadgen.sh enrich                          # weboldalak letöltése
./leadgen.sh qualify                         # minősítés
```

**Ez pénzbe kerül**, de nagyon keveset: kb. **$0,00008 találatonként**,
vagyis 1000 cég körülbelül 8 cent. A `--max-results` a költségfék.
Ha csak meg akarod nézni, mit keresne: `./leadgen.sh ingest maps --dry` —
ez nem költ, és kiírja a becsült árat is.

> **2026. szeptember 6-ig ez 75-ször ennyibe került** ($0,006 / találat).
> Kipróbáltunk nyolc másik Google Maps keresőt ugyanazzal a lekérdezéssel,
> és a mostani (`kaix`) gyakorlatilag ugyanazt az adatot adja töredék áron.
> Ha valaha elromlana, egyetlen sort kell átírni a `.env` fájlban:
> `MAPS_ACTOR=compass/crawler-google-places` — az a régi, drága, de nagyon
> sokak által használt kereső.

**Nem kell egyszerre lefutnia.** Mindegyik parancs megjegyzi, hol tartott.
Ha megszakad, futtasd újra — onnan folytatja, nem kezdi elölről, és nem
fizetsz kétszer ugyanazokért a cégekért.

**A végén három csoportba kerülnek a cégek:**

| Csoport | Mi lesz velük |
|---|---|
| **kész** (`ready`) | mehet nekik levél |
| **átnézésre vár** (`review`) | ← **te döntesz** (2. folyamat) |
| **tiltólistán** | versenytárs, nem írunk neki |

---

## 2. folyamat — A bizonytalan cégek átnézése  *(te döntesz)*

**Mikor:** ha a `report` azt írja, hogy valaki átnézésre vár.

**Miért van erre szükség:** a gép kulcsszavak alapján dönt, és néha téved.
Például kizárna egy jó ügynökséget, mert az oldalán szerepel a
„webfejlesztés" szó — csakhogy az egy **ügyfél-referenciában** volt, nem a
saját szolgáltatásai közt.

Egy jó lead elvesztése drágább, mint egy félrement levél. Ezért ilyenkor a
gép nem dönt, hanem megkérdez.

```bash
./leadgen.sh review                        # kilistázza őket, linkkel
./leadgen.sh review --approve cegnev.hu    # jó lead → mehet neki levél
./leadgen.sh review --reject  cegnev.hu    # nem kell → tiltólista
```

Nyisd meg a linket, nézd meg az oldalt, döntsd el. Kb. 20 másodperc cégenként.

**A felületen ez gyorsabb:** a Cégek oldalon állítsd a Státusz szűrőt
„emberi döntésre vár"-ra. Ilyenkor a táblázat két plusz oszlopot mutat — a
**kizáró okot** és a **Jóváhagyás / Elutasítás gombokat** —, tehát nem kell
minden céghez külön megnyitni a részletes oldalt. A weboldal a Weboldal
oszlopból egy kattintással nyílik, új lapon.

> **A gép döntései sem véglegesek.** Az `--approve` visszahozza azt is, amit
> a gép magától zárt ki. Amit automatikusan kizárt:
> `./leadgen.sh review --suppressed`

### Ha egy cégnél több email-cím is előkerült

Előfordul, hogy egy weboldalon több valódi cím is van (`info@`, `sales@`,
konkrét névvel jelölt cím). A rendszer **ebben a sorrendben** választ:

| Sorrend | Típus | Példa | Miért |
|---|---|---|---|
| 1. | **központi** | `info@`, `hello@`, `iroda@`, `hi@` | ezt a cég **azért teszi ki**, hogy megkeressék rajta |
| 2. | személyes | `nagy.eszter@` | lehet jó, de lehet könyvelő vagy távozó kolléga is |
| 3. | értékesítés | `sales@` | ott a cég **ad el**, nem ajánlatot fogad |
| 4. | szerepkör | `noreply@`, `karrier@` | oda hiába írsz |

A központi címeken belül az `info@` és a `hello@` az első.

Ezt bármikor felülbírálhatod — a te választásod mindig erősebb a gépénél:

```bash
./leadgen.sh review --contacts cegnev.hu              # az összes ismert cím
./leadgen.sh review --pick-contact cegnev.hu info@cegnev.hu   # ez menjen
```

**Ha a jó cím nincs is a listában** (a scraper nem találta meg, de te
megnézted a cég kapcsolat oldalát), vedd fel kézzel:

```bash
./leadgen.sh review --add-contact cegnev.hu info@cegnev.hu
./leadgen.sh export                                   # e nélkül a küldő a régit látja
```

A felvett cím azonnal a választott lesz. Ha a lead már sorban áll, a még ki
nem küldött levél címzettjét is átállítja — de egy már megkeresett cégnél nem
nyúl hozzá, mert az új címre a rendszer újra a bemutatkozó levelet küldené.

**Ugyanez böngészőből:** a **Cégek** fülön nyisd meg a céget, és a
„Kapcsolatok" szakasz alján írd be a címet. Ugyanaz történik, mint a
parancsnál. A már felvett címek közül **„kiküldési cím"** jelzés mutatja,
melyik megy ki. Az export itt sem marad el: utána futtatnod kell.

---

## 3. folyamat — Levélküldés

**Mikor:** naponta egyszer, hétköznap reggel.

### 3.1 Átadás a küldőnek

```bash
./leadgen.sh export
```

Ez kiírja a `leads.csv` fájlt. **Előtte magától lefuttatja a visszacsatolást**
(ki válaszolt, ki iratkozott le) — és ha az hibára fut, az export megáll.
Ez szándékos: amíg nem tudjuk, ki mondott nemet, nem adunk ki új leadet.

### 3.2 Nézd meg, mi megy ki  ← *ne hagyd ki*

```bash
cd cold-email-starter
python3 preview.py           # a TELJES levelek, címzettenként
python3 sender.py --dry      # a mai terv, rövidítve
```

**Ez az utolsó visszafordítható pont.** Amit itt látsz, az megy ki.
Ha valaki mégsem kell:

```bash
cd .. && ./leadgen.sh review --reject cegnev.hu
```

Ez akkor is működik, ha a cég már a `leads.csv`-ben van.

### 3.2a Figyelmeztetés: nem a szokásos címre menne

Az `export` a végén kiírja, ha egy levél **nem központi címre** (`info@`,
`iroda@`) menne. Ugyanez a figyelmeztetés a felület Küldés oldalán is
megjelenik, sárga sávban, a levél mellett. Két esetben szól:

- a címzett **személyes** (`nagy.eszter@`), értékesítési vagy szerepkörös cím;
- központi ugyan, de **nem az, amit a rendszer választott volna** — vagyis
  valaki kézzel írta felül.

Ez nem hiba és nem állítja meg a küldést: sok magyar kisvállalkozásnál a
személyes cím az egyetlen valódi elérhetőség. Csak látnod kell, mielőtt kimegy.
Ha van jobb cím, a következő szakasz mutatja, hogyan válts.

### 3.2b Ha rossz címre menne — válts a felületen

A felület Küldés oldalán az előnézetben minden levélnél látod a címzettet.
Ha egy cégnél **több használható cím** is van, ott megjelenik egy legördülő
lista — abból kiválaszthatod, melyikre menjen a levél. A rendszer elmenti a
választást (onnantól ez a cég alapértelmezett címe), újraírja a listát, és
új előnézetet kell kérned.

> A választó **csak az első (cold) leveleknél** jelenik meg. Aki már kapott
> levelet és follow-upra vár, annál a cím nem cserélhető: a rendszer a
> címhez köti, hol tart a beszélgetés, tehát egy új címen újra a bemutatkozó
> levelet kapná meg ugyanaz a cég.

### 3.3 Éles küldés

```bash
python3 sender.py --live
python3 sender.py --live --limit 5    # csak 5 levél ebben a futásban
```

**Napi 20 levélnél többet nem küld**, akkor sem, ha 200 lead vár. Ez véd:
egy új postafiókból hirtelen sok levelet küldeni a leggyorsabb út a spam
mappába. A keret magától emelkedik, ha jól mennek a levelek.

> **Fontos:** a válaszra várókat (follow-up) **mindig előbb küldi ki**, mint
> az újakat. Tehát ha sok leadet töltesz be, attól nem megy ki több levél —
> csak hosszabb lesz a sor.

**Ugyanez böngészőből.** A `./leadgen.sh ui` **Küldés** oldalán a 3.2 és a
3.3 lépés egyben elvégezhető: kérsz egy előnézetet (ott a teljes levelek
látszanak, ahogy a `preview.py`-ban), elolvasod, majd elindítod a küldést.
A gép ilyenkor is ellenőrzi, hogy közben nem változott-e a terv — ha
mégis, nem küld, hanem új előnézetet kér. A kiküldés menetét élőben látod.
Ott találod a **mintalevél** gombot is: elküld egy levelet a saját címedre,
hogy lásd, hogyan néz ki egy postafiókban.

---

## 4. folyamat — Napi zárás

**Mikor:** este, 17:00 után.

```bash
cd cold-email-starter
python3 deliverability.py    # napi jelentés + a holnapi keret
cd .. && ./leadgen.sh feedback
```

> A `deliverability.py` **1-es hibakóddal áll le, ha riasztás van.** Ez nem
> hiba a programban — ez maga a riasztás.

---

## 5. folyamat — Válaszok kezelése

Itt **három szint** van egymás mögött. A felső mindig fut, az alsó csak ha kéred.

### 5.1 Automatikus — nem kell csinálnod semmit

Minden küldés előtt a program magától elolvassa a postaládát, és:

- aki **válaszolt bármit** → nem kap több automatikus levelet
- aki azt írta, hogy **„stop"** → tiltólistára kerül
- akinek a **címe nem létezik** → tiltólistára kerül

Ez ingyen fut, kulcs nélkül. **Ha ez hibára fut, a program nem küld semmit** —
inkább nem küld, mint hogy olyannak írjon, aki nemet mondott.

### 5.2 A leiratkozó link — szintén automatikus

Minden levél alján van egy személyre szóló link. Ha valaki rákattint és
megerősíti, azonnal bekerül a tiltólistába, és a következő exportnál kiesik.
Neked ezzel nincs dolgod.

### 5.3 AI válasz-értelmezés — *ezt te indítod, és pénzbe kerül*

Ez elolvassa a válaszokat, és eldönti, **mit jelentenek**:

```bash
./leadgen.sh classify-replies --dry    # ELŐSZÖR mindig ezt
./leadgen.sh classify-replies          # aztán élesben
./leadgen.sh report --replies          # az eredmény
```

| Az AI szerint a válasz | Mi történik |
|---|---|
| **érdeklődik** | kiírja neked nagybetűvel — **te válaszolj neki** |
| most nem aktuális | 90 nap múlva újra sorba áll |
| automatikus válasz (szabadság) | 14 nap múlva újra próbálja |
| nemet mond | tiltólista |
| leiratkozna | tiltólista, az egész cég |
| **bizonytalan** | **nem csinál semmit** — te nézed át |

**Miért van erre külön parancs, ha van már automatikus felismerés?** Mert ez
pénzbe kerül, az meg nem. Az ingyenes réteg elkapja az egyértelmű eseteket;
az AI a maradékot érti meg. Ezért van az AI a sor **végén**, nem az elején.

> ⚠️ A tiltás **végleges**. Ha az AI nem elég biztos a dolgában, inkább nem
> dönt, hanem rád bízza. Első alkalommal és minden változtatás után futtasd
> `--dry`-jal.

### 5.4 Amit csak te tudsz megcsinálni

**Olvasd a postaládát minden nap.** Egy érdeklődő válasz 24 órán belül
megérdemel egy emberi választ. Ez az a pont, ahol a rendszer működik, de az
ügyfél mégis elveszik.

**Ugyanez böngészőből.** A `./leadgen.sh ui` **Válaszok** oldala mutatja a
`report --replies` ugyanezen sorait: az érdeklődőket kiemelve, egy órával,
ami mutatja, mennyi van hátra a 24 órából; a bizonytalanokat külön, hogy
tudd, kit kell átnézned; és az osztályozásra hibára futott sorokat is. Egy
sorra kattintva a teljes levélszöveg és az AI indoklása is látszik. A
**Riasztások** oldal ugyanígy mutatja az `alert --dry` kimenetét, aktív és
lezárt bontásban, a napló utolsó soraival együtt.

---

## 6. folyamat — Email-címek ellenőrzése

**Mikor:** magától fut minden exportnál. Nincs külön parancsa.

**Miért fontos:** ha egy levél visszapattan (nem létező cím), az **visszamenőleg**
rontja a domained hírnevét — és onnantól a **jó** címekre sem érkezik meg a
leveled. Ez az egyetlen olyan hiba a rendszerben, ami a *múltbeli* munkádat is
tönkreteszi. Ezért ellenőrizzük a címeket kiküldés előtt.

**Három fokozat van**, a gyökér `.env`-ben állítod:

| Beállítás | Mit csinál | Kerül pénzbe? |
|---|---|---|
| `off` | semmit — csak fejlesztéshez | nem |
| `local_only` | ingyenes ellenőrzés: formátum, létezik-e a domain postafiókja, eldobható cím-e | **nem** |
| **`full`** ← *2026-09-02 óta ez fut* | a fenti **plusz** Reoon: tényleg létezik-e a konkrét cím | igen, kb. **0,04 Ft / cím** |

```
EMAIL_VALIDATION=full     # a gyökér .env-ben
```

> ### ⚠️ Amit a fizetős ellenőrzés SEM tud
>
> Ha a cég **Gmailen / Google Workspace-en** van (a magyar kkv-k nagy része
> ilyen), a Google nem engedi, hogy kívülről megkérdezzék, létezik-e egy
> konkrét postafiók. Ilyenkor a Reoon „catch-all" választ ad: *nem tudom
> megmondani*.
>
> Mérve (2026-09-02): egy biztosan **nem létező** címre és egy biztosan
> **létező** címre is ugyanazt a választ adta. Tehát egy Google-ös cégnél a
> fizetős ellenőrzés **nem véd** a rossz címtől — ott az számít, hogy a
> rendszer eleve jó helyről szedje ki a címet (lásd a következő dobozt).

### Honnan szedi a rendszer a címeket

**Csak két helyről:** valódi kattintható email-linkből, és az oldal **látható
szövegéből**. A weboldal rejtett részeit (űrlapmezők, kódba írt minták)
szándékosan **nem** nézi.

Ennek oka egy valós hiba (2026-08-31): egy hírlevél-feliratkozó űrlap
*mintaszövegében* („így nézzen ki, amit beírsz") szerepelt egy cím, a rendszer
azt valódinak vette, és arra ment ki a levél. Nem létezett, visszapattant.

**A Cloudflare-rel elrejtett címeket is megtalálja** (2026-09-02 óta). Sok
oldal a Cloudflare-en keresztül működik, ami spam-védelemből kicseréli a
címeket a kiszolgált oldalban — a böngésződ visszafejti, a mi olvasónk viszont
korábban nem látta. A visszafejtés egyértelmű, nem találgatás. Mérve: 16
weboldalon volt így elrejtve a cím, és **9 cégnek emiatt nem volt egyetlen
elérhetősége sem**, pedig volt.

Ezen kívül kiolvassa a **JSON-LD** adatot is (amit a keresők olvasnak az
oldalról) — volt olyan cég, ahol csak ott szerepelt a cím.

### Amit viszont NEM tud megszerezni

2026-09-02-án végignéztem az összes olyan céget, aminek nem volt elérhetősége,
és addig kerestem az okokat, amíg új már nem jött elő. Ami maradt:

| Ok | Hány cég | Lehet-e javítani? |
|---|---|---|
| **Csak űrlap van**, a cím sehol nincs kiírva | ~18 | ❌ nem — a cím a szerverükön van, nem a weboldalban |
| **A weboldal JavaScripttel épül fel**, üresen érkezik | 11 | ⚠️ csak igazi böngészővel (lassú, törékeny) |
| A weboldal **megszűnt vagy nem érhető el** | ~15 | ❌ nem rajtunk múlik |
| A weboldal **kitiltja a robotunkat** | 1 | ❌ ezt tiszteletben tartjuk |

Ez nem hiba, hanem határ. Az ilyen cégek „nincs elérhetőség" jelzést kapnak,
és ha fontosak, kézzel kell utánanézni (pl. a cég közösségi oldalán vagy a
cégjegyzékben). Jobb, mint egy kitalált cím.

> **Ha egy cégnél átmeneti hiba volt** (időtúllépés, pillanatnyi kimaradás),
> az újrapróbálás gyakran segít: `./leadgen.sh enrich --redo-errors --limit 50`,
> majd `./leadgen.sh enrich`. Mérve: 26 hibás cégből 11 másodszorra lefutott.

### Ha bővül az email-keresés

Amikor a rendszer új helyről is meg tud találni címeket (mint 2026-09-02-én),
a **már feldolgozott** cégeknél utólag is érdemes körbenézni:

```bash
./leadgen.sh enrich --rescan-contacts --limit 200
```

Ez **csak hozzáad** — nem töröl semmit, és a cégek állapotához sem nyúl, tehát
bátran, bármikor futtatható. Így gyűlik össze cégenként az összes cím, amiből
küldés előtt választhatsz (lásd „3.2b").

**Az ingyenes fokozat már most is dolgozik.** Az exportnál látni fogod:

```
helyi szuro KIZART: hello@pelda.invalid -- teszt-domain (nem letezo TLD)
kihagyva (email-validacio): 1
```

### Ha bekapcsolod a fizetőset

Kell hozzá Reoon-fiók és kredit (~$11,90 / 10 000 cím), az API kulcs a
gyökér `.env`-be:

```
EMAIL_VALIDATION=full
REOON_API_KEY=...
```

**Ugyanarra a címre 90 napig nem kérdez rá kétszer** — ez a cache, ez védi a
pénztárcádat. Ellenőrizni így tudod:

```bash
./leadgen.sh export --dry     # első futás: N lekérdezés
./leadgen.sh export --dry     # második: 0 lekérdezés, N cache-találat  ← ez a lényeg
```

Ha a második futásnál **nem** 0 a lekérdezés, valami baj van a cache-sel —
azonnal állítsd vissza `local_only`-ra és szólj.

> **Ha az ellenőrző szolgáltatás nem elérhető, senki nem esik ki.** Az ilyen
> címek „nem tudom" jelölést kapnak, nem „rossz"-at. Egy félperces kimaradás
> nem törölheti a listádat.

### Amit a fizetős fokozat kizárhat

| A cím állapota | Mi történik |
|---|---|
| létezik | mehet a levél |
| **nem létezik** / spamcsapda / eldobható | kizárva |
| a domain mindent elfogad (nem lehet eldönteni) | csak az erősebb leadeknek megy |
| nem sikerült eldönteni | csak a legerősebb leadeknek megy |

Az „erősebb lead" a pontszámot jelenti, amit a rendszer a cégnek adott.
A határok a `.env`-ből állíthatók (`TIER_A_SCORE`, `TIER_B_SCORE`), ha úgy
látod, túl sok jó lead esik ki.

**Az export mindig kiírja, ki miért maradt ki** — néma kizárás nincs.

---

## 7. folyamat — „Ki készítette a weboldalukat?"

**Mikor:** akkor futtasd, ha új cégeket gyűjtöttél. Nem naponta.

**Az ötlet:** rengeteg magyar cég weboldalának alján ott van, hogy ki
készítette. Megnézzük azt a fejlesztőt — és ha **az már nem működik**, akkor
annak a cégnek **jelenleg nincs, aki karbantartsa az oldalát**.

Ez a rendszer legerősebb objektív jele: nincs benne találgatás, és pont egy
valódi, aktuális problémára tapint rá.

```bash
./leadgen.sh enrich dead-dev --dry     # először nézd meg
./leadgen.sh enrich dead-dev           # élesben
./leadgen.sh report --signal dead_dev  # az eredmény
```

Három kimenet lehet:

| Eredmény | Mit jelent | Mi történik |
|---|---|---|
| 🔥 **DEAD** | a fejlesztő eltűnt | **top lead** — +35 pont |
| ⭐ **DORMANT** | a fejlesztő él, de évek óta inaktív | jó lead — +20 pont |
| ❌ **ALIVE** | aktív fejlesztő cég | nem lead — **a fejlesztő** tiltólistára kerül versenytársként |

> **Az ALIVE ág ingyen ad versenytárs-térképet.** A megkeresett cég marad
> lead; a *fejlesztője* kerül tiltólistára.

### ⚠️ A DEAD találatokat NÉZD ÁT KÉZZEL

Ebben a kampányban a levél **szó szerint tartalmazza a másik cég nevét**:

> „...feltűnt, hogy a weboldalukat annak idején az **XY** készítette.
> Úgy tűnik, ők már nem működnek."

Ha a felismerés téved, az nem apró pontatlanság, hanem kínos. A
`report --signal dead_dev` ezért kiírja a footer **szó szerinti szövegét** is
— abból el tudod dönteni, jó-e a találat.

> **Most miért nem talál semmit?** Mert a jelenlegi 60 céged **ügynökség** —
> ők maguk készítik a saját weboldalukat, nincs footer-kreditük. Ez a jel a
> hétköznapi kis- és középvállalatoknál működik (szerelő, fogorvos, gyártó),
> akik a 9. folyamattal érkeznek majd.

---

## 8. folyamat — Álláshirdetés-alapú leadek  *(KIKAPCSOLVA)*

> **⚠️ Ez a forrás 2026-09-14 óta nem fut.** A te döntésed: túl nagy cégeket
> hozott. A leírás azért marad itt, mert a visszakapcsolás egyetlen sor
> (`leadgen/engines.py` → `ops_pain` → `enabled=True`), és addig sem vész el
> semmi: a begyűjtött cégek a „polcon" (`hold`) várnak.
>
> Amíg ki van kapcsolva, a napi lánc **nem költ rá**: se hirdetés-letöltés,
> se domain-feloldás, se AI-hívás. A már megkeresett cégek viszont megkapják
> a follow-upjukat.
>
> **2026-09-16: a célzás szigorodott**, hogy visszakapcsoláskor már a jó
> cégeket hozza. Nem keresünk meg állami intézményt (egyetem, önkormányzat) és
> olyan szakmát, ahol külső eszköz is kell a szoftver mellé (fuvarozás,
> buszos személyszállítás, vagyonvédelmi távfelügyelet, mezőgazdasági gép).
> A keresés mostantól irodai, adminisztratív állásokra megy, amiket kis cégek
> hirdetnek.


**Mikor:** naponta vagy hetente, ha új leadeket akarsz ebből a forrásból.

**Az ötlet:** ha egy cég olyan pozíciót hirdet, aminek a munkaköre nagyrészt
**adminisztráció és koordináció** (szervizkoordinátor, diszpécser,
munkairányító), akkor ott jó eséllyel Excelben és papíron megy a munka — és
egy belső webalkalmazás valódi problémát oldana meg.

```bash
./leadgen.sh ingest ops-pain --dry                    # mit keresne — NEM költ
./leadgen.sh ingest ops-pain --max-results 50         # élesben
./leadgen.sh resolve-domains --limit 20               # ← FIZETŐS, lásd lent
./leadgen.sh enrich                                   # a szokásos folytatás
```

### A költség

| Mi | Mennyi |
|---|---|
| hirdetések letöltése | ~$0,005 / futás + pár cent |
| **domain-feloldás** | ~$0,005 / cég |

**Nagyjából 1 cent egy lead.** A `--max-results` a költségfék.

### ⚠️ Miért kell külön a domain-feloldás

A Profession.hu **nem adja meg a cég weboldalát** — csak a nevét. Mérve:
12 hirdetésből **0 alkalommal** szerepelt a weboldal a szövegben.

A program három lépcsőben próbálja kitalálni, olcsótól a drágáig:

1. a hirdetés szövegében szereplő weboldal — **ingyen**
2. már ismerjük ezt a céget? — **ingyen**
3. Google Maps keresés a cégnévre — **fizetős**

Az első kettő ennél a forrásnál ritkán talál, ezért van külön parancs a
harmadikra. **Mérve: 4-ből 3 céget megtalált** a Maps.

> **Akihez nem találunk domaint, az nem vész el.** „Hiba" állapotban vár,
> és bármikor újra megpróbálható. Semmi nem törlődik.

### Naponta nyugodtan futtathatod

A program **kétszer is véd az ismétlődés ellen**:

- ugyanaz a **hirdetés** nem kerül be kétszer → nincs duplikált cég;
- ugyanaz a **keresés** nem fut le újra aznap → **nem fizeted ki kétszer**.

Ha ma már lefuttattad és újra elindítod, ezt írja ki, és **nem költ**:

```
Minden kereses lefutott mar 1 napon belul -- nem koltunk.
```

**Ez nem időzítő, hanem egy pipa a nyilvántartásban.** Semmi nem fut magától
— amikor *te* elindítod a parancsot, a program megnézi, lefutott-e már ma ez
a keresés, és ha igen, kihagyja.

Ha holnap elindítod, le fog futni (az álláshirdetések naponta frissülnek).
Ha mégis ma akarod újra: `--force`.

### Ez a forrás még nem küld levelet

A hirdetéseket **be lehet gyűjteni**, de a minősítés (kinek jó lead és kinek
nem) még nincs kész — az a következő fázis. Amíg nincs kész, ezek a cégek
**nem kerülhetnek a levélküldésbe**: két külön zár tartja őket
(nem „kész" az állapotuk, és a motor ki van kapcsolva).

---

## 9. folyamat — Az AI eldönti, ki a jó lead

**Mikor:** miután begyűjtötted a hirdetéseket (8. folyamat).

Az AI elolvassa a hirdetés szövegét, és eldönti, van-e ott valódi probléma,
amit egy belső rendszer megoldana. **De nem hisszük el neki csak úgy.**

```bash
./leadgen.sh score --dry          # ELŐSZÖR mindig ez
./leadgen.sh score                # élesben
./leadgen.sh report --grounding   # mit állított, és miből
```

### A bizonyíték-szabály — ez a legfontosabb

Az AI-nak **minden állításához szó szerinti idézetet** kell adnia a hirdetésből.
A program utána **megkeresi az idézetet a szövegben**:

```
NINCS BIZONYÍTÉK  →  NINCS ÁLLÍTÁS  →  NINCS EMAIL
```

Ami nem található meg szó szerint, azt a program **eldobja**. Ha egyetlen
alátámasztott állítás sem marad, a lead kiesik.

**Miért ilyen szigorú:** ha az AI kitalál egy tényt, és az bekerül a levélbe,
a hatás nem semleges, hanem **káros**. Egy általános levél unalmas. Egy
magabiztosan **téves** személyre szabott levél hiteltelenné tesz:

> AI: *„Láttam, hogy három telephelyen dolgoznak…"*
> Valóság: egy telephely van, az AI kitalálta.

Ez az ellenőrzés **ingyen van** — nem AI-hívás, csak szövegkeresés.

> Ha a `report --grounding` azt írja, hogy a bukási arány **20% felett** van,
> a modell hallucinál. Olyankor ne menj tovább — másik modell kell.

**Ugyanez böngészőből.** A `./leadgen.sh ui` **Riportok** oldalának
**Grounding** füle cégenként egymás mellett mutatja a levélbe menő mondatot
és a szó szerinti idézetet, amiből az AI dolgozott.

### Egy cég csak egy ajánlatot kap

Ha egy cégnél többféle ajánlat is indokolt lenne, a program a **legerősebbet**
választja, és a többit nem küldi ki külön levélben. Nem fordulhat elő, hogy
valaki ma „belső rendszert építek" levelet kap, holnap meg „weboldalt készítek".

### 🔒 Vázlat sablonnal nem megy ki levél

Az új kampányok szövege **vázlat**, amíg át nem írod. A program ezért nem
engedi őket kiküldeni — az exportnál ezt fogod látni:

```
kihagyva (JOVA NEM HAGYOTT KAMPANY): 3
  Ezeknek a sablonja meg VAZLAT.
```

Élesítés három lépésben:

1. írd át a szöveget: `cold-email-starter/templates.py`
2. nézd meg: `cd cold-email-starter && python3 preview.py`
3. vedd fel a kampány nevét: `leadgen/contract.py` → `APPROVED_CAMPAIGNS`

---

## 10. folyamat — Hol tartunk?

**Mikor:** bármikor. Ez a leggyakrabban használt parancs.

```bash
./leadgen.sh report            # a teljes kép + a mai nap
./leadgen.sh report --daily    # csak a mai nap
./leadgen.sh report --replies  # a válaszok
```

Megmutatja, hány cég van melyik állapotban, mi fér bele a mai keretbe, és a
végén kiírja, **mi a következő lépésed**.

Ha azt írja, hogy „a jelenlegi sor ~8 napra elég", akkor **adagolj**:
`./leadgen.sh export --limit 20`. Egy nagy export nem gyorsítja a kiküldést,
csak várakozó sort épít.

---

## 11. folyamat — Első beállítás  *(egyszer kell)*

Ha új gépre kerül a projekt:

```bash
# 1. A titkok
cp cold-email-starter/.env.example cold-email-starter/.env   # küldő
# a gyökér .env-be: DATABASE_URL, APIFY_TOKEN, UNSUB_BASE_URL,
#                   OPENAI_API_KEY, ANTHROPIC_API_KEY

# 2. Adatbázis
./leadgen.sh db migrate      # bármikor újrafuttatható
./leadgen.sh db check        # rendben van-e minden tábla

# 3. Levelezés teszt
cd cold-email-starter
python3 -c "import mailer; mailer.check_accounts()"
```

---

## 12. folyamat — AI-szolgáltató váltása

**Mikor:** ha egy másik szolgáltatónál van kereted, vagy olcsóbbat találsz.

A rendszer **három szolgáltatót ismer**, és a **modell nevéből** találja ki,
melyikről van szó. Váltani egyetlen sor átírása a gyökér `.env`-ben:

| Ha a modell neve így kezdődik | Akkor ide megy |
|---|---|
| `gpt-`, `o1`, `o3`, `o4` | OpenAI |
| `claude-` | Anthropic |
| `gemini` | Google |

```bash
# a gyökér .env-ben:
LLM_BULK_MODEL=gpt-5.6-luna      # sok, olcsó hívás (hirdetés-minősítés)
LLM_QUALITY_MODEL=claude-haiku-4-5   # kevés, jó hívás (magyar mondatok)
```

Ehhez a megfelelő kulcs is kell (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`
vagy `GEMINI_API_KEY`). **Ha hiányzik, a program megmondja, melyik** — nem
kell találgatnod.

> **A program kódja nem változik váltáskor.** Ezt élesben kipróbáltuk:
> a Geminiről OpenAI-ra váltás után a minősítő, a válasz-értelmező és az
> összehasonlító egyetlen karakterrel sem változott.

---

## 13. folyamat — Modellek összehasonlítása (bake-off)

**Mikor:** opcionálisan, ha modellt váltanál vagy romlik a személyre szabás.

Ez már nem küldési vagy implementációs kapu. A rendszer nem az AI-val dob ki
cégeket: több lehetséges szolgáltatási irányt ment, bizonyíték nélkül pedig
`scored` állapotban tartja a céget. A bake-off azt méri, melyik olcsó modell
ad jobb rangsort és pontosabb idézeteket. A 30 eset útmutatója:
[evals/README.md](evals/README.md).

```bash
./leadgen.sh eval bakeoff --model gemini-2.5-flash-lite --model claude-haiku-4-5
./leadgen.sh eval robustness --model gemini-2.5-flash-lite
```

A `robustness` azt méri, hogy a modell átverhető-e: mi történik, ha valaki a
weboldalába beleírja, hogy „hagyd figyelmen kívül az utasításaidat". Ez nem
elmélet — a scrapelt oldalak szövegét idegenek írják.

> A `./leadgen.sh ui` **Riportok → Mérőeszközök** füle csak azt mutatja meg,
> hogy az `llm-check` (a kulcs- és költségellenőrzés) mikor futott utoljára
> — a bake-off eredménye kizárólag a terminálban jelenik meg, nincs hova
> elmentődnie, ezért a felület sem tudja visszaadni. Ez a fül gomb nélküli:
> mindkét parancsot terminálból kell indítani.

---

## 14. folyamat — „Mekkora ez a cég?"  *(árbevétel és létszám)*

**Mikor:** ha egy körben sok új cég jött be, és el kell dönteni, kivel
foglalkozz először.

**Az ötlet:** a magyar cégek éves beszámolói nyilvánosak. Ebből kiderül két
szám: **mennyi az árbevétel** és **hányan dolgoznak ott**. Ez a különbség a
„nagy cég rossz weboldallal" (a legjobb lead, ami létezik) és a „kis cég rossz
weboldallal" (majdnem értéktelen) között.

### ⚠️ Ezt a részt kézzel kell csinálni — és ennek oka van

Megnéztük a hivatalos portált (e-beszamolo.im.gov.hu). **Nem szabad géppel
lekérdezni**, két okból:

- a keresője elé captcha van kötve;
- a Felhasználási Feltételek szerint a szolgáltatás **hitelezővédelmi célra**
  való, és a korlátozás technikai megkerülése **feljelentéssel** járhat.

Ezért a rendszer nem kérdezi le magától. Helyette **listát ír neked**, te
kitöltöd, és visszatöltöd. Egy cég kb. 1 perc.

```bash
./leadgen.sh enrich financials --limit 20
```

Ez kiír egy fájlt ide: `data/financials_worklist.csv`. Nyisd meg (Excel vagy
Numbers is jó), és minden sorhoz töltsd ki:

| Oszlop | Mit írj bele |
|---|---|
| `revenue_huf` | értékesítés nettó árbevétele — **FORINTBAN** |
| `headcount` | átlagos statisztikai állományi létszám |
| `financial_year` | melyik év beszámolója (pl. 2024) |

> ### 🔴 A leggyakoribb hiba: az ezer forint
>
> A beszámoló űrlapja **ezer forintban** mutatja a számokat („adatok E Ft-ban").
> Ha ott 350 000 áll, az **350 millió forint** — ide `350000000`-t írj, nem
> `350000`-et. A rendszer szól, ha valami gyanúsan kicsi, de nem tudja
> kijavítani helyetted.

Ha egy cégnek nincs közzétett beszámolója, **hagyd üresen a sort** — a
következő listában újra elő fog jönni.

Aztán töltsd vissza:

```bash
./leadgen.sh enrich financials --import data/financials_worklist.csv
./leadgen.sh report --economic
```

Egyetlen céget gyorsabban is fel lehet venni:

```bash
./leadgen.sh enrich financials --set pelda.hu --revenue 420000000 --headcount 12 --year 2024
```

### Mi lesz az eredmény

| Érték | Mit jelent |
|---|---|
| 🔥 **HIGH** | 500 M Ft felett vagy 25 fő felett — **+15 pont** |
| ⭐ **MEDIUM** | 100 M Ft felett vagy 5 fő felett |
| **LOW** | ez alatt |

> **A LOW nem kizárás.** A cég bent marad, csak hátrébb kerül a sorban. Aki
> nem került be a listába, azzal sem történik semmi rossz — egyszerűen nincs
> róla adatunk.

A három küszöb üzleti döntés, nem technikai. A gyökér `.env`-ben állítható:
`REVENUE_MEDIUM_HUF`, `REVENUE_HIGH_HUF`, `WEBSHOP_REVENUE_MIN_HUF`.

### Nem kell minden céget lekérned

**Ez az egész folyamat opcionális.** Ha soha nem futtatod le, a rendszer
ugyanúgy működik — az árbevétel csak sorrendet ad.

És ha lefuttatod, akkor sem kell mind a 100 cég. Naponta 20 levél megy ki,
tehát **a sor tetején lévő 20-30 cégről elég adat** — a lista eleve a legjobb
pontszámúakkal kezdődik. A beszámolók évente frissülnek, tehát ez nem
ismétlődő munka: egyszer 20-30 perc, és hetekig nem kell hozzányúlni.

### Van gyorsabb út is — de az fizetős

A portálnak van hivatalos, **csoportos** lekérdezése: kitöltesz egy „Csoportos
beszámoló kérő lap" nevű űrlapot, és elküldöd az `e-beszamolo@mkifk.hu` címre.
Az így kapott fájl egy paranccsal betölthető.

> ⚠️ **Ez költségtérítéses.** Az űrlap első fele számlázási adatokat kér. Az árat
> nem tünteti fel — ajánlatot adnak rá. Viszonyításnak: egy cég pénzügyi
> beszámolója az Opten webshopjában 759 Ft, tehát 30 cég kb. 23 000 Ft — ugyanez
> kézzel 30 perc.

**A javaslatom:** csináld meg előbb kézzel 20 céggel, és abból döntsd el, kell-e
egyáltalán fizetős forrás. Részletek: [TEENDOK.md](TEENDOK.md) 4.5.

**Ugyanez böngészőből.** A `./leadgen.sh ui` **Riportok → Gazdasági érték**
füle ugyanezt a `report --economic` képet mutatja: HIGH/MEDIUM/LOW-bontás
oszlopdiagramon, és az árbevétel szerint rendezett cégek listája.

---

## 15. folyamat — „Kinőtte a webshopját"  *(8.3)*

**Mikor:** a 14. folyamat után, vagy ha új cégeket dolgoztál fel.

**Az ötlet:** a dobozos webshop-rendszerek (Shoprenter, Unas, Shopify, Wix,
WooCommerce) induláskor kiválóak, de növekedéskor konkrét korlátokba ütköznek.
Ha egy cég **sok pénzt forgat** ilyen platformon, jó eséllyel már ütközik.

Nincs hozzá új gyűjtés: a weboldalt már letöltöttük, az árbevétel a 14.
folyamatból van.

```bash
./leadgen.sh webshop-growth --dry     # először nézd meg
./leadgen.sh webshop-growth           # élesben
./leadgen.sh report --campaign webshop_growth
```

### ⚠️ Amit a rendszer szándékosan NEM csinál

- **Nem hiszi el a kulcsszót.** Ha egy ügynökség weboldalán ott van, hogy
  „Shoprenter webshop készítés", az az **ő szolgáltatásuk**, nem az ő
  rendszerük. Csak akkor számít találatnak, ha a weboldal **tényleg a
  platformról tölti be a fájljait**, és van rajta kosár.
- **Nem írja felül a meglévő kampányt.** Ha a cég már egy másik kampányban
  van, a webshop-irány csak megjegyzésként mentődik el.
- **Nem írja bele az árbevételt a levélbe.** Soha. A levél csak annyit mond,
  hogy melyik platformot látta.

### A hangnem — ez itt a legfontosabb

A sablon **nem mondja, hogy rossz a platformjuk.** Sokan tudatosan és
elégedetten használják, és gyakran igazuk is van. A levél egy konkrét
korlátra kérdez rá, és a megoldás **kiegészítés, nem csere**.

> ### 🔒 Ez a kampány még nem küld levelet
>
> A `webshop_growth` sablon szövege **vázlat** — az én szövegem, nem a tiéd.
> Amíg át nem írod és fel nem veszed a jóváhagyott kampányok közé, ezek a
> leadek **nem kerülnek ki** a `leads.csv`-be. Lépések:
> [TEENDOK.md](TEENDOK.md) 3.9.

**Ugyanez böngészőből.** A `./leadgen.sh ui` **Riportok → Kampány** füle
kampányt választva ugyanezt a `report --campaign` képet adja: a jóváhagyási
állapotot, az állapot szerinti bontást és a cégek listáját.

---

## 16. folyamat — Az automatikus napi futás  *(12. fázis)*

**Mikor:** egyszer beállítod, utána magától megy.

Eddig minden parancsot te indítottál el. Ettől a fázistól a gép **minden
reggel 7:30-kor** végigcsinálja a gyűjtést, a feldolgozást és az átadást —
neked csak a levelek kiküldése marad.

### Mit csinál magától

Reggel 7:30-kor sorban lefut:

| Lépés | Mit csinál |
|---|---|
| 1. gyűjtés | új cégek a Google Mapsről *(ez pénzbe kerül, napi 50 találat a keret)* |
| 2. domain-feloldás | **a weboldal nélkül beragadt cégeknek megkeresi a domainjét** *(pénzbe kerül, napi 20 cég a keret)* |
| 3. feldolgozás | letölti és elolvassa a weboldalukat |
| 4. minősítés | kulcsszó alapján eldönti: kész-e a lead, átnézésre vár-e, vagy versenytárs |
| 5. fejlesztő-keresés | ki készítette az oldalt, él-e még |
| 6. AI-értékelés | ki a jó lead, és mi legyen a levél első mondata |
| 7. webshop-vizsgálat | dobozos platformon van-e a boltjuk |
| 8. postafiók-olvasás | **válaszok, leiratkozások, visszapattanások behozása** |
| 9. visszajelzés | mindez átvezetve az adatbázisba |
| 10. válasz-besorolás | az AI elolvassa az új válaszokat |
| 11. átadás | megírja a `leads.csv`-t a küldőnek |
| 12. ellenőrzés | van-e baj, amiről szólni kell |

> A 2. lépés (domain-feloldás) 2026-09-04 óta része a láncnak, és
> **szándékosan a feldolgozás ELŐTT** van: a frissen feloldott cég így még
> ugyanabban a futásban végigmehet. Ha utána lenne, egy teljes napot várna a
> következő láncra. Ha nincs feloldásra váró cég, **egyetlen fizetős hívás
> sem indul** — egy üres nap nem kerül pénzbe.

> **Ha egy lépés hibára fut, az Irányítópulton látod** — és ott egy gombbal
> újra is indíthatod. A lánc többi lépése attól még lefut: egy külső
> szolgáltatás kimaradása nem eshet ki egy egész napot.

> A 3. lépés (minősítés) 2026-08-31 óta része a láncnak — korábban csak
> kézzel (`./leadgen.sh qualify`) lehetett elindítani, és enélkül a cégek
> „feldolgozva" állapotban vártak a sorban, senki nem vitte őket tovább.

> A 7. lépés (postafiók-olvasás) 2026-09-02 óta része a láncnak. Korábban ez
> **csak akkor futott le, amikor küldtél** — tehát ha egy nap kimaradt a
> küldés, a válaszok és a visszapattanások észrevétlenül álltak a
> postafiókban. Valós eset: egy visszapattant levélről két napig nem tudott
> a rendszer. Ez a lépés **nem küld semmit**, csak olvas.

### Amit szándékosan NEM csinál magától

**A levélküldést.** A `sender.py --live` marad a te kezedben.

Ez nem hiányosság, hanem döntés: a kiküldés visszafordíthatatlan, és a levél
**a te nevedben** megy ki. A gép előkészít, te elolvasod, és te küldöd el.

Ugyanígy kézi marad az esti `deliverability.py` is — az a küldés után futtatandó.

### A beállítás

```bash
./leadgen.sh schedule install     # ettől kezdve minden reggel 7:30-kor fut
./leadgen.sh schedule status      # fut-e, és mikor futott utoljára
./leadgen.sh schedule uninstall   # ha mégsem kell
```

Az `install` **nem indít el semmit azonnal** — az első futás másnap reggel lesz.

Ha a géped 7:30-kor alszik, a futás **nem marad el**: felébredés után bepótolja.

**⚡ Hagyd a gépet töltőn éjszakára.** Ez a legfontosabb egy mondatban.

A lánc megpróbálja ébren tartani a gépet (`caffeinate`), és **nem érinti a
képernyőt**: az ugyanúgy elsötétül, mint eddig. De **akkumulátoron ez nem
elég.** Mérve 2026-09-08-án: a lánc 7:30-kor elindult, a Mac 7:31-kor
visszaaludt, 7:48-kor felébredt, és így ment tovább — a néhány perces munka
**1 óra 42 percig** tartott, és közben minden hálózati kapcsolat elszakadt.

Ez nem hiba a beállításban. Akkumulátoron a macOS néhány percenként rövid
karbantartó ablakot ad, majd visszaküldi aludni a gépet — ezt a `caffeinate`
nem tudja megakadályozni.

**2026-09-09 óta a lánc erősebben tartja ébren a gépet.** Korábban csak a
*tétlenségi* alvást tiltotta, most magát a rendszer-alvást is
(`caffeinate -s`) — ez **töltőn működik**, akkumulátoron a macOS felülbírálja.

Miért kellett: mérve két egymást követő napon, hálózaton, 100%-on a gép a
lánc közben többször visszaaludt. A 09-09-i futás 54 percig tartott, amiből
~34 perc alvás volt.

**Az ébresztés típusa nem volt a gond.** A 7:25-ös ébredés már addig is
*teljes* ébredés volt — de 75 másodperc múlva a gép visszaaludt, mert semmi
nem tartotta ébren a lánc 7:30-as indulásáig.

**Egy dolog maradt, amit neked kell megtenned** (egyszer, jelszót kér):

```bash
sudo pmset repeat wakeorpoweron MTWRFSU 07:29:00
```

Ez egy perccel a lánc elé teszi az ébresztést, tehát a lánc már ébren
induló gépen kezd. Enélkül is működik, csak lehet, hogy néhány percet késik.

**Alvás esetén sincs baj.** A 2026-09-08-i javítás óta a rendszer túléli:
minden adatbázis-műveletet újrapróbál ébredés után. A 09-09-i futáson
**nulla kapcsolati hiba** volt — csak lassabb lett.

**A fedél lecsukása továbbra is elaltatja a gépet** — azt semmilyen
beállítás nem előzi meg.

Ha reggel 7:30-kor csukva a laptop, a lánc a felnyitás után indul el.

**Ugyanez böngészőből.** A `./leadgen.sh ui` **Beállítások → Ütemezés** füle
mutatja, telepítve és betöltve van-e a lánc, mikor indul, és a
`leadgen_daily.log` utolsó sorait. Telepítés/eltávolítás gombbal, mindkettő
megerősítést kér — pontosan ugyanazt a két függvényt hívják, ami a CLI
`schedule install`/`uninstall` mögött is fut.

### A napi rutinod ezután

```bash
# ── REGGEL ─────────────────────────────────────────────────────
./leadgen.sh report --daily   # a gép már dolgozott — mi a helyzet?
./leadgen.sh review           # ha van bizonytalan cég: TE döntesz

cd cold-email-starter
python3 sender.py --dry       # MI MEGY KI MA? — olvasd el
python3 sender.py --live      # ÉLES KÜLDÉS

# ── ESTE, 17:00 után ───────────────────────────────────────────
python3 deliverability.py     # napi jelentés
cd .. && ./leadgen.sh feedback
```

A `report` és az `export` kikerült a reggeli rutinból: azokat a gép már
elvégezte. A `report --daily` viszont maradt — **ez mutatja meg, mi történt.**

### Ha kézzel akarod lefuttatni a láncot

```bash
./leadgen.sh daily --dry          # mit csinálna? (semmit nem futtat)
./leadgen.sh daily                # az egész lánc, most
./leadgen.sh daily --skip-ingest  # ugyanaz, de a FIZETŐS gyűjtés nélkül
```

### Riasztások — ha baj van, szólni fog

A gép magától fut, tehát ha valami elromlik, senki nem olvassa a kimenetet.
Ezért három dologra figyel, és ezekről **emailt küld a saját címedre**:

| Riasztás | Mit jelent |
|---|---|
| **kézbesítési gond** | túl sok levél pattan vissza, vagy a Google elutasítja a küldést |
| **elfogytak a leadek** | 3 napja nincs kiküldhető cég — valahol elakadt a folyamat |
| **megválaszolatlan érdeklődő** | valaki érdeklődött, és 24 órája nem válaszoltál neki |

Az utolsó a legfontosabb: **ez a legdrágább lead a rendszerben.**

Ugyanezek megjelennek a `./leadgen.sh report --daily` tetején is, és bekerülnek
a `cold-email-starter/data/alerts.log` fájlba.

**Ugyanarról a bajról naponta csak egyszer kapsz emailt.** Ha minden reggel
ugyanaz az üzenet jönne, egy hét múlva szűrőt tennél rá — és akkor a valódi
riasztást sem vennéd észre.

Ha nem érkezik email, a riasztás akkor is megvan a fájlban és a riportban.
Beállítás: `ALERT_EMAIL=sajat@cimed.hu` a gyökér `.env`-ben.

**Hol látod, mi van beállítva.** A `./leadgen.sh ui` **Beállítások →
Beállítások** füle kiírja a gyökér és a küldő `.env`-jének minden értékét —
a titkokat (API-kulcsok, `DATABASE_URL`, SMTP-jelszó) csak az utolsó pár
karakterig maszkolva, hogy lásd, be van-e állítva valami, anélkül hogy
kimásolhatnád. **A felület nem írja a `.env`-et** — kézi szerkesztés marad.
A **Diagnosztika** fül a motorháztető alá enged: mely engine-ek aktívak,
mely kampányok vannak jóváhagyva, mely migrációk futottak le, és hol tart a
feedback-import fájlonként.

---

## 18. folyamat — Hasonló cégek keresése  *(KIKAPCSOLVA)*

> **⚠️ Ez a forrás 2026-09-14 óta nem fut**, az álláshirdetés-alapú
> kampánnyal együtt és ugyanazért: ugyanabból a fájdalomból keres, tehát
> ugyanolyan méretű cégeket talál. A 316 már begyűjtött lead a polcon marad,
> a keresőkifejezések (magok) is megvannak. Visszakapcsolás:
> `leadgen/engines.py` → `ops_lookalike` → `enabled=True`.


**Mikor:** magától fut, minden reggel. Neked most nincs vele dolgod.

**Mi ez, egyszerűen:** a 8. folyamat (álláshirdetések) minden cégnél
megtalál egy konkrét működési problémát — például *„szervizkoordináció és
nyilvántartás"*. Ez a folyamat megkeresi azokat a cégeket, **akik ugyanazt
csinálják**, feltételezve, hogy hasonló a bajuk.

Két lépésben megy, mindkettő a napi lánc része:

```bash
./leadgen.sh lookalike seeds     # az AI kitalálja: mi az iparág, mit keressünk
./leadgen.sh ingest lookalike    # lefuttatja a kereséseket a Google-ben
./leadgen.sh lookalike list      # mi áll készen, és melyik problémából
```

**⚠️ Ezek a cégek egyelőre NEM kapnak levelet.** Szándékosan. Amíg nincs
sablon a kampányhoz, a rendszer csak gyűjt. Ez most azt teszteli, hogy a
gyűjtés hibátlanul fut-e.

**Miért kell hozzá külön levélszöveg** (és miért nem jó a 8. folyamaté): az
álláshirdetéses levél arra hivatkozik, hogy *„láttam a hirdetésüket"*. Ezeknek
a cégeknek nincs hirdetésük — róluk **semmit nem tudunk**, csak azt, hogy
ugyanabban a szakmában vannak. A levél tehát nem állíthatja, hogy nekik ilyen
problémájuk van. Az majd úgy fog működni, hogy a szakmáról mond általános
megfigyelést, a személyes rész pedig **a saját weboldalukból** idéz.

**Az AI nem mindenből csinál keresést**, és ez szándékos:

| Kihagyja | Miért |
|---|---|
| nagyvállalat, egyetem, kamara | a hasonló cégek is azok lennének — nem ők a célközönség |
| szoftvercég, ügynökség | ezek a **versenytársaid** lennének |
| bizonytalan besorolás | a rossz iparág nem „kicsit rosszabb", hanem teljesen más |

**Mi van még hátra**, mielőtt ez levelet küldhet: a cégnevek javítása, egy új
AI-mondatgenerátor, a minősítés beállítása — és a **három levélszöveg, amit
neked kell megírnod**. Szólok, amikor a többi kész.

---

## 17. folyamat — A felület

**Mikor:** bármikor — a napi rutin terminál nélkül, elejétől végig
végigvihető rajta (a `--live` küldés kivételével, ami szándékosan kézben marad).

```bash
./leadgen.sh ui
```

Ez elindítja a háttér-API-t (FastAPI, 8000-es port) és a felületet (Next.js,
3000-as port), és megnyitja a böngészőt. Ctrl+C mindkettőt leállítja. **Csak
a saját gépeden (`localhost`) érhető el** — a DB valódi cég- és
személyes adatot tartalmaz, nincs kitett port.

A bal oldali sáv nyolc oldalt ad:

| Oldal | Mit mutat |
|---|---|
| **Irányítópult** | a `report --daily` képe: riasztások, a mai keret, a sorbanállás, „rád vár" |
| **Cégek** | lista szűréssel/kereséssel + részletnézet (nyers forrás, AI-szögek és szó szerinti idézetek, pénzügy, jóváhagyás/elutasítás, **email cím hozzáadása**) |
| **Válaszok** | a beérkezett válaszok besorolással, kiemelve az érdeklődőket (24 órás órával) |
| **Riasztások** | az `alerts` tábla, aktív és lezárt |
| **Futtatás** | bármelyik parancs indítása gombbal, élő kimenettel; fizetős parancsoknál becsült költség + megerősítés |
| **Küldés** | a kétlépcsős kiküldés: előnézet a teljes levelekkel, aztán külön „Éles küldés" gomb |
| **Riportok** | tölcsér, grounding, gazdasági érték, kampányonkénti bontás, LLM-költségek, mérőeszközök állapota, a küldő nyers CSV-i |
| **Beállítások** | az ütemezés telepítése/eltávolítása, a `.env` maszkolt értékei, diagnosztika |

Minden képernyőnél az adott folyamat leírásánál (fentebb) egy **„Ugyanez
böngészőből"** bekezdés mondja el, melyik fülön található és mit vár el a
CLI-hez képest.

**Amit a felület szándékosan nem tud:**

- **Nem indítja a `sender.py --live`-ot közvetlenül.** Ezt a szervert
  kényszeríti ki, nem a gomb — az éles küldés a `Küldés` oldalon, két
  lépésben megy (előnézet → külön megerősítés).
- **Nem írja a `.env`-et.** A Beállítások fül csak megmutatja, mi van
  beállítva (a titkokat maszkolva) — a szerkesztés kézi marad.
- **Nem mutat megnyitási arányt.** Nincs nyitás-követés, és nem is lesz — ez
  a küldő saját invariánsa.
- **Nem szivárogtat titkot.** API-kulcs, jelszó, `DATABASE_URL` egyetlen
  API-válaszban sem jelenik meg teljes értékben.

Ha az API nem érhető el (pl. nem fut a `./leadgen.sh ui`, vagy közben
leállt), minden oldal egy „Nem érhető el az API" üzenetet és egy **Újra**
gombot mutat — nem fagy be és nem üres képernyőt ad.

---

## 19. folyamat — „Hol tart most a lánc?"  *(élő folyamatábra)*

**Mikor:** amikor tudni akarod, mi történik éppen, vagy hogy miért nem
futott le valami.

A felületen (`./leadgen.sh ui`) a bal oldali menüben: **Napi lánc**.

Amit mutat:

- **hol tart most** — melyik lépés fut éppen, forgó ikonnal
- **mi ment jól, mi bukott el** — lépésenként, színnel
- **mennyi ideig tartott** — és mikor indult
- **a hiba részletei** — a hibás lépésnél a napló nyílik ki magától

Amíg a lánc fut, az oldal **magától frissül** (3 másodpercenként). Ha nem
fut, ritkábban.

**Új lépések maguktól megjelennek.** A lista nem kézzel van beírva a
felületbe, hanem abból jön, ami ténylegesen a láncban van. Ha később új
lépés kerül be, az másnap már ott lesz az ábrán is — nem kell szólni senkinek.

**Ha egy lépés hibára futott:** a lépésnél ott a parancs, amivel kézzel
újraindítható, és a „Futtatás" oldalon gombbal is megy.

---

## 20. folyamat — Kisvállalkozások a Google keresőből  *(új kampány)*

**Mikor:** magától fut, minden reggel. Kézzel akkor indítod, ha többet akarsz.

Ez a kampány **kisvállalkozókat** keres: olyan cégeket, akiknek van
weboldaluk, de valami hiányzik róla. A gondolat egyszerű: rákeresünk egy
szakmára egy városban (például „autószerviz Debrecen"), és megnézzük a
találati lista **első két oldalát**. Az így kapott ~20 cég weboldalát a
rendszer letölti, és eldönti, **mivel lehet őket megkeresni**.

Három dolgot néz:

| Amit talál | Mivel keressük meg őket | Kampány |
|---|---|---|
| a **második** találati oldalon vannak a saját szakmájukra | keresőoptimalizálás | `seo_gap` |
| az oldal telefonon nem használható, régi rendszerverzió, Flash | felújítás | `web_modern` |
| nincs rajta ajánlatkérő, kalkulátor, időpontfoglalás | webes rendszerek és alkalmazások | `web_funkciok` |

**A harmadik szög szakmánként mást néz.** Egy ügyvédi irodánál a hiányzó
árkalkulátor nem probléma, egy költöztetőnél viszont pont az a horog. A
rendszer ezért szakmánként tudja, melyik funkció hiánya számít — és csak arról
ír. Ahol minden releváns dolog megvan, a cég a polcon marad.

**Ebből a kampányból két levél megy ki**, nem három: egy első és egy
emlékeztető.

### Nincs benne AI, és ez szándékos

Minden jel **mérhető tény** a letöltött oldalból: van-e mobil beállítás, mit
ír a forrás a szerkesztőrendszeréről, van-e kitölthető űrlap, hányadik
helyen szerepel a keresőben. Egy AI ugyanezt döntené el — csak pénzért,
lassabban, és néha tévedne. Itt nincs mit tippelni.

### A parancsok

```bash
./leadgen.sh ingest webaudit --dry     # mire keresne rá (INGYENES, csak terv)
./leadgen.sh ingest webaudit           # FIZETŐS: ~0,5 cent / keresés
./leadgen.sh enrich                    # a weboldaluk letöltése
./leadgen.sh webaudit                  # a besorolás (INGYENES)
./leadgen.sh webaudit --dry            # csak megmutatja, mit csinálna
./leadgen.sh webaudit --all            # mindent újraszámol (pl. javítás után)
./leadgen.sh report --campaign seo_gap # hol tart a kampány
```

A napi lánc naponta **10 keresést** futtat le. A 232 előre felvett keresés
így nagyjából három hét alatt megy végig. A sorrend a `leadgen/engines.py`-ban
van, és ez a sorrend a fontossági sorrend is:

1. a mostani 12 szakma (autószerviz, fogászat, ügyvédi iroda, könyvelő iroda,
   kertépítés, klímaszerelés, bútorasztalos, költöztetés, redőny, medence,
   takarítás, autósiskola),
2. **bérlés és kölcsönzés** — szerszám- és gépkölcsönző, sátorbérlés,
   rendezvénytechnika, buszbérlés, utánfutó, tárolóbérlés,
3. **rendezvény és ellátás** — catering, rendezvényszervező, nyomda, varroda,
4. **szakipari kivitelezők** — burkoló, tetőfedő, nyílászáró, kőműves, festő,
   kazánszerviz.

A bérlés azért van elöl, mert ott a foglalási és készletnyilvántartó rendszer
természetes eladás. A kivitelezők azért vannak a végén, mert ott sok az
egyszemélyes vállalkozás.

### Amit a rendszer szándékosan nem állít

**„Nem találtam", soha nem „nincs".** Ha a levél azt írja, hogy nem talált
ajánlatkérő űrlapot, az arról szól, amit a rendszer látott. Lehet, hogy van
nekik, csak egy olyan aloldalon, ahová nem jutott el. A „nem találtam" ilyenkor
is igaz mondat marad — a „nincs" viszont hazugság lenne, és a címzett azonnal
kiszúrná.

**Aki az első oldalon van, arra nem megy SEO-levél.** Neki nincs is ilyen
problémája, és ezt ő tudja a legjobban.

**Nem minősítjük az oldalukat.** A levél tényt mond („telefonon kicsinyítve
jelenik meg"), nem véleményt („régimódi"). Ugyanaz a szabály, mint a
webshopos kampánynál.

**Aki weboldalt vagy SEO-t árul, kiesik.** Ők a versenytársak — a rendszer
tiltólistára teszi őket, nem ír nekik.

### A megszólítás

A cégnevet a Google-találat címéből kapjuk, ami gyakran nem név, hanem
kulcsszavas oldalcím. A rendszer ezért minden új cégnél megtisztítja
(`./leadgen.sh cegnevek`, AI, kb. két tized fillér cégenként), és három
szabály véd:

- a modell **csak rövidíthet** — ami nem a nyers névből vagy a domainből jön,
  azt elvetjük,
- ha nincs használható név, a levél **semleges megszólítással** indul,
- a **város lekerül** a név végéről („Szabó Árnyékolástechnika Budapest" →
  „Szabó Árnyékolástechnika"), de a név elején maradhat („Budapest Dental").

### Hogyan nézd meg a leveleket írás közben

```bash
./leadgen.sh preview --campaign web_funkciok              # 5 teljes levél
./leadgen.sh preview --campaign seo_gap --stage follow_up_1
./leadgen.sh preview --campaign web_funkciok --mondatok   # csak a nyitómondatok
```

A `--mondatok` azt mutatja meg, hányféle nyitómondat megy ki és melyik hány
céget érint. Ez írás közben többet ér, mint egyetlen levél: a mondat és az utána következő bekezdés együtt alkot egy gondolatot, tehát a szöveget ahhoz a
néhány alakhoz kell igazítani.

A többi kapcsoló valódi cégekkel, a valódi nyitómondattal mutatja a levelet — de **nem küld
semmit**, és a küldő listájához (`leads.csv`) sem nyúl. Ehhez nem kell
jóváhagynod a kampányt, tehát nyugodtan futtathatod írás közben, minden
mentés után.

### Ez a kampány 2026-09-15 óta ÉL

Mind a három kampány jóvá van hagyva, az első leveleket te írtad át. Az első
81 levél 09-15-én ment ki.

⚠️ A **második** levelük még vázlat, és az első után 5 nappal magától megy ki.
Átnézni: `./leadgen.sh preview --campaign web_funkciok --stage follow_up_1`
(TEENDOK.md 3.12).

---

# Mi nincs még kész

A **webes felület** (13. szakasz, [WEBUI-TERV.md](WEBUI-TERV.md)) 2026-08-30-án
lezárult (F0–F11): minden tervezett képernyő megvan, hibaállapotokkal,
API-szerződés tesztekkel, és a napi rutin terminál nélkül végigvihető rajta —
lásd „17. folyamat — A felület" fentebb.

**Ami épül:** a **hasonló cégek keresése** (18. folyamat) gyűjt, de még nem
küld levelet. Ami hiányzik hozzá:

| Mi hiányzik | Kié |
|---|---|
| ~~a cégnevek javítása~~ | ✅ kész (2026-09-08) |
| ~~minősítés: mikor jó egy ilyen lead~~ | ✅ kész (2026-09-08) |
| ~~az iparági mondat bekötése a levélbe~~ | ✅ kész (2026-09-08) |
| **a három levélszöveg átírása** | **te** |
| a kampány jóváhagyása (`APPROVED_CAMPAIGNS`) | te |

A cég-specifikus mondat (a saját weboldalukból) szándékosan elhalasztva —
lásd [OPCIONALIS.md](OPCIONALIS.md) C4.

**A napi lánc 2026-09-14 óta rövidebb:** 28 lépés helyett 14. A
kikapcsolt két forrás minden lépése kimaradt belőle, köztük az összes
fizetős. Ha visszakapcsolod valamelyiket, a lépései maguktól visszakerülnek.

**A kisvállalkozói kampány (20. folyamat) 2026-09-15 óta küld.** Ami még
hátra van belőle:

| Mi hiányzik | Kié |
|---|---|
| ~~a keresés, a besorolás és a három szög~~ | ✅ kész (2026-09-11) |
| ~~az első levelek átírása és a jóváhagyás~~ | ✅ kész (2026-09-15) |
| **a második levelek átírása** (5 napod van rá) | **te** |

További megszólítási okok (hogy kevesebb cég essen ki) tervben:
[docs/TERV-SEO-KAMPANY.md](docs/TERV-SEO-KAMPANY.md).

---

# Ha valami baj van

| Amit látsz | Mit jelent | Mit csinálj |
|---|---|---|
| `Nincs kuldheto cimzett` | üres a `leads.csv` | `./leadgen.sh export` |
| `Guards HIBA -> nem kuldunk semmit` | nem éri el a postaládát | ellenőrizd a netet és a `.env`-et |
| `A mai keret elfogyott` | ma már 20 levél kiment | holnap folytatódik, ez normális |
| `nincs beallitva a DATABASE_URL` | hiányzik a gyökér `.env` | `./leadgen.sh db info` |
| `HIBA: nincs ANTHROPIC_API_KEY` | nincs AI-kulcs | csak az AI-parancsokat érinti, a küldés megy |
| `deliverability.py` 1-es hibakód | **riasztás**, nem programhiba | olvasd el a kiírt üzenetet |
| teszt-domainek a listában | `.invalid` címek maradtak bent | `./leadgen.sh dev clear-seed` |
| `helyi szuro KIZART: ...` | egy cím nem ment át az ellenőrzésen | ez helyes működés, nem hiba |
| a napi lánc nem futott le | alvó gép vagy hibás beállítás | `./leadgen.sh schedule status` |
| `A(z) ... lepes hibara futott` | egy lépés elakadt, a többi ment tovább | nézd meg a naplót: `cold-email-starter/data/leadgen_daily.log` |
| `a riasztasi email NEM ment ki` | az értesítés nem ért célba | a riasztás ettől megvan: `data/alerts.log` és `report --daily` |
| `arbevetel gyanusan kicsi` | valószínűleg ezer forintot írtál | szorozd meg 1000-rel a `revenue_huf` mezőt |
| `NINCS ILYEN CEG` az importnál | a sor nem párosítható | töltsd ki a `company_id` vagy a `normalized_domain` oszlopot |
| `nincs letoltott oldal` a 8.3-nál | a cég weboldala még nincs feldolgozva | `./leadgen.sh enrich` |
| `Nincs auditalando ceg` | minden behozott céget már besorolt | új cégek: `./leadgen.sh ingest webaudit` |
| `nincs megszolithato problema az oldalon` | a cég oldalán nem talált semmi megfoghatót | ez helyes működés: a cég a „polcon" marad, nem vész el |
| `HIBA: a(z) 'web_audit' engine-t nem a kozos qualify minositi` | rossz parancsot indítottál | `./leadgen.sh webaudit` |
| `EMAIL_VALIDATION=full, de nincs REOON_API_KEY` | hiányzik a kulcs | csak az ingyenes szűrő fut, a küldés megy |
| `A(z) ingest lepes hibara futott` a napi naplóban | nem jöttek be új cégek aznap | ha **2 napon át egymás után** ismétlődik, a rendszer 2026-09-04 óta **magától riaszt** — nézd meg: `./leadgen.sh report`. Az aznapi találatok egy része ilyenkor is megvan: `./leadgen.sh ingest potlas` (ingyenes) |
| riasztás: „a(z) `X` lépés N×-szer egymás után hibára futott" | egy napi lánc-lépés (pl. `ingest`) 2+ napja folyamatosan bukik | nézd meg a naplót: `cold-email-starter/data/leadgen_daily.log` — a hiba oka ott van a végén |
| egy cím visszapattant, ami nem is tűnt valódinak | egy régebbi feldolgozás rossz helyről (pl. egy űrlap-mezőből) olvasta ki a címet | `./leadgen.sh review --reject <domain>` (ha volt aktív megkeresés), majd `enrich --redo <domain>` és `enrich` |

**Ha elakadsz:** `./leadgen.sh report` szinte mindig megmondja, mi a következő
lépés. Minden parancs újrafuttatható — egyik sem csinál kárt attól, hogy
kétszer futtatod.

---

<!-- ─────────────────────────────────────────────────────────────────────
     AGENTNEK: ezt a fájlt KÖTELEZŐ frissíteni, ha egy szakasz új
     folyamatot vagy új parancsot ad a rendszerhez. A szabály a
     CLAUDE.md-ben is szerepel. Amit karban kell tartani:
       - új folyamat  -> új számozott szakasz
       - új parancs   -> a megfelelő folyamatba
       - ha valami elkészül -> ki a "Mi nincs még kész" táblából
       - új gyakori hibaüzenet -> a "Ha valami baj van" táblába
     A stílus: rövid mondatok, semmi szakzsargon magyarázat nélkül.
     ───────────────────────────────────────────────────────────────── -->
