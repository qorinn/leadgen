# Opcionális módosítások

> Élő lista. Semmi nem sürgős — a rendszer mindegyik nélkül működik.
> Ha eszedbe jut valami, szólj, és felveszem ide. Ha kérsz egyet, megcsinálom.
>
> A becslés **agent-munkaidő**, nem a te időd.

---

## A) Már megbeszéltük

### A1. ~~Gemini → GPT csere~~ — ✅ **KÉSZ (2026-08-22)**

**Elkészült, a becsült ~30 perc tartott.** Az OpenAI a BULK tier
alapértelmezése; a **Gemini-integráció érintetlenül megmaradt** a
`llm.py`-ban, egy `.env` sorral visszakapcsolható.

Amit a csere igényelt (pontosan annyi, amennyit becsültem):
egy új függvény (`_call_openai`), a névfelismerés bővítése, egy kulcs a
configban. **A hívó oldalak — `score.py`, `classify.py`, `evals.py` — egyetlen
karakterrel sem változtak.**

Egy dolgot menet közben javítani kellett: a hibaüzenetek bedrótozva kérték a
`GEMINI_API_KEY`-t. Modellváltás után ez rossz kulcsot kért volna. Most a
**providerből** vezetjük le (`llm.kulcs_hianyzik`), tesztsorral védve.

<details><summary>Az eredeti leírás</summary>

**Miről szól:** jelenleg két AI-szolgáltató van bedrótozva — a Claude (válasz-
értelmezés) és a Gemini (nagy volumenű leadszűrés, még nincs éles feladata).
A Gemini helyére bármikor jöhet GPT.

**Mennyire bonyolult:** kevéssé. A kód a **modell nevéből** ismeri fel, melyik
szolgáltatóé, ezért csak ennyi kell:

- egy új függvény a GPT híváshoz (~40 sor, ugyanolyan alakú, mint a meglévő
  Gemini-hívás)
- három egysoros kiegészítés: névfelismerés, API kulcs, elérhetőség-ellenőrzés

A többi kód **nem változik** — a válasz-értelmező, a bake-off, a riport
ugyanúgy fut tovább.

**Javaslatom:** ne cseréld le vakon, hanem **tegyük be a GPT-t versenyzőnek.**
Az eredeti terv eleve jelöltként sorolja fel (`gpt-5-nano`, `gpt-5-mini`), és
a beépített összehasonlító (`eval bakeoff`) pont arra való, hogy ne
találgassunk: ugyanaz a 30 teszteset, három modell, a mérés dönt.
A terv ártáblázata szerint a `gpt-5-nano` a legolcsóbb jelölt.

> Ehhez OpenAI API kulcs kell, és a 30 teszteset ([TEENDOK.md](TEENDOK.md) 3.3).

</details>

---

### A2. A leiratkozó oldal kivétele az Analyticsből  `~10 perc (a weboldal repójában)`

**A gond:** a leiratkozó URL tartalmazza a személyes tokent
(`/leiratkozas/<token>`), és a Google Analytics ezt `page_path`-ként elküldi a
Google-nek. Ez egy **személyhez köthető azonosító** — méghozzá pont azon az
egy oldalon, ahová azok érkeznek, akik kifejezetten békét kértek.

A cookie-banner miatt valószínűleg nem jogsértő (a mérés csak hozzájárulás
után indul), de fölösleges kockázat. Mellékesen a bannert is el kell tüntetnie
a látogatónak, mielőtt leiratkozhat — rossz élmény pont ott.

**Megoldás:** a `/leiratkozas/*` útvonal kizárása a mérésből, vagy a token
levágása a küldött útvonalból. Ez a **weboldal repójában** van, nem itt.

---

### A3. Az érvénytelen leiratkozó link 404 helyett 200  `~5 perc (a weboldal repójában)`

Jelenleg az érvénytelen token **404-et** ad. Szemantikailag rendben, de
levélbe ágyazott linknél a 200 biztonságosabb: egyes céges link-ellenőrzők a
404-et „törött link"-ként jelölik, ami rontja a levél megítélését.
A megjelenített oldal maga jó.

