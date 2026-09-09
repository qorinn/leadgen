"""A webes felulet kontraktusa: az uzleti logika Pythonban marad.

MIERT KELL EZ A TESZT (WEBUI-TERV.md, Invariansok #1):

A frontend a `GET /api/meta`-bol tudja meg, mi engedelyezett -- nem magatol.
Ha valaki egyszer beir egy `const STATUSES = ["new", "ready", ...]` sort egy
komponensbe, az ELESBEN NEM DOB HIBAT: a felulet tovabbra is renderel, csak
csendben MAST mutat, mint amit a rendszer csinal. Pontosan a nema hiba
esete, amiert ebben a repoban egyaltalan van teszt (CLAUDE.md).

Konkret peldak, amiket ez a teszt elkap:
  - egy uj status a 014-es migracioban -> a Python latja, a bedrotozott
    TS-lista nem, es a ceg "ismeretlen allapot"-kent tunik el a szurobol;
  - egy kampany felkerul az APPROVED_CAMPAIGNS-ba -> a felulet tovabbra is
    "VAZLAT"-kent mutatja, es a felhasznalo nem exportal;
  - egy suppression-ok bovites -> a felulet nem kinalja fel, tehat egy
    valodi tiltas nem rogzitheto.

A masik fele: minden endpointnak legyen `response_model`-je. Enelkul az
OpenAPI sema URES objektum, a generalt `api-types.ts` hasznalhatatlan, es a
frontend KENYTELEN kezi tipust irni -- amit ugyanez az invarians tilt.

F11 (lezaras) harom tovabbi ellenorzest tesz ide, a WEBUI-TERV.md sajat
listaja szerint: a `/api/meta` a kampanyok AKTUALIS jovahagyasi allapotat
tukrozi (nem egy regi masolatot), egyetlen GET-valasz sem tartalmaz titkot,
es a `/api/send/live` ervenytelen tokennel elutasit. A negyedik F11-pont (a
job-katalogusban nincs `--live`) mar F6/F7-ben megvan (test_webui_jobs.py,
test_webui_send.py) -- azt itt nem ismeteljuk.
"""
import ast
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from leadgen import config, engines, report
from leadgen.contract import APPROVED_CAMPAIGNS
from webui.api.main import app

REPO = Path(__file__).resolve().parent.parent
APP_DIR = REPO / "webui" / "app"
API_DIR = REPO / "webui" / "api"

# A generalt tipusfajl KIVETEL: azt az OpenAPI sema hozza letre, tehat a
# benne szereplo nevek eppen hogy a Pythonbol szarmaznak, nem masolatok.
_GENERALT = {"api-types.ts"}

# A `shadcn add` altal telepitett komponens-konyvtarak KIVETELEK: ezeket nem
# mi irjuk, es egy legkozelebbi `shadcn add` ujra felulirja oket -- tehat egy
# talalat itt nem uzleti-szabaly-atszivargas, hanem veletlen szo-utkozes a
# vendor sajat (uzlettol fuggetlen) szohasznalataval. Peldaul a Bklit
# bar-chart sajat animacios allapotgepe a "ready" es "hold" szavakat hasznalja
# chart-fazisokra -- ez nem a companies.status-t masolja, csak veletlenul
# ugyanaz a ket angol szo (WEBUI-TERV.md F2, 2026-08-30-i dontes).
_VENDOR_KONYVTARAK = {"ui", "charts"}

# Csak az idezojeles/sablon string-literalok TARTALMAT vizsgaljuk, nem a
# teljes fajlszoveget -- a teszt sajat docstringje is ezt a mintat irja le
# ("const STATUSES = [...]"): egy azonosito neve (pl. a `ReviewActions`
# komponens vagy a `review-actions.tsx` fajlnev egy import-utvonalban) vagy
# egy komment sosem "masolt lista", csak egy futaskor ertekelt string ertek
# lehet az. Ez egyben azt is jelenti, hogy a `.field` property-access
# kivetel (regi kommentekben lasd lejjebb) mar nem is kellene kulon -- egy
# `daily.review` bare kod sosem esik bele egy string-literalba --, de
# vedelmi tobbszorozeskent bent hagyjuk (WEBUI-TERV.md F5, 2026-08-30-i
# dontes).
_STRING_LITERAL = re.compile(
    r'"(?:[^"\\\n]|\\.)*"' r"|'(?:[^'\\\n]|\\.)*'" r"|`(?:[^`\\]|\\.)*`",
    re.DOTALL,
)
# Import-utvonalak es sajat API-route-ok (pl. "./review-actions",
# "@/lib/api", "/api/review/suppressed") NEM uzleti ertekek, akkor sem, ha
# egy statusz-szoval egyeznek meg reszben (pl. a "suppressed" szo egy
# route-utvonalban) -- ezek kod-szintu hivatkozasok, nem adat.
_UTVONAL_MINTA = re.compile(r'^["\'`](\.{1,2}/|@/|/api/)')


