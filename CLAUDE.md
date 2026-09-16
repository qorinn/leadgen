# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Mi ez a repó

A repó két rendszert tartalmaz, amiket össze kell hangolni:

- `cold-email-starter/` — a kész, működő cold email küldő motor (stdlib-only, a gépen
  a rendszer `python3` 3.9.6-ján fut).
- `leadgen/` — a **lead-scraper**, épül. Saját venv (Python 3.12), Supabase Postgres.
  Az 1. szakasz (alapozás) 2026-08-19-én elkészült: séma, migrációk, normalizáló réteg.
  Üzleti logika még nincs benne.
- `webui/` — a **webes felület** (13. szakasz, 2026-08-30-án lezárva): FastAPI
  backend + Next.js frontend, csak `localhost`-on. Lásd lent „A webes felület
  (`webui/`)" szakaszt.
- [HOGYAN-HASZNALD.md](HOGYAN-HASZNALD.md) — **a felhasználói útmutató**: a valódi
  folyamatok, hogyan kell futtatni őket, mi opcionális bennük, és mi nincs még kész.
  Laikusnak írva, rövid mondatokkal. **Lásd lent a karbantartási kötelezettséget.**
- [TEENDOK.md](TEENDOK.md) — **amit a felhasználónak kell elvégeznie**, fázisokon
  átívelően. Ha egy szakasz emberi feladatot termel, ide is vedd fel.
- [OPCIONALIS.md](OPCIONALIS.md) — elhalasztott és felmerült módosítási ötletek,
  becsléssel. Nem TODO: innen a felhasználó választ.
- [DOMAIN-BEMELEGITES.md](DOMAIN-BEMELEGITES.md) — hogyan kell egy új küldő
  domaint előkészíteni és bemelegíteni. **Tartalmaz egy rendszer-specifikus
  korlátot:** a `daily_cap()` a fiókok számával szoroz, a `next_account()` pedig
  egyenletesen oszt — ezért egy második `SMTP_ACCOUNTS` bejegyzés a hideg
  postafiókot azonnal napi 20 levéllel indítaná. A bemelegítés ezért külön
  példányban fut, nem második fiókként.
- [INTEGRATION-PLAN.md](INTEGRATION-PLAN.md) — **a végrehajtási terv**: a két rendszer
  közti kontraktus, az eldöntött integrációs kérdések, a szakaszok és az állapotuk.
  Egy új session ezzel kezdjen — a tetején lévő állapot-blokk megmondja, hol tartunk.
- [WEBUI-TERV.md](WEBUI-TERV.md) — **a webes felület (13. szakasz) végrehajtási terve**,
  12 fázisra bontva (F0–F11), fázisonkénti ellenőrzéssel. Mellette
  [WEBUI-MODELLEK.md](WEBUI-MODELLEK.md) (melyik fázis melyik modellel) és
  [WEBUI-PROMPT.md](WEBUI-PROMPT.md) (a bemásolható fázis-prompt).
  **A felület megépült** (F0–F11 kész, 2026-08-30) — indítás: `./leadgen.sh ui`.
  A felhasználói leírás: [HOGYAN-HASZNALD.md](HOGYAN-HASZNALD.md) „17. folyamat".
- [SCRAPER-PLAN.md](SCRAPER-PLAN.md) — **a repó elsődleges követelményrendszere**, 3258 sor.
  Ne olvastasd végig egy sessionben; célzottan olvasd `sed -n`-nel. A load-bearing fejezetek:

  | Fejezet | Sorok | Miért kell |
  |---|---|---|
  | `0.4 Jogi minimum` | 190–225 | a `suppression` tábla és a forrás-rögzítés kötelezettsége |
  | `Validation` | 2088–2155 | kétlépcsős validáció, `EMAIL_VALIDATION = off\|local_only\|full` |
  | adatbázis-séma | 2156–2311 | `companies` / `sources` / `contacts` / `suppression` / `outreach` |
  | `Az aranyszabály` | 2312–2341 | **domain lock**: egy domain = egy aktív sequence |
  | `Offer arbitration` + `Cooldown` | 2342–2405 | egy cég egy kampányba kerül; cooldown-szabályok |
  | `Fontos: mi fut hol` | 2645–2711 | `status` lifecycle, batch-elt rövid futások |
  | `Építési sorrend` | 2837–2980 | határidőre optimalizált sorrend, és amit NEM építünk |
  | `Függelék: bake-off` | 2981–3258 | a modellváltás evalja |

- `ignore/` — munkaanyagok. Az
  [ignore/AI-model-teszteles-manualisan.md](ignore/AI-model-teszteles-manualisan.md) a
  bake-off protokoll **korábbi, rövidebb változata**; a mérvadó verzió a `SCRAPER-PLAN.md`
  függeléke. A könyvtár a neve ellenére **be van commitolva** (`git ls-files`).