---

### A4. `UNSUB_BASE_URL` a `www.` verzióra  `~1 perc`

A `paladi-web.hu` 301-gyel átirányít a `www.paladi-web.hu`-ra. Működik (az
űrlap relatív, a POST jó helyre megy), de egy fölösleges ugrás van a
levélben lévő linkben. A `.env`-ben:

```
UNSUB_BASE_URL=https://www.paladi-web.hu/leiratkozas
```

Utána egy `./leadgen.sh export` kell, hogy a `leads.csv` frissüljön.

---

### A5. Inbox placement mérés  `~2 óra + előfizetés`

Seed-listás mérés: elküldöd ugyanazt a levelet több szolgáltatónál lévő
teszt-fiókoknak, és megnézik, melyik fülbe esett (GlockApps, MailReach,
Inbox Monster).

**Most nem éri meg:** a szerkezeti javítások után a próbaleveled a fő
postaládába érkezett. Akkor térj vissza rá, ha a válaszarány indokolatlanul
leesik, vagy új sablon/kampány indul.

Ingyenes változat: ugyanaz a levél egy privát Gmailre, egy céges
Workspace-címre és egy outlook.com-ra.

---

### A6. Hard bounce után újrapróbálás másik címmel  `~1 óra`

**Jelenleg:** ha egy cím visszapattan, a céget **nem** próbáljuk újra másik
címmel. Ez tudatos döntés (2026-08-20): a bounce az egyetlen hiba, ami
visszamenőleg is kárt okoz, és a második cím ugyanabból az elavult forrásból
származna.

**Mikor térjünk vissza rá:** ha már van ügyfél, és a lead-utánpótlás válik
szűk keresztmetszetté. Akkor `rejected` helyett `ready` + cooldown jöhet, de
csak olyan második címre, amit a Reoon `valid`-nak mért.

---

### A7. Fizetős céginformációs adatforrás  `~3 óra + előfizetés`

**A helyzet:** a 11. fázisban kiderült, hogy az e-beszámoló portál automatikus
lekérdezése jogilag nem járható (captcha + „hitelezővédelmi cél" a
Felhasználási Feltételekben). Marad a kézi lista és a hivatalos, e-mailben
igényelt csoportos lekérdezés (TEENDOK.md 4.5).

**Amit lehetne:** van fizetős magyar céginformációs API (Opten, Bisnode/Dun &
Bradstreet, Céginfo). Ezek szerződéssel, gépi lekérdezéssel adják ugyanezt az
adatot — árbevétel, létszám, adószám, jogi cégnév.

**Mit adna:** ez oldaná meg azt is, hogy **jelenleg 0 cégnek van adószáma** a
DB-ben, és hogy a Maps-leadek 78%-ánál csak márkanevet ismerünk, nem jogi
cégnevet — ami a beszámoló-kereséshez kellene.

**A kód készen áll rá:** a `financials.ment()` egy `forras` paramétert kap
(`manual` / `csv_import` / `api:<nev>`). Egy adapter beírása után minden
más — az `economic_value`, a bónusz, a 8.3 metszet — változatlanul működik.

**Mit tudunk az árról (2026-08-27):** az API-előfizetéseknek **nincs publikus
listaára** — Opten és Bisnode is ajánlatkérésre dolgozik. Viszonyítási pont a
darabáras webshop: egy pénzügyi beszámoló **759 Ft**, egy hatályos cégadatlap
1 320 Ft. Előfizetésben ez darabonként olcsóbb, de csak ajánlatból derül ki.

**Mikor éri meg:** ha havonta több száz céget kell minősíteni. 20-30 leadnél
a kézi út olcsóbb — és az e-beszámoló csoportos igénylése (szintén fizetős,
TEENDOK.md 4.5) is olcsóbb lehet nála.

### A8. Webshop-célzott Maps engine  `~30 perc (adat, nem kód)`