def _string_literal_tartalom(szoveg: str) -> str:
    darabok = []
    for talalat in _STRING_LITERAL.finditer(szoveg):
        egesz = talalat.group()
        if _UTVONAL_MINTA.match(egesz):
            continue
        darabok.append(egesz)
    return "\n".join(darabok)


def _frontend_forrasok() -> list[Path]:
    """A sajat (nem generalt, nem fuggoseg) frontend-forrasok."""
    if not APP_DIR.exists():
        return []
    talalat = []
    for alkonyvtar in ("app", "components", "lib"):
        gyoker = APP_DIR / alkonyvtar
        if not gyoker.exists():
            continue
        for path in gyoker.rglob("*"):
            if path.suffix not in (".ts", ".tsx") or path.name in _GENERALT:
                continue
            if "node_modules" in path.parts:
                continue
            relativ = path.relative_to(gyoker).parts
            if alkonyvtar == "components" and relativ and relativ[0] in _VENDOR_KONYVTARAK:
                continue
            talalat.append(path)
    return talalat


def _tiltott_szavak() -> set[str]:
    """Az uzleti listak ertekei -- ezek egyike sem allhat a frontend kodjaban.

    A forras mindig a Python: ha oda uj ertek kerul, ez a halmaz magatol no,
    tehat a teszt a JOVOBELI bovitesekre is vedelmet ad.
    """
    szavak = set(report.STATUS_ORDER)
    szavak |= set(report._REPLY_ORDER)
    szavak |= set(APPROVED_CAMPAIGNS)
    szavak |= set(engines.ALL_ENGINES)
    szavak |= {e.campaign for e in engines.ALL_ENGINES.values()}
    # A suppression-okok a DB CHECK constraintjebol jonnek (db.suppression_reasons()),
    # de a teszt nem nyithat DB-kapcsolatot -- ezek a ma ervenyes ertekek.
    szavak |= {"unsubscribe", "negative_reply", "manual_block",
               "competitor", "existing_client", "hard_bounce"}
    # A tul altalanos szavak kihagyva: ezek angol koznevkent is elofordulnak
    # egy komponensben (pl. egy `error` valtozo), tehat hamis riasztast adnanak.
    return {s for s in szavak if s not in ("new", "error", "done", "other")}


def test_a_frontend_nem_drotoz_be_uzleti_listat():
    forrasok = _frontend_forrasok()
    assert forrasok, "nem talalhato frontend forrasfajl -- elmozdult a webui/app?"

    tiltott = _tiltott_szavak()
    talalatok = []
    for path in forrasok:
        szoveg = _string_literal_tartalom(path.read_text(encoding="utf-8"))
        for szo in tiltott:
            # Szo hataron keresunk, hogy a `readyState` ne legyen `ready`.
            #
            # (?<!\.)  -- egy `.field` property-access (pl. `daily.review`)
            # NEM talalat: ez egy MAR TIPUSOS API-valaszon (DailyResponse stb.)
            # olvas mezot, amit a `npm run types` general a Pythonbol -- ha a
            # mezo eltunik/atnevezodik, a `tsc` hibat ad, nem csendes
            # elteres (WEBUI-TERV.md F3, 2026-08-30-i dontes).
            #
            # (?<!status=) -- egy `?status=<kulcs>` navigacios link (pl.
            # "/cegek?status=review") sem talalat: ez EGY ISMERT mezonevre
            # (a DailyResponse sajat `review`/`ready`/... mezojere) mutato
            # fix kereszthivatkozas, nem egy masolt lista -- analog azzal,
            # ahogy a Python `report.ACTIONABLE` dict is "review" ->
            # "./leadgen.sh review" parost tarol (WEBUI-TERV.md F3,
            # 2026-08-30-i dontes).
            if re.search(rf"(?<!\.)(?<!status=)\b{re.escape(szo)}\b", szoveg):
                talalatok.append(f"{path.relative_to(REPO)}: {szo!r}")

    assert not talalatok, (
        "Uzleti ertek van bedrotozva a frontendbe. Ezeket a `GET /api/meta`-bol\n"
        "kell kiolvasni, nem TypeScriptben leirni (WEBUI-TERV.md Invariansok #1):\n  "
        + "\n  ".join(sorted(talalatok))
    )


