# Terv: Google keresési találatok mint lead-forrás

**Állapot: TERVEZVE, NEM IMPLEMENTÁLVA** (2026-09-04). A felhasználó
kifejezetten kérte, hogy csak a terv készüljön el most — a kódolás egy
későbbi, külön döntés.

## 1. A felvetés és az indoklás

A felhasználó ötlete (2026-09-04): a Google Maps-alapú `agency_partner`
motor mellett a **Google keresési találati lista** is forrás lehetne — két
külön jelre építve, UGYANABBÓL a lekérdezésből:

1. **A 2. oldalon lévő találatok** (pozíció 11-20) — a cégnek van
   weboldala, akar rangsorolni egy lokális kulcsszóra, de nem sikerül. Ez
   önmagában jel: gyenge SEO-alap, valószínűleg technikai hiányosság is van
   mögötte.
2. **Az 1. oldalon lévő találatok** (pozíció 1-10) is érdekesek —
   párhuzamosan vizsgálhatók **elavultság** szempontjából (lásd 4. pont).

**Miért éri meg:** a felhasználó saját szavaival — *"ebből milliók vannak,
sőt külföldiekkel milliárdok"*. Ez egy volumen-kar, nem egy minőség-kar: a
Google Maps ügynökségi listája végesnek bizonyult (60-300 cég
Magyarországon), a keresési index gyakorlatilag korlátlan.

**Mikor éri meg bevezetni:** a felhasználó explicit döntése szerint **most
még nem** — a jelenlegi szűk keresztmetszet nem a lead-mennyiség (34 cég vár
döntésre, napi keret 15-30). Akkor kerül elő, ha a mennyiség ténylegesen
számítani kezd (lásd a 2026-09-04-i beszélgetés a napi 400-600 e-mailes
célról).

## 2. Mit NEM kell újraépíteni

Ez a forrás **kizárólag a felfedezési lépcsőt** adja hozzá. Minden más
változatlan:

- a weboldal letöltése és feldolgozása (`leadgen/enrich.py`
  `fetch_site()`) — ugyanaz fut, akár Maps-ről, akár Search-ről jött a
  domain;
- a cég-azonosítás és dedup (`leadgen/blocklist.py`
  `resolve_company_key()` — domain → adószám → cégnév+település →
  telefon) — egy már ismert cég nem duplikálódik, ha mindkét forrásból
  bejön;
- a raw-first mentési minta (`sources` tábla, `company_id` lehet NULL) —
  lásd `leadgen/sources/maps.py` mintáját;
- az `apify.run_actor()` (2026-09-03-i javítás után aszinkron, timeout- és
  kapcsolat-biztos) — ugyanaz hívható más actorral, más payload-dal.

Egyetlen új modul kell: `leadgen/sources/serp.py`, a `maps.py` mintájára.

## 3. A választott Apify actor

