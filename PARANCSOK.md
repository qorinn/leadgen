# Parancsok — mit tud a rendszer

> Minden parancs a **repó gyökeréből** futtatandó:
> `/Users/paladibalint/Developer/seo-checker/scraper/scraper`
>
> A `./leadgen.sh` bárhonnan működik — megkeresi a venv-et és a gyökeret.

---

## A napi rutin (ez a rövid válasz)

```bash
./leadgen.sh report                   # ← hol tartunk, mi vár rám
./leadgen.sh review                   # ← TE döntesz (ha van átnézendő)
./leadgen.sh export                   # átadás a küldőnek (feedback-et is futtat)

cd cold-email-starter
python3 sender.py --dry               # ← MI MEGY KI MA? (utolsó ellenőrzés)
python3 sender.py --live              # ← éles küldés

# este, a küldési ablak (17:00) után:
python3 deliverability.py             # napi jelentés + a holnapi keret
cd .. && ./leadgen.sh feedback        # a nap eredménye vissza a DB-be
```

**Új cégek gyűjtése** nem napi feladat — akkor futtasd, ha a `report` azt
mutatja, hogy fogy a sor:

```bash
./leadgen.sh ingest maps --engine agency_partner --max-results 100
./leadgen.sh enrich
./leadgen.sh qualify
```

---

# 1. SCRAPER — `./leadgen.sh ...`

## Leadek gyűjtése

| Parancs | Mit csinál |
|---|---|
| `ingest maps --engine agency_partner` | Google Maps → új cégek a DB-be |
| `ingest maps --max-results 100` | **költség-korlát** (~$0.00008/találat) |
| `ingest maps --dry` | megmutatja, mit keresne — **nem költ** |
| `ingest maps --force` | a már lefuttatott lekérdezéseket is újra futtatja |
| `ingest maps --refresh-days 60` | ennyi napnál régebbi lekérdezés futhat újra (0 = soha) |

> **Melyik kereső fut:** a `.env` `MAPS_ACTOR` sora dönti el. Alapértelmezés a
> `kaix/google-maps-places-scraper` ($0,00008/találat); tartaléknak bent maradt
> a `compass/crawler-google-places` ($0,006/találat). A `--dry` mindig kiírja,
> melyik fut és mennyibe kerülne. Actort váltani nem futtatja újra a már
> elvégzett kereséseket — arra a `--force` való.
| `ingest webaudit` | kisvállalkozások Google-kereséssel (az 1–2. találati oldal) |
| `ingest webaudit --dry` | megmutatja, mire keresne rá — nem költ |
| `ingest webaudit --limit-searches 5` | csak az első N keresőkifejezés |
| `ingest lookalike` | hasonló cégek Google-kereséssel (az ops_pain fájdalmaiból) |
| `ingest lookalike --dry` | megmutatja, mit keresne — nem költ |
| `lookalike seeds` | keresőkifejezések készítése a mai fájdalmakból (AI, olcsó) |
| `lookalike list` | mi áll készen, és melyik fájdalomból |
> A **Napi lánc** oldal (`./leadgen.sh ui` → bal menü) élőben mutatja, hol
> tart a lánc, és melyik lépés futott hibára. A lépéslista magától bővül.

| `ramp` | **ingyenes** — a napi keret újraértékelése a lezárt napokra (nem küld, nem nyit IMAP-ot) |
| `pozicio-cimek` | a hirdetés-címek levélbe illeszthető alakja (AI, a **címre** gyorsítótárazva) |
| `fix-names` | **ingyenes** — a Google találat címéből származó cégnevek javítása a már letöltött oldalból |
| `fix-names --dry` | megmutatja, mit írna át |
| `ingest potlas` | **ingyenes** — a már kifizetett, de feldolgozatlan Maps-találatok pótlása |
| `ingest potlas --engine ops_pain` | ugyanaz az álláshirdetésekre |
| `ingest potlas --engine web_audit` | ugyanaz a kisvállalkozói keresésekre |
| `ingest potlas --dry` | megmutatja, mit pótolna — nem ír |

> **Mi az a `potlas`?** Mindent összeszed, amit **már kifizettünk, de nem
> kaptunk meg**. Két helyen akadhat el az adat:
>
> 1. **Még az Apify-nál áll** — az actor lefutott, de a letöltés elszállt (vagy
>    az indítás válasza nem ért vissza, és a futásról nem is tudtunk). A `potlas`
>    letölti; ez **nem kerül pénzbe**, a futásért már fizettünk.
> 2. **Nálunk van, de cég nem lett belőle** — a nyers találat bekerült a
>    `sources` táblába, de a céghez kapcsolás elszállt.
>
> Bármikor újrafuttatható, és a napi lánc magától lefuttatja az `ingest` után.
> Ha nincs mit pótolni, egy SELECT után visszatér.
>
> **Minden fizetős forrásnak külön pótlása van** (`ingest potlas` a Google
> Mapsre, `--engine ops_pain` az álláshirdetésekre). Ez nem kényelmi kérdés:
> a rendszer nem futtatja le újra azt a keresést, amiért már fizetett — tehát
> ha egy forrás pótlása kimaradna, a kifizetett adata **véglegesen beragadna**.
> A napi lánc mindkettőt futtatja, és egy tesztsor őrzi, hogy egy új forrás
> se maradhasson le róla.