def test_minden_endpointnak_van_response_modelje():
    """Enelkul a generalt TS-tipus ures, es a frontend kezi tipust kenyszerul irni.

    KIVETEL: ha a fuggveny visszateresi tipusa NEM `dict` (pl. `PlainTextResponse`
    egy CSV-letoltesnel, WEBUI-TERV.md F5 `/api/financials/worklist`) -- egy
    fajl-letoltes nem JSON, nincs is mit tipizalni a Pydantic oldalon, es a
    frontend ilyenkor amugy sem parsol valaszt, csak az URL-t hasznalja
    (lasd `api.financialsWorklistUrl`).
    """
    router_dir = API_DIR / "routers"
    assert router_dir.exists(), "nincs webui/api/routers konyvtar"

    hianyzik = []
    for path in sorted(router_dir.glob("*.py")):
        fa = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(fa):
            if not isinstance(node, ast.FunctionDef):
                continue
            visszateres_dict = (
                node.returns is None
                or (isinstance(node.returns, ast.Name) and node.returns.id == "dict")
                or isinstance(node.returns, ast.Subscript)
            )
            for dek in node.decorator_list:
                if not isinstance(dek, ast.Call):
                    continue
                # @router.get("/api/...") alaku dekoratorok
                if not (isinstance(dek.func, ast.Attribute) and dek.func.attr == "get"):
                    continue
                if not visszateres_dict:
                    continue
                if not any(kw.arg == "response_model" for kw in dek.keywords):
                    utvonal = dek.args[0].value if dek.args else "?"
                    hianyzik.append(f"{path.name}: {utvonal}")

    assert not hianyzik, (
        "Ezeknek az endpointoknak nincs `response_model`-juk, tehat az OpenAPI\n"
        "semajuk ures, es a `npm run types` hasznalhatatlan tipust general:\n  "
        + "\n  ".join(hianyzik)
    )


def test_a_frontend_csak_localhostra_mutat():
    """WEBUI-TERV.md Invariansok #5: nincs 0.0.0.0, nincs kitett port.

    Ez a SAJAT szerverunk (API_BASE, fetch-hivasok) cimeire vonatkozik -- nem
    arra, hogy a felulet kifele mutasson linket (pl. a scrapelt ceg sajat
    weboldalara, "domain (kattinthato)", WEBUI-TERV.md F4). Egy sablon-string
    (pl. `` `https://${domain}` ``), aminek a cime futaskor, adatbazisbol
    szarmazo ertekbol epul fel, SOHA nem lehet egy bedrotozott szerver-cim --
    a `${` jelenlete a talalatban ezt jelzi, ezert az ilyeneket kihagyjuk.
    """
    for path in _frontend_forrasok():
        szoveg = path.read_text(encoding="utf-8")
        assert "0.0.0.0" not in szoveg, f"{path.relative_to(REPO)}: 0.0.0.0"
        for url in re.findall(r"https?://[^\"'\s`]+", szoveg):
            if "${" in url:
                continue
            assert re.match(r"https?://(127\.0\.0\.1|localhost)(:\d+)?", url), (
                f"{path.relative_to(REPO)}: nem-localhost cim: {url}"
            )


# ─── F11: lezaras -- a terv sajat harom ellenorzese ────────────────────────