[`apify/google-search-scraper`](https://apify.com/apify/google-search-scraper)
— a hivatalos Apify-actor, ugyanaz a gyártó, mint a már használt
`compass/crawler-google-places`.

| Paraméter | Szerep |
|---|---|
| `queries` | keresőkifejezések listája |
| `countryCode` | Google-domain (pl. `hu`) |
| `languageCode` / `searchLanguage` | `hl`/`lr` — magyar nyelvű találatok |
| `maxPagesPerQuery` | hány 10-es találati oldalt hozzon (2 = pozíció 1-20) |
| `resultsPerPage` | találatok laponként (10-100) |

Az egyes találatok mezői: **Position** (rangsor-pozíció), Title, URL,
Display URL, Description. A `Position` mezőből **közvetlenül**
eldönthető, hogy 1. vagy 2. oldali találatról van-e szó — nincs szükség
külön logikára.

**Ár:** ~$1,80 / 1000 lekért oldal (~$0,0018/találat) — nagyságrendekkel
olcsóbb, mint a Maps actor ($0,005/találat), mert egyetlen keresés akár
10-20 találatot ad egy híváson belül.

*(A pontos árazást és mezőneveket a tényleges implementáció előtt egy kis
tesztfutással érdemes megerősíteni — az Apify actorok ára/inputja
időnként változik.)*

## 4. Az „elavult weboldal" jel — ez jórészt MÁR MEGVAN

Fontos felismerés: a **tech-ujjlenyomat már készül** minden enrichelt
cégnél, forrástól függetlenül (`leadgen/enrich.py` `_tech_fingerprint()`):
copyright-év, `viewport` megléte (mobilbarát-e), CMS/platform. A
`pipeline.run_enrich()` már ma is **+15 pontot ad**, ha a copyright-év
2023 vagy korábbi.

**Amit ehhez a forráshoz hozzá kell tenni:** nem egy új crawlelési
logikát, hanem egy **minősítő döntést** — mikor elég erős ez a jel ahhoz,
hogy önmagában `ready`-be vigyen egy céget, és mikor menjen csak
`review`-ba (gyenge jel, ember döntsön — ugyanaz a minta, mint a
versenytárs-kizárásnál).

## 5. Architektúra — lépésről lépésre

```
leadgen/sources/serp.py          # UJ modul, maps.py mintajara
  ├─ ACTOR = "apify/google-search-scraper"
  ├─ ingest(engine, keywords, max_results, ...)
  │    ├─ apify.run_actor(ACTOR, payload)     # ujrahasznositott, javitott hivo
  │    ├─ raw-first mentes: sources(source_type='serp', ...)
  │    ├─ pozicio szerinti cimke: company_labels 'serp_page1' / 'serp_page2'
  │    └─ _upsert_company(...)                 # resolve_company_key ujra
  │
leadgen/engines.py                # a kereso kifejezesek ADATKENT
  └─ EngineDef bovitese egy uj mezovel (pl. `serp_searches`), vagy
     kulon EngineDef-ek a maps_searches mintajara

leadgen/pipeline.py               # ujra hasznositott run_enrich()
  └─ VALTOZATLAN -- a serp-rol jott ceg is 'new' statusszal indul,
     ugyanugy megy at az enrichmenten

leadgen/qualify (uj vagy bovitett lepes)
  └─ dontes: a company_labels 'serp_page2' + gyenge tech-jel eleg-e
     `ready`-hez, vagy `review`-ba kell-e (ember dontsön)
```

## 6. Kulcsszó-stratégia — NYITOTT KÉRDÉS

A Maps-motor ügynökségeket keres (`marketing ügynökség`,
`webfejlesztés` stb.). Ez a forrás viszont **végfelhasználó cégeket**
keresne — ehhez iparág × település kombinációk kellenek, hasonlóan a
`MapsSearch` mintájához, de sokkal szélesebb listával (mert itt nem
ügynökségi konkurenciát nézünk, hanem bármilyen kisvállalkozást).

**Ez a felhasználó döntése, mielőtt implementáció indul:**
- Mely iparágakat célozzuk elsőként? (Ez nem ugyanaz a kérdés, mint a
  korábban elvetett „nincs weboldala" hideghívásos irány — itt van
  weboldal, és e-mailen szólítjuk meg, nem telefonon. A korábbi elvetés
  oka a hideghívás-verseny volt, nem maga az iparág-célzás.)
- Hány kulcsszó × település kombináció induljon egyszerre (költségfék,
  mint a Maps `--max-results`-nál)?

## 7. A sablon-szög — KRITIKUS, korábbi döntéshez kötve

A 2026-09-03-i beszélgetésben lefektetett elv: **az alkalmazás legyen az
elsődleges ajánlat, ne a weboldal/SEO.** Ez erre a forrásra különösen
vonatkozik, mert itt a *felismerés* jele pont SEO/weboldal-eredetű.

**A tervezett megoldás:** a megtalálás jele (rossz rangsorolás, elavult
oldal) csak a **nyitómondatban** jelenhet meg észrevételként ("Feltűnt,
hogy..."), a **CTA-nak** viszont a meglévő `agency_partner`/app-fókuszú
iránnyal kell összhangban lennie, nem önálló "SEO-javítást ajánlunk"
üzenetként. Ez azt jelenti, hogy **ez a forrás valószínűleg NEM önálló
kampányt kap**, hanem a meglévő kampány(ok) egyikéhez szolgáltat új
jelöltet és nyitómondat-alapanyagot — vagy egy vadonatúj, vázlat státuszú
kampányt, amit a felhasználónak a `templates.py`-ban kell megírnia és
jóváhagynia, ugyanúgy, ahogy az `ops_pain`-nél történt.

## 8. Volumen- és időbecslés

- **Apify-költség:** elhanyagolható a Maps-hez képest (~$0,0018/találat).
- **Crawl-idő:** lineárisan nő az új domainek számával, ugyanazzal az
  ütemmel, mint ma (mérve 2026-09-04: ~4,5 mp/sikeres cég, szekvenciálisan,
  ~25-30% hibaarány mellett is 400 crawl ≈ 30-40 perc). Ha a volumen
  jelentősen 1000+ fölé nő, érdemes a `pipeline.run_enrich()`-et
  párhuzamosítani (domainek között szabadon lehet, csak **egy domainen
  belül** kötelező az 1 mp-es szünet) — de ez külön, későbbi döntés.

## 9. Kockázatok / még eldöntendő

1. **Kulcsszó-lista** (7. pont) — a legnagyobb nyitott kérdés, felhasználói
   döntés kell hozzá.
2. **A `serp_page1`/`serp_page2` minősítés küszöbei** — mikor elég erős a
   jel automatikus `ready`-hez, mikor kell `review`.
3. **A sablon-szög** (7. pont) — vázlat kampány, jóváhagyás előtt nem megy
   ki levél (ugyanaz a védelem, mint az `ops_pain`-nél,
   `contract.APPROVED_CAMPAIGNS`).
4. **Az actor input-mezőinek és árának friss ellenőrzése** implementáció
   előtt — az Apify-piactér gyakran frissül.
5. **Dedup-teszt**: mielőtt élesítjük, egy kis mintán (pl. 20 találat)
   ellenőrizni kell, hogy a `resolve_company_key` tényleg nem duplikál,
   ha ugyanaz a cég a Maps-ről is, a Search-ről is bejön.

## 10. Javasolt implementációs sorrend, amikor eljön az ideje

1. `leadgen/sources/serp.py` — az actor hívása, raw-first mentés, dedup
   ellenőrzése kis mintán (`--dry`, mint a Maps-nél).
2. Kulcsszó-lista első köre (felhasználói döntés + `engines.py` bővítés).
3. Minősítő lépés a `serp_page1`/`serp_page2` címkékre.
4. Sablon-vázlat + jóváhagyási kapu, `preview.py`-val ellenőrizve.
5. Kis kerettel (`--max-results` alacsonyan) élesben tesztfutás, mielőtt a
   napi láncba kerülne.