**A helyzet:** a 8.3 („kinőtte a webshopját") kód kész és mért, de **a
jelenlegi adathalmazon 0 találat** — a listánk marketingügynökségekből és
álláshirdető cégekből áll, azok nem webshopok.

**Amit lehetne:** egy új `EngineDef` blokk a `leadgen/engines.py`-ban
webshop-jellegű keresésekkel („webáruház", „online bolt", + iparágak). Az
iparág adat, nem kód — a scrapelés, enrichment, export változatlan marad.

**Mit adna:** a 8.3-nak valódi bemenetet. Enélkül a 8.3 csak akkor talál
valamit, ha véletlenül webshopos cég kerül be másik forrásból.

## B) Amit én javaslok

### B1. ~~A „stop" mintafelismerő elhagyása~~ — **ELVETVE (2026-08-22)**

**Felhasználói döntés: marad.** Az indok, amiért felmerült: az AI
válasz-értelmező látszólag átvette a szerepét. Az indok, amiért mégis marad:
az AI **pénzbe kerül és kézzel indul**, a mintafelismerő pedig **ingyen fut,
minden küldés előtt, magától**.

A kettő nem verseng: a mintafelismerő az egyértelmű eseteket kapja el
azonnal és ingyen, az AI pedig **mögötte** áll a sorban, és a maradékot érti
meg. Ez a sorrend spórol pénzt.

*Ez a döntés a mai szűkítés után érvényes: a listából kikerültek a bizonytalan
minták (`nem érdekel`, `köszönöm, nem`), és csak az egyértelműek maradtak.*

### B2. Postafiókonkénti napi keret  `~1,5 óra`

**A jelenlegi korlát** (mérve 2026-08-22): a küldő két helyen kezeli a
fiókokat, és mindkettő egyenlően bánik velük:

```python
limits.daily_cap()  = cap × a fiókok SZÁMA      # a keret duplázódik
mailer.next_account() = körbejár, egyenletesen   # a levél 50-50%-ban oszlik
```

Vagyis egy második postafiók felvétele **azonnal 20-ról 40-re emeli** a napi
keretet, és a vadonatúj, hideg fiók **az első napon 20 levelet küldene**.

**Miért fáj ez:** így nem lehet egy új domaint lassan bemelegíteni a rendszeren
belül. A [DOMAIN-BEMELEGITES.md](DOMAIN-BEMELEGITES.md) ezért külön példányt
javasol (`cp -r cold-email-starter cold-email-warmup`) — az működik, csak
kicsit kényelmetlen.

**Amit ez a módosítás adna:** fiókonkénti `cap` és fiókonkénti rámpa, hogy a
régi domain teljes sebességgel mehessen, miközben az új napi 3-mal indul.

**Mikor éri meg:** amikor tényleg két domainen küldesz párhuzamosan. Addig a
külön példány olcsóbb megoldás.

### B3. Webes felület  `~1 nap`

A terv 13. fázisa, opcionálisként. Napi 20-40 lead kézzel is átnézhető a
`review` paranccsal. Akkor éri meg, ha a napi átnézés 15 percnél többet visz.

### B4. ~~`score.py` kontakt-ellenőrzés az AI-hívás elé~~ — ✅ **KÉSZ (2026-09-04)**

**Amit megvalósítottunk:** a `score.run()` lekérdezése mostantól megköveteli,
hogy a cégnek legyen használható kapcsolata. A szűrés **az SQL-ben** van, nem
a cikluson belüli `continue`-ban — ez nem stílus-kérdés: Python-oldali
kihagyásnál a `scored_at` `NULL` maradna, a cégek minden nap újra elfoglalnák
a `limit` helyeit, és egy idő után egyetlen jó cég sem jutna el az AI-ig.

Mérve közvetlenül a javítás után: **40 → 3 cég** menne AI-hoz (**92%
megtakarítás**).

A "hasznalhato kapcsolat" definíciója átkerült a `validate.py`-ba
(`CONTACT_USABLE_SQL`), és az `export.py` is onnan veszi — így egy későbbi
szigorítás mindkét helyen egyszerre hat.

**A domain-ellenőrzés külön nem kellett:** domain nélkül nincs enrichment,
tehát kapcsolat sincs — a kapcsolat-szűrés automatikusan kizárja őket. Ezzel
a `resolve-domains` versenyhelyzete is megszűnt: a domain nélküli cégek
`error` állapotban **maradnak**, tehát a parancs újra megtalálja őket.

*(Az eredeti leírás alább, az indoklás és a mérési adatok miatt.)*

### B4 (eredeti leírás). `score.py` kontakt- ÉS domain-ellenőrzés az AI-hívás elé, + a `resolve-domains` versenyhelyzete  `~30 perc`

**A jelenlegi viselkedés** (mérve, majd ugyanaznap bővítve, 2026-08-31): a
`leadgen/score.py` az ops_pain (Profession.hu) cégeket AI-val minősíti, és
csak UTÁNA — a `status`-t eldöntő lépésnél — nézi meg, van-e használható
kapcsolata (`van_kapcsolat`). Ha nincs, a cég `status='scored'`-ra áll
(`"nincs hasznalhato kapcsolat"` jegyzettel), de az AI-hívás (és a vele járó
token-költség) **már megtörtént**.

**Ez ELSŐRE csak pénzkidobásnak tűnt, de valójában rosszabb: eltéríti a
domain-feloldás egyetlen belépési pontját.** A `score.run()` lekérdezése
(`status not in ('suppressed','rejected')`) **nem zárja ki** a domain
nélküli, `status='error'` cégeket sem — tehát a napi lánc automatikus
`score` lépése ezeket a cégeket IS AI-val minősíti, és a saját döntése
szerint kiírja őket `error`-ból `scored`/`ready`-be. A `resolve-domains`
(Google Maps-es domain-feloldás) viszont **kizárólag `status='error'`**
cégeket keres — miután a `score` egyszer hozzáért egy domain nélküli
céghez, az a `resolve-domains` számára örökre láthatatlanná válik, hiába
nincs neki valójában domainje.

Élesben ellenőrizve (2026-08-31): **mind a 32 domain nélküli ops_pain cég**
`scored`/`ready` állapotban volt, **egyetlen egy sem `error`-ban** — a
`resolve-domains`-nak jelenleg nincs mit feldolgoznia, pedig mind a 32-nek
tényleg nincs domainje. A napi lánc lépéssorrendje (`ingest → enrich →
qualify → dead-dev → score → ...`) miatt ez minden reggel, minden új
domain nélküli cégen automatikusan megtörténik, mire az ember egyáltalán
kézzel elindíthatná a `resolve-domains`-t.

**Amit ez a módosítás adna:** két külön szűrés, ugyanabban a `score.run()`
lekérdezésben:
1. domain-ellenőrzés (`normalized_domain is not null`) — egy domain nélküli
   cég meg se induljon az AI felé, amíg a `resolve-domains` esélyt nem
   kapott rá;
2. kontakt-ellenőrzés (a meglévő `van_kapcsolat`) — korábbra hozva, hogy egy
   domainnel rendelkező, de kapcsolat nélküli cég se fusson be feleslegesen.

A cég egyik esetben sem esne ki — csak később, a `resolve-domains`/
kontakt-találat UTÁN kapná meg az AI-minősítést, amikor már tényleg
exportálható lenne belőle valami.

**Mikor éri meg:** most már nem csak "ha sokat költünk feleslegesen" kérdés
— a `resolve-domains` parancs jelenleg gyakorlatilag használhatatlan emiatt.
Mérőszám: a `domain_missing` címkéjű cégek száma `status='error'`-ban
(ma: 0, a valós domain-hiányos cégek száma: 32).

---

## C) A te ötleteid

*(ide kerülnek, amiket menet közben mondasz)*

### C1. Leiratkozás HTML linkként — MEGFONTOLVA, egyelőre marad plain text

**A felvetés** (2026-08-31): zavaró, hogy a leiratkozó link teljes URL-ként
látszik a levél alján, nem kattintható szövegként ("unprofessional" hatás).

**Miért marad mégis plain text:** ez nem elfeledett részlet, hanem egy mért,
dokumentált döntés a küldőben (`cold-email-starter/mailer.py` fejléce). Az
első éles próbalevél HTML-es/tömeges jelekkel a Gmail **Promóciók** fülén
landolt, nem az Elsődlegesben. Emiatt a rendszer tudatosan kerül minden
jelet, ami "tömeges levelezőnek" néz ki: nincs `List-Unsubscribe` fejléc
sem (pedig azt könnyű lenne feltenni), és quoted-printable kódolást használ
base64 helyett, hogy géppel nézve is emberi kézzel írt levélnek tűnjön. Egy
HTML link ennél is erősebb "ez marketing-levél" jel lenne — pont azt adná
fel, amiért a rendszer egyáltalán plain textet küld
(CLAUDE.md Invariánsok #5: "Nincs HTML levél. Plain text only.").

**Mikor éri meg mégis megfontolni:** a `mailer.py` maga jelzi, hogy ez a
döntés napi 20 levélnél érvényes — a Gmail 2024-es "bulk sender"
előírásai napi 5000 levél felett **kötelezővé teszik** a
`List-Unsubscribe` fejlécet. Ha valaha odáig nő a volumen (jelenleg
elképzelhetetlenül távoli), a HTML kérdést is újra kell nyitni, mert addigra
a bulk-jelek elkerülése amúgy sem lesz opció.

---

### C2. Scrapling mint scraper-keretrendszer — ÁTNÉZVE, most nem cseréljük

**A felvetés** (2026-09-02): a saját crawler helyett a
[Scrapling](https://scrapling.readthedocs.io/) (BSD-3, ingyenes, aktívan
fejlesztett) átvenné-e hosszú távon a cégek weboldalának feldolgozását?

**Amit tud, és nekünk mit érne** — a 2026-09-02-i hibavizsgálat hat oka
alapján (ott mindegyiket megmértük):

| A mi problémánk | Megoldotta volna? |
|---|---|
| Cloudflare email-obfuszkáció (16 domain) | ❌ nem — az visszafejtés, nem letöltés |
| Üres attribútum → TypeError | ❌ nem (bár lxml-lel talán fel sem merül) |
| Hibás link → ValueError | ❌ nem — az `urllib`, marad a miénk |
| Hiányos HTTP-fejléc → 403 (3 domain) | ✅ igen — `stealthy_headers` alapból |
| `error` cégek újrapróbálása (11 nyert) | ✅ igen — beépített `retries=3` |
| JSON-LD-ből kiolvasás | ❌ nem |
| **JS-ből felépülő oldalak (11 cég)** | ✅ **igen — `DynamicFetcher`** |

Vagyis a hat okból kettőt előzött volna meg; a többi a mi saját logikánk,
amit bármelyik könyvtár mellett magunknak kell megírni.

**Amiért mégsem cseréljük le most:**

1. **A fő eladási pontja ütközik a rendszer kimondott hozzáállásával.**
   A Scrapling zászlóshajó-funkciói a botvédelem megkerülése: TLS-ujjlenyomat
   hamisítás, „bypass all types of Cloudflare's Turnstile", fingerprint
   spoofing. A mi crawlerünk ezzel szemben betartja a `robots.txt`-et,
   önazonosító User-Agentet küld (`PaladiLeadBot`, `+https://paladi-web.hu`),
   és 2026-09-02-én **tudatosan nem** változtattuk meg a UA-t, hogy átjussunk
   a `kmumarketing.hu` tiltásán. Már az alap `Fetcher` is alapértelmezetten
   böngészőnek adja ki magát. Ez nem technikai csere lenne, hanem
   irányváltás — és a jogalapot (B2B jogos érdek, publikus forrásból) is
   gyengíti, ha hozzáférés-védelmet kerülünk meg.
2. **A fő újdonsága (adaptív parsing) nálunk nem hasznosul.** A
   `find_similar()` azt a bajt orvosolja, hogy egy oldal-átalakítás eltöri a
   konkrét szelektorokat. Nekünk nincsenek oldal-specifikus szelektoraink:
   általánosakat használunk (`footer`, `nav`, `meta`, `a[href]`) plusz
   regexet. Nincs mit adaptálni.
3. **A sebességi funkciói (Spider, párhuzamosítás, AutoThrottle) sem
   kellenek.** Szándékosan lassan megyünk (1 mp szünet, cégenként max 7
   oldal), és nem a scrapelés a szűk keresztmetszet, hanem a napi küldési
   keret (CLAUDE.md: „nem a leadhiány a szűk keresztmetszet, hanem a küldési
   keret").
4. **Függőség-fegyelem.** A `requirements.txt` szándékosan 8 csomag, és a
   böngészős fetcherekhez Playwright-binárisok kellenének (~500 MB).

**Mikor éri meg mégis megfontolni:** ha a **11 JS-ből felépülő oldal**
(designter.hu, eazy.digital, klikkmarketing.hu, kontraszt.com, lokalitas.hu,
marketing-store.hu, primetech.hu, zepnet.hu és társaik) valóban értékes
leadeket rejt. Ilyenkor a helyes lépés **nem a teljes csere**, hanem egy
szűk, kiegészítő tartalék: ha a letöltött oldal szövege ~500 karakternél
kevesebb, akkor — és csak akkor — böngészővel is megnézzük. Ez a
`DynamicFetcher` (sima Playwright-renderelés), **nem** a `StealthyFetcher`:
a JavaScript lefuttatása nem álcázás, csak ugyanannak az oldalnak az
elolvasása, ahogy egy böngésző tenné.

**Mérőszám, mielőtt bárki nekiáll:** előbb nézz meg kézzel 3-4-et abból a
11-ből. A 2026-09-02-i vizsgálatban két hasonló gyanús oldalról
(omwings.hu, marketingkalkulator.hu) kiderült, hogy a kapcsolat-oldaluk
**amúgy is üres** — csak űrlap van rajta. Ha a 11-ből is ez jön ki, a
böngésző-réteg nulla leadet hozna, cserébe a rendszer nehezebb és lassabb
lenne.

---

### C5. Automatikus válasz az érdeklődőknek — ELHALASZTVA, NYITOTT KÉRDÉSSEL

**Állapot: nincs megépítve** (2026-09-10). A felhasználó kérdésére:
**a rendszerben jelenleg NINCS auto-reply.** Semmi nem válaszol magától egy
bejövő levélre. Ami levelet küld:

| Ki | Kinek | Ki indítja |
|---|---|---|
| `sender.py --live` | a leadeknek | **ember** |
| `preview.py --send-to` | magadnak, minta | ember |
| `alerts.py` | **a saját címedre** | a napi lánc |

A `classify.py` `auto_reply` címkéje **nem küldés**, hanem besorolás a bejövő
„házon kívül vagyok" válaszokra (14 nap cooldown).

**A felvetés:** ha valaha lesz automatikus válasz, akkor **kizárólag az
`interested` besorolásra**, és **3 nap után**.

**⚠️ NYITOTT KÉRDÉS — ezt tisztázni kell, mielőtt bárki nekiáll.** A „3 nap
után" kétféleképp értelmezhető, és a kettő teljesen mást jelent:

1. **Biztonsági háló:** ha a *felhasználó* 3 napon belül nem válaszolt egy
   érdeklődőnek, a rendszer küld egy rövid „megkaptam, hamarosan jelentkezem"
   üzenetet. Ennek van értelme — az érdeklődő ne érezze, hogy elveszett.
   A rendszer már **riaszt is** erre (`unanswered_interested`), tehát ez
   annak az eszkalációja lenne.
2. **Késleltetett válasz:** a rendszer 3 nappal az érdeklődés után válaszol.
   Ennek nincs értelme — érdeklődésre 24 órán belül kell reagálni, és a
   `HOGYAN-HASZNALD.md` is ezt írja.

Az 1. olvasat a valószínű, de ez **kimondott döntést igényel**, mert
átlépi a rendszer legerősebb határát: eddig **levelet csak ember küld**.

**A felhasználó felvetése a címekről — igen, valós, de kezelve van.** A
válasz gyakran más címről érkezik, mint amire írtunk (`info@ceg.hu` →
`nev@ceg.hu`). Ez két külön kérdés:

- **kinek válaszolnánk:** annak a címnek, amelyik írt. Ez egyszerű, a
  bejövő levél feladója adja.
- **melyik céghez tartozik:** ez volt a valódi probléma, és **2026-09-10-én
  megoldódott** — a `classify._kovetkezmeny` domain szerint is keres, ha az
  e-mail nem talál. Enélkül hét `not_now` válaszból négy elveszett.

**Mikor éri meg:** ha az érdeklődők száma akkora lesz, hogy a 24 órás
kézi válasz nem tartható. Jelenleg 2 érdeklődő van összesen.

---

### C4. Cég-specifikus személyre szabás a lookalike kampányban — ELHALASZTVA

**Állapot: szándékosan elhalasztva** (2026-09-08, felhasználói döntés):
*„egyelőre legyen az OPCIONALIS.md-ben, most nem kell, amikor már működik a
kampány, erre visszatérhetünk, hogy tovább fokozzuk a személyre szabást."*

**Ami most van (v1):** az `ops_lookalike` levél **iparági** mondatot használ,
amit a `lookalike_seeds.problema` mező tárol — iparáganként egyet, az
`ops_pain` fájdalmából származtatva. Ez igaz, olcsó (iparáganként egy
AI-hívás), és nem állít semmit a címzettről.

**Ennek az ára:** a levél szó szerint azonos minden cégnek ugyanabban az
iparágban, csak a megszólítás más. A többi kampányban a `personalization`
mondat cégenként változik.

**Ami ebből lehetne (v2):** cégenkénti mondat a **saját weboldalukból**. A
nyersanyag már megvan — az `enrich` letölti és a `cache/` alá menti az
oldalt, a `grounding.py` pedig szó szerint ellenőrzi az idézetet.

Az AI olyan idézhető tényt keresne, ami működési összetettségre utal:
telephelyek száma, flotta/géppark mérete, ügyeleti idő, hogyan lehet
időpontot kérni. A mondat két részből állna:

> **„A weboldalukon három telephely szerepel"** ← idézet, ellenőrizhető
> **„— ilyenkor szokott gondot okozni, hogy melyik munka hol tart."** ← általános

Az első fele bizonyíték róluk, a második általános megfigyelés. Egyik sem
tipp. Ha az idézet nem ellenőrizhető, a mondat kiesik, és visszaesik az
iparági mondatra — ugyanaz a minta, mint a többi kampányban.

**Kód-előfeltétel:** a `score.py` `_forrasszoveg()` fixen a
`source_type='profession'`-t olvassa; engine-tudatossá kell tenni, hogy a
`website_crawl` is forrás lehessen.

**Mikor éri meg:** ha a v1 kampányra érkezik válasz, tehát a szög működik, de
a válaszarány alacsony. Ha a szög egyáltalán nem működik, ez a munka
megspórolható.

---

### C3. Google keresési találatok mint lead-forrás — ✅ MEGÉPÜLT (2026-09-08)

**A felvetés** (2026-09-04): a Google Maps-alapú `agency_partner` motor
véges (60-300 cég Magyarországon); a Google keresési index gyakorlatilag
korlátlan volument adna, ha egyszer a mennyiség ténylegesen szűk
keresztmetszetté válik (napi 400-600 e-mailes cél esetén).

**A teljes terv:** [TERV-GOOGLE-KERESES-FORRAS.md](TERV-GOOGLE-KERESES-FORRAS.md)
— actor-választás (`apify/google-search-scraper`), architektúra
(`leadgen/sources/serp.py`, a `maps.py` mintájára), a 2. oldali
találatok és az elavultsági jel (a tech-ujjlenyomat **már megvan** a
`pipeline.run_enrich()`-ben) összekötése, a sablon-szög összhangja a
2026-09-03-i „alkalmazás, ne weboldal" döntéssel, és a nyitott kérdések
(kulcsszó-lista, minősítési küszöbök).

**Ami megépült (2026-09-08):** `leadgen/sources/serp.py` + `leadgen/lookalike.py`
+ az `ops_lookalike` engine. A célzási logika viszont **más lett, mint a
terv 6. pontjában**: nem iparág × település kombinációkat drótoztunk be
(az volt a terv 1. számú nyitott kérdése), hanem a keresőkifejezések az
`ops_pain` már kinyert fájdalmaiból származnak — ez a felhasználó ötlete.

Az SEO-szög **kimaradt**: a `SZOLGALTATASOK.md` szerint SEO csak saját
készítésű oldalhoz vállalható, tehát idegen oldalra ígérni téves ígéret
lenne. A 2. oldali találatokat ettől még gyűjtjük.

**Ami még hátra van a levélküldésig:** cégnév javítása a crawlból, AI
mondatgenerátor a cég saját weboldalából, minősítési küszöbök, és a három
sablon (ez utóbbi a felhasználóé).

---

### C4b. Az SEO-szög mégis megépült — másik ajánlattal (2026-09-11)

**Felhasználói kérés:** a kisvállalkozókat SEO-val, weboldal-modernizálással
és üzleti funkciókkal keressük meg, a Google-keresés első két találati
oldaláról.

A C3-ban rögzített korlát (**SEO csak saját készítésű oldalhoz**) ettől
érvényben marad, csak máshol érvényesül: a 2. oldali helyezés a levélben
**bizonyíték**, nem ajánlat. Az ajánlat a felmérés, illetve a felújítás —
mindkettő szerepel a `SZOLGALTATASOK.md`-ben. A `templates.py` fölött ez
kommentként is ott áll, hogy egy későbbi átírás se csússzon el.

**Ami megépült:** `leadgen/webaudit.py` + a `web_audit` engine + három
kampány (`seo_gap`, `web_modern`, `web_funkciok`). AI nincs benne: minden
jel mérhető tény a letöltött oldalból.

**További megszólítási okok** (hogy kevesebb kifizetett cég essen ki):
[docs/TERV-SEO-KAMPANY.md](docs/TERV-SEO-KAMPANY.md) — mérve: az 1. találati
oldalon álló cégek 65%-ára ma nincs szögünk.

#### ✅ Megépült: az ajánlatkérő CTA felismerése (2026-09-25)

**Éles ellenpélda:** a `legkondicionalok.hu` `web_funkciok` levele azt
állította, hogy nem található ajánlatkérési lehetőség. A főoldalon azonban
több feltűnő „Ajánlatkérés” gomb is `/ajanlatkeres` oldalra mutat, és a lap
szövege kifejezetten az ott kitölthető űrlapra hívja a látogatót.

**Mi történt:** az `enrich._discover_links()` csak kapcsolat, rólunk,
szolgáltatások, impresszum, csapat és karrier aloldalt ismer fel. Az
`/ajanlatkeres` így nem került a cache-be. A `webaudit._valodi_urlap()`
eközben helyesen nem számította be a letöltött oldalakon lévő egymezős
keresőt üzleti űrlapnak, de a látható, belső ajánlatkérő CTA-t sem fogadta el
kapcsolatfelvételi útként.

**Megvalósított javítás:**

1. az `ajanlatkeres` / `arajanlat` útvonal és linkfelirat prioritásos
   crawl-cél lett;
2. a belső, egyértelmű ajánlatkérő CTA már önmagában tiltja a
   `nincs_urlap` és `nincs_ajanlatkero` állítást;
3. a JavaScriptes/modális megnyitók felirata és vezérlő attribútumai is
   kapcsolatfelvételi útnak számítanak;
4. a nyers crawl bármilyen űrlapjelzése konzervatív védőháló: bizonytalan
   esetben inkább nem állítjuk, hogy hiányzik az űrlap;
5. végrehajtható JavaScript vagy iframe mellett teljes böngészőrenderelés
   nélkül nem tekintjük bizonyítottnak az űrlap vagy ajánlatkérő hiányát;
6. minden webaudit-nyitómondat tartalmazza az ellenőrzött domaint.

A változás az új auditokra érvényes. A korábban sorba állított levelek
szövegét külön újraauditálás nélkül nem írja át.