def test_meta_kampanyok_az_approved_campaigns_aktualis_allapotat_tukrozi():
    """WEBUI-TERV.md F11: "a /api/meta tartalmazza a contract.APPROVED_CAMPAIGNS
    AKTUALIS tartalmat (ne legyen bedrotozott masolat)".

    A router fuggvenyet KOZVETLENUL hivjuk (nem csak a HTTP-valaszt nezzuk),
    hogy a hiba akkor is kiderujon, ha valaki egy statikus listat masolna a
    meta.py-ba a `sorted(campaign_keys)` helyett."""
    from webui.api.routers.meta import meta

    valasz = meta()
    jovahagyott = {k["kulcs"] for k in valasz["kampanyok"] if k["jovahagyott"]}
    assert jovahagyott == set(APPROVED_CAMPAIGNS)


def test_send_live_ervenytelen_tokennel_409et_ad(monkeypatch):
    """WEBUI-TERV.md F11: "a /api/send/live ervenytelen tokennel elutasit".

    A `send.terv()` a kuldot kerdezi meg egy subprocess-en -- ezt
    monkeypatch-eljuk, hogy a teszt eredmenye ne fuggjon attol, be van-e
    allitva ezen a gepen eppen a cold-email-starter/.env (a token-kaput
    magat, tervvaltozas-erzekenyseget stb. a test_webui_send.py meri)."""
    from leadgen import send
    from webui.api.routers import send as send_router

    hamis_terv = send.Terv(
        ok=True,
        levelek=[send.Level(cimzett="a@pelda.hu", ceg="pelda.hu", fok="cold",
                             targy="targy", torzs="torzs")],
    )
    monkeypatch.setattr(send_router.send, "terv", lambda: hamis_terv)

    valasz = TestClient(app).post("/api/send/live", json={"token": "nincs-ilyen-token"})
    assert valasz.status_code == 409


# A generatoros GET vegpontok (path-parameterrel) kezelese a titok-sepro
# teszthez -- (utvonal-sablon -> konkret (utvonal, query) parok). Ha egy uj
# parameteres GET vegpont kerul be, es nincs itt bejegyzese, a teszt HANGOSAN
# elbukik (lasd lent), nem csendben kihagyja.
_NEM_JSON_UTVONALAK = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
_NINCS_TESZTADAT_UTVONALAK = {"/api/jobs/{job_id}", "/api/jobs/{job_id}/stream"}


def _titkos_ertekek() -> list[str]:
    """A MA beallitott titkok valodi erteke -- csak a nem-ureseket adjuk
    vissza, kulonben egy ures string "egyezne" mindenhol."""
    ertekek = [
        config.DATABASE_URL, config.OPENAI_API_KEY, config.ANTHROPIC_API_KEY,
        config.GEMINI_API_KEY, config.REOON_API_KEY, config.APIFY_TOKEN,
    ]
    ertekek += [fiok["password"] for fiok in config.sender_smtp_accounts()]
    return [e for e in ertekek if e]


def test_egyetlen_valasz_sem_tartalmaz_titkot():
    """WEBUI-TERV.md F11: "egyetlen API-valasz sem tartalmaz titkot (kulcs,
    jelszo, DATABASE_URL)".

    A vegpont-listat magabol az `app`-bol olvassuk (nem egy itt karbantartott
    masolatbol) -- egy uj GET vegpont automatikusan bekerul az ellenorzesbe.
    """
    titkok = _titkos_ertekek()
    if not titkok:
        pytest.skip("nincs beallitott titok ezen a gepen -- nincs mit ellenorizni")

    client = TestClient(app)

    cegek = client.get("/api/companies", params={"per_page": 1}).json()
    elso_ceg_id = cegek["items"][0]["id"] if cegek["items"] else None
    meta_valasz = client.get("/api/meta").json()
    csv_nevek = meta_valasz["kuldo_csv_nevek"]
    elso_kampany = meta_valasz["kampanyok"][0]["kulcs"] if meta_valasz["kampanyok"] else None

    helyettesitesek: dict[str, list[tuple[str, dict]]] = {
        "/api/report/sender-csv/{nev}": [(f"/api/report/sender-csv/{n}", {}) for n in csv_nevek],
        "/api/logs/{nev}": [(f"/api/logs/{n}", {}) for n in ("sender", "alerts", "daily")],
        "/api/companies/{company_id}": (
            [(f"/api/companies/{elso_ceg_id}", {})] if elso_ceg_id else []
        ),
    }

    ellenorzendo: list[tuple[str, dict]] = []
    for route in app.routes:
        methods = getattr(route, "methods", None)
        path = getattr(route, "path", None)
        if not methods or "GET" not in methods:
            continue
        if path in _NEM_JSON_UTVONALAK or path in _NINCS_TESZTADAT_UTVONALAK:
            continue
        if "{" in path:
            csere = helyettesitesek.get(path)
            assert csere is not None, (
                f"uj parameteres GET vegpont ({path}) nincs kezelve a titok-sepro "
                "tesztben -- vedd fel a `helyettesitesek` tablaba"
            )
            ellenorzendo.extend(csere)
        else:
            ellenorzendo.append((path, {}))

    if elso_kampany:
        ellenorzendo.append(("/api/report/campaign", {"name": elso_kampany}))

    for path, params in ellenorzendo:
        valasz = client.get(path, params=params)
        szoveg = valasz.text
        for titok in titkok:
            assert titok not in szoveg, f"{path}: titkos ertek szivargott a valaszba"