A scraper feladata: **jelölt** leadeket termelni a `cold-email-starter/data/leads.csv`-be.
A döntést, hogy tényleg megy-e levél, minden futásnál újra a küldő védelmi rétege hozza meg.
A küldő részletes rendszerleírása:
[cold-email-starter/SCRAPER_INTEGRATION.md](cold-email-starter/SCRAPER_INTEGRATION.md)
(a benne felsorolt „nyitott kérdések" azóta eldőltek — lásd az INTEGRATION-PLAN.md 2. részét).

A `cold-email-starter/AGENTS.md` a küldő motorra vonatkozó kemény szabályokat tartalmazza —
ezek a lenti "Invariánsok" szakaszban is szerepelnek, és érvényesek maradnak.

## A határidő mint tervezési kényszer

**2026. október 12., legalább 1 ügyfél.** Egy fejlesztő, Claude Code-dal. A terv vezérelve
szó szerint: *„Az első emaileknek a 2. héten ki kell menniük, nem a 6. héten."* Egy félkész
pipeline, ami küld, többet ér, mint egy tökéletes, ami még nem.

- **Tudatosan feláldozva:** VPS / saját infra, teljes source-lefedettség, kézi
  üzenet-validáció kiküldés előtt, deliverability finomhangolás.
- **NEM áldozható fel** (olcsó most, utólag napokba kerül): `suppression` tábla, platform
  blocklist, evidence grounding, `status` oszlop.
- **Volumen-korlát:** `DAILY_CAP_START=20`, `RAMP_STEP=20` / 3 tiszta nap, `ceiling=200`
  **postafiókonként** → egy postafiókkal ~7 hét a plafonig. A határidőig nem a leadhiány
  a szűk keresztmetszet, hanem a küldési keret. Ezzel tervezz.

## Parancsok

Nincs test suite, nincs linter, nincs csomagkezelő (szándékosan nulla külső függőség).
A "tesztelés" ezek a smoke-futtatások, mind a `cold-email-starter/` könyvtárból:

```bash
cp .env.example .env && cp data/leads.example.csv data/leads.csv   # első beállítás
python3 -c "import mailer; mailer.check_accounts()"   # SMTP bejelentkezés-teszt
python3 sender.py --dry --skip-guards                 # fejlesztés közben EZ a fő ellenőrzés
python3 sender.py --dry                               # dry, de IMAP-ot igényel (guards lefut)
python3 sender.py --live                              # éles küldés
python3 guards.py                                     # csak a védelmi kör (IMAP)
python3 deliverability.py                             # napi jelentés + ramp értékelés
```

`--skip-guards` nélkül a `--dry` is IMAP-kapcsolatot nyit, és guards-hiba esetén exit 1-gyel
áll le, mielőtt bármit kiírna. (Beállított `SMTP_ACCOUNTS` nélkül a `sender.py` már ez előtt
kilép.) Bármilyen küldési-logika módosítás után a `--dry --skip-guards` kimenetét
(terv + renderelt levelek) kell átnézni.

`sender.py --limit N` levágja az adott futás tervét; `deliverability.py` **exit 1-et ad,
ha riasztás van** — cronban ezt ne értelmezd hibának.

### A scraper parancsai — a repó gyökeréből

> **Teljes parancs-referencia: [PARANCSOK.md](PARANCSOK.md)** — ott minden
> funkció szerepel, magyarázattal. Az alábbi csak a leggyakoribbak.
>
> A `./leadgen.sh` indító bárhonnan működik (megkeresi a venv-et és a gyökeret).

A scraper **külön interpreteren fut**: saját venv Python 3.12-vel. A `python3` a gépen
3.9.6, azon a küldő fut. Ne keverd őket.

```bash
.venv/bin/python -m leadgen.cli db info        # kapcsolódási adatok, jelszó nélkül
.venv/bin/python -m leadgen.cli db migrate     # idempotens, bármikor újrafuttatható
.venv/bin/python -m leadgen.cli db check       # táblák és sorszámok
.venv/bin/python -m leadgen.cli report         # hol tart a tölcsér + a mai keret
.venv/bin/python -m leadgen.cli daily          # a teljes napi lánc (12. szakasz)
.venv/bin/python -m leadgen.cli alert --dry    # riasztás-ellenőrzés, írás nélkül
.venv/bin/python -m leadgen.cli schedule status  # fut-e az ütemezés
.venv/bin/pytest                               # a normalizáló réteg tesztjei
```

## A napi rutin — 5. szakasz óta ez a rendszer üzemmódja

**A 12. szakasz óta a scraper-oldal futhat magától** (`./leadgen.sh schedule
install` → launchd, minden reggel 7:30). A küldés szándékosan kézi maradt.
Minden lépés rövid, batch-elt és újrafuttatható, tehát egy kihagyott nap nem
borít fel semmit — a következő futás onnan folytatja.

```bash
# ── reggel, 5 perc ────────────────────────────────────────────────────────
# (ütemezett futásnál a report/export lépést a lánc már elvégezte 7:30-kor)
./leadgen.sh report --daily           # riasztások + mi fér a mai keretbe
./leadgen.sh review                   # ha van átnézendő: TE döntesz
./leadgen.sh export                   # feedback-import + leads.csv újraírás

cd cold-email-starter
python3 sender.py --dry               # a mai terv, guards-szal (utolsó ellenőrzés)
python3 sender.py --live              # ÉLES — ezt EMBER indítja, agent soha

# ── este, a küldési ablak (17:00) után ────────────────────────────────────
python3 deliverability.py             # napi jelentés + a holnapi keret
cd .. && ./leadgen.sh feedback        # a nap eredménye vissza a DB-be
```

**Amit egy agentnek tudnia kell erről a rutinról:**

- **A `--live` futást soha nem az agent indítja.** Ez nem technikai korlát,
  hanem munkamegosztás: a kiküldés visszafordíthatatlan, és a levél a
  felhasználó nevében megy ki. Az agent előkészít és ellenőriz.
- **A `deliverability.py` exit 1-et ad, ha riasztás van** — ez nem hiba,
  ez a jelzés. A `--live` után futtatva a ramp-értékelést is elvégzi, és az
  a `last_eval` mező miatt **naponta csak egyszer** hat.
- **A sorrend nem cserélhető fel:** az `export` maga futtatja a `feedback`-et
  első lépésként, és ha az elszáll, nem ír semmit. Az esti `feedback` külön
  futtatása azért kell, hogy a nap eredménye (kiment levelek, válaszok,
  bounce-ok) még aznap átvezetődjön — nem másnap reggel derüljön ki.
- **A `report --daily` a „hány napra elég a sor" számot mutatja.** Ha ez 5 nap
  fölé megy, adagolni kell (`export --limit 20`): a follow-up mindig veri a
  friss cold-ot ugyanabban a napi keretben, tehát egy nagy export nem gyorsít,
  csak várakozó sort épít.
- **A `--live` NEM kerülhet be az ütemezett láncba.** A `leadgen/schedule.py`
  szándékosan csak a scraper-oldalt futtatja; tesztsor őrzi
  (`test_a_lanc_soha_nem_kuld_eles_levelet`). Ez felhasználói döntés
  (2026-08-27), nem technikai korlát — ha valaha megváltozik, az legyen
  kimondott döntés, ne egy „beteszem a láncba is" módosítás mellékhatása.
- **Az utolsó visszafordítható pont a `sender.py --dry`.** Amit ott látsz, az
  megy ki. Ha egy lead mégsem kell, `./leadgen.sh review --reject <domain>` —
  ez már exportált (`queued`) leadre is működik, lezárja az outreach sort, és
  a következő export kiveszi a `leads.csv`-ből.

## Architektúra

### Adatmodell: négy CSV, nincs adatbázis
Minden állapot `cold-email-starter/data/` alatt, `store.py` kezeli. Fejlécek a `store.py`
tetején (`LEADS_HEADER` stb.):

| Fájl | Ki írja | Szerep |
|---|---|---|
| `leads.csv` | a scraper / a felhasználó | bemenet; `email` az **egyetlen kulcs** az egész rendszerben |
| `sent.csv` | csak `sender.py` | igazságforrás a napi volumenre ÉS a szekvencia-fokra |
| `do-not-contact.csv` | csak `guards.py` | suppression; ide kerül a válaszoló, leiratkozó, hard bounce |
| `bounces.csv` | csak `guards.py` | bounce-napló |

`store._append` sima fájl-append: **nincs tranzakció, nincs lock**. Ha bármi (scraper, cron)
párhuzamosan írhat, `flock` kell.

### Futási ciklus (`sender.py:main`)
`guards.run()` → `limits.in_send_window()` → `limits.remaining_today()` →
`build_plan()` → `mailer.send()` → `store.record_send()`.

### Amit csak több fájl elolvasásából lehet tudni

- **A `template` mező a `sent.csv`-ben load-bearing.** A `sender._stage_of` a leadhez tartozó
  `sent.csv` sorok `template` értékeiből (`"cold"` / `"follow_up_1"` / `"follow_up_2"`)
  vezeti le, hol tart a szekvencia. Ha átnevezel egy sablon-azonosítót a `templates.py`-ban,
  minden korábban kiküldött lead visszaesik egy korábbi fokra és **újra kap levelet**.
  A `templates.LADDER` konstans jelenleg deklaratív: a `build_plan` nem olvassa.
- **A follow-up mindig veri a friss cold-ot ugyanabban a napi keretben** (`build_plan`:
  `followups + fresh`, aztán `[:limit]`). Sok új lead betöltése nem gyorsítja a kiküldést,
  csak várakozó sort épít.
- **A napi keret nem a lead-mennyiségtől függ.** `limits.daily_cap()` = a rampelt
  per-fiók keret × a `SMTP_ACCOUNTS` fiókok száma. `evaluate_ramp()` kizárólag
  kézbesítési jelekből (bounce/reject) emel vagy csökkent, és a `last_eval` mező miatt
  **naponta csak egyszer** hat — többszöri hívás csendben nem csinál semmit.
- **Az időablak dry-run alatt nincs kikényszerítve** (`if live and not open_now`), így
  bármikor tesztelhető.
- **`config._load_dotenv` `os.environ.setdefault`-ot használ**: a már beállított valódi
  környezeti változó felülírja a `.env` értékét, nem fordítva.
- **A `LEADS_HEADER` biztonságosan bővíthető** (pl. `source_url`, `scraped_at`,
  `status`), mert minden olvasás/írás `csv.DictReader`/`DictWriter`, tehát név szerinti,
  nem pozíció szerinti — amíg az `email` mező megvan, más modul nem törik el.
- **`verify.py` az egyetlen hely, ahol opcionális külső csomag felmerül**: `dns.resolver`,
  ha telepítve van, különben a rendszer `dig` parancsa. Nem kötelező függőség.
- **`verify.probe_mailbox` "unknown" értéke SOHA nem jelent rossz címet** — csak `dead`-re
  szabad címet véglegesen kizárni. Sok felhőszolgáltató blokkolja a kimenő 25-ös portot,
  ilyenkor minden cím "unknown" lenne.
- **`deliverability.daily_report` csak azokat a bounce-okat számolja a mai arányba, akiknek
  MA is küldtünk** — a `bounces.csv` timestampje a feldolgozás, nem a kiküldés ideje.
  A riasztás pedig csak a reputáció-releváns (nem soft) bounce-okra néz.

## ⚠️ Ahol a terv és a küldő ellentmond egymásnak

A `SCRAPER-PLAN.md` feltételezései és a `cold-email-starter/` tényleges viselkedése között
hat ellenőrzött eltérés van. Egyik sem látszik egyetlen fájlból. Ha ezek ismerete nélkül
kezdesz integrációt építeni, csendben rossz rendszert építesz.

| # | A terv feltételezi | A küldő valójában | Következmény |
|---|---|---|---|
| 1 | **Domain lock** — egy domain egyszerre egy sequence-ben (`Az aranyszabály`) | `sender.build_plan` `dict[email] -> lead`-et épít, a domain fogalmát nem ismeri | Ha egy cégről két cím kerül be (`info@` + `nev@`), **mindkettő kap külön levelet**. A terv legfontosabb szabálya sérül. A domain lockot az exportáló oldalon kell kikényszeríteni — a küldő nem tudja kifejezni. |
| 2 | AI-generált **personalization mondat** megy az emailbe (Tier A/B) | `templates.py` csak `contact_name` / `company` / `industry` mezőt renderel | A terv teljes personalization rétegének **nincs hova landolnia**. `LEADS_HEADER` bővítés + `templates.py` módosítás kell. |
| 3 | **Offer arbitration** + engine-enként külön CTA (webapp / website / mobil) | egyetlen sablonkészlet: `cold` / `follow_up_1` / `follow_up_2` | Négy engine nem szolgálható ki egy sablonnal; `campaign` mező + sablonválasztás kell. |
| 4 | `suppression` **domain- vagy email-szintű**, okok: `unsubscribe`, `negative_reply`, `manual_block`, `competitor`, `existing_client` | `do-not-contact.csv` **csak email-szintű**, okok: `replied`, `unsubscribe_request`, `hard_bounce` | A két taxonómia nem fedi egymást, és a küldő nem ismer domain-szintű tiltást. A 8.1 engine melléktermékként `competitor` sorokat termel — ezeknek nincs helyük a DNC-ben. |
| 5 | AI válasz-osztályozás tölti a suppressiont (AI-feladat #5) | `guards.UNSUB_PATTERNS` tartalmazza a `r"\bnem\b"` mintát, és a válasz **első 600 karakterén** illeszt | Magyar szövegben a „nem" szó szinte biztosan előfordul → **tömeges hamis `unsubscribe_request`**. Egy érdeklődő válasz is véglegesként kerülhet suppressionbe. |
| 6 | Validation kiszűri: `noreply@`, `webmaster@`, `admin@`, `privacy@`, `gdpr@` | `verify.ROLE_PREFIXES` = `abuse, postmaster, noreply, no-reply, donotreply, spam, webmaster, hostmaster, root` — **nincs benne** `admin`, `privacy`, `gdpr` | A két szűrőlista eltér. (`info@` **mindkettőben átmegy** — szándékosan: magyar KKV-nál gyakran ez az egyetlen cím, és a `data/leads.example.csv` is ilyet használ.) |

Az 5. pont javítása **nem gyengíti** a védelmi réteget: minden válaszoló a `replied`
szabály miatt amúgy is DNC-be kerül, tehát az `UNSUB_PATTERNS` szűkítése nem enged ki
senkit, csak az *okot* pontosítja.

## A scraper (`leadgen/`) — 1. szakasz óta létezik

Külön rendszer, saját függőségekkel. A teljes terv: [INTEGRATION-PLAN.md](INTEGRATION-PLAN.md).

| | |
|---|---|
| Futtatás | `.venv/bin/python -m leadgen.cli ...` a **repó gyökeréből** |
| Python | 3.12 (Homebrew), saját `.venv`. A küldő a rendszer 3.9.6-ján fut. |
| Függőségek | `psycopg[binary]`, `httpx`, `selectolax`, `pytest` (`requirements.txt`) |
| Adatbázis | Supabase Postgres 17, **session pooler** (5432). A 6543-as transaction pooleren a migrációk elhasalnának. |
| Titkok | a **gyökér** `.env`-ben (`DATABASE_URL`, ...). A küldőé külön: `cold-email-starter/.env`. |

**Modulok és a felelősségük:**

- `leadgen/db.py` — **az egyetlen hely, ahol `psycopg`-t hívunk.** Ha a DB valaha
  költözik, egy fájl változik. Máshol ne olvasd a connection stringet.
- `leadgen/normalize.py` — domain / cégnév / telefon / email, tiszta függvények.
  A `.hu` másodszintű suffixek (`shop.hu`, `co.hu`, ...) be vannak drótozva:
  e nélkül minden `*.shop.hu` cég egyetlen `shop.hu` kulcsra esne össze.
- `leadgen/blocklist.py` — platform-domainek + a cégkulcs feloldása
  (domain → adószám → cégnév+település → telefon).
- `leadgen/migrations/*.sql` — sima SQL, névsorrendben. **Egy már lefuttatott
  migrációt soha ne írj át** (checksum védi): vegyél fel újat.

**Miért van itt pytest, ha a küldőben nincs test suite:** a normalizálás hibái némák —
két cég összeolvad, vagy egy cég kétszer kap levelet, és semmi nem dob hibát. Csak
ide írunk tesztet, máshova nem.

**Az iparág adat, nem kód.** A [leadgen/engines.py](leadgen/engines.py) `EngineDef`
blokkjai írják le, hogy egy vertikum mit keres a Google Mapsen, milyen kulcsszó
minősít, mi zár ki, és melyik kampány sablonjai renderelnek. Új iparág = új blokk
ott + sablonok a `templates.py`-ban. **A scrapelés, enrichment, export és feedback
kódja változatlan marad** — azok forrástól és iparágtól függetlenek. Van egy kész,
`enabled=False` példa-definíció (`field_service`), ami megmutatja a mintát.

**A kizárás két szintű** (`exclude_hard` / `exclude_soft`): az erős jel azonnal
versenytárs-suppressionbe visz, a gyenge jel `review` állapotba, emberi döntésre.
Ez azért van, mert a kulcsszó gyakran ügyfél-referenciából vagy blogcikkből jön,
nem a cég saját szolgáltatás-listájából — és egy jó lead elvesztése drágább, mint
egy félrement levél.

**Van kampány, ahol a személyre szabás nem dísz, hanem FELTÉTEL.** Az
`EngineDef.personalization_kotelezo` mező (deklaratív, nem elágazás a közös
kódban): ha igaz, a `run_qualify` a mondat nélküli leadet `review`-ba teszi,
nem `ready`-be. Az `ops_lookalike`-nál ez azért kell, mert ott az iparági
mondat **az egyetlen relevancia-jel** — nélküle a levél teljesen generikus
hideg email. Mérve az élesítés napján (2026-09-10): 33 `ready` leadből 13 így
állt, mind egy korábbi kézi tesztkeresésből.

**Vázlat sablonnal nem mehet ki levél: `contract.APPROVED_CAMPAIGNS` a kapu.**
Az agent VÁZLAT sablonokat tesz a `templates.py`-ba (`dead_dev`, `ops_pain`),
amiket a felhasználónak át kell írnia — de az exportot ez korábban nem
érdekelte: ami `ready`, az kiment. Élesben látszott a 10. szakaszban: 2 lead
`ready` lett `ops_pain` kampánnyal, és csak azért nem exportálódott, mert még
nem volt email címük. Az `enrich` után kiment volna, jóváhagyás nélkül.
**Új kampány élesítése: szöveg átírása → `preview.py` → felvétel az
`APPROVED_CAMPAIGNS`-ba.** Tesztsor őrzi, hogy a vázlatok ne legyenek benne.

**A lookalike nyitómondat KÖTÖTT szerkezetű, és ez nem stílus-kérdés.**
Felhasználói döntés (2026-09-10): *„Több &lt;iparág, helyesen ragozva&gt; láttam
már, hogy …"*. A keret azért ez, mert **általános érvényű megfigyelés az
iparágról, nem állítás a címzettről** — róla ugyanis semmit nem tudunk. A
`lookalike._ervenyes_mondat()` ellenőrzi is: a *„Önöknél…"*, *„az Ön
cégénél…"* alakokat elveti.

**A ragozást AI végzi, nem szabály.** „autószerviz**nél**", „fuvarozó
cég**nél**", „cukrászdá**nál**" — ez géppel törékeny (ugyanaz a lecke, mint a
`_nevelo`-nél), az AI viszont helyesen csinálja.

**⚠️ A mondat frissítése KÜLÖN függvény, és soha nem a teljes mag
újraszámolása.** A `mondatok_frissitese()` csak a `problema` mezőt írja; a
`magok_keszitese --ujraszamol` a **keresőkifejezéseket is** újraírná, azok
pedig elmozdulnának — a `source_runs` dedup a kifejezés *szövegére* kulcsol,
tehát egy elmozdult kifejezés új keresésnek látszana, és **újra kifizetnénk
gyakorlatilag ugyanazokat a cégeket**. Tesztsor őrzi, hogy a mondat-frissítés
ne nyúljon a keresésekhez.

**A lookalike iparági mondat a keresőkifejezésen keresztül talál a céghez.**
A `lookalike_seeds.problema` iparáganként egy mondatot tárol; a cég és a mag
közti kapcsolat a `sources.raw_signal._ingest_context.term` mezőn át áll össze
(a `gyujtes.futtat` minden nyers rekordba beleírja, melyik keresésből jött).
**Nem kellett új oszlop a `companies`-ba.** A `run_qualify` egy alkérdéssel
hozza, és a `raw` dictbe injektálja (`_lookalike_problema`) — az engine
`personalization` visszahívása `(QualifyResult, dict)`-et kap, DB-hozzáférése
nincs, és nem is lehet: a minősítés determinisztikus és ingyenes lépés.

**A `ready` lead személyre szabás nélkül is kimegy — ezért címkézzük.**
A sablon ilyenkor a saját, általános tartalék-mondatára esik vissza: a levél
nem téves, de teljesen generikus. Az `ops_lookalike`-nál ez különösen számít,
mert ott az iparági mondat **az egyetlen relevancia-jel**. Mérve 2026-09-08-án:
15 `ready` leadből 13 így állt (kézi tesztkeresésből jöttek, amihez nincs mag)
— címke és figyelmeztetés nélkül ez a kiküldésig láthatatlan maradt volna.
A `qualify` ezért `personalization_missing` címkét tesz rájuk, és külön kiírja
a darabszámot.

**⚠️ A KARAKTERKÓDOLÁS a letöltésnél dől el, és a hiba VÉGIGMEGY a
rendszeren.** Éles eset (2026-09-15, arsnatura.hu): a megszólítás *„Tisztelt
Kert?p?t?s, Kerttervez?s!"* alakban ment volna ki. Az ok három lépéssel
korábban volt: a szerver `Content-Type: text/html` fejlécet küld **charset
nélkül**, az oldal a HTML-ben deklarál `iso-8859-2`-t, a httpx pedig a fejléc
hiányában UTF-8-ra esik vissza. Innentől a cache, a kinyert e-mail és a cégnév
is romlott — és semmi nem dob hibát. Az `enrich._dekodol()` ezért a böngésző
sorrendjét követi: fejléc, aztán a HTML saját deklarációja. Mérve: 17 cég neve
volt így elrontva.

**A cégnév AI-jal tisztul, és ez ugyanaz az indokolt AI-használat, mint a
pozíciócímnél.** A [leadgen/cegnev.py](leadgen/cegnev.py) a Google-találat
címéből származó nevet alakítja megszólítássá. Mérve (2026-09-15, 542 kész
leaden): a determinisztikus út (`enrich.cegnev_a_crawlbol`) az elválasztókra
épül, a rossz nevek feléből viszont pont az elválasztó hiányzik („SZG Egyedi
bútorgyártás Győr és környéke"), a városnév pedig hol a név része („Budapest
Dental"), hol csak toldalék („Ügyvéd Miskolc"). A szószám sem dönt: a
javítandó név három szó, a helyes „Kontraszt Web és Videó Stúdió" öt.

Három védelem, ugyanaz, mint a `pozicio.py`-ban: (1) a modell **csak
rövidíthet** — a `_ervenyes` minden kimeneti szót visszakeres a bemenetben
**vagy a domainben**; (2) ha nincs név, a válasz `NINCS`, és a megszólítás
semleges lesz; (3) a nyers név megmarad (`companies.name_raw`), tehát egy
javított logika az EREDETI szövegnek futhat neki.

**A domain ÉRVÉNYES forrás a névhez, és ez mérésből jött.** Az `arsnatura.hu`
címében nincs név, a modell mégis „Ars Natura"-t adott — a domainből olvasta
ki. Az első változat ezt elvetette, pedig ez a helyes név: amit a modell
hozzátesz, az a **szóhatár**, nem az információ. A puszta domain-visszhang
(`zoldsziget`, egy szóban) viszont elvetendő: az webcím, nem megszólítás.

**⚠️ A cégnevet SOHA nem nullázzuk.** A „nincs név" eset első változata
`NULL`-ra állította a `company_name`-et, és a `companies_has_key` megszorítás
(001-es migráció) a futás **közepén** állította meg: akinek nincs domainje és
adószáma, annak a név az egyetlen kulcsa. A név ezen kívül a riportban és az
emberi átnézésben is kell. Helyette `nev_nem_hasznalhato` **címke** jár, és az
**export** ad át üres `company` mezőt — a DB tudja a legjobb ismert nevet, a
levél viszont semlegesen köszön. Két külön kérdés: mit tudunk a cégről, és mit
mondunk neki.

**A `templates._greeting` a VÉGSŐ háló, nem az első védvonal.** Gépiesen
felismerhető eseteket fog meg (U+FFFD, domain névként, 45 karakternél
hosszabb), és a név végéről levágja a várost — de **nem listából**, hanem a
lead saját `city` mezőjéből, tehát csak azt, amiről tudjuk, hogy a keresés
városa volt. A név elején álló város marad („Budapest Dental").

**A SERP-ből jövő cégnév IDEIGLENES, és ezt címke jelzi — nem heurisztika.**
A `serp.py` a Google találat *címéből* veszi a nevet, mert az ingest
pillanatában nincs más, és az gyakran oldalcím („Rólunk", „Szerviz",
„Buszbérlés Debrecen"). A levél így *„Tisztelt Rólunk Csapata!"* alakban
indulna. Az `enrich` a letöltött oldalból javítja
([enrich.cegnev_a_crawlbol](leadgen/enrich.py)), **de csak a
`provisional_name` címkével jelölt cégeknél**.

Miért nem a „gyanús-e a név" heurisztikára indul: éles próba (2026-09-08)
szerint arra 42 cég jött vissza, és a többségüknek **Mapsről származó, helyes**
neve volt — a csere rosszabbat adott volna (*„Kontraszt Web és Videó Stúdió"* →
*„videófelvétel készítés"*). A Maps a cég valódi nevét adja, csak hosszan.
A címke viszont ott keletkezik, ahol **biztosan tudjuk**, hogy oldalcímből jött.

Két dolog, ami ebből nem látszik: (1) a **domain dönti el**, melyik `<title>`
darab a cégnév — hol az első, hol a második (*„Buszbérlés Debrecen | Jámbor
Busz"* vs. *„Cezár Tours - Autóbuszos személyszállítás"*); (2) az
`og:site_name` **sem mentes** a szolgáltatás-szavaktól (mérve: literálisan
*„JámborBusz Buszbérlés Buszrendelés Debrecen"*), ezért azt is a domainig
vágjuk.

**Az `ops_lookalike` az EGYETLEN engine, ami nem bizonyítékból indul — és
ezért külön szabályok vonatkoznak rá.** Minden más engine a cég *saját*
weboldalából vagy *saját* álláshirdetéséből dolgozik. Itt a fájdalom egy
**másik cég** hirdetéséből származó feltételezés: azért keressük meg a B
céget, mert ugyanazt csinálja, mint az A cég, akinek ismerjük a baját.
**A feltételezés céloz, nem állít.** A levélben a hipotézis csak a célzást
vezérli (a címzett nem látja); a személyre szabott mondatnak a cég saját
weboldalából kell idéznie, a szakmai megfigyelés pedig csak általánosként
mondható ki („Szervizeknél gyakran látom, hogy…"), „önöknél" alakban soha.
A `grounding.py` ezt **nem tudja kikényszeríteni**, mert nincs mihez
hasonlítani a fájdalmat — a védelem a promptban és a sablonban van.

**Az `enabled` NEM a küldés kapuja — a küldést az `APPROVED_CAMPAIGNS`
zárja.** A kettő két külön kapcsoló, és a függetlenségüket tesztsor őrzi. Aki
egyszer összekeveri őket, egy feltételezésre épülő levelet küldene ki tényként.
Ma ez a különbség a másik irányban látszik: az `ops_pain` és az
`ops_lookalike` **ki van kapcsolva** (nem gyűjt többé), a kampányuk viszont
**bent maradt** a jóváhagyottak közt, hogy a már megkeresett cégek megkapják
a follow-upjukat.

**⚠️ Az `enabled` jelentése 2026-09-14-én BŐVÜLT: a napi láncot is zárja.**
Addig csak az `engines.get()`-et (kézi parancsok), tehát egy kikapcsolt engine
**fizetős** lépései — Apify-ingest, domain-feloldás, `score` és
`pozicio-cimek` AI-hívások — minden reggel tovább futottak volna. Ez néma
pénzköltés: a lánc zölden fut, a számla nő, és semmi nem jelzi. A
[leadgen/schedule.py](leadgen/schedule.py) `_ENGINE_LEPESEK` táblája mondja
meg, melyik lépés melyik engine-hez tartozik; ami nincs benne, az közös lépés
és mindig fut. A lépéslista maga TELJES marad, a szűrés a végén történik egy
helyen — így a visszakapcsolás egyetlen sor, és a sorrend sem csúszik el.
Ugyanezt a kaput a két kézi `ingest` parancs is megkapta, különben a
kikapcsolás fél-kikapcsolás lenne (a lánc nem költ, a webui gombja igen).

**A lookalike magok szándékosan STABILAK, és az elutasítás is nyomot hagy.**
A keresőkifejezéseket AI származtatja, aminek a kimenete nem determinisztikus
— ugyanarra a fájdalomra holnap más kifejezés jöhetne ki. A `source_runs`
dedup viszont a **kifejezés szövegére** kulcsol, tehát egy elmozdult
kifejezés új keresésnek látszana, és újra kifizetnénk ugyanazokat a cégeket.
Ugyanez az ok miatt kap a **visszautasított** fájdalom is sort
(`aktiv=false` + `indok`): mérve 2026-09-08-án, e nélkül a második futás
ugyanazt a 8 fájdalmat dolgozta fel újra, és a lépés napról napra lassult
(20 hívás > 2 perc). Ugyanaz a minta, mint a `source_runs`-nál: amit egyszer
eldöntöttünk, azt ne döntsük el mégegyszer pénzért.

**A magból nem lehet szoftvercéget keresni.** A `lookalike._TILTOTT_IPARAG`
kiszűri a szoftver/webfejlesztés/ügynökség/SaaS iparágakat. Éles eset: a
„Melon HR Technology" fájdalmából az AI a *„HR szoftver fejlesztő cégek"*
keresést származtatta — vagyis a saját versenytársainkat. Az engine
`exclude_hard`-ja ezt elkapná, de csak **miután már fizettünk** a keresésért,
a crawlért és az AI-hívásért.

**Az evidence grounding NEM AI-hívás.** [leadgen/grounding.py](leadgen/grounding.py):
szóköz- és kisbetű-normalizálás, majd string-keresés a forrásszövegben, 40
karakteres részleges egyezéssel. Amit **nem** normalizálunk: ékezet, ragozás,
szórend, szinonima — az átfogalmazás már következtetés, nem idézet, és pont
azt szűrjük. A `MIN_IDEZET` (15 karakter) azért kell, mert egy rövid töredék
szinte bármely szövegben megtalálható, tehát átmenne anélkül, hogy bizonyítana.

**A Profession.hu NEM adja meg a cég weboldalát.** Mérve (2026-08-22, 12
hirdetés): a `description` teljes szöveggel megvan — **de csak
`includeDetails=True` mellett** —, a cég domainje viszont sehol, még a
profession.hu profiloldalán sem. Ezért a domain-feloldás három lépcsős
([leadgen/sources/profession.py](leadgen/sources/profession.py)), és a
harmadik (Google Maps, ~$0,005/cég) **külön parancs**: az `ingest`
inkrementális, tehát a már látott hirdetéseket a feloldás előtt kiejti — egy
`--resolve-maps`-szel megismételt ingest sosem érné utol a beragadt cégeket.
Ezt az éles teszt találta meg. Domain nélkül a cég `status='error'`-ban vár,
**nem vész el**.

**A 8.2 footer-felismerésben a kulcsszó önmagában ~85%-ban téved.** Mérve a 49
letöltött oldalon: a „készítette / weboldal készítés / powered by" minták 7
helyen találtak, de csak **1** volt valódi fejlesztő-kredit — a többi a cég
saját szolgáltatás-menüje, egy stock-fotó kredit és a WordPress/tárhely volt.
A [leadgen/deadev.py](leadgen/deadev.py) ezért három feltételt köt össze:
minta a footerben + link **a minta UTÁN, 60 karakteren belül** + a link idegen,
nem-platform, nem-tárhely domainre mutat. A hosting-kontextust a link
**szövegében is** nézi (`<a>Hosting: Smartsector</a>`). Mindegyik szűkítést
valós hamis pozitív indokolta, és tesztsor őrzi.

**Az email-validáció kétlépcsős, és a `role_account` NEM érvénytelen cím.**
A [leadgen/validate.py](leadgen/validate.py) `_STATUS_MAP`-jában a legfontosabb
sor a `role_account → valid`: a Reoon külön státusszal jelzi a szerepkörös
címeket (`info@`, `office@`), és ha ezt `invalid`-nak vennénk, **a magyar
KKV-lista nagy része csendben eltűnne** (a 46 kapcsolatból 31 `generic`,
túlnyomórészt `info@`). Ugyanígy load-bearing: **minden API-hiba `unknown`,
soha nem `invalid`** — egy Reoon-kimaradás nem törölheti a listát.
A cache (90 nap) nem optimalizáció, hanem költségvédelem; kötelező teszt védi.

**Az AI réteg két tieres, és a provider a modellnévből derül ki.**
Három provider van bekötve: `gpt-*`/`o1`/`o3`/`o4` → OpenAI, `claude-*` →
Anthropic, `gemini*` → Google. **Providert váltani = egy sort átírni a
`.env`-ben** (`LLM_BULK_MODEL`), a hívó oldalak nem változnak — ez 2026-08-22-én
élesben bizonyult, amikor a BULK tier Geminiről OpenAI-ra váltott. A
Gemini-integráció szándékosan **megmaradt**, nincs törölve.
**Kulcshiány-üzenet: soha ne drótozd be a provider nevét** — az
`llm.kulcs_hianyzik()` a modellnévből vezeti le, különben egy modellváltás után
a rossz kulcsot kérnénk a felhasználótól. Tesztsor védi.
A [leadgen/llm.py](leadgen/llm.py) `bulk()` (olcsó, nagy volumen) és
`quality()` (jobb magyar) függvényt ad; a `call(model, ...)` bármelyik
modellel megy, ezért tud a bake-off ugyanazon a kódon több modellt mérni.
A promptok egy helyen vannak ([leadgen/prompts.py](leadgen/prompts.py)), mert a
prompt caching **stabil prefixet** kíván — a változó lead-adat mindig külön
paraméter, sosem a rendszer-prompthoz fűzve.

**Minden fizetos Apify-forras egyetlen kozos vazon fut
([leadgen/sources/gyujtes.py](leadgen/sources/gyujtes.py)).** A `maps.py` és a
`profession.py` ingestje hat lépésből áll, és ebből öt szó szerint ugyanaz volt
— két másolatban. A javítások csak az egyikbe kerültek be: 2026-09-08-án a
Maps már hordozta a fizetés-védelmet, a Profession még nem, és aznap 27
kifizetett álláshirdetésből 25 veszett el. **Új leadforrás = a `Forras`
dataclass kitöltése**, a hat védelmet ingyen kapja.

Három szabály a lépések sorrendjébe van kódolva, és mindhárom valós hibából
származik: (1) **a DB-kapcsolat nem lehet nyitva az Apify-hívás alatt**;
(2) **az `elokeszit` (lassú, fizetős külső munka — domain-feloldás) a
tranzakción KÍVÜL fut**, mert a feldolgozás tranzakciója újrajátszható, és egy
visszajátszás újra fizetne; (3) **a könyvelés (`source_runs`, `apify_runs`)
ugyanabban a tranzakcióban van, mint a céghez kapcsolás** — ha a feldolgozás
elszáll, a „már lefutott" jelzés se maradjon ott.

**A számlálók a tranzakción belül keletkeznek, és csak siker után adódnak
hozzá a `stats`-hoz.** Ha közvetlenül a `stats`-ot növelnék, egy visszajátszott
tranzakció megint megszámolná ugyanazokat a rekordokat, és a napi riport
csendben hazudna. Tesztsor őrzi — ellenőrizve úgy is, hogy a régi írásmóddal
elbukik.

**Amiért fizettünk, azt be KELL tudni hozni — különben beragad.** A
`mar_lefutott` kizárja azokat a kereséseket, amikért már fizettünk
(`apify_runs`), hogy ne vegyük meg őket még egyszer. Ennek az ára, hogy az
adatot valakinek be kell hoznia: **minden fizetős forrásnak kell `potlas`
lépés a napi láncban**. Pótlás nélkül a kifizetett adat csendben beragadna — a
keresés többé nem futna le, és senki nem nézné a nyers sorokat. Tesztsor őrzi
(`test_minden_fizetos_forrasnak_van_potlasa_a_lancban`), és egy új leadforrás
felvételekor ez bukik el elsőként.

**A leadadat és a megkereshetőség két külön réteg.** Minden scraper-találatot
előbb teljes nyers payloadként ments a `sources` táblába; a `company_id` lehet
NULL, ha még nincs stabil cégazonosító. Gyenge vagy hiányzó szolgáltatási jel,
domain, kontakt vagy personalization miatt új kód **nem állíthat `rejected`-et**:
használj `scored`/`review`/`hold` státuszt és `company_labels` címkét. Az AI
`opportunity_angles` listát ad, a pontszám rangsorol, nem kizár. Suppression csak
leiratkozás, negatív válasz, hard bounce, meglévő ügyfél, kézi tiltás vagy
bizonyítható közvetlen versenytárs. Az export továbbra is csak `ready` +
használható kontakt + jóváhagyott kampány esetén enged, és külön viszi a lead
eredetét (`lead_source_*`) és a kontakt forrását (`contact_source_url`).

**A prompt few-shot példái SABLONNÁ válnak — ezt hat kimenet együtt látszik.**
Mérve 2026-08-25: a personalization mind a 6 mondata ugyanúgy folytatódott
(*„Ilyenkor szokott segíteni egy közös webes felület, ahol…"*), mert a prompt
JÓ példái pont ezt a fordulatot használták. Egyetlen kimeneten ez nem
látszik. Javítva: a példák **szerkezetileg különböznek** egymástól, a prompt
kimondja, hogy a példák a szerkezetet mutatják és nem a szövegezést, és
felsorol tiltott sablon-fordulatokat. **Prompt-módosítás után mindig
6+ kimenetet nézz egyszerre**, ne egyet.

**A hirdetés címe AI-jal formázódik levélbe illeszthető alakra
([leadgen/pozicio.py](leadgen/pozicio.py)) — és ez indokolt AI-használat.**
A cím szó szerint kerül a levélbe („láttam a *{cím}* pozícióra kiírt
hirdetésüket"), a hirdetések címei viszont állásportál-alakúak: nagybetűsek,
helynevet és műszakot tartalmaznak. Mérve 66 valódi címen: a determinisztikus
kisbetűsítés a **tulajdonneveket is elrontja** („Dutch Speaking…" →
„dutch speaking…", „Újpesten" → „újpesten"), a helyszín pedig csak akkor
vágható le szabállyal, ha kötőjel választja el — a „Diszpécser diákmunka
Újpesten" esetén nem.

⚠️ **A cím ÁLLÍTÁS a címzettről.** Ha a modell más pozíciót ad vissza, a levél
nem létező hirdetésre hivatkozik. Ezért minden kimenet átmegy egy
tény-ellenőrzésen (`pozicio._ervenyes`): a kimenet minden érdemi szavának
közös töve kell legyen a bemenet valamelyik szavával — a modell tehát csak
**rövidíthet, sosem találhat ki**. Bukás esetén a determinisztikus alak megy,
ami legfeljebb csúnya, de sosem hamis.

**A gyorsítótár a CÍMRE kulcsol, nem a cégre.** Ugyanaz a cím sok
hirdetésben előfordul („Diszpécser" tízszer); cégenkénti gyorsítótárral
minden alkalommal újra fizetnénk ugyanazért. Mérve az első teljes futáson:
72 hirdetés → 63 AI-hívás, 6 cache — innentől napi néhány új cím.

**A záró kisbetűsítés determinisztikus, nem AI.** A modell többnyire
kisbetűvel kezd, de 66 címből 7 maradt nagybetűs — és ebből **5 helyesen**
(„BULK logisztikai koordinátor", „IT Help Desk munkatárs", „Norwegian
Speaking…"). A szabály, ami mind a 7-et jól kezeli: akkor kisbetűsíts, ha a
többi rész már csupa kisbetű **és** az első szó nem betűszó.

**Az `ops_pain` személyre szabása EGY mondat, és ez mérésből következik.**
2026-09-09-ig két mondat volt: (1) mi áll a hirdetésben, (2) mi nehezedhet.
Kilenc valódi kimenetet egymás alá téve **mind a kilenc** ugyanúgy folytatódott
— *„könnyen nehézzé válhat követni, melyik … hol tart"* —, csak a főnév
cserélődött. Ugyanaz a hiba, mint a 2026-08-25-i eset: a few-shot példa
sablonná válik, és **egyetlen kimeneten ez nem látszik**.

A második mondat ráadásul az egyetlen rész volt, ami **nem a hirdetésből
jött**, hanem feltételezés a működésükről — az elsőt az idézet alapozza meg.
A levél harmadik bekezdése („pontosan az ilyen kézi, több helyen vezetett
folyamatok kiváltására") amúgy is elvégzi a kapcsolást.

**A prompt nem elég hozzá: a vágás kódban is megvan** (`score.elso_mondat()`,
`ROVID_KAMPANYOK`). A nyelvi modell nem determinisztikus — elég, ha tízből
egyszer hozzátold egy következtetést, és az sablonos második mondatként megy
ki. **A mondathatárt nem szabad puszta pontra vágni:** a magyar cégnevek és
rövidítések pontot tartalmaznak („Kft.", „sz."), ezért pont + szóköz +
nagybetű a feltétel.

**A már kiküldött (`sent`) leadek szövege NEM változik.** Az `outreach` sor a
sorba állításkor befagyasztja a personalizationt, hogy egy futó sorozat ne
váltson üzenetet menet közben — a `queued` sorokat viszont érdemes átvezetni,
mert azoknak még nem ment ki semmi.

**Ellentmondó hossz-utasítás = a modell találgat.** Ugyanabban a promptban
egyszerre szerepelt *„egyetlen mondat"*, *„KÉT-HÁROM MONDAT"* és *„három
mondat, maximum 70 szó"* — a bővítések rétegződtek egymásra. A modell
ilyenkor nem hibázik hangosan, csak kiszámíthatatlan hosszúságút ad.
Prompt bővítésekor **a régi utasítást is javítsd**, ne csak told hozzá az újat.

**Az `ops_pain` levél megnevezi a forrását, és emiatt a mondatszám
kampányfüggő.** 2026-09-08-ig a kampány szándékosan *nem* hivatkozott az
álláshirdetésre („megfigyelt-érzést kelt"). Élesben a fordítottja látszott: az
AI-mondat nagyon konkrét volt a problémáról, de semmi nem támasztotta alá,
miből gondoljuk — és ettől lett furcsa az egész levél. A felhasználó döntése
alapján a levél első mondata most megnevezi a hirdetést és a pozíciót, a
személyre szabott mondat pedig **csak a problémáról szól** — az irányt a
sablon saját, statikus bekezdése mondja ki. Három dolog, ami ebből nem
látszik egyetlen fájlból:

- **A `prompts.ROVID_KAMPANYOK` hat prompt-részt vált egyszerre** — feladat,
  példák, hossz-szabály, idézet-szabály, óvatosság, sablon-tiltás
  (`prompts._alap()`). Négy ezek közül a két változatban **ellentétes**: a
  rövid változat első mondata szándékosan visszamondja a hirdetést (ez a
  bizonyíték), a hosszabb változat viszont tiltja. Egy listában a modell két
  ellentétes utasítást kapna, és csendben találgatna. Tesztsor őrzi, hogy a
  kötött mondatszám ne maradjon ott.
- **Amit a levél állíthat, az csak az, hogy MI ÁLL A HIRDETÉSBEN.** Az „is
  ide tartozik" / „is a feladatok közé tartozik" alak tényként állítja, mi
  tartozik a munkakörbe — azt nem tudjuk. Helyette „A feladatok között … is
  szerepel". A gondolatjel ugyanígy tiltott: két gondolat két mondat, a
  gondolatjellel összeragasztott változat gépiesen hat. Mindkettő
  felhasználói javítás, valós kimeneteken (2026-09-08).
- **A pozíció címét nem ragozzuk, hanem idézőjelbe tesszük** — a magyar
  ragozás ezekre a címekre gépileg nem megbízható („Szervizkoordinátor /
  műszaki szerviz diszpécser" + „-i"?). A határozott névelőt viszont
  **kiszámoljuk** a cím kezdőhangjából (`templates._nevelo`), mert az „a(z)"
  alak űrlapszerű. A zárójeles kiegészítést az exportáló oldal vágja le
  (`normalize.pozicio_cim`): a 49 letöltött hirdetésből 8-ban volt zárójel, és
  azok jellemzően nem a levélbe való részletek („(12 órás munkarend)").
- **Az export a LEGFRISSEBB profession-forrás címét viszi** — ugyanazt a sort,
  amiből a `score.py` a mondatot irattatta és amit a `check-ads` ellenőriz. Ha
  ez a három elcsúszna, a levél egy másik hirdetésre hivatkozna, mint amiről a
  mondata szól.

**Minden LLM-hívás tokenjeit MI számoljuk** ([leadgen/pricing.py](leadgen/pricing.py)),
mert a szolgáltatók dashboardja lassan frissül és **összevonja a modelleket** —
egy bake-off ettől értelmetlen lenne. A `score`, a `classify-replies` és az
`llm-check` mind modellenkénti bontást ír ki, és a `data/llm_usage.csv` napló
összeadható. Az árak kézzel karbantartott tábla, forrással és dátummal;
ismeretlen modellnél a tokenszám pontos, az ár helyén „ISMERETLEN AR" áll —
**soha ne találj ki árat**.

**Az `anthropic` SDK 1.0.0 `messages.create()`-je NEM fogad el `temperature`-t.**
A paraméter teljesen eltűnt: az átadása `TypeError`, még HTTP-hívás előtt. Ez
nem modellfüggő korlát — a korábbi feltevés („a Haiku még elfogadja") téves
volt, és az első valódi hívás cáfolta meg. Tesztsor ellenőrzi a **telepített**
SDK szignatúráját, nem emlékezetből.

**A `temperature` nem küldhető minden modellnek.** A `claude-haiku-4-5` még
elfogadja, az Opus 5 / Sonnet 5 / Fable 5 viszont **400-zal elutasítja**. Mivel
a modellnév `.env`-ből jön, egy modellváltás enélkül minden hívást eltörne —
ezért van az `llm._SAMPLING_TILTVA` lista. Új modell felvételekor ellenőrizd.

**A válasz-osztályozás az egyetlen visszafordíthatatlan AI-döntés.**
Az `unsubscribe` és a `negative` címke suppressionbe teszi a céget. Három
védelmi réteg van egymáson, és **mindhárom kell**: (1) a prompt bizonytalanság
esetén `other`-t kér; (2) a **bizalmi kapu** — 0.70 alatti bizonyosságnál a
visszafordíthatatlan címke `other` lesz; (3) a `--dry` az alapértelmezett
munkamódszer. A `not_now` és az `auto_reply` **nem** suppression, hanem
cooldown (90 / 14 nap) — ezeket soha ne told át a visszafordíthatatlanok közé.

**⚠️ ÚJ TÁBLA = `enable row level security`, KIVÉTEL NÉLKÜL.** A Supabase
2026-09-06-án riasztott: három táblán (`step_health`, `apify_runs`,
`lookalike_seeds`) nem volt bekapcsolva az RLS, az `anon` szerepnek viszont
SELECT/INSERT/UPDATE/DELETE/**TRUNCATE** joga volt rájuk. Az anon kulcs
szándékosan publikus — a projekt URL-jével bárki olvashatta és **törölhette**
volna ezeket a sorokat.

A hiba **néma** volt: a `db migrate` lefutott, a rendszer működött, a tesztek
zöldek voltak. A 006-os migráció minden *akkor létező* táblára bekapcsolta az
RLS-t, a 007/010/012 követte a mintát — a 015/018/019 nem, és semmi nem
emlékeztetett rá.

Ezt most **három teszt** őrzi ([tests/test_rls.py](tests/test_rls.py)): minden
public táblán van-e RLS; nincs-e olyan policy, ami az `anon`nak adna jogot
(egy `using (true)` visszanyitná a lyukat, és a Supabase riasztása **nem
szólna**, mert az csak a bekapcsolt RLS-t nézi); és hogy a **migrációs
forrásban** minden `create table` mellett ott van-e az `enable row level
security` — ez utóbbi egy friss klónon, üres adatbázison is fog.

**A leiratkozás linken keresztül megy, és a link nem ír a küldő fájljaiba.**
A `contacts.unsub_token` a címhez tartozik (nem a kampányhoz), tehát egy régi
levélben lévő link egy év múlva is működik. A weboldal két `security definer`
függvényt hívhat (`unsub_lookup` / `unsub_confirm`), semmi mást — **a táblákon
RLS van, nulla policy-vel**, mert a Supabase `anon` szerep alapból mindenre
kapna jogot, az anon kulcs pedig szándékosan publikus. A scrapert ez nem
érinti: `postgres` szerepkörrel csatlakozik, ami a táblák tulajdonosa.
A leiratkozás érvényesítése az exportnál történik (a lead kimarad a
`leads.csv`-ből, az `outreach` sora `stopped` lesz) — **a `do-not-contact.csv`
marad a `guards.py` tulajdona.**

**A sablon-írás köre fel van bontva: előnézet jóváhagyás nélkül.**
A `contract.APPROVED_CAMPAIGNS` a kikerülhetetlen kapu a küldéshez, de emiatt
egy vázlat szövegét nem lehetett valódi adattal megnézni: az előnézethez
jóváhagyás kellett, a jóváhagyáshoz kész szöveg. Aki emiatt jóváhagy egy
vázlatot, annál **másnap 7:30-kor a lánc `export` lépése csendben sorba
állítja** a vázlat szöveggel készülő leveleket. Az `export.preview_sorok()` +
`./leadgen.sh preview --campaign X` ezt bontja fel úgy, hogy a kaput nem
gyengíti: külön fájlba ír (`cache/preview-leads.csv`), a `leads.csv`-hez nem
nyúl, nem állít `queued` státuszt és nem hív validációt. A `preview.py`
`--leads` kapcsolója olvassa. Két tesztsor őrzi, hogy ez így is maradjon.

**A Reoon-validáció csak JÓVÁHAGYOTT kampány címeire fut.** Az
`export.collect()` a `SQL_NEW`-val minden `ready` céget behoz, kampánytól
függetlenül — a sablon-kapu csak lentebb, a ciklusban szűr. A validáció
viszont feljebb fut, tehát e nélkül olyan leadek címeit fizetnénk ki, amiknek
nem is mehet levél. Mérve (2026-09-14): három vázlat kampány 411 készleadje,
ebből 292 validálatlan cím — egyetlen export ennyi kreditet költött volna
olyan cégekre, akiket a kapu úgyis kihagy. A kihagyás a riportban továbbra is
látszik (`skipped_campaign`), csak nem kerül pénzbe.

**Az e-beszámoló portált NEM kérdezzük le géppel — ez jogi, nem technikai
korlát.** A 0.3 előteszt (2026-08-26) három dolgot talált: Altcha
proof-of-work captchát a kereső előtt; a Felhasználási Feltételekben a
rendeltetésszerű használat definícióját (*„a Cégtörvényben meghatározott
**hitelezővédelmi célból**"* — egy értékesítési céllista nem az); és azt, hogy
a *„különféle technikai megoldások igénybevételével"* történő megkerülés
**rendőrségi feljelentéssel** jár. A [leadgen/financials.py](leadgen/financials.py)
ezért worklist + `--import` + `--set` úton dolgozik, és **tesztsor tiltja,
hogy bárki HTTP-klienst hozzon be a modulba**. A hivatalos tömeges út létezik:
„Csoportos beszámoló kérő lap" → `e-beszamolo@mkifk.hu` (TEENDOK.md 4.5).

**Az `economic_value` rangsorol, nem szűr, és a `signal_score` bónusz
idempotens.** A terv eredeti *„csak MEDIUM+ megy outreachbe"* mondatát a
2026-08-25-i megőrző leadmodell felülírja: a `LOW` címke, nem elutasítás. A
bónusz (`+15` magas árbevétel, `+25` dobozos webshop + magas árbevétel) azért
külön `financial_bonus` oszlopban tárolódik, mert a `signal_score` kumulatív —
`signal_score + 15` alakban írva minden újrafuttatás újra hozzáadná, és a
rangsor csendben elromlana. Minden újraszámolás `régi le, új fel`.
**Az árbevétel FORINTBAN van**: a beszámoló űrlapja „adatok E Ft-ban" formában
mutat, ezért az importer minden 1 M Ft alatti értékre hangosan szól.

**A 8.3-ban a `tech.platform` mező 100%-ban tévedett.** Mérve a 49 letöltött
oldalon (2026-08-26): 12 találat, **0 valódi saját webshop** — partner-logók,
egy `partners/shoprenter.png` képfájl, egy `szakertok.shoprenter.hu` link,
szolgáltatás-szövegek, egy téma-CSS `.woocommerce` szelektora és egy
**kikommentelt** stylesheet. A [leadgen/webshop.py](leadgen/webshop.py) ezért
három feltételt köt össze: a marker a betöltött **eszköz URL-jének hostjában**
(SaaS platform) vagy a **konkrét plugin-útvonalban** (saját üzemeltetésű) van +
van **bolt-gépezet** (kosár/termék link) + **parszolunk, nem regexelünk** (a
kikommentelt elem így fel sem merül — ezt ne írd vissza regexre). Mérve: 0
hamis pozitív a 49 oldalon, 3/3 valódi webshop felismerve. **A Magento és a
PrestaShop szándékosan nincs a „dobozos" halmazban** — azok nyílt, bővíthető
rendszerek, ott a „kinőtted" állítás nem igaz.

**A kampány és a personalization mondat együtt alkot egy levelet.** Élesben
látszott: a cég megkapta a `webshop_growth` kampányt, de a `personalization`
mezőben egy korábbi, **ügynökségi** szögből született mondat maradt — a levél
webshopról szólt volna, a nyitómondata viszont másról. Kampányváltáskor
mindkettőt frissítsd. A 8.3 emellett **nem írja felül a meglévő kampányt** (a
domain lock miatt, és mert egy ember által átnézett kampányt nem cserélhet le
csendben); a szög ilyenkor `opportunity_angles` sorként akkor is elmentődik.
**Az árbevétel soha nem kerülhet a levélbe** — tesztsor őrzi, hogy a 8.3
mondata ne tartalmazzon számjegyet.

**⚠️ A CÉLCSOPORT-SZŰRÉS AZ INGESTBEN VAN, NEM AZ ENGINE `exclude_hard`-jában.**
Ez a legkönnyebben elrontható pont az `ops_pain` körül: az
`OPS_PAIN.qualifier` **soha nem fut le**. A `pipeline.run_qualify` csak az
`agency_partner` és az `ops_lookalike` útján hívódik, az `ops_pain` cégeiről
pedig a `score.py` dönt (AI + grounding), kulcsszó-szűrés nélkül. Aki a
szigorítást az `_OPS_PAIN_EXCLUDE` listába írja, az **csendben semmit nem ér
el**. A kapu ezért ott áll, ahol a pénz elmegy: `engines.nem_celcsoport()` +
`profession._ceghez_kapcsol`, még a domain-feloldás (~$0,005/cég), az
enrichment és az AI-hívás előtt. Tesztsor őrzi a kapu helyét is.

**Kiket nem keresünk meg (felhasználói döntés, 2026-09-16).** Szó szerint:
*„nem akarok ilyen nagyvállalatoknak és állami cégeknek írni, inkább csak
casualabb vállalkozásoknak"*, és *„az ilyen dolgok amelyek külső eszközöket is
igényelnek nem az én ligám"*. Ebből **két kemény** kategória lett
(`ALLAMI_KOZINTEZMENY`, `KULSO_ESZKOZT_IGENYEL`) és **egy puha**
(`NAGYVALLALAT_JELEK` → csak `nagy_ceg_gyanu` címke, mert méret-adatunk nincs,
és a döntés másik fele az volt, hogy *„nem kell teljesen kisvállalkozásra
szűkíteni"*).

A határ a külső eszköznél **nem a cég mérete, hanem a projekt természete**:
ahol a megoldáshoz nyomkövető, riasztó, RFID vagy PLC is kell, ott a szoftver
csak a feladat egy része. Mérve a kiküldött listán (2026-09-15): a lookalike
29 megkeresett cégéből 9 buszos vagy fuvarozó volt, az ops_pain 26 cégéből 8
szállítmányozó és 3 állami (köztük a **BME**).

**A célzás fő kapcsolója a keresőkifejezés, nem a szűrő.** Az
`_OPS_PAIN_SEARCHES` a diszpécser-világból jött („diszpécser",
„munkairányító", „logisztikai koordinátor"), és pontosan azt hozta, amit a
felhasználó nem akar. 2026-09-16 óta irodai, adminisztratív munkakörökre
keres („irodai adminisztrátor", „recepciós", „számlázási ügyintéző"), amiket
egy **kis** cég hirdet meg — ott a fájdalom időpont, árajánlat és
ügyfélkövetés, vagyis amit egy egyszerű webes rendszer kivált. A már
kifizetett kifejezésekért nem jár vissza semmi: a törölt kifejezés egyszerűen
nem fut többé.

**Az `ops_pain` és az `ops_lookalike` 2026-09-14 óta ki van kapcsolva —
felhasználói döntés, nem technikai ok.** Szó szerint: *„túl nagy cégek vannak
az ops_ kampányokban és nem szeretnék ilyen corporate bs-be belekerülni."* Az
álláshirdetést fizető cég szerkezetileg nagyobb, mint a `web_audit`
célcsoportja (helyi kisvállalkozás), a lookalike pedig ugyanabból a
fájdalomból keres, tehát ugyanabba a méretsávba talál. A kód, a sablonok, a
`lookalike_seeds` magok és a 327 begyűjtött lead **épen maradnak** (`hold`
állapot, nem törlés), a visszakapcsolás egyetlen sor.

**A leállítás három külön kapcsoló, és mindhárom kell.** Ez a legkönnyebben
elrontható pont: (1) `enabled=False` — nem gyűjt többé, és a napi lánc sem
költ rá; (2) a `ready` leadek `hold`-ba — különben az export továbbra is
kiadná őket, mert az a `status`-t nézi, nem az engine-t; (3) az
`APPROVED_CAMPAIGNS` — ez zárja a küldést, és **szándékosan utoljára**, mert
a kivétele a már futó sorozatok follow-upjait is elvágja. A ki nem küldött
`queued` sorok `stopped`-ra zárása külön döntés volt: azok új szálat
nyitottak volna egy épp elhagyott kampányban.

**A `web_audit` engine HÁROM kampány közé oszt, és ezért nem a közös
`qualify` minősíti.** A [leadgen/webaudit.py](leadgen/webaudit.py) a már
letöltött HTML-ből eldönti, hogy a céget SEO-hiánnyal (`seo_gap`), elavult
oldallal (`web_modern`) vagy hiányzó üzleti funkciókkal (`web_funkciok`)
érdemes megkeresni — **a szög kiválasztása maga a minősítés**, a kettő nem
választható szét. A `pipeline.run_qualify` viszont egyetlen kampányra szűr
(`where c.campaign = engine.campaign`) és `ready`-t ír: lefutva minden céget
a **placeholder** kampánnyal (`web_audit`) és üres nyitómondattal tenne
`ready`-be, némán. Ezért van az `EngineDef.sajat_minosites` mező, ami
beszédes hibával megállítja. A placeholder kampánynak szándékosan **nincs
sablonja** — így látszik a riportban, hány cég vár még besorolásra.

**A szög-sorrend RÖGZÍTETT (modern → seo → funkciok), nem pontverseny.**
A három kategória pontjai nem összehasonlíthatók (más a mércéjük). Egy
2009-es oldalnál a SEO-tanács értelmetlen, mert nincs mire építeni; a
hiány-állítás (`funkciok`) pedig a leggyengébb, ezért az utolsó. A nem
nyertes szögek `opportunity_angles` sorként és az `audit_signals` jsonb-ben
is megmaradnak — egy `webaudit --all` futás bármikor átsorolhat.

**Aki BÁRMELYIK keresésünkre az első találati oldalon van, arra nem megy
SEO-levél.** A `_LEKERDEZES` a LEGJOBB (legkisebb) helyezést hozza, nem a
legrosszabbat. Fordítva egy cégről, aki a 3. helyen áll a fő kifejezésére,
azt állítanánk, hogy nem látszik a keresőben — ezt ő látja a legjobban, hogy
nem igaz. Egy ellenőrizhetően hamis nyitómondat rosszabb, mint a generikus levél.

**A hiány-állításnak három kapuja van, és a levélben SOHA nem „nincs", hanem
„nem találtam".** Az űrlap lehet JS-ből betöltve vagy egy be nem járt
aloldalon, ezért (1) legalább két letöltött oldal kell hozzá, (2) a letöltött
szövegnek értelmes hosszúságúnak kell lennie — különben egy cookie-fal vagy
egy WAF-oldal van a cache-ben, és **minden** hiányozni látszik —, és (3) a
megfogalmazás arról szól, amit láttunk. Ha a címzettnek mégis van űrlapja, a
„nem találtam" akkor is igaz mondat marad. Tesztsor őrzi mindhármat.

**A hiányzó üzleti funkció csak abban a szakmában nyit szöget, ahol
értelme van.** Az `engines.IPARAG_FUNKCIOK` tábla mondja meg, melyik szakmában
melyik funkció hiánya számít (ügyvédi iroda: ajánlatkérő; költöztetés:
árkalkulátor; kölcsönző: időpontfoglalás), és a sorrend a prioritás — a levél
azt nevezi meg, ami a listában előbb áll és hiányzik. Mérve (2026-09-14, a
300 szög nélküli cégen): iparág-tudatos kapuval **143 cég vált
megszólíthatóvá**, 67 pedig helyesen maradt a polcon, mert nála minden
releváns funkció megvan. Különbségtétel nélkül mind a 226 kapott volna levelet
— köztük egy ügyvédi iroda a hiányzó árkalkulátorról, ami nevetséges
nyitómondat. Ismeretlen szakmánál marad a szigorú alapeset: csak a teljesen
hiányzó űrlap nyit szöget.

**Az iparágat és a várost a keresőkifejezésből vezetjük le.** A SERP-forrás
egyiket sem adja, ezért 2026-09-14-ig mind a 986 `web_audit` cégnél `NULL`
volt a `companies.industry` és `city` — pedig az adat végig ott állt a
kifejezésben, amit mi magunk állítottunk össze (`"<szakma> <város>"`).
Az `engines.iparag_a_kifejezesbol()` a leghosszabb illeszkedő szakmanevet
veszi, hogy a *„redőny és árnyékoló"* ne akadjon el egy rövidebb néven.

**⚠️ A kampányok sablonkészlete KÜLÖNBÖZŐ HOSSZÚ lehet.** A három új kampány
két sablonból áll (felhasználói döntés, 2026-09-14: *„az új kampányokban csak
1 followup legyen"*), a régiek háromból — ott a már kiküldött harmadik levelek
nyoma értelmezhető kell maradjon. A küldésre ez nem hat: a `LADDER` 09-10 óta
kétfokú, tehát harmadik levél egyik kampányból sem megy ki. Ami eltörhet tőle,
az a `preview.py`: az `cold, fu1, fu2 = templates.for_campaign(...)` alakban
bontott ki, ami két elemű kampányon `ValueError` — vagyis pont a felhasználó
ellenőrző eszköze állt volna meg. A `_render()` most a kampány tényleges
hosszából dolgozik, és tesztsor őrzi.

**A régi HTML-elem önmagában gyenge jel — és a rá épített mondat
lebecsülés volt.** A `legacy_markup` egyetlen feltételből állt: szerepel-e a
`<font>`, `<center>`, `<marquee>`, `<frameset>` vagy `<blink>` az oldalon. A
levél ebből azt állította, hogy *„a kódja még a 2000-es évek elejének
megoldásait használja"*. Mérve (2026-09-15, a 67 ilyen kész leaden):
**58-nak volt működő mobil nézete**, nyolcnál pedig **egyetlen darab `<font>`**
volt az egész bizonyíték. Vagyis a címzettek többsége egy rendben lévő, sokszor
szép oldalról kapott volna egy azonnal ellenőrizhető lekicsinylést — pont az,
amit a sablon 4. szabálya tilt („ne minősítsd az oldalt"). Felhasználói jelzés
indította el a mérést, nem hibajelenség: a rendszer végig zölden futott.

Azóta két szint van: a `<marquee>`/`<frameset>`/`<blink>` önmagában is elég
(`elavult_elem`, ezek sosem maradnak bent véletlenül), a `<font>`/`<center>`
viszont csak támogató jel, tehát **sosem lesz belőle nyitómondat**. A 67 leadből
4 maradt súlyos esetként, 12 másik erős jelen, 45 pedig jobban illeszkedő
kampányba került (19 `seo_gap`, 26 `web_funkciok`), és mindössze 6 esett a
polcra. Tesztsor őrzi mindkét irányt, és azt is, hogy értékítéletet hordozó szó
ne kerülhessen egyik mondatba sem.

**⚠️ A `webaudit --all` a `ready` leadeket is átsorolja.** A `ready` állapotú
céghez még semmi nem ment ki (az export az, ami `queued`-be viszi), tehát az
újrasorolásuk nem szakít félbe semmit — a `queued`/`sent`/`replied` viszont
szándékosan érintetlen marad. Ez 2026-09-15-ig fordítva volt, és emiatt egy
detektor-javítás **nem érte el azokat a leadeket, amikért készült**: a
`legacy_markup` szigorítása 283 céget nézett át a 837 helyett, és pont az a 67
maradt ki, amelyik miatt az egész változtatás indult. Néma hiba: a parancs
lefut, zölden, csak nem azon, amire szántad.

**⚠️ A selectolax `node.css()` MAGÁT A CSOMÓPONTOT IS visszaadja.** A
táblázatos elrendezés felismerése emiatt `len(t.css("table")) > 1` — egy
`t.css_first("table")` **minden** táblázatra igazat adna, tehát minden
árlistás oldalról kimenne egy „táblázatos elrendezéssel készült" állítás.
Néma hiba: a kód helyesnek látszik, és a tesztsor fogta meg.

**A SEO-levél FELMÉRÉST ajánl, nem SEO-szolgáltatást — ez üzleti korlát.**
A `SZOLGALTATASOK.md` kimondja: keresőoptimalizálás *„az általam készített
weboldalakhoz"*, és további SEO-módosítás csak előzetes technikai felmérés
után vállalható (kivétel a Soro/AutoSEO blogrendszer, ami idegen
technológiához is megy). Az `OPCIONALIS.md` C3 emiatt **el is vetette** az
SEO-szöget 2026-09-08-án. A 2026-09-11-i felhasználói kérés nem ezt a
korlátot törölte: a találati helyezés a levélben **bizonyíték**, az ajánlat
pedig a felmérés és a felújítás. A `templates.py` fölött ez az 5. szabályként
szerepel, hogy egy későbbi átírás se csússzon el.

**Az audit AI nélkül dönt, és ez mérési döntés.** Minden jel mérhető tény a
letöltött HTML-ből (viewport meta, `<form>`, `meta[name=generator]`) vagy a
keresésből (helyezés). Egy AI-besorolás ugyanezt adná, csak fizetve és
néha máshogy ugyanarra a bemenetre. Ami **nem** fedhető le szabállyal — pl.
hogy egy ügyvédi irodánál melyik hiányzó funkció fáj igazán —, az a
[docs/TERV-SEO-KAMPANY.md](docs/TERV-SEO-KAMPANY.md)-ben van, a további
megszólítási okokkal együtt. **Mérve (2026-09-11, 60 letöltött oldalon): az
1. találati oldalon álló cégek 65%-ára ma nincs szögünk** — ezek `scored`
állapotban, `audit_no_angle` címkével a polcon várnak, és egy új szög
megépülésekor egy `--all` futás ingyen visszahozza őket.

**Az ütemezett futás három dolgot tör el, ami kézi futtatásnál nem
látszik.** (12. szakasz) (1) **A `store._append` lock nélkül nem biztonságos**:
a 12. szakasz óta két folyamat ír a `data/` alá (a launchd lánca és a kézzel
indított küldő), és egy félig kiírt `sent.csv` sor csendben rossz napi keretet
vagy rossz szekvencia-fokot okoz — ezért `flock` van minden íráson **és**
olvasáson. (2) **A Python fájlba irányítva blokkosan pufferel**: élesben mérve
50 másodperc futás után a launchd naplója még teljesen üres volt, tehát egy
beragadt láncnál pont az nem látszana, hol akadt el. A plist ezért
`PYTHONUNBUFFERED=1`-et ad az egész folyamatfának. (3) **A launchd nagyon szűk
környezettel indít** — a `PATH`-ban nincs benne a Homebrew, ahol a venv
Pythonja van. Mindhárom hibát csak éles launchd-futás mutatta meg, kézi
futtatás soha.

**A `caffeinate -i` NEM tartja ébren a gépet — töltőn sem —, és emiatt
kilenc napig három különböző hibaüzenetet kergettünk.** (2026-09-09 óta a
plist `-s -i`-t ad: a `-s` a `PreventSystemSleep` assertiont hozza létre,
amit a `-i` nem — élesben mérve `caffeinate -i` → `PreventSystemSleep 0`,
`caffeinate -s -i` → `1`. A `-s` csak hálózatról működik, de a felhasználó
töltőn hagyja a gépet.)

**Az ébresztés TÍPUSA nem volt a probléma, és ez a leggyakoribb tévút itt.**
A `pmset repeat wake` 07:25-ös ébresztése már 2026-09-09-én is *teljes*
`Wake` volt, nem DarkWake — 75 másodperc múlva mégis visszaaludt a gép, mert
semmi nem tartotta ébren a lánc 07:30-as indulásáig. Egy „ébressze fel
jobban" típusú javítás ezért önmagában nem old meg semmit; az assertion tart,
nem az ébresztés. A `pmset -g log`
mutatta meg (2026-09-08): a lánc 07:30:10-kor egy DarkWake ablakban indult,
a Mac 07:31-kor visszaaludt, 07:48:08-kor ébredt — és így tovább, 09:12-ig.
A napló szerint `Sleep Service Back to Sleep`, `cap time=180 secs`: a Power
Nap karbantartó ablaka **fix ideig tart, majd visszaküldi aludni a gépet**,
és ezt a `-i` (csak a *tétlenségi* alvás tiltása) nem előzi meg. Egy
ütemezett `pmset repeat wake` sem elég: az felébreszti, de nem tartja ébren.

Amit ez elrejtett: a `server closed the connection unexpectedly`, a
`consuming input failed` és a `the connection is lost` **ugyanaz az egy ok** —
alváskor minden nyitott TCP-kapcsolat meghal. **Ez NEM Supabase-timeout**:
az éles szerveren `idle_session_timeout = 0` és
`idle_in_transaction_session_timeout = 0`, tehát a Postgres soha nem zárja le
a tétlen kapcsolatot. Nincs mit átállítani a Supabase adminban — ezért van a
`db.py`-ban újrapróbálás. Egy jövőbeli „állítsuk át a timeoutot" ötlet
ugyanezen a falon fog megállni.

**A visszajátszás határa a `commit`.** A `db.tranzakcio()` egy elveszett
kapcsolatnál elölről futtatja a műveletet — ez azért biztonságos, mert a
megszakadt tranzakció sosem commitolt, a szerver eldobta. Ha viszont maga a
`commit` száll el, **nem tudjuk, végrehajtotta-e a szerver**, ezért azt soha
nem próbáljuk újra: egy újrajátszás duplán írna be ugyanazt a céget vagy
`source_runs` sort. Tesztsor őrzi mindkét irányt.

**A riasztás akkor ér valamit, ha ritka.** A feltételek napokig fennállnak
(„3 napja nincs `ready` lead"), tehát fékezés nélkül ugyanaz a mondat menne ki
minden reggel — három nap múlva a felhasználó szűrőt tenne rá, és onnantól a
*valódi* riasztást sem látná. Ezért van az `alerts` tábla `last_notified`
oszlopa és a 24 órás cooldown. A dedup kulcsa a riasztás **tárgyát** is
tartalmazza (`unanswered_interested:<email>`), különben a második érdeklődő
elnyomva maradna, amíg az elsőt meg nem válaszolod.

**A riasztási email best-effort, a fájl az igazságforrás.** Egy SMTP-kimaradás
pontosan az a helyzet, amikor a riasztás a legfontosabb — és pont akkor nem
működik az email út. Ezért az `alerts._emailben()` **soha nem dob kivételt**,
hanem a hibaszöveget adja vissza, ami maga is bekerül a naplóba. A sorrend
kötött: fájl → DB → email.

**A ramp csak akkor értékelt, ha valaki elindította — és emiatt három tiszta
nap elveszett.** Mérve 2026-09-10-én: a felhasználó 09-07/08/09-én küldött
(23, 30, 30 levél, nulla bounce), a napi keret mégis 15 volt és a
`clean_days` 0, mert az esti `deliverability.py` 09-05 óta nem futott. **Néma
hiba:** a levelek kimentek, a riport helyes volt, csak a keret nem nőtt.
Azóta a `limits.ramp_bepotlas()` végigértékeli a kihagyott napokat a
`sent.csv` / `bounces.csv` / `rejects.csv` alapján, és a napi lánc `ramp`
lépése futtatja. **Csak LEZÁRT napot értékel (tegnapig)** — a mai nap még
változhat (a küldési ablak 17:00-ig tart, a bounce-ok később érkeznek). A
lépés a `guards` UTÁN van, mert az frissíti a bounce-adatot.

**Egy „tiszta nap" nem azt jelenti, hogy kiküldted a maximumot.** Bármelyik
nap tiszta, amikor `sent > 0` és a bounce/reject nem lépte át a küszöböt. Ezt
gyakran félreértik.

**A `templates.LADDER` 2026-09-10 óta tényleg vezérel.** Addig deklaratív
volt (ezt a CLAUDE.md korábban is jelezte), és a `build_plan` bedrótozva
ismerte a fokokat — aki a LADDER-t rövidítette, azt hitte, kevesebb levél
megy ki, közben semmi nem változott. A `sender._kovetkezo_fok()` most a
LADDER-ből olvassa a sorrendet és a napokat; a sablon pozíció szerint
párosul. Ezért maradhat a `CAMPAIGNS`-ben három sablon akkor is, ha a létra
kettő — **a 3. levél szövege szándékosan bent maradt**, hogy a
visszakapcsolás egy sor legyen, és a már kiküldött harmadik levelek nyoma
értelmezhető maradjon.

**A felületen látszó napszám a konstansból jön, nem a címke szövegéből.**
Éles hiba (2026-09-10): a cooldown 90-ről 365 napra változott, de a felület
tovább írta a *„90 nap cooldown"*-t, mert a szám bele volt drótozva a
`report._REPLY_LABEL` szövegébe. **Ugyanaz a hibaosztály, mint a frontendbe
drótozott üzleti lista, csak egy szinttel beljebb:** a Python „egy igazság"
ugyan, de két helyen állt. Nem dob hibát, és a felület magabiztosan mutatja a
régi számot — a felhasználó vette észre a badge-en. Tesztsor őrzi, hogy a
címke a `classify._COOLDOWN_NAPOK`-ból számoljon.

**A `not_now` cooldown 365 nap, de SZÁNDÉKOSAN cooldown maradt, nem
suppression** (felhasználói döntés, 2026-09-10). Az `auto_reply` marad 14 nap:
az nem elutasítás, hanem időzítési pech.

**A válasz gyakran MÁS CÍMRŐL érkezik, mint amire írtunk.** Mérve: hét
`not_now` válaszból **négy** így esett ki (`info@ceg.hu`-ra írtunk,
`nev@ceg.hu` válaszolt), és azok a cégek **cooldown nélkül maradtak** — vagyis
a döntés rájuk nem érvényesült. A `classify._kovetkezmeny` ezért domain
szerint is keres, ha az e-mail nem talál. A `blocklist.is_platform` gátja itt
load-bearing: nélküle egy `gmail.com`-ról jött válasz minden gmailes céget
eltalálna.

**A `deliverability.py` fixen nullát adott át a rampnak.** Emiatt a
`REJECT_RATE_ALERT` küszöb **soha nem sült el**, és a ramp csak a
visszapattanásokból tanult — nem látta, ha a Google *elutasítja* a küldést. A
`sender.py` már számolta a sikertelen küldéseket, csak nem mentette gépi
olvasásra alkalmas formában; most `rejects.csv`. A két arány **nevezője
szándékosan különbözik**: a bounce a kiküldött (`sent`), a reject a
megkísérelt (`sent + rejects`) levelekre vetül — utóbbi nélkül 20 kísérletből
20 elutasítás esetén a nevező nulla lenne, és pont a legsúlyosabb eset adna
0%-ot.

**A napi lánc egy hibás lépés után tovább megy — a `feedback` kivételével.**
Egy elszállt `ingest` (Apify-kimaradás) nem eshet ki egy egész napot: a többi
lépésnek van mit feldolgoznia tegnapról. A `feedback` viszont `kotelezo=True`,
és utána a lánc megáll: visszajelzés nélkül exportálni annyi, mint újra
levelet küldeni annak, aki tegnap nemet mondott. Tesztsor őrzi a sorrendet is.

**A Profession jogi cégnevet ad, a Maps márkanevet.** Mérve a 100 cégen: a
Profession-leadek 75%-ánál (30/40) szerepel a jogi forma a névben, a
Maps-leadeknél 22%-ánál (13/60) — a cégjegyzék viszont jogi néven keres.
A DB-ben jelenleg **0 cégnek van adószáma**, ezért a pénzügyi import
párosítása `company_id → adószám → domain` sorrendben megy; **cégnév szerint
szándékosan soha**, mert egy téves névegyezés rossz céghez írna árbevételt.

**A SERP actor is cserélhető — és ez nem elméleti óvatosság volt.** Éles eset
(2026-09-11): a `scraperlink` actor **ingyenes kerete (100 keresés) elfogyott**,
és onnantól minden hívás hibaüzenetet adott vissza — **`SUCCEEDED` futásként**.
A lookalike keresés egy csapásra leállt, és a `resolve-domains` is ugyanezt az
actort használja.

⚠️ **A hiba „nulla találatnak" látszott**, tehát a keresés sikeresen
lekönyvelődött (`source_runs`) — 20 keresőkifejezés veszett volna el
véglegesen —, és közben minden üres futásért fizettünk. A `_hibat_dob()`
ezért **actoronként** ellenőrzi a választ, és tesztsor megy végig a
`SERP_ACTOROK` tábla minden elemén: egy új actor felvételekor könnyű
elfelejteni a hiba-ágat.

**A mért két actor:** az Apify **saját** `apify/google-search-scraper`
(~$4,50/1000, nincs kapu, lassabb) és a harmadik feles `scraperlink`
(~$0,50/1000, négyszer gyorsabb, de 100 keresés után zár). A 2026-09-05-i
mérés szerint **ugyanazt a domaint találták meg**. A mi volumenünkön a
különbség elhanyagolható: napi ~15 keresésnél a drágább is ~$2/hó, egy
fizetős Apify-csomag $49/hó.

**Az actorok kötegelve hívhatók: soronként egy keresés.** Külön futásokban
minden keresés újra megfizeti az indítási időt (mérve: 6-18 mp) — 88 keresés
így ~25 perc lenne, kötegelve 28 másodperc. ⚠️ A **könyvelés viszont
lekérdezés-szintű marad**: a `szetoszt` a válasz `search_term` / `searchQuery.term`
mezője alapján bontja vissza, és minden keresés saját `source_runs` sort kap —
e nélkül egy megszakadt köteg után nem lehetne tudni, mely keresések futottak
le. A köteg `apify_runs` sorának `term`-je **NULL**: ha egy konkrét keresés
neve állna ott, a dedup azt az egyet kizárná (mérve: 88 helyett 87 maradt).

**A Google Maps actor cserélhető, és az ára nagyságrendekkel különbözik.**
A [leadgen/sources/maps.py](leadgen/sources/maps.py) `ACTOROK` táblázata írja
le, melyik actor milyen bemenetet kér és milyen mezőneveken válaszol; a
választás a `.env` `MAPS_ACTOR` sorából jön — **ugyanaz a minta, mint az
`LLM_BULK_MODEL`-nél, és a hívó kód nem változik**. Bake-off 2026-09-06,
nyolc actor ugyanazzal a lekérdezéssel: a `compass/crawler-google-places`
$0,006/hely, a `kaix/google-maps-places-scraper` $0,00008/hely — **75-szörös
különbség lényegében ugyanazért az adatért** (21 pécsi ügynökségből a compass
20-at, a kaix 17-et hozott, és a kaix talált egy olyat is, amit a compass
nem). A compass **szándékosan bent maradt**: 36 ezer havi felhasználója van a
kaix 205-ével szemben.

Három dolog, ami ebből nem látszik egyetlen fájlból:

- **A `compass` külön díjat kér minden szűrőért** (+$0,001/találat), és a
  `skipClosedPlaces` is szűrőnek számít. Mérve ugyanazon a lekérdezésen: 20
  hely szűrőkkel $0,1202, szűrők nélkül $0,0802 — a szűrő nélküli halmazban
  mindössze 2 volt weboldal nélkül, 0 pedig zárva. Az `only_with_website`
  ezért **költség-kapcsoló, nem adatminőségi szabály**, és a `kaix`-nál nincs
  is hatása (ott a weboldal nélküli cég `status='error'` + `domain_missing`
  címkével kerül a polcra, nem vész el).
- **A `_mar_lefutott` szándékosan nem szűr az éppen aktív actorra.** Ha
  szűrne, egy actorváltás után minden korábbi lekérdezés újra lefutna, és újra
  kifizetnénk ugyanazokat a cégeket — pont az ellen a hiba ellen készült a
  `source_runs` tábla. Szándékos újrajárásra a `--force` van. Tesztsor őrzi.
- **A `sources` dedup-kulcsa actoronként más lehet** (a compass a Maps
  `url`-jét adja, a kaixnak nincs `url` mezője, tehát `maps:<placeId>` lesz
  belőle), ezért ugyanaz a hely két nyers rekordot kaphat. A `stats['uj_ceg']`
  emiatt **nem a nyers rekord újdonságából** számol, hanem az
  `_upsert_company` visszatérési értékéből — különben az actorváltás utáni
  első futás minden ismert céget „újként" jelentene.

A `kaix` mezőleképezésének egyetlen csapdája: az iparág a
`googleMapsTypeLabel`, **nem** a `primaryTypeDisplayName` — utóbbi a mérésben
többnyire „Szolgáltatások" volt, vagyis nulla információ. A `MapsSearch`
`radius_km` mezője csak a sugár szerint kereső actoroknál számít; a kaix
alapértelmezett 50 km-e a pécsi keresést Kaposvárig és Horvátországig
elvitte (20 találatból 13 volt pécsi), 10 km-rel 19/20 lett.

**A domain lock adatbázis-szinten él:** részleges UNIQUE index az
`outreach (company_id) WHERE status IN ('queued','sent')` feltétellel. A küldő ezt
nem tudja kifejezni (`build_plan` email szerint kulcsol), ezért itt kell kikényszeríteni.

## A webes felület (`webui/`) — 13. szakasz óta létezik

Harmadik réteg a scraper és a küldő mellett, de **nem harmadik igazságforrás**:
csak megjelenít és gombot nyom, dönteni nem dönt. A teljes végrehajtási terv
(fázisonként, ellenőrzéssel): [WEBUI-TERV.md](WEBUI-TERV.md). A felhasználói
nézet: [HOGYAN-HASZNALD.md](HOGYAN-HASZNALD.md) „17. folyamat — A felület".

| | |
|---|---|
| Indítás | `./leadgen.sh ui` — a `leadgen` venv-jéből fut, **nem** a `python3` 3.9.6-on |
| Backend | `webui/api/` — FastAPI, csak `127.0.0.1`-en, `leadgen` függvényeket importál |
| Frontend | `webui/app/` — Next.js + shadcn/ui + Bklit UI (chartok), TypeScript |
| Kontraktus | `GET /api/meta` — innen tudja a felület, mi a jóváhagyott kampány, mi a suppression-ok, mi a státusz-sorrend |

**A napi lánc élő folyamatábrája (`/lanc`) a `schedule.lepesek()`-ből épül,
nem a naplóból.** Ez a különbség load-bearing: ha a végpont a naplóból
olvasná ki a lépésneveket, egy **új lánc-lépés csak azután jelenne meg**, hogy
egyszer már lefutott — addig hiányozna az ábráról, és senki nem tudná, miért.
A napló csak az *állapotot* adja hozzá. Ami a naplóban szerepel, de a mai
listában már nincs (átnevezett lépés), a lista végére kerül, hogy egy régi
futás se tűnjön el. Tesztsor őrzi mindkét irányt.

**A „fut-e a lánc" kérdést `pgrep` dönti el, nem a napló frissessége.** Egy
lassú lépés (`resolve-domains`, `score`) percekig nem ír semmit — egy időalapú
heurisztika ilyenkor „megszakadt"-nak jelentene egy tökéletesen élő láncot, és
a felhasználó feleslegesen indítaná újra.

**A legfontosabb szabály: az üzleti logika soha nem másolódik TypeScriptbe.**
Egy `tests/test_webui_contract.py` teszt (`test_a_frontend_nem_drotoz_be_uzleti_listat`)
ezt automatikusan ellenőrzi is — string-literálként keresi a frontend
forrásaiban a `report.STATUS_ORDER`, `contract.APPROVED_CAMPAIGNS` és hasonló
Python-listák elemeit, és elbukik, ha bármelyik előfordul. Ha egy jövőbeli
fázis egy Python-oldali listát akar a frontenden megjeleníteni, a helyes út
egy új mező a `/api/meta` válaszban, nem egy bedrótozott TS-tömb.

**A küldő (`cold-email-starter/`) moduljait a webui is csak subprocess-en át
hívja** — ugyanaz az ok, mint a `leadgen/report.py`-nál (`_sender_state()`):
másik interpreteren futnak. A `webui/api/routers/send.py` és a `jobs.py` ezt
a mintát követi.

**Minden riport-jellegű Python-függvénynek van egy `*_adat()` ikertestvére**
(pl. `report.funnel_adat()` a `report.funnel()` mellett): az `*_adat()`
dict-et ad vissza, amit a CLI kiíró függvénye ÉS a webui router is hív. Ha
egy új API-végpont közvetlenül `db.query()`-t írna a router fájlba a meglévő
`leadgen`-függvény megkerülésével, két igazság lenne ugyanarra a számra — ez
az, amit a fázis-promptok „ne írj új lekérdezést, ha van már függvény"
szabálya elkerül.

**A titkok maszkolása Pythonban dől el, nem a routerben.** A `.env` értékeit
a `leadgen.config.settings_adat()` maszkolja (`webui/api/routers/settings.py`
csak hívja) — egy `tests/test_webui_contract.py` teszt (`test_egyetlen_valasz_sem_tartalmaz_titkot`)
minden GET-végpontot végigmegy, és a MA beállított titkok egyikét sem szabad
megtalálnia egyetlen válaszban sem.

## 📌 Dokumentáció-karbantartás — kötelező, nem opcionális

**Ha egy szakasz új folyamatot vagy új parancsot ad a rendszerhez, a
[HOGYAN-HASZNALD.md](HOGYAN-HASZNALD.md) frissítése a szakasz része** — nem
külön feladat, és nem a felhasználó kérésére történik. A felhasználó
kifejezetten ezt kérte (2026-08-22): az útmutató maradjon együtt a kóddal.

Amit frissíteni kell:

| Ha ez történt | Ezt kell frissíteni |
|---|---|
| új folyamat (pl. ütemezés, új leadforrás) | új számozott szakasz a folyamatok közt |
| új CLI parancs | a megfelelő folyamatba + [PARANCSOK.md](PARANCSOK.md) |
| **egy hiányzó funkció elkészült** | ki a „Mi nincs még kész" táblából |
| új gyakori hibaüzenet | a „Ha valami baj van" táblába |
| új emberi feladat keletkezett | [TEENDOK.md](TEENDOK.md) |
| felmerült, de elhalasztott ötlet | [OPCIONALIS.md](OPCIONALIS.md) |

**A stílus kötelező része a tartalomnak:** rövid mondatok, szakzsargon csak
magyarázattal, laikus olvasónak. Ne told bele a tervezési indoklásokat — azok
az INTEGRATION-PLAN.md-be valók.

## Invariánsok — ezeket ne törd el

1. **Dry-run az alapértelmezés.** Csak `--live` küld. Ezt a védelmet ne fordítsd meg;
   ha éles-szerű kimenet kell teszthez, a `--dry` print-jéből dolgozz.
2. **Guards hiba = nem küldünk semmit.** `mailer.fetch_recent` hiba esetén *kivételt dob*,
   sosem ad vissza üres listát; a `sender.py` ilyenkor exit 1-gyel megáll. "Nem tudom"
   soha nem lehet egyenlő azzal, hogy "senki nem válaszolt".
3. **A DNC-lista szent.** Aki rajta van, annak semmilyen körülmények között nem megy levél.
4. **Titok sosem kerül kódba** — minden a `.env`-ből. A `data/*.csv` valódi felhasználói
   adat: ne commitold, ne másold ki, ne küldd el sehova. A repó gyökerében **van**
   `.gitignore` (a `.env`-et, a `/cache/`-t, a `/data/`-t és a seed-CSV-ket zárja), a
   küldő saját fájljait pedig a `cold-email-starter/.gitignore` védi. Ha a scraper
   máshova ír titkot vagy nyers felhasználói adatot (pl. e-mail címeket), ahhoz **új
   `.gitignore`-bejegyzés kell** — ezért megy a `preview-leads.csv` is a `cache/` alá. A
   `.claude/settings.json` `deny` blokkja tiltja a `Read(.env)` és
   `Read(**/*credentials*)` hívásokat — ez nem hiba, hanem szándékos.
5. **Nincs követőpixel, nincs nyitás-követés, nincs HTML levél.** Plain text only.
6. **`templates.py` a felhasználóé.** A szöveget csak kifejezett kérésre írd át. A benne
   drótozott szabályok (fájdalom először; nincs hamis "utoljára írok" ígéret; nincs nyers
   `[Nev]` placeholder — `_greeting()` üres névnél semleges megszólítást ad) valós
   incidensekből származnak.
7. **Stdlib-only a küldő modulokban** (`config`, `store`, `mailer`, `guards`, `limits`,
   `verify`, `templates`, `sender`, `deliverability`). A scraper hozhat saját függőséget
   (`requests`, `beautifulsoup4`, `playwright`), de ne szivárogtasd be a küldő oldalra —
   ha mégis muszáj, dokumentáld a döntést a kódban.

## Konvenciók

- **A dokumentáció és a kód-kommentek magyarul vannak.** A `.py` fájlokban a magyar szöveg
  **ékezet nélkül** (ASCII-transzliterálva) szerepel, a `.md` fájlokban ékezettel. Kövesd ezt.
- Azonosítók, CSV-fejlécek, log-kulcsok angolul.
- Email-normalizálás mindenhol `.strip().lower()` — a dedup erre épül.
- A modulok lapos, egy szintű importokkal hivatkoznak egymásra (`import store`), nincs
  csomag-struktúra; a scripteket a `cold-email-starter/` könyvtárból kell futtatni.

## A két rendszer határa, és ami még nyitott

**A határ egyetlen fájl:** `cold-email-starter/data/leads.csv`. Minden más a küldőben az
ő saját állapota.

**Két külön állapotgép, ne mosd össze őket:**

- a terv `status` lifecycle-je (`new → enriched → scored → ready → sent`) a **lead**
  életciklusa, és a scraper adatbázisáé;
- a küldő szekvencia-foka (`cold` / `follow_up_1` / `follow_up_2` / `done`) az **üzenet**
  állapota, és a `sent.csv`-ből származtatott.

**Ezek a kérdések 2026-08-19-én eldőltek** — a válaszok és az indoklásuk az
[INTEGRATION-PLAN.md](INTEGRATION-PLAN.md) 2. részében (A–F pont) vannak. Röviden:

- **Két tároló, koncernenként egy birtokos.** Supabase = ki a jelölt; CSV = mi ment ki.
- **Írási jogok:** a scraper a DB-t és a `leads.csv`-t írja; a küldő a `sent.csv`-t,
  DNC-t, bounce-okat. Egyik sem nyúl a másikéhoz.
- **Az export teljesen újraírja a `leads.csv`-t** (atomikusan), és tartalmazza a
  folyamatban lévő leadeket is — különben elmaradnának a follow-upjaik.
- **A feedback-import kötelező az export előtt**; ha hibára fut, az export exit 1-gyel
  megáll. Ez a küldő „guards hiba = nem küldünk" invariánsának a párja.
- **Validáció:** ingyenes szűrő enrichmentkor, Reoon az export kapujában, 90 napos cache.
- **Válasz-osztályozás a scraperben**, de előbb a `guards.py`-nak meg kell őriznie a
  válaszok szövegét (`replies.csv`) — ma eldobja őket.

Amiről a küldő oldaláról már most tudni kell: a `leads.csv`-n belül **nincs** dedup (a
`build_plan` csendben az utolsó sort veszi ismétlődő email esetén), és **nincs** upsert a
`store.py`-ban — csak append és teljes újraolvasás. Jogalap: B2B jogos érdek
(GDPR 6(1)(f)) — publikus, üzleti kontextusú forrásokból gyűjts.
