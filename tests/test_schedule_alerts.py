"""12. szakasz -- utemezes, riasztas, fajl-zarolas: a NEMA hibak elleni tesztek.

MIERT PONT EZEK A TESZTEK: a 12. szakasz minden hibaja nema. A rendszer
attol fut, hogy a cron elindul; ha kozben rosszul dontunk, semmi nem dob
kivetelt -- csak nem tortenik meg valami:

  - a lanc atugorja a `feedback`-et  -> ujra levelet kap, aki nemet mondott
  - a riasztas minden nap ujra kimegy -> megtanulod figyelmen kivul hagyni
  - a `--live` bekerul a lancba       -> a gep kuld a te nevedben
  - a fajl-zarolas kimarad            -> felig kiirt CSV-sor a sent.csv-ben

Ezek egyike sem latszik egy futas kimenetebol. Ezert van ide teszt.
"""
import ast
from pathlib import Path

from leadgen import alerts, schedule

REPO = Path(__file__).resolve().parent.parent
SENDER = REPO / "cold-email-starter"


def _kod(modul_vagy_ut) -> str:
    """A forras KOMMENT es DOCSTRING nelkul.

    Ugyanaz a minta, mint a test_financials.py-ban: az alabbi tesztek tiltott
    szavakat keresnek a kodban ("--live", "rejects=0"), es ezek a MAGYARAZO
    SZOVEGBEN is elofordulnak -- pont azert, mert a fejlec elmagyarazza, miert
    nem szabad oket hasznalni. Nyers szoveges keresessel tehat a sajat
    dokumentacionk buktatna el a tesztet.

    A `.py` ut is elfogadhato, mert a kuldo moduljai (cold-email-starter/)
    nem importalhatok innen: mas interpreteren futnak, lapos importokkal.
    """
    ut = Path(getattr(modul_vagy_ut, "__file__", modul_vagy_ut))
    fa = ast.parse(ut.read_text(encoding="utf-8"))
    for node in ast.walk(fa):
        if not isinstance(node, (ast.Module, ast.FunctionDef,
                                 ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        test = node.body[0] if node.body else None
        if (isinstance(test, ast.Expr) and isinstance(test.value, ast.Constant)
                and isinstance(test.value.value, str)):
            node.body.pop(0)
            if not node.body:
                node.body.append(ast.Pass())
    return ast.unparse(ast.fix_missing_locations(fa))


# ─── A napi lanc ───────────────────────────────────────────────────────────

def test_a_lanc_soha_nem_kuld_eles_levelet():
    """A `--live` NEM kerulhet be a napi lancba.

    EZ A LEGFONTOSABB TESZT AZ EGESZ SZAKASZBAN. A felhasznaloi dontes
    (2026-08-27) az, hogy a scraper-oldal fut utemezetten, a kikuldes viszont
    ember kezeben marad: a level a felhasznalo neveben megy ki, es
    visszafordithatatlan. Egy kesobbi "csak beteszem a lancba is" modositas
    ezt csendben megforditana -- a kovetkezmenyt pedig a cimzettek postafiokja
    mutatna meg eloszor, nem egy hibauzenet.
    """
    # A TENYLEGESEN VEGREHAJTOTT parancsokat nezzuk, nem a forras szoveget.
    # A `napi_lanc()` kiirja emlekeztetokent azt a ket parancsot, ami kezi
    # marad ("sender.py --live") -- az egy print, nem futtatas. Ha a forrasban
    # keresnenk a "--live" szot, pont ez a HASZNOS emlekezteto buktatna el a
    # tesztet, es a javitas az lenne, hogy toroljuk. Rossz oszton: a teszt
    # azt vedje, hogy a lanc mit CSINAL, ne azt, hogy mit ir ki.
    argv_szoveg = _lepes_argv_szoveg()
    assert "--live" not in argv_szoveg, "a napi lanc NEM indithat eles kuldest"
    assert "sender" not in argv_szoveg, \
        "a kuldo scriptje nem lehet a lanc lepesei kozott"
    assert "deliverability" not in argv_szoveg, \
        "a kezbesitesi orjarat a kuldesi ablak zarasa utan fut, nem a reggeli lancban"

    # ...es azt is, hogy a lanc egyaltalan a leadgen CLI-t hivja, ne shellt
    for lepes in schedule.lepesek():
        assert lepes.argv and not any("|" in a or ";" in a for a in lepes.argv), \
            f"a(z) {lepes.nev} lepes nem lehet shell-parancs"


def _lepes_argv_szoveg() -> str:
    """A lanc TENYLEGES parancsai (nem a magyarazo szovegek)."""
    return " ".join(" ".join(l.argv) for l in schedule.lepesek())


def test_a_feedback_kotelezo_es_megelozi_az_exportot():
    """A sorrend es a `kotelezo` jelzes egyutt vedi a rendszer invariansat.

    "A feedback-import kotelezo az export elott; ha hibara fut, az export
    exit 1-gyel megall." (CLAUDE.md) Ha a feedback nem `kotelezo`, a lanc
    egy elszallt feedback utan is exportalna -- vagyis ujra kikuldene annak,
    aki tegnap nemet mondott. Ez nem dobna hibat: a lanc "sikeresen" lefutna.
    """
    nevek = [l.nev for l in schedule.lepesek()]
    assert "feedback" in nevek and "export" in nevek
    assert nevek.index("feedback") < nevek.index("export"), \
        "a feedback-nek MEG KELL ELOZNIE az exportot"

    feedback = next(l for l in schedule.lepesek() if l.nev == "feedback")
    assert feedback.kotelezo, \
        "a feedback hibaja utan a lancnak MEG KELL ALLNIA (kotelezo=True)"


def test_a_guards_megelozi_a_feedbacket_es_nem_kotelezo():
    """A guards IRJA a ket vedelmi CSV-t, a feedback OLVASSA oket.

    Ha a guards a feedback UTAN futna, a feedback a tegnapi allapotot latna,
    es a ma reggel erkezett leiratkozas/bounce csak holnap vezetodne at --
    kozben a mai export mar kikuldte volna a kovetkezo levelet.

    NEM `kotelezo`: egy IMAP-kimaradas ne allitsa meg az egesz lancot. A
    valodi kapu a kuldesnel van (a `sender.py` elso lepese szinten a guards,
    es ott a hiba MAR megallitja a kuldest).
    """
    nevek = [l.nev for l in schedule.lepesek()]
    assert "guards" in nevek, "a guards legyen a napi lanc resze"
    assert nevek.index("guards") < nevek.index("feedback"), \
        "a guards-nak MEG KELL ELOZNIE a feedbacket (o irja, amit az olvas)"

    guards = next(l for l in schedule.lepesek() if l.nev == "guards")
    assert not guards.kotelezo


def test_az_ingest_nem_kotelezo():
    """Egy kulso szolgaltatas kimaradasa ne essen ki egy egesz napot.

    Az `ingest` az Apify-tol fugg. Ha ez `kotelezo` lenne, egy Apify-kimaradas
    az enrichmentet, a minositest ES az exportot is elvinne -- pedig azoknak
    van mibol dolgozniuk a tegnapi cegekbol.
    """
    ingest = next((l for l in schedule.lepesek() if l.nev == "ingest"), None)
    assert ingest is not None
    assert not ingest.kotelezo


def test_a_skip_ingest_kihagyja_a_fizetos_lepest():
    """A `--skip-ingest` a koltsegfek: legyen igaz, amit iger."""
    nevek = [l.nev for l in schedule.lepesek(skip_ingest=True)]
    assert "ingest" not in nevek
    # ...de a tobbi lepes megmarad, kulonben nem lenne ertelme
    assert "export" in nevek and "enrich" in nevek


# ─── A riasztasok ──────────────────────────────────────────────────────────

def test_a_riasztas_email_hibaja_nem_dob_kivetelt(monkeypatch):
    """Egy SMTP-kimaradas NEM nyelheti el a riasztast.

    Ez a modul legfontosabb hibakezelesi dontese: az emailkuldes pont akkor
    nem mukodik, amikor a legnagyobb szukseg lenne ra. Ha az `_emailben()`
    kivetelt dobna, a hivo oldal elszallna -- es a riasztas, ami mar a
    fajlban es a DB-ben van, ugy tunne el, mintha meg sem tortent volna.
    """
    def robban(*a, **kw):
        raise OSError("szimulalt SMTP-kimaradas")

    monkeypatch.setattr(alerts.config, "ALERT_EMAIL", "teszt@example.invalid")
    monkeypatch.setattr(alerts.config, "sender_smtp_accounts",
                        lambda: [{"user": "a@b.hu", "password": "x"}])
    monkeypatch.setattr(alerts.smtplib, "SMTP_SSL", robban)
    monkeypatch.setattr(alerts.smtplib, "SMTP", robban)

    r = alerts.Riasztas("k", "t", "uzenet", {})
    hiba = alerts._emailben([r])          # nem dobhat
    assert "szimulalt SMTP-kimaradas" in hiba, \
        "a hibat VISSZA kell adni, hogy naplozni lehessen"


def test_nincs_alert_email_eseten_sem_dob():
    """Beallitatlan ALERT_EMAIL mellett a riasztas naplozasa tovabb mukodik."""
    import unittest.mock as mock
    with mock.patch.object(alerts.config, "ALERT_EMAIL", ""):
        assert alerts._emailben([alerts.Riasztas("k", "t", "u", {})])


def test_a_visszafordithatatlan_cimkek_nem_riasztasi_tipusok():
    """A riasztas SOHA nem allit at ceg-allapotot.

    A riasztas megfigyeles, nem beavatkozas. Ha valaha suppressionbe tudna
    tenni egy ceget (pl. "nem valaszolt, zarjuk le"), az egy nema, automatikus
    es visszafordithatatlan dontes lenne -- pont az, amit a rendszer tobbi
    resze harom vedelmi reteggel kerul.
    """
    kod = _kod(alerts)
    for tiltott in ("insert into suppression", "update companies",
                    "delete from companies"):
        assert tiltott not in kod.lower(), \
            f"a riasztas-modul nem irhat cegallapotot ({tiltott})"


def test_a_cooldown_nem_nulla():
    """Fekezes nelkul ugyanaz a riasztas minden nap ujra kimenne.

    A `NOTIFY_COOLDOWN_ORA = 0` szintaktikailag helyes, es semmi nem jelezne
    -- csak harom nap mulva tennel szurot a sajat riasztasaidra.
    """
    assert alerts.NOTIFY_COOLDOWN_ORA >= 1


# ─── A kuldo oldal: fajl-zarolas es a reject-naplo ─────────────────────────

def _sender_modul(nev: str) -> str:
    """A kuldo egy moduljanak forrasa, KOMMENT NELKUL -- lasd `_kod()`."""
    return _kod(SENDER / f"{nev}.py")


def _sender_nyers(nev: str) -> str:
    """A nyers forras, kommentekkel egyutt (az ASCII-teszthez kell)."""
    return (SENDER / f"{nev}.py").read_text(encoding="utf-8")


def test_a_store_minden_irast_zarol():
    """A `_append` es a `_read` flock nelkul felig kiirt sort eredmenyezhet.

    A 12. szakasz ota ket folyamat ir a `data/` ala: a leadgen lanca
    (launchd) es a kuldo (kezi inditas). A `store._append` sima szoveges
    hozzafuzes -- lock nelkul ket egyideju iras egymasba csuszhat. A serult
    sor nem dob hibat: a sent.csv-bol szarmazik a napi volumen ES a
    szekvencia-fok, tehat csendben rossz levelet kuldene ki.
    """
    kod = _sender_modul("store")
    assert "import fcntl" in kod
    for fn in ("def _append", "def _read"):
        assert fn in kod
    # A zarolo segedfuggveny letezik es hasznaljak is
    assert "_locked(" in kod
    assert kod.count("_locked(") >= 3, \
        "az irasnak ES az olvasasnak is zarolnia kell"


def test_a_reject_naplo_letezik_es_a_ramp_hasznalja():
    """A ramp vak foltja (a terv 6. pontja).

    A `deliverability.py` korabban FIXEN nullat adott at az elutasitasoknak,
    ezert a REJECT_RATE_ALERT kuszob soha nem sult el. Ez nem latszott
    semmilyen kimeneten: a rendszer ugy nezett ki, mintha nulla elutasitas
    lenne -- pedig csak nem merte oket.
    """
    store_kod = _sender_modul("store")
    assert "def record_reject" in store_kod
    assert "def rejects_today_count" in store_kod

    sender_kod = _sender_modul("sender")
    assert "store.record_reject(" in sender_kod, \
        "a sender.py hibaagan naplozni kell az elutasitast"

    deliv_kod = _sender_modul("deliverability")
    assert "rejects=0" not in deliv_kod.replace(" ", ""), \
        "a hardcode-olt nulla visszakerult -- a ramp megint vak lenne"
    assert "rejects=rep[" in deliv_kod.replace(" ", "")


def test_a_ket_reject_rate_ugyanazt_a_nevezot_hasznalja():
    """A `limits.evaluate_ramp` es a `deliverability.daily_report` egy szamot
    szamol -- ha szetcsusznak, a riport mast mutat, mint amire a ramp lep.

    Mindketto a MEGKISERELT kuldessel oszt (`sent + rejects`), nem a
    sikeressel: 20 kiserletbol 20 elutasitas eseten a `sent` nulla lenne, es
    pont a legsulyosabb eset adna 0%-ot.
    """
    for nev in ("limits", "deliverability"):
        kod = _sender_modul(nev).replace(" ", "")
        assert "sent+rejects" in kod, \
            f"a {nev}.py nem a megkiserelt kuldessel oszt"


def test_a_store_ascii_marad():
    """A `.py` fajlokban a magyar szoveg ekezet nelkul all (CLAUDE.md).

    Ezt kezzel konnyu elrontani, es semmi nem jelzi -- a fajl attol meg fut.
    """
    for nev in ("store", "sender", "deliverability", "limits"):
        for i, sor in enumerate(_sender_nyers(nev).splitlines(), 1):
            gyanus = [c for c in sor if ord(c) > 127 and c not in "─➜"]
            assert not gyanus, f"{nev}.py:{i} nem-ASCII karakter: {gyanus}"


# ─── A launchd bejegyzes ───────────────────────────────────────────────────

def test_a_plist_nem_indul_el_telepiteskor():
    """`RunAtLoad=False`: a telepites ne inditson azonnal FIZETOS futast."""
    assert schedule._plist_dict()["RunAtLoad"] is False


def test_a_plist_path_ja_tartalmazza_a_homebrew_utat():
    """A launchd nagyon szuk kornyezettel indit.

    A venv Pythonja Homebrew-alapu, es a lanc a rendszer `python3`-jat is
    hivja (a kuldo allapotahoz). PATH nelkul a futas "command not found"-dal
    halna el -- es ez csak a logbol derulne ki, napokkal kesobb.
    """
    path = schedule._plist_dict()["EnvironmentVariables"]["PATH"]
    for kell in ("/opt/homebrew/bin", "/usr/bin"):
        assert kell in path


def test_a_lancot_caffeinate_inditja():
    """A gep ne aludjon el a lanc ALATT.

    ELES BUKAS (2026-09-06): akkumulatoron a `pmset` `sleep 1` beallitasa
    miatt a gep a lanc indulasa utan 1 masodperccel elaludt, es csak
    ~16 percenkent ebredt fel par masodpercre. A lanc igy 2,5 oran at
    darabokban futott, es minden alvas eldobta a nyitott halozati
    kapcsolatokat -- ez okozta az `ingest` nyolc napos bukasat, harom
    kulonbozo hibauzenettel (RemoteProtocolError, ReadTimeout, "server
    closed the connection unexpectedly").

    Egy FUTO folyamat magatol nem tartja ebren a gepet; ehhez macOS-en
    teljesitmeny-assertion kell, amit a `caffeinate` tart fenn.
    """
    argv = schedule._plist_dict()["ProgramArguments"]
    assert argv[0] == "/usr/bin/caffeinate", \
        "a lancot nem `caffeinate` inditja -- a gep elalszik futas kozben"
    assert "-i" in argv, \
        "a `-i` nelkul a tetlensegi alvas nincs tiltva"
    assert argv[-1] == "daily" and argv[-2].endswith("leadgen.sh")


def test_a_plist_naploz():
    """launchd-kimenet naplo nelkul elveszik -- egy nem futo lancnal ez az
    elso hely, ahova nezni kell."""
    p = schedule._plist_dict()
    assert p["StandardOutPath"] and p["StandardErrorPath"]


# ─── A reject-import (feedback) ────────────────────────────────────────────

def test_a_reject_szamlalo_nem_inkrementalodik():
    """A `send_reject_count` beallitodik, NEM novekszik.

    A `feedback` watermarkja nullazodhat (ha a CSV megrovidul), es olyankor
    ugyanazokat a sorokat megegyszer feldolgozzuk. `oszlop + 1` alakban irva
    a szamlalo felfele torzulna -- egy egeszseges cim ugy nezne ki, mint egy
    halott, es a rangsor csendben elromlana. Ugyanaz a hiba, amit a
    `financial_bonus` elkerul a 011-es migracioban.

    Elesben merve (2026-08-27): ugyanaz a 2 soros rejects.csv ketszer
    feldolgozva 2-t adott, nem 4-et.
    """
    from leadgen import feedback

    kod = _kod(feedback)
    # A tiltott minta: a szamlalo sajat magabol szamolva
    assert "send_reject_count = send_reject_count" not in kod, \
        "a reject-szamlalot BEALLITANI kell, nem inkrementalni"
    assert "send_reject_count + " not in kod


def test_a_reject_nem_tesz_suppressionbe():
    """Az SMTP-elutasitas a KULDO oldalarol szol, nem a cegrol.

    Suppressionbe tenni egy leadet azert, mert a mi szerverunk epp limitbe
    utkozott, csendben megsemmisitene a listat. A megorzo leadmodell
    (2026-08-25) szerint valodi tiltas csak leiratkozas, negativ valasz,
    hard bounce, meglevo ugyfel, kezi tiltas vagy versenytars lehet.
    """
    import ast as _ast
    from leadgen import feedback

    forras = Path(feedback.__file__).read_text(encoding="utf-8")
    fa = _ast.parse(forras)
    fn = next(n for n in _ast.walk(fa)
              if isinstance(n, _ast.FunctionDef) and n.name == "_import_rejects")
    torzs = _ast.unparse(fn).lower()
    for tiltott in ("suppression", "_suppress", "status = 'suppressed'"):
        assert tiltott not in torzs, \
            f"a reject-import nem tehet suppressionbe ({tiltott})"


# ─── A lanc-lepes ismetlodo hibaja (2026-09-04) ────────────────────────────


def test_egy_hiba_meg_nem_riaszt_de_ketto_igen():
    """Az ELSO hiba az ingest-nel MAGATOL is helyrejohet (Apify-kimaradas,
    pillanatnyi halozati zavar) -- errol nem kell riasztani, kulonben minden
    egyszeri kimaradas felesleges zajt keltene.

    ELES ESET (2026-08-29 -- 09-03): az `ingest` HAT egymast koveto napon
    bukott, es ez csak a naplofajlban latszott, amit senki nem olvas
    naponta. A `STEP_HIBA_KUSZOB=2` a felhasznaloi dontes szo szerinti
    megfogalmazasat koveti: "ha ... megszakad UJRA, akkor innentol jelezze".
    """
    from leadgen import db

    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("delete from step_health where step = 'teszt_egyszeri_hiba'")
        cur.execute(
            "insert into step_health (step, consecutive_failures, last_fail_at) "
            "     values ('teszt_egyszeri_hiba', 1, now())")
    try:
        talalt = {r.reszletek.get("step") for r in alerts._ellenoriz_lanc_lepeseket()}
        assert "teszt_egyszeri_hiba" not in talalt
    finally:
        with db.connect() as conn, conn.cursor() as cur:
            cur.execute("delete from step_health where step = 'teszt_egyszeri_hiba'")


def test_ket_egymas_utani_hiba_mar_riaszt():
    from leadgen import db

    with db.connect() as conn, conn.cursor() as cur:
        cur.execute("delete from step_health where step = 'teszt_ketszeri_hiba'")
        cur.execute(
            "insert into step_health (step, consecutive_failures, last_fail_at) "
            "     values ('teszt_ketszeri_hiba', 2, now())")
    try:
        talalatok = {r.reszletek.get("step"): r for r in alerts._ellenoriz_lanc_lepeseket()}
        assert "teszt_ketszeri_hiba" in talalatok
        assert talalatok["teszt_ketszeri_hiba"].tipus == "chain_step_failing"
    finally:
        with db.connect() as conn, conn.cursor() as cur:
            cur.execute("delete from step_health where step = 'teszt_ketszeri_hiba'")


def test_a_step_health_frissites_soha_nem_dob(monkeypatch):
    """A `_step_health_frissit` MEGFIGYELES, nem vedelem -- ha maga a DB-iras
    is elszall (pl. epp az a kapcsolat szakadt meg, amit figyelnenk), a lanc
    nem allhat meg emiatt.

    A `db.connect`-et KOZVETLENUL cserejuk ki. Egy korabbi valtozat a
    `sys.modules`-t irta at, de a fuggveny `from . import db`-t vegez a
    torzseben, ami a MAR BETOLTOTT modult adja vissza -- a csere nem hatott,
    es a teszt VALODI sort irt az ELES adatbazisba ("barmi" nevu lepessel,
    ami utana megjelent a `report --daily` kimeneteben.)
    """
    from leadgen import db, schedule

    def robban(*a, **kw):
        raise RuntimeError("szimulalt kapcsolat-megszakadas")

    monkeypatch.setattr(db, "connect", robban)
    schedule._step_health_frissit("teszt_soha_nem_letezo_lepes", False)  # nem dobhat


class TestAlvasMegelozes:
    """⚠️ EZ A TESZT KET NAP ELVESZTETT IDEJET ORZI (2026-09-08, 09-09).

    A lanc egy laptopon fut, es a gep ELALSZIK kozben. Ket egymast koveto
    napon merve, HALOZATON es 100%-on:

        09-09  07:25:00  Wake      <- a pmset utemezett, TELJES ebresztese
               07:26:15  DarkWake  <- 75 masodperc mulva mar visszaaludt
               07:42:42  DarkWake  <- a lanc vegul csak itt indult
               07:58, 08:15        <- es kozben meg ketszer elaludt

    A lanc 54 percig tartott, amibol ~34 perc alvas volt.
    """

    def test_a_plist_a_RENDSZER_alvast_is_tiltja(self):
        """A `-i` csak a TETLENSEGI alvast tiltja
        (`PreventUserIdleSystemSleep`). A Power Nap karbantarto ablaka
        viszont fix ideig tart, majd `Sleep Service Back to Sleep` neven
        VISSZAKULDI aludni a gepet -- az nem tetlensegi alvas.

        A `-s` (`PreventSystemSleep`) az, ami ezt megelozi. Elesben merve:
        `caffeinate -i`   -> PreventSystemSleep 0
        `caffeinate -s -i` -> PreventSystemSleep 1
        """
        from leadgen import schedule

        argv = schedule._plist_dict()["ProgramArguments"]
        assert argv[0].endswith("caffeinate")
        assert "-s" in argv, (
            "a plist csak `-i`-t ad a caffeinate-nek -- az a Power Nap "
            "visszaalvasat NEM elozi meg")

    def test_a_magyarazat_a_kodban_marad(self):
        """A `-s` egy soros valtozas, aminek az OKA harom napi meresbol jott.
        Ha a kommentet valaki kitorli, a kovetkezo olvaso ártalmatlan
        felesleget lat benne, es visszaallitja `-i`-re."""
        import inspect

        from leadgen import schedule

        forras = inspect.getsource(schedule._plist_dict)
        assert "PreventSystemSleep" in forras