# ─── A napi lanc elo folyamatabraja (2026-09-09) ───────────────────────────


class TestLancAllapot:
    """A `/api/schedule/lanc` a folyamatabra egyetlen adatforrasa."""

    def test_a_lepeslista_a_lepesek_fuggvenybol_jon(self):
        """⚠️ EZ A TESZT AZT ORZI, HOGY AZ UJ LEPESEK MAGUKTOL MEGJELENNEK.

        A felhasznalo kifejezett kerese: "a kesobbi uj elemek is
        automatikusan legyenek majd hozzaepitve". Ha a vegpont egy sajat
        listat epitene (pl. a naplobol olvasva a lepesneveket), egy uj
        lanc-lepes CSAK azutan latszana, hogy egyszer mar lefutott -- addig
        hianyozna a folyamatabrarol, es senki nem tudna, miert.
        """
        from leadgen import schedule

        adat = schedule.lanc_allapot_adat()
        kanonikus = [l.nev for l in schedule.lepesek()]
        latott = [l["nev"] for l in adat["lepesek"]]
        assert latott[:len(kanonikus)] == kanonikus, (
            "a folyamatabra lepeslistaja nem a schedule.lepesek()-bol jon -- "
            "egy uj lanc-lepes nem jelenne meg magatol")

    def test_minden_lepesnek_van_allapota(self):
        from leadgen import schedule

        ervenyes = {"ok", "hibas", "fut", "var", "kimaradt", "nem_futott",
                    "megszakadt"}
        for l in schedule.lanc_allapot_adat()["lepesek"]:
            assert l["allapot"] in ervenyes, f"ismeretlen allapot: {l}"

    def test_a_frontend_nem_drotozza_be_a_lepesneveket(self):
        """A lanc-lepesek nevei UZLETI lista -- a frontend nem tarthatja.

        Ugyanaz a szabaly, mint a statuszoknal es a kampanyoknal: ha egy
        lepesnev bekerulne a TS-be, egy atnevezes utan a felulet csendben
        rossz nevet mutatna.
        """
        from pathlib import Path

        from leadgen import schedule

        gyoker = Path(__file__).resolve().parent.parent / "webui" / "app"
        forrasok = [p for p in gyoker.rglob("*.ts*")
                    if "node_modules" not in p.parts and ".next" not in p.parts]
        szoveg = "\n".join(p.read_text(encoding="utf-8", errors="replace")
                           for p in forrasok)
        for lepes in schedule.lepesek():
            assert f'"{lepes.nev}"' not in szoveg, (
                f"a(z) {lepes.nev!r} lanc-lepes neve be van drotozva a "
                "frontendbe -- a /api/schedule/lanc adja")

    def test_a_futas_eszlelese_nem_idoalapu(self):
        """⚠️ Egy lassu lepes (`resolve-domains`, `score`) percekig nem ir a
        naploba. Egy "regen frissult a naplo -> megszakadt" heurisztika
        ilyenkor HALOTTNAK jelentene egy tokeletesen elo lancot, es a
        felhasznalo feleslegesen inditana ujra."""
        import inspect

        from leadgen import schedule

        forras = inspect.getsource(schedule._lanc_fut_e)
        assert "pgrep" in forras
        assert "mtime" not in forras and "st_mtime" not in forras