> **Mi az a `lookalike`?** Az `ops_pain` kampány minden cégnél azonosít egy
> működési problémát az álláshirdetésből (pl. „szervizkoordináció és
> nyilvántartás"). Ez a forrás megkeresi azokat a cégeket, **akik ugyanazt
> csinálják** — feltételezve, hogy hasonló a bajuk.
>
> Két lépés: a `lookalike seeds` az AI-jal kitalálja, mi a cég iparága és
> hogyan lehet hasonlókat keresni; az `ingest lookalike` pedig lefuttatja a
> kereséseket. Mindkettő a napi lánc része.
>
> **⚠️ Ezek a cégek egyelőre NEM kapnak levelet.** Az `ops_lookalike` kampány
> nincs a jóváhagyottak közt, mert még nincs sablonja. Amíg nincs, a rendszer
> gyűjt, de nem küld.

> **Az `ingest` folytatólagos.** Megjegyzi, melyik (kifejezés + település) párost
> futtatta már le, és legközelebb a következővel folytatja. Ha a `--max-results`
> keret elfogy, egyszerűen futtasd le újra ugyanazt a parancsot — onnan folytatja.
> Így soha nem fizetsz kétszer ugyanazokért a cégekért.
| `enrich` | letölti a weboldalakat (`new` → `enriched`) |
| `enrich --limit 10` | csak ennyit dolgoz fel egy futásban |
| `enrich --redo bda.hu` | egy már feldolgozott cég visszaáll `new`-ra, újra lefut rajta az enrichment |
| `enrich --redo-errors --limit 50` | **minden hibás (`error`) cég újrapróbálása** |
| `enrich --rescan-contacts --limit 200` | további email-címek gyűjtése a már feldolgozott cégekhez |
| `enrich --reclassify` | az email-típusok (generic/personal/sales/role) újraszámolása |
| `qualify` | minősít (`enriched` → `ready` / `review` / `suppressed`) |
| `check-ads` | **ingyenes** — élnek-e még az `ops_pain` leadek álláshirdetései |
| `check-ads --dry` | megmutatja, kit tenne `hold`-ba — nem ír |

> **Miért kell a `check-ads`?** Az `ops_pain` lead értéke maga a hirdetés: azt
> állítjuk, hogy épp most van náluk adminisztrációs fájdalom. Ha a hirdetés már
> nem él, az állítás alapja tűnt el. Mérve 2026-09-07-én: a 23 exportra váró
> leadből **13 hirdetése már nem élt**. A lejárt hirdetésű cég `hold` állapotba
> kerül — **nem** suppressionbe: a cég létezik, csak ez a hivatkozási alap szűnt
> meg, és egy másik kampány bármikor visszahozhatja. A napi lánc magától
> lefuttatja, az `export` előtt.

> Az `enrich --redo` a régi (2026-09-02 előtti) kódtól származó, gyanús
> kontaktokat is törli — azokat, amiket még a nyers HTML-t is átregexelő
> változat talált. Ha a cégnek **folyamatban lévő** (`queued`/`sent`)
> megkeresése van, előbb zárd le: `review --reject <domain>`, különben az
> `enrich --redo` visszautasítja.

> **A `--rescan-contacts` és a `--redo` két különböző eszköz.** A `--redo`
> **töröl** (a gyanús, régi címeket) és `new`-ra állítja a céget — ez akkor
> helyes, ha egy konkrét cím hibásnak bizonyult. A `--rescan-contacts` viszont
> **csak hozzáad**: nem töröl, és a cég állapotához sem nyúl. Ezt akkor
> futtasd, ha az email-kinyerés bővült, és a már feldolgozott cégeknél is meg
> akarod találni, amit korábban nem láttunk. Bármikor újrafuttatható.

> **A `--redo-errors` azért kell, mert egy `error` céghez soha semmi nem nyúl
> újra.** Egy pillanatnyi hiba (időtúllépés, egyperces kiszolgáló-kimaradás,
> egy 403) különben véglegesen kiejtené a céget. Mérve 2026-09-02-án: 26
> hibás cégből 11 másodszorra simán lefutott — nem a weboldaluk volt rossz,
> hanem a pillanat, amikor megnéztük. A kontaktokhoz nem nyúl, csak újra
> megnézi az oldalt. Havonta egyszer érdemes lefuttatni.

## Emberi döntés

| Parancs | Mit csinál |
|---|---|
| `review` | kilistázza a bizonytalan cégeket, domainnel és indokkal |
| `review --approve bda.hu` | jó lead → `ready` |
| `review --reject amarketingese.hu` | ne keressük meg → `suppressed` |
| `review --reject mito.group --reason competitor` | ugyanaz, megadott okkal |
| `review --suppressed` | **amit a gép automatikusan kizárt** — indoklással |
| `review --approve <domain>` | visszahozza az automatikusan kizártat is |
| `review --contacts bda.hu` | a céghez tartozó **összes** ismert email, forrással és validációval |
| `review --pick-contact bda.hu info@bda.hu` | kézzel kiválasztod, melyik cím menjen kikuldésre |
| `review --add-contact bda.hu info@bda.hu` | **új cím felvétele**, amit a scraper nem talált meg (böngészőből: Cégek → a cég → Kapcsolatok) |
| `review --bounce-override bda.hu` | visszahozza a hard bounce miatt kizárt céget (a rossz cím tiltva marad) |

> A `--bounce-override` akkor való, ha a visszapattanást **nem a cég okozta,
> hanem mi** — például egy hibásan kinyert cím miatt. A rossz cím ettől még
> véglegesen tiltva marad; csak a cég lesz újra megkereshető, egy másik,
> újra kinyert címen. A címke tartós: a `feedback` később sem teszi vissza
> a céget tiltólistára ugyanabból a bounce-ból.

> Az `--approve` `review`, `suppressed` és `rejected` állapotból is visszahoz.
> Így a rendszer automatikus döntései **nem véglegesek** — bármikor felülbírálhatod.

> A `--reject` **már exportált (`queued`) és megkeresett (`sent`) leadre is
> működik.** Ez az 5. szakasz óta fontos: az utolsó visszafordítható pont a
> `sender.py --dry` kimenete, és amit ott meglátsz, azt innen tudod kihúzni.
> A parancs lezárja a folyamatban lévő outreach sort is, a `leads.csv`-ből
> pedig a következő `export` veszi ki. `sent` állapotú leadnél ez a még
> hátralévő follow-upokat állítja le.
>
> A `--reason` értékei: `manual_block` (alapértelmezés), `competitor`,
> `existing_client`, `negative_reply`, `unsubscribe`.

> Ha egy cégnél **több valódi cím is van**, az `export` ebben a sorrendben
> választ (`leadgen/enrich.py` — `EMAIL_TYPE_SORREND`, ez az **egyetlen**
> forrás, az export, a küldés-választó és a riport is ezt használja):
>
> 1. **központi** (`info@`, `hello@`, `iroda@`, `hi@`) — ezen belül `info@`, majd `hello@`
> 2. **személyes** (`nagy.eszter@`)
> 3. **értékesítés** (`sales@`) — ott a cég ad el, nem ajánlatot fogad
> 4. **szerepkör** (`noreply@`, `karrier@`)
>
> Azonos típuson belül a valódi `mailto:` linkből származó cím előzi a szöveges
> találatot, az ellenőrzött az ellenőrizetlent. A `--pick-contact` (és a
> felület legördülője) ezt bármikor felülbírálja — az mindig erősebb.

> Az `--add-contact` akkor kell, ha a keresett cím **nincs is a listában** —
> a scraper nem találta meg. A felvett cím azonnal a választott lesz, és ha a
> lead már sorban áll, a rendszer a **még ki nem küldött** levél címzettjét is
> átállítja. Egy már megkeresett (`sent`) leadnél nem: ott a küldő e-mail cím
> szerint tartja számon, hol tart a sorozat, tehát az új cím újra a bemutatkozó
> levelet kapná. **A `leads.csv`-be az `export` viszi át** — enélkül a küldő
> még a régi címet látja.

## Átadás és visszacsatolás

| Parancs | Mit csinál |
|---|---|
| `export --dry` | megmutatja, mi menne a `leads.csv`-be — **nem ír** |
| `export` | kiírja a `leads.csv`-t (domain lock + suppression + cooldown) |
| `export --limit 20` | egyszerre csak ennyi ÚJ leadet ad ki (adagolás) |
| `guards` | válaszok / leiratkozások / bounce-ok a postafiókból a küldő CSV-ibe |
| `feedback` | a küldő eredménye (küldés, válasz, bounce) → DB |

> Az `export` **mindig lefuttatja a `feedback`-et először**. Ha az hibára fut,
> az export megáll, és a `leads.csv` érintetlen marad.

> A `guards` **nem küld semmit** — csak a postafiókot olvassa, és a küldő két
> védelmi fájlját írja. A `feedback` ezeket olvassa, ezért a sorrend kötött:
> `guards` → `feedback`. A napi lánc 2026-09-02 óta magától elvégzi mindkettőt.

## Modell-összehasonlítás

| Parancs | Mit mér |
|---|---|
| `eval sentences --limit 9 --model A --model B` | **a magyar mondatok minősége — VAKON** |
| `eval bakeoff --model A --model B` | a hirdetés-minősítés pontossága (30 teszteset kell) |
| `eval robustness --model A` | átverhető-e (prompt injection) |

> **Az `eval sentences` vakon dolgozik:** minden mondatnál más sorrendben
> keveri a modelleket, és a megfejtés a fájl végén, lenyitható blokkban van.
> Ha látnád, melyiket melyik írta, a drágábbtól önkéntelenül jobbat várnál.
>
> A terv szerint érdemes **másnap** elolvasni. A kritérium egyetlen kérdés:
> **kiküldenéd a saját neveddel?**

> Kiírja a **skálázott költséget** is: mit jelentene napi 333 új leadnél
> (= napi ~1000 levél, mert egy lead 3 levelet kap).

## Költségmérés — token- és árszámolás

| Parancs | Mit csinál |
|---|---|
| `llm-check --dry` | **becsült** költség — nem hív API-t |
| `llm-check` | éles teszt: működik-e a kulcs + mennyibe került |
| `llm-check --model gpt-5.6-luna --model claude-sonnet-5` | több modell egymás mellett |
| `llm-check --repeat 5` | ennyi hívás modellenként (pontosabb átlag) |
| `llm-check --budget 2.00` | költségfék USD-ben — e felett **el sem indul** |
| `llm-check --summary` | az eddigi összes mérés, modellenként |

> **Miért számolunk mi:** a szolgáltatók dashboardja lassan frissül és
> **összevonja a modelleket** — egy összehasonlítás ettől értelmetlen lenne.
> Minden hívás tokenjeit külön vezetjük: `data/llm_usage.csv`.

> A `score` és a `classify-replies` is kiírja a saját futása token- és
> költségbontását, modellenként.

> ⚠️ Ez **számítás, nem számla.** Az árak a `leadgen/pricing.py` táblájából
> jönnek, forrással és dátummal. Ismeretlen árú modellnél a tokenszám pontos,
> az ár helyén „ISMERETLEN AR" áll — nem talál ki számot.

## AI-szolgáltató váltása

Egyetlen sor a gyökér `.env`-ben — a **provider a modellnévből** derül ki:

```
LLM_BULK_MODEL=gpt-5.6-luna            # gpt-*/o1/o3/o4 → OpenAI
LLM_QUALITY_MODEL=claude-haiku-4-5     # claude-*       → Anthropic
                                       # gemini*        → Google
```

> Mindhárom integráció megvan és megmarad. A Geminire visszatérni ennyi:
> `LLM_BULK_MODEL=gemini-2.5-flash-lite` + `GEMINI_API_KEY=...`

> Kulcshiánynál a program megmondja, **melyik** kulcs kell — a modellnévből
> vezeti le, nem bedrótozva.

## AI-minősítés + evidence grounding (10. szakasz)

| Parancs | Mit csinál |
|---|---|
| `score --dry` | megmutatja a minősítést — **semmit nem ír** |
| `score --limit 20` | élesben, batch-elve |
| `report --grounding` | mit állított az AI, és milyen idézetből |

> **Bizonyíték-szabály:** minden AI-állításhoz szó szerinti idézet kell a
> forrásszövegből. Ami nem található meg, azt a rendszer eldobja. Ha nem marad
> alátámasztott állítás, a lead `rejected`. Ez **ingyen** van — nem AI-hívás.

> **Ha a grounding-bukás 20% felett van**, a modell hallucinál → bake-off,
> másik modell.

> **Offer arbitration:** egy cég egy kampányba kerül. A legerősebb ajánlat nyer.

> 🔒 **Vázlat sablonnal nem megy ki levél.** Az `APPROVED_CAMPAIGNS`
> ([leadgen/contract.py](leadgen/contract.py)) a kapu — csak az ott felsorolt
> kampányok exportálódnak.

## Álláshirdetés-forrás — Profession.hu (9. szakasz)  *(KIKAPCSOLVA)*

> **A célcsoport 2026-09-16 óta szűkebb.** Állami intézmény és külső
> eszközt igénylő szakma (fuvarozás, buszos személyszállítás, vagyonvédelmi
> távfelügyelet, mezőgazdasági gép) már az ingestnél kiesik — a
> domain-feloldás és az AI-hívás előtt, tehát nem kerül pénzbe. A nyers
> hirdetés megmarad: ha a célcsoport változik, a `potlas` újra feldolgozza.

> **⚠️ 2026-09-14 óta az `ops_pain` engine `enabled=False`.** Az alábbi
> parancsok beszédes hibával megállnak, a napi lánc pedig kihagyja a
> lépéseiket (`ingest-ops-pain`, `resolve-domains`, `score`, `check-ads`,
> `pozicio-cimek`) — ezek fele fizetős volt. Visszakapcsolás:
> `leadgen/engines.py` → `enabled=True`.


| Parancs | Mit csinál |
|---|---|
| `ingest ops-pain --dry` | megmutatja, mit keresne — **nem költ** |
| `ingest ops-pain --max-results 50` | hirdetések letöltése (költségfék) |
| `ingest ops-pain --location Budapest` | csak erre a településre |
| `resolve-domains --limit 20` | **FIZETŐS**: a beragadt cégek domainje Maps-ből |
| `resolve-domains --dry` | megmutatja, kiket kérdezne le |
| `resolve-domains --retry-failed` | a **feladott** cégeket is újra próbálja |

> **Mikor „adja fel" a rendszer egy cég feloldását?** Háromféle kudarc van, és
> nem egyformán számítanak:
>
> | Jel | Mi történt | Számít kísérletnek? |
> |---|---|---|
> | ⃠ | a cégnév csak általános szavakból áll (`24/7 Hungary Zrt.`) | **azonnal kiesik, ingyen** — ez holnap sem lesz más |
> | ⚠ | technikai hiba (Apify-kimaradás, hálózat) | **nem** — ez nem a cégről szól |
> | ❔ | megkerestük, nem találtuk | igen, 2 ilyen után kiesik |
>
> Enélkül ugyanaz a néhány cég minden reggel újra lekérdeződne — fizetős
> hívással, örökre —, és a napló minden nap ugyanazokat a kudarcokat írná ki,
> elnyomva a valódi új munkát. Ez **nem végleges**: ha a feloldás logikája
> javul, a `--retry-failed` mindet visszahozza.

| `ingest ops-pain --force` | a ma már lefuttatott kereséseket is újra futtatja |
| `ingest ops-pain --refresh-days 0` | soha ne hagyjon ki keresést |

> **Két szinten véd az ismétlődés ellen, és a kettő más:**
>
> | Szint | Mit véd | Mit spórol |
> |---|---|---|
> | **hirdetés** (`sources`) | ugyanaz a hirdetés nem kerül be kétszer | nincs duplikált cég, nem fut le kétszer a drága feldolgozás |
> | **keresés** (`source_runs`) | ugyanaz a keresés nem fut le újra aznap | **az Apify-lekérdezés árát** |
>
> A második nélkül a napon belül megismételt futás újra kifizetné a keresést,
> hiába nem hozna egyetlen új hirdetést sem. Mérve: `$0.01` egy olyan futásért,
> ami 0 új hirdetést hozott. Alapértelmezés: naponta egyszer futhat le egy
> keresés — álláshirdetés naponta jelenik meg új.

> **Miért külön a `resolve-domains`:** az ingest a HIRDETÉSEKBŐL indul, és a
> már látottakat kiejti — a korábban beragadt cégeket tehát nem érné utol.
> Ez a parancs a CÉGEKBŐL indul.

> A Profession.hu **nem adja meg a cég weboldalát** (mérve: 12 hirdetésből 0).
> A feloldás ~$0,005/cég, mért találati arány 4/3.

## Halott fejlesztő — 8.2 (8. szakasz)

| Parancs | Mit csinál |
|---|---|
| `enrich dead-dev --dry` | megmutatja a találatokat — **nem ír** |
| `enrich dead-dev` | élesben: pontozás + versenytárs-suppression |
| `enrich dead-dev --all` | a már megvizsgáltakat is újra nézi |
| `report --signal dead_dev` | DEAD / DORMANT / ALIVE bontás + a footer szövege |

> **A DEAD találatokat ember nézze át.** A fejlesztő neve szó szerint bekerül
> a levélbe — ha téves, az kínos. A riport ezért kiírja a footer eredeti
> szövegét is.

> Nem kell hozzá új scrapelés: a footer már benne van a letöltött HTML-ben.

## Árbevétel és létszám — 7.1 (11. szakasz)

**A portált NEM kérdezzük le géppel** (captcha + a Felhasználási Feltételek
hitelezővédelmi célt írnak elő). Kézi vagy importált adat.

| Parancs | Mit csinál |
|---|---|
| `enrich financials --limit 20` | listát ír `data/financials_worklist.csv`-be, kitöltésre |
| `enrich financials --import FAJL` | a kitöltött lista (vagy csoportos beszámoló-export) beolvasása |
| `enrich financials --import FAJL --dry` | csak megmutatja, mit írna be |
| `enrich financials --set DOMAIN --revenue FT --headcount FO --year EV` | egyetlen cég |
| `enrich financials --set DOMAIN --missing` | nincs közzétett beszámolója |
| `report --economic` | LOW / MEDIUM / HIGH bontás + a számok |

> **FORINTBAN, nem ezer forintban.** A beszámoló űrlapja „adatok E Ft-ban"
> formában mutat. Az importer minden 1 M Ft alatti árbevételre hangosan szól —
> az szinte biztosan elírás.

> **A LOW nem kizárás.** A pénzügyi érték **rangsorol**, nem szűr; a hiányzó
> adat végképp nem állít le semmit.

> **A küszöbök a gyökér `.env`-ben:** `REVENUE_MEDIUM_HUF` (100 M),
> `REVENUE_HIGH_HUF` (500 M), `HEADCOUNT_MEDIUM` (5), `HEADCOUNT_HIGH` (25),
> `WEBSHOP_REVENUE_MIN_HUF` (300 M). Ez üzleti döntés — kalibráld.

> **Ez a lépés opcionális**, és nem kell minden céget lekérni: napi 20 levélnél
> a sor tetején lévő 20-30 cégről elég adat.

> **A tömeges, hivatalos út FIZETŐS:** „Csoportos beszámoló kérő lap" →
> `e-beszamolo@mkifk.hu`, költségtérítéssel (az űrlap számlázási adatot kér).
> A kapott fájl ugyanezzel az `--import`-tal megy be. Kérd bele az **adószámot**
> is — a párosítás `company_id → adószám → domain` sorrendben megy, cégnév
> szerint soha.

## Webshop kinövés — 8.3 (11. szakasz)

| Parancs | Mit csinál |
|---|---|
| `webshop-growth --dry` | megmutatja a találatokat — **nem ír** |
| `webshop-growth` | élesben: platform + metszet az árbevétellel |
| `webshop-growth --all` | a már megvizsgáltakat is újra nézi |
| `report --campaign webshop_growth` | a kampány cégei + a jóváhagyási állapot |

> **A kulcsszó nem elég.** Az `enrich` `tech.platform` mezője a 49 mért oldalon
> **12-ből 12-szer tévedett** (partner-logó, szolgáltatás-szöveg, téma-CSS).
> A 8.3 ezért a betöltött **eszköz hostját** vagy a **plugin-útvonalat** nézi,
> és kosár-linket is kér mellé.

> **Nem írja felül a meglévő kampányt.** Ha a cég már kampányban van, a
> webshop-irány `opportunity_angles` sorként mentődik el.

> **A `webshop_growth` sablon VÁZLAT** — amíg nincs az `APPROVED_CAMPAIGNS`
> listában, ezek a leadek nem exportálódnak.

## Cégnevek tisztítása (14. szakasz)

| Parancs | Mit csinál |
|---|---|
| `cegnevek --dry` | listázza, melyik nevet nézné meg — **nem hív modellt** |
| `cegnevek` | a megszólításba illeszthető alak (AI, ~$0.0002/cég) |
| `cegnevek --campaign web_funkciok` | csak egy kampány cégei |

> **Miért kell?** A Google-találat **címe** nem cégnév: „SZG Egyedi bútorgyártás
> Győr és környéke", „Kertépítés, Kerttervezés, öntözőrendszer". Ez a levél
> első sorába kerülne: „Tisztelt …!".

> **A modell csak rövidíthet.** Minden kimeneti szót visszakeresünk a
> bemenetben vagy a domainben; ami nem onnan jön, azt elvetjük. Ha nincs
> használható név, a levél semleges megszólítással indul — nem találunk ki
> nevet.

> **Csak az új cégekre fut.** A `companies.name_raw` a gyorsítótár: amit
> egyszer megnéztünk, arra nem hívunk újra modellt. A napi lánc `cegnevek`
> lépése naponta 100 céget néz át.

## Levél-előnézet — a sablonírás közben (14. szakasz)

| Parancs | Mit csinál |
|---|---|
| `preview --campaign web_funkciok` | 5 valódi lead TELJES levele, a képernyőre |
| `preview --campaign seo_gap --limit 2` | ennyi leadet mutasson |
| `preview --campaign web_modern --stage follow_up_1` | a 2. levél előnézete |
| `preview` | kampány nélkül: a legjobb pontszámú kész leadek |
| `preview --campaign X --mondatok` | **csak a nyitómondatok**, alakonként összesítve |

> **A `--mondatok` a sabloníráshoz való.** Egyetlen levél mindig rendben néz
> ki; a gond csak több kimenetet egyszerre nézve látszik. Ez a nézet a 224
> leadet néhány sorra vonja össze, és megmutatja, melyik mondat hány céget
> érint — a sablon szövegét ehhez a néhány alakhoz kell hangolni, mert a
> mondat és a következő bekezdés együtt alkot egy gondolatot.

> **Miért van erre külön parancs?** A küldő a `leads.csv`-ből dolgozik, abba
> pedig csak **jóváhagyott** kampány kerül. Amíg a szöveget írod, a kampány
> még nincs jóváhagyva — tehát a `preview.py` üres kézzel állt volna.
> Jóváhagyni viszont pont a kész szöveg előtt nem szabad: a másnap reggeli
> lánc `export` lépése csendben sorba állítaná a vázlat szöveggel készülő
> leveleket.

> **Ez a parancs nem küld, és a `leads.csv`-hez sem nyúl.** A sorokat külön
> fájlba írja (`cache/preview-leads.csv`), és azt rendereli a küldő
> sablonjaival. Tesztsor őrzi, hogy sose írhasson a `leads.csv`-be.

## Weboldal-audit — SEO / modernizálás / üzleti funkciók (14. szakasz)

| Parancs | Mit csinál |
|---|---|
| `ingest webaudit` | **fizetős** — Google-keresés szakmára és városra (~$0,005/keresés) |
| `webaudit --dry` | megmutatja a besorolást — **nem ír** |
| `webaudit` | élesben: a letöltött oldalak besorolása három szög közé |
| `webaudit --all` | a már auditált cégeket is újra besorolja |
| `report --campaign seo_gap` | a kampány cégei + a jóváhagyási állapot |

> **Mit csinál?** Rákeres egy szakmára egy városban („autószerviz Debrecen"),
> és a találati lista **első két oldalát** hozza be. A cégek weboldalát az
> `enrich` letölti, a `webaudit` pedig eldönti, mivel lehet őket megkeresni:
> **SEO-hiány** (a 2. oldalon vannak), **elavult oldal** (telefonon
> használhatatlan, régi rendszer, Flash) vagy **hiányzó üzleti funkciók**
> (nincs ajánlatkérő, kalkulátor, időpontfoglalás).

> **Nincs benne AI.** Minden jel mérhető tény a letöltött HTML-ből, a
> helyezés pedig a keresésből. Ezért ingyenes, és bármikor újrafuttatható —
> egy detektor javítása után a `--all` az egész állományt átsorolja.

> **A `qualify` erre az engine-re NEM fut.** Ez a modul maga minősít (három
> kampány között oszt), ezért a `qualify --engine web_audit` beszédes hibával
> megáll: `./leadgen.sh webaudit`.

> **A funkció-hiány szakmafüggő.** Az `engines.IPARAG_FUNKCIOK` tábla mondja
> meg, melyik szakmában melyik hiány számít (ügyvédi iroda: ajánlatkérő;
> költöztetés: árkalkulátor; kölcsönző: időpontfoglalás). Ahol minden releváns
> funkció megvan, a cég a polcon marad. Új keresőkifejezéshez **kötelező**
> tábla-sort is felvenni, különben a kifizetett keresésből sosem lesz lead —
> tesztsor őrzi.

> **Rögzített sorrend:** elavultság → SEO → üzleti funkciók. Egy 2009-es
> oldalnál a SEO-tanács értelmetlen, mert nincs mire építeni. A nem nyertes
> szögek `opportunity_angles` sorként így is elmentődnek.

> **Aki az első találati oldalon van, arra nem megy SEO-levél.** A „nem
> látszik a keresőben" állítás ilyenkor ellenőrizhetően hamis lenne.

> **A három sablon (`seo_gap`, `web_modern`, `web_funkciok`) VÁZLAT** — amíg
> nincsenek az `APPROVED_CAMPAIGNS` listában, ezek a leadek nem exportálódnak.

## Email-ellenőrzés (7. szakasz)

Nincs külön parancsa — **az exportnál automatikusan lefut**. A gyökér `.env`
kapcsolója vezérli:

| Beállítás | Mit csinál |
|---|---|
| `EMAIL_VALIDATION=off` | semmit |
| `EMAIL_VALIDATION=local_only` | ingyenes szűrő: formátum, MX-rekord, eldobható domain |
| `EMAIL_VALIDATION=full` | + Reoon a túlélőkre (fizetős, `REOON_API_KEY` kell) |

```bash
EMAIL_VALIDATION=full ./leadgen.sh export --dry   # egy futásra felülvezérelve
```

> **A cache pénzt véd:** ugyanarra a címre `VERIFY_CACHE_DAYS` (90) napon belül
> nem kérdez rá kétszer. Két egymás utáni `export --dry` közül a másodiknak
> **0 lekérdezést** kell mutatnia. Ha nem így van, állítsd vissza `local_only`-ra.

> **API-hiba nem zár ki senkit.** Minden hiba `unknown`, soha nem `invalid`.

## AI réteg (6. szakasz)

| Parancs | Mit csinál |
|---|---|
| `classify-replies --dry` | megmutatja a besorolást — **semmit nem ír** |
| `classify-replies` | besorol és átvezeti a következményeket |
| `classify-replies --limit 20` | egyszerre csak ennyit |
| `eval bakeoff --model <modell>` | a 30 teszteset végigfuttatása |
| `eval bakeoff --model A --model B` | két modell egymás mellett, egy táblázatban |
| `eval robustness --model <modell>` | támadó bemenetek (üres, hosszú, angol, HTML, **prompt injection**) |
| `report --replies` | a válaszok besorolás szerint + akire lépned kell |

> **A `--dry` itt nem formalitás.** Az `unsubscribe` és a `negative` címke
> véglegesen kizárja a céget. Első futtatáskor és minden prompt-módosítás
> után nézd át szárazon.

> **Bizalmi kapu:** ha a modell `unsubscribe`-ot vagy `negative`-ot javasol
> **0.70 alatti** bizonyossággal, a rendszer `other`-re teszi, és ember dönt.
> A modell eredeti javaslata megmarad a `rationale` mezőben.

> A `bakeoff` tesztkészlet **emberi munka**: [evals/README.md](evals/README.md).
> A 10 határeset kézi címkéje a te üzleti döntésed — a könnyű eseteken minden
> modell jó lesz.

## Automatikus futás és riasztás (12. szakasz)

| Parancs | Mit csinál |
|---|---|
| `schedule install` | a napi lánc **minden reggel 7:30-kor** fut (launchd) |
| `schedule status` | fut-e az ütemezés, és mikor futott utoljára |
| `schedule uninstall` | az ütemezés kikapcsolása |
| `schedule install --dry` | csak megmutatja a telepítendő beállítást |
| `daily` | a **teljes napi lánc** most, kézzel |
| `daily --dry` | mit futtatna? — semmit nem hajt végre |
| `daily --skip-ingest` | a lánc a **fizetős** gyűjtés nélkül |
| `daily --limit 20` | export-adagolás: ennyi új leadnél többet ne állítson sorba |
| `alert` | riasztás-ellenőrzés + értesítés |
| `alert --dry` | csak megmutatja — nem ír és nem küld emailt |
| `alert --skip-deliverability` | a küldő kézbesítési körje nélkül (az IMAP-ot igényel) |

**A lánc SOHA nem küld élesben.** A `sender.py --live` és a
`deliverability.py` szándékosan kimarad belőle — azokat ember indítja.
Tesztsor őrzi, hogy ez így is maradjon.

**Az `alert` és a `deliverability.py` 1-es kilépési kódja jelzés, nem hiba:**
azt jelenti, hogy *van* riasztás. Cronban ezt ne értelmezd programhibának.

## Áttekintés

| Parancs | Mit csinál |
|---|---|
| `report` | **a teljes tölcsér** + a mai kép egyben |
| `report --daily` | csak a mai kép: **riasztások**, napi keret vs. sorbanállás |
| `report --replies` | a válaszok besorolás szerint |
| `engines` | milyen iparágak vannak, melyik aktív |
| `db check` | táblák és sorszámok |
| `db info` | kapcsolódási adatok (jelszó nélkül) |
| `db migrate` | séma frissítése (idempotens) |

## Fejlesztői

| Parancs | Mit csinál |
|---|---|
| `dev seed` | 3 teszt-cég `.invalid` címekkel (nem küldhető ki valódi levél) |
| `dev clear-seed` | teszt-cégek törlése |

## Webes felület (13. szakasz, F0–F7)

| Parancs | Mit csinál |
|---|---|
| `./leadgen.sh ui` | elindítja a FastAPI-t (8000) és a Next.js-t (3000), megnyitja a böngészőt; Ctrl+C mindkettőt leállítja |
| `cd webui/app && npm run types` | a `GET /openapi.json`-ból TypeScript típusokat generál (`lib/api-types.ts`) — csak futó API mellett |
| `cd webui/app && npx tsc --noEmit` | típusellenőrzés — ezt futtasd a `npm run types` után |

**Csak `127.0.0.1`-en fut** (nincs kitett port). Az F1 óta az olvasó API kész
(`/api/meta`, `/api/report/daily`, `/api/report/funnel`, `/api/companies`,
`/api/companies/{id}`, `/api/replies`, `/api/alerts`, `/api/costs`,
`/api/runs`, `/api/schedule/status`, `/api/logs/{nev}`), az F5 óta megvannak
az emberi döntések (`/api/review/*`, `/api/financials/*`), az F6 óta pedig a
**Futtatás** oldal: a lenti parancsok többsége böngészőből is indítható.

### A Futtatás oldal (F6)

A felület `/futtatas` oldaláról ugyanazok a parancsok indíthatók, amiket
fentebb kézzel is futtatnál — **ugyanaz a `leadgen.cli`, ugyanabban a
venv-ben**, csak a kimenete a böngészőben látszik menet közben.

| Amit tud | Részlet |
|---|---|
| **Egyszerre egy futás** | a második indítás elutasítva (409), a futó job megnevezésével |
| **Élő napló** | soronként, futás közben (SSE) — nem a végén egyben |
| **Megszakítás** | a teljes folyamatcsoportot állítja le, az alfolyamatokat is |
| **Előzmények** | mikor, mi, meddig futott, mi lett a kilépési kód (`data/webui_jobs.jsonl`) |
| **Naplók** | `leadgen_daily.log` · `sender.log` · `alerts.log` — megtekintés, követés, szűrés |

**Fizetős parancs csak megerősítés után indul**, és a párbeszéd kiírja a
keretet és a becsült költséget. Az Apify-rész kiszámolható (egységár ×
darab, a `leadgen/pricing.py`-ból); az AI-rész **tokenenként számlázódik,
ezért ott szándékosan nem áll dollárösszeg** — a tényleges költséget futás
után a `report --costs` / a Riportok oldal mutatja.

> **A kiküldés NINCS ebben a katalógusban.** A `sender.py --live` a Küldés
> oldal külön, kétlépcsős útján megy (lásd lent), és ezt a szerver
> kényszeríti ki, nem a gomb. Tesztsor őrzi (`tests/test_webui_jobs.py` és
> `tests/test_webui_send.py`), hogy a küldés soha ne csússzon be a
> futtatható parancsok közé. Ugyanígy kimarad a `dev seed` is: az
> teszt-cégeket szúrna az éles adatbázisba.

### A Küldés oldal (F7)

A kiküldés a felületről is indítható, de **két lépésben**, és a kaput a
szerver őrzi — nem a gomb.

| Lépés | Mi történik |
|---|---|
| **1. Előnézet** | a felület lekérdezi a mai tervet a küldőtől, és kiírja a **teljes** leveleket (nem az első 400 karaktert), a mai kerettel és a terv méretével együtt |
| **2. Éles küldés** | csak az előnézetből kapott tokennel indul; a szerver **újra lekérdezi a tervet**, és összehasonlítja |

A token a terv tartalmi ujjlenyomata (címzettek, fokok, tárgyak **és a
levelek szövege**). **10 percig érvényes és egyszer használatos.** Ha közben
bármi változik — lefut egy export, elutasítasz egy leadet, átírsz egy
sablont —, a küldés `409`-cel elutasításra kerül, és új előnézetet kell
kérned.

Amit a felület a küldés előtt kiír: a mai keret, a terv mérete, a
**küldési időablak** állapota (az ablakon kívül a küldő kilép anélkül, hogy
bármit kiküldene), és hogy a **védelmi kör (guards) még nem futott le** — az
előnézet ugyanis szándékosan guards nélkül készül (az írna a tiltólistába).
Küldéskor a guards lefut, és a listát csak szűkítheti.

A kiküldés maga a Futtatás oldal job-kezelőjén megy, **élő kimenettel** —
ugyanaz a képernyő, ugyanaz a megszakítás. Amíg küldés fut, más parancs nem
indítható (és fordítva): egy export a küldő lábai alatt írná át a
`leads.csv`-t.

**Mintalevél magadnak.** A `preview.py --send-to` megfelelője: egy valódi
levél a saját címedre. A valódi címzettek nem kapnak semmit, a küldési
előzményük sem változik, és a leiratkozó link tesztcímre mutat.

Az API-oldala: `POST /api/send/preview` · `POST /api/send/live` ·
`POST /api/send/sample`.

Az API-oldala: `GET /api/jobs/catalog` (mi indítható, milyen kerettel, mibe
kerül) · `POST /api/jobs/start` · `GET /api/jobs/current` ·
`GET /api/jobs/{id}` · `GET /api/jobs/{id}/stream` (SSE) ·
`POST /api/jobs/{id}/cancel` · `GET /api/jobs/history`.

> **A felület soha nem tudja magától, mi engedélyezett.** A státuszok, a
> kampányok jóváhagyottsága, a tiltás okai és a küszöbök mind a
> `/api/meta`-ból jönnek — a Pythonból, ahol a szabály tényleg érvényes.
> Ezt tesztsor őrzi (`tests/test_webui_contract.py`): ha valaki bedrótoz egy
> ilyen listát a TypeScriptbe, a `pytest` elhasal.

---

# 2. KÜLDŐ — `cd cold-email-starter && python3 ...`

## Mielőtt bármit kiküldenél

| Parancs | Mit csinál |
|---|---|
| `python3 preview.py` | **a TELJES levelek**, címzettenként |
| `python3 preview.py --stage follow_up_1` | a 2. levél előnézete |
| `python3 preview.py --limit 3` | csak az első 3 |
| `python3 preview.py --send-to en@cimem.hu --limit 2` | **mintát küld MAGADNAK** |
| `python3 sender.py --dry --skip-guards` | a mai terv, rövidítve |
| `python3 sender.py --dry` | ugyanaz, de a guards is lefut (IMAP kell) |

## Küldés

| Parancs | Mit csinál |
|---|---|
| `python3 sender.py --live` | **ÉLES küldés**, a napi keretig |
| `python3 sender.py --live --limit 5` | csak 5 levél ebben a futásban |

## Figyelés

| Parancs | Mit csinál |
|---|---|
| `python3 guards.py` | válasz / leiratkozás / bounce beolvasás (IMAP) |
| `python3 deliverability.py` | napi jelentés + a holnapi keret |
| `python3 -c "import mailer; mailer.check_accounts()"` | SMTP bejelentkezés-teszt |

---

# 3. Amit érdemes tudni

**A `--dry` mindenhol biztonságos.** Sem a `sender.py`, sem az `export` nem ír
semmit `--dry` mellett. Az éles küldéshez **explicit `--live`** kell.

**A `preview.py --send-to` nem írja a `sent.csv`-t.** Tehát ha magadnak küldesz
mintát, a valódi lead attól még várakozik, és később megkapja a rendes levelét.

**A napi keret a `sent.csv`-ből számol.** Amit a `preview.py --send-to` küld,
az a mi rendszerünkben **nem számít bele** — a Google viszont valódi levélnek
számolja (a Workspace napi limitje ~2000 külső címzett, tehát pár teszt-levél
érdektelen).

**A `report` megmondja, hány napra elég a sor.** Ha ez 5 nap fölé megy,
adagolj (`export --limit 20`): a follow-up **mindig veri** a friss cold-ot
ugyanabban a napi keretben, tehát egy nagy export nem gyorsítja a kiküldést,
csak várakozó sort épít. A napi keret a kézbesítési jelekből emelkedik
(`deliverability.py`), nem a leadek számától.

**A leiratkozó link csak akkor jelenik meg a levélben, ha az `UNSUB_BASE_URL`
be van állítva** a gyökér `.env`-ben. Amíg nincs, a levél a *„írd vissza, hogy
stop"* mondattal megy ki — az is működik. **Csak akkor állítsd be, ha a
leiratkozó oldal már él**: egy 404-re mutató link rosszabb, mint a mondat.

**A `preview.py --send-to` teszt-levelében a leiratkozó link szándékosan nem
működik.** Enélkül a saját tesztelésed egy valódi céget iratna le.

**Minden parancs újrafuttatható.** Egyik sem duplikál: az `ingest` a már ismert
cégeket kihagyja, az `enrich` a `status` oszlopból tudja, hol tart, az `export`
ugyanabból az állapotból mindig ugyanazt a fájlt írja.

**Az automatikus lánc egy hibás lépés után is tovább megy** — kivéve a
`feedback`-et. Ha az elszáll, az `export` **nem fut le**: visszajelzés nélkül
exportálni annyi, mint újra levelet küldeni annak, aki tegnap nemet mondott.
Egy elszállt `ingest` viszont nem állítja meg a napot, mert a többi lépésnek
van mit feldolgoznia a tegnapi cégekből.

**A napi lánc naplója:** `cold-email-starter/data/leadgen_daily.log`.
Ha egy reggel nem történt semmi, ez az első hely, ahova nézni kell.

**Ugyanarról a riasztásról naponta csak egyszer megy email.** A fájl-napló
(`data/alerts.log`) és a `report --daily` viszont mindig mutatja, amíg fennáll.
