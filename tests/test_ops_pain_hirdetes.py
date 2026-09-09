"""Az `ops_pain` level hirdetes-hivatkozasa (2026-09-08).

MIERT KERULT BE: a kampany eddig SZANDEKOSAN nem mondta meg, honnan tudunk a
cegrol -- a templates.py fejlece kimondta, hogy a "lattam, hogy hirdettek egy
allast" mondat megfigyelt-erzest kelt. Elesben viszont a forditottja latszott:
az AI-mondat nagyon konkret volt a problemarol, de semmi nem tamasztotta ala,
MIBOL gondoljuk -- es igy az egesz level furcsa lett.

A felhasznalo dontese (2026-09-08): a forrast nem titkoljuk. A level elso
mondata megnevezi a hirdetest es a poziciot, a szemelyre szabott mondat pedig
mostantol CSAK a problemarol szol -- az iranyt a sablon sajat, statikus
bekezdese mondja ki.

Harom dolog torhet el csendben, ezert van rajuk teszt:
  1. a pozicio cime nem jut el a levelig (uj mezo a leads.csv-ben),
  2. a prompt ket helyen mondana mas mondatszamot,
  3. a level ketszer mondana ki ugyanazt a megoldast.
"""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SENDER = REPO / "cold-email-starter"

sys.path.insert(0, str(REPO))

from leadgen import export, normalize, prompts          # noqa: E402
from leadgen.contract import LEADS_HEADER               # noqa: E402


class TestPozicioCim:
    """A cim SZO SZERINT bekerul a kimeno levelbe, tehat nem eleg adatnak jonak
    lennie: olvashato mondatreszne kell valnia."""

    def test_a_zarojeles_kiegeszites_lekerul(self):
        # Mind a harom valodi cim a 49 letoltott hirdetesbol.
        assert normalize.pozicio_cim(
            "IT/Távfelügyeleti diszpécser (12 órás munkarend)") == \
            "IT/Távfelügyeleti diszpécser"
        assert normalize.pozicio_cim(
            "Ügyfélreferens (Érd-Budaörs vonzáskörzete)") == "Ügyfélreferens"
        assert normalize.pozicio_cim(
            "Senior Customer Service Representative- German Speaking (Castrol)"
        ) == "Senior Customer Service Representative- German Speaking"

    def test_a_perjeles_cim_valtozatlan_marad(self):
        """Csak a zarojelet vagjuk. A perjeles cim ertelmes mondatresz marad,
        es a levelben idezojelben all -- nem kell ragozni."""
        cim = "Szervizkoordinátor / műszaki szerviz diszpécser"
        assert normalize.pozicio_cim(cim) == cim

    def test_ures_bemenet_nem_dob_hibat(self):
        """A sablon ures cim eseten a cim nelkuli valtozatra esik vissza --
        de csak akkor, ha ide nem robban be az export."""
        assert normalize.pozicio_cim("") == ""
        assert normalize.pozicio_cim(None) == ""

    def test_a_maradek_irasjel_lekerul(self):
        assert normalize.pozicio_cim("Diszpécser -") == "Diszpécser"
        assert normalize.pozicio_cim("  Diszpécser  ") == "Diszpécser"


class TestAdatut:
    """A cim harom rendszerhataron megy at: DB -> leads.csv -> sablon."""

    def test_a_mezo_mindket_fejlecben_ott_van(self):
        """A parost a test_contract.py orzi; ez azt orzi, hogy a mezo LETEZIK.
        Nelkule a sablon csendben a cim nelkuli valtozatot renderelne minden
        levelben -- hibauzenet nelkul."""
        assert "lead_position" in LEADS_HEADER
        store_src = (SENDER / "store.py").read_text(encoding="utf-8")
        assert "lead_position" in store_src

    def test_az_export_a_legfrissebb_hirdetes_cimet_viszi(self):
        """UGYANAZ a sor, amibol a `score.py` a mondatot iratta es amit a
        `check-ads` ellenoriz. Ha ez a harom elcsuszna, a level egy MASIK
        hirdetesre hivatkozna, mint amirol a mondata szol."""
        assert "s.raw_signal->>'title'" in export._COMMON_FIELDS
        assert "order by s.detected_at desc limit 1" in export._COMMON_FIELDS

    def test_az_export_levagja_a_zarojelet(self):
        sor = export._to_csv_row({"lead_position": "Ügyfélreferens (Érd)"})
        assert sor["lead_position"] == "Ügyfélreferens"


def _level(lead: dict, fuggveny: str = "ops_pain_cold") -> str:
    """A sablont a KULDO interpreteren rendereljuk (rendszer python3, 3.9.6).

    Ugyanaz az ok, mint a `report._sender_state()`-nel: a `templates.py` nem
    importalhato a leadgen venv-jebol, mert a kuldo modulja.
    """
    kod = (
        "import json, sys, templates\n"
        "lead = json.loads(sys.argv[1])\n"
        f"sys.stdout.write(templates.{fuggveny}(lead)['body'])\n"
    )
    import json
    r = subprocess.run(["python3", "-c", kod, json.dumps(lead)],
                       cwd=str(SENDER), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


class TestALevel:
    LEAD = {"company": "Kaptás Autószervíz Kft.",
            "lead_position": "Szervizkoordinátor",
            "personalization": "Úgy gondolom, több párhuzamos javításnál "
                               "nehézzé válhat, melyik munka hol tart."}

    def test_a_level_megnevezi_a_forrast_es_a_poziciot(self):
        """A cim IDEZOJELE a felhasznaloe (`templates.py` invarians): a teszt
        csak azt orzi, hogy a forras es a pozicio megjelenik a levelben."""
        body = _level(self.LEAD)
        assert "profession.hu" in body
        assert "Szervizkoordinátor" in body

    def test_a_nevelo_a_cim_kezdohangjahoz_igazodik(self):
        """A magyar hatarozott nevelo a KOVETKEZO szohoz igazodik, a cim pedig
        leadenkent mas. Bedrotozva minden masodik level hibas lenne, "a(z)"
        alakkal pedig urlapszeru."""
        assert "láttam a Szervizkoordinátor" in _level(self.LEAD)
        maganhangzos = dict(self.LEAD, lead_position="Ügyfélreferens")
        assert "láttam az Ügyfélreferens" in _level(maganhangzos)
        assert "a(z)" not in _level(maganhangzos)

    def test_cim_nelkul_is_megnevezi_a_forrast(self):
        """Kezzel felvett sor vagy regi leads.csv. A forras megnevezese akkor
        is fontosabb, mint a pontos pozicio -- a level nem eshet vissza a
        hivatkozas nelkuli, "furcsa" valtozatra."""
        nincs_cim = dict(self.LEAD)
        nincs_cim.pop("lead_position")
        body = _level(nincs_cim)
        assert "profession.hu" in body
        assert "Szervizkoordinátor" not in body

    def test_a_follow_up_1_onalloan_is_hivatkozik(self):
        """A 2. levelet a cimzett tobbnyire az ELSO nelkul olvassa, tehat a
        hivatkozasnak ott is allnia kell magaban."""
        body = _level(self.LEAD, "ops_pain_follow_up_1")
        assert "profession.hu" in body
        assert "Szervizkoordinátor" in body

    def test_az_irany_egyszer_szerepel(self):
        """A sablon sajat, statikus irany-bekezdese ES egy ketmondatos
        AI-mondat egyutt KETSZER mondana ki ugyanazt a megoldast."""
        body = _level(self.LEAD)
        assert body.count("Egyedi belső rendszereket fejlesztek") == 1


class TestPrompt:
    """CLAUDE.md: "Ellentmondo hossz-utasitas = a modell talalgat." A
    mondatszam MINDEN erintett reszt egyszerre valt."""

    def test_az_ops_pain_EGY_mondatot_ker(self):
        """⚠️ FELHASZNALOI DONTES, 2026-09-09: a masodik mondat kikerult.

        Merve 9 valodi kimeneten a valtoztatas elott: MIND A 9 ugyanazt a
        masodik mondatot irta ("konnyen nehezze valhat kovetni, melyik ...
        hol tart"), csak a fonev cserelodott. Ez pontosan az a hiba, amit a
        CLAUDE.md mar rogzitett: "a prompt few-shot peldai SABLONNA valnak".

        Az elso mondat viszont valodi kulonbseget mutat: az a HIRDETESBOL jon.
        """
        s = prompts.personalization_system(True, "ops_pain", "webapp")
        assert "EGYETLEN RÖVID MONDAT" in s
        assert "PONTOSAN EGY mondat" in s
        assert "KÖVETKEZTETÉST NE FŰZZ HOZZÁ" in s

    def test_az_ops_pain_promptbol_KIKERULT_a_kovetkeztetes_kerese(self):
        """A hossz-szabaly, a peldak es a feladat-leiras EGYUTT valtozott.
        Ha barmelyik ottmarad, a modell ket ellentetes utasitast kap."""
        s = prompts.personalization_system(True, "ops_pain", "webapp")
        for maradvany in ("1-2 mondat, ritkán 3", "MI NEHEZEDHET",
                          "a második mondat EGY dolgot nevezzen meg",
                          "a következtetés NEVEZZE MEG",
                          "második mondat igealakja"):
            assert maradvany not in s, f"ottfelejtett utasitas: {maradvany!r}"

    def test_az_ops_pain_promptban_NINCS_ketmondatos_utasitas(self):
        """Ez a teszt a lenyeg: a regi, KOTOTT mondatszamu utasitas
        ottfelejtese nem dob hibat, csak kiszamithatatlan hosszu szoveget ad.

        A "ket mondat" szokapcsolat onmagaban NEM tiltott (a rovid valtozat is
        beszel arrol, hogy ket gondolat ket mondat) -- a KOTELEZO mondatszam az,
        ami nem kerulhet ide.
        """
        s = prompts.personalization_system(True, "ops_pain", "webapp")
        assert "PONTOSAN KÉT MONDAT" not in s
        assert "PONTOSAN két mondat" not in s
        assert "a második mondatban mindig" not in s

    def test_az_ops_pain_tiltja_a_robotos_fordulatot(self):
        """"is ide tartozik" / "is a feladatok koze tartozik": TENYKENT allitja,
        amirol csak a hirdetes szovege szol -- es robotosan hangzik. A
        felhasznalo javitasa, 2026-09-08."""
        s = prompts.personalization_system(True, "ops_pain", "webapp")
        assert '"is ide tartozik"' in s
        assert "A feladatok között ... is szerepel" in s

    def test_az_ops_pain_a_gondolatjel_helyett_pontot_ker(self):
        s = prompts.personalization_system(True, "ops_pain", "webapp")
        assert "GONDOLATJEL (—) HELYETT PONT" in s

    def test_az_ops_pain_promptja_tiltja_a_megoldast(self):
        s = prompts.personalization_system(True, "ops_pain", "webapp")
        assert "MEGOLDÁST NE EMLÍTS" in s

    def test_a_tobbi_kampany_marad_ketmondatos(self):
        s = prompts.personalization_system(False, "agency_partner", "webapp")
        assert "PONTOSAN KÉT MONDAT" in s
        assert "PONTOSAN két mondat" in s
        assert "KIMENET: csak a két mondat" in s
        assert "PONTOSAN EGY MONDAT" not in s

    def test_a_user_prompt_is_koveti_a_mondatszamot(self):
        egy = prompts.personalization_user(
            "X Kft.", "idezet", irany="webapp", fajdalom="admin",
            rovid=True)
        assert "ezt kövesd a mondatban" in egy
        assert "megoldást ne írj" in egy
        ketto = prompts.personalization_user(
            "X Kft.", "idezet", irany="webapp", fajdalom="admin")
        assert "ezt kövesd a két mondatban" in ketto


class TestKeziKontakt:
    """`review --add-contact` -- kezzel ellenorzott cim felvetele.

    MIERT KELL: a `pick_contact` csak a MAR ISMERT cimek kozul valaszt. Eles
    eset (2026-09-08): az `agrikon-alfa.hu` kapcsolat oldalan ott volt az
    `email@agrikon-alfa.hu`, de az `enrich.EMAIL_JUNK` sablon-placeholder
    mintaja (`^(example|sample|your|email|name|user)@`) eldobta -- igy a
    kozponti cim nem letezett a rendszerben, es nem is lehetett bevinni.
    """

    def test_az_ervenytelen_cim_meg_a_DB_elott_elakad(self):
        """A `normalize.normalize_email` a kapu. Igy egy elgepelt cim nem tud
        se kontaktkent bekerulni, se a sorban allo levelet atallitani."""
        from leadgen import review
        r = review.add_contact("agrikon-alfa.hu", "nem ervenyes cim")
        assert r.ok is False
        assert "nem ervenyes" in r.hiba

    def test_a_sent_sort_SOHA_nem_irja_at(self):
        """A kuldo a szekvencia-fokot EMAIL-CIM szerint vezeti le
        (`sender._stage_of`). Egy mar megkeresett cegnel a cimcsere azt
        jelentene, hogy a rendszer ujra COLD levelet kuld ugyanannak a cegnek
        -- lasd `send.CSEREHETO_FOK`."""
        import inspect
        from leadgen import review
        forras = inspect.getsource(review.add_contact)
        assert "status = 'queued'" in forras
        assert "'sent'" not in forras

    def test_a_preferenciat_ES_a_sorban_allo_sort_is_allitja(self):
        """Ket kulon hely dont a cimzettrol: a rangsor (`preferred_contact_id`,
        az uj jeloltekre) es a mar sorba allitott `outreach` sor, ahol a cim
        BE VAN FAGYASZTVA. Ha csak az egyiket allitanank, a valasztas
        megtortenne, de a level a regi cimre menne."""
        import inspect
        from leadgen import review
        forras = inspect.getsource(review.add_contact)
        assert "preferred_contact_id" in forras
        assert "update outreach set contact_id" in forras

    def test_ember_nezte_meg_de_a_validacio_azert_lefut(self):
        """`local_check='pass'`: a formai szurot ember helyettesiti. A Reoon
        viszont az export kapujaban ettol fuggetlenul lekerdezi -- kulonben
        egy elgepelt cim hard bounce-t hozna."""
        import inspect
        from leadgen import review
        assert "'manual', 'pass'" in inspect.getsource(review.add_contact)


class TestCimFigyelmeztetes:
    """`send.cim_figyelmeztetesek` -- a kuldes elotti jelzes, ha NEM a
    szokasos cimre menne a level (felhasznaloi keres, 2026-09-08).

    MIERT KELL: a rangsor kozponti cimet valaszt, HA VAN. Ha nincs, csendben
    egy szemelyes cimre kuld -- es ez eddig csak akkor latszott, ha valaki
    kinyitotta a felulet legordulojet. Eles pelda ugyanebbol a futasbol: a
    `press@mito.group` allt sorban, holott `office@mito.group` is letezik.
    """

    def _fake(self, monkeypatch, rows):
        """A fuggveny a modulon keresztul hivja a `db.query`-t, ezert eleg a
        modul-attributumot kicserelni -- eles DB nelkul is meresre alkalmas."""
        from leadgen import db, send
        monkeypatch.setattr(db, "query", lambda *a, **k: rows)
        return send

    def test_a_szemelyes_cim_figyelmeztet(self, monkeypatch):
        send = self._fake(monkeypatch, [
            {"cimzett": "nagy.eszter@ceg.hu", "email": "info@ceg.hu",
             "email_type": "generic"},
            {"cimzett": "nagy.eszter@ceg.hu", "email": "nagy.eszter@ceg.hu",
             "email_type": "personal"},
        ])
        f = send.cim_figyelmeztetesek(["nagy.eszter@ceg.hu"])
        assert "személyes cím" in f["nagy.eszter@ceg.hu"]
        assert "info@ceg.hu" in f["nagy.eszter@ceg.hu"]

    def test_kozponti_cim_hianyat_is_kiirja(self, monkeypatch):
        """Nem ugyanaz a ket eset: ha nincs kozponti cim, nincs mit valasztani
        helyette -- a figyelmeztetes ilyenkor tudomasul vetel, nem teendo."""
        send = self._fake(monkeypatch, [
            {"cimzett": "peter@ceg.hu", "email": "peter@ceg.hu",
             "email_type": "personal"},
        ])
        f = send.cim_figyelmeztetesek(["peter@ceg.hu"])
        assert "nincs központi cím" in f["peter@ceg.hu"]

    def test_a_rangsor_elso_kozponti_cime_NEM_figyelmeztet(self, monkeypatch):
        """A jo eset nem adhat zajt: ha minden levelnel ott allna egy sarga
        doboz, harom nap mulva senki nem olvasna el (ugyanaz az elv, mint az
        `alerts` 24 oras cooldownjanal)."""
        send = self._fake(monkeypatch, [
            {"cimzett": "info@ceg.hu", "email": "info@ceg.hu",
             "email_type": "generic"},
            {"cimzett": "info@ceg.hu", "email": "nagy.eszter@ceg.hu",
             "email_type": "personal"},
        ])
        assert send.cim_figyelmeztetesek(["info@ceg.hu"]) == {}

    def test_a_gyengebb_kozponti_cim_is_figyelmeztet(self, monkeypatch):
        """`marketing@` az `info@` helyett: ez kezi felulbiralas vagy egy
        befagyott outreach sor -- mindketto szandekos lehet, de latszania kell."""
        send = self._fake(monkeypatch, [
            {"cimzett": "marketing@ceg.hu", "email": "info@ceg.hu",
             "email_type": "generic"},
            {"cimzett": "marketing@ceg.hu", "email": "marketing@ceg.hu",
             "email_type": "generic"},
        ])
        f = send.cim_figyelmeztetesek(["marketing@ceg.hu"])
        assert "info@ceg.hu" in f["marketing@ceg.hu"]

    def test_a_szoveget_a_SZERVER_adja(self):
        """WEBUI Invariansok #1: a frontend nem forditja le a `personal` /
        `role` erteket, es nem ismeri a rangsort. Ha a tipusnevek TS-be
        kerulnenek, ket helyen kellene karbantartani ugyanazt."""
        from pathlib import Path
        tsx = (Path(__file__).resolve().parents[1] / "webui" / "app" / "app"
               / "kuldes" / "kuldes-folyamat.tsx").read_text(encoding="utf-8")
        assert "figyelmeztetesek" in tsx
        for szo in ("személyes cím", "szerepkörös cím", "központi cím"):
            assert szo not in tsx


class TestElsoMondat:
    """A mar legeneralt, KETMONDATOS szemelyre szabasok vagasa.

    ⚠️ MIERT NEM GENERALJUK UJRA: az elso mondat valtozatlanul helyes es
    groundolt -- az idezetbol jon. Az ujrageneralas fizetos AI-hivas lenne
    azert, hogy ugyanazt kapjuk vissza.
    """

    def test_a_masodik_mondatot_levagja(self):
        from leadgen.score import elso_mondat
        assert elso_mondat(
            "A hirdetésben az X és az Y is szerepel. Több munkánál könnyen "
            "nehézzé válhat követni, melyik hol tart."
        ) == "A hirdetésben az X és az Y is szerepel."

    def test_a_MAGYAR_ROVIDITES_pontja_NEM_mondathatar(self):
        """⚠️ Nem eleg pontra vagni: a magyar cegnevek es roviditesek pontot
        tartalmaznak ("Kft.", "sz.", "kb."). A mondathatar jele a pont UTANI
        szokoz ES nagybetu."""
        from leadgen.score import elso_mondat
        assert elso_mondat(
            "A feladatok között a Kft. adminisztrációja is szerepel. Ilyenkor nehéz."
        ) == "A feladatok között a Kft. adminisztrációja is szerepel."

    def test_az_egymondatos_szoveget_bekeni_hagyja(self):
        from leadgen.score import elso_mondat
        egy = "A hirdetés szerint a szervizigények kezelése is szerepel."
        assert elso_mondat(egy) == egy
        assert elso_mondat("") == ""

    def test_a_generalas_is_vag_a_ROVID_kampanynal(self):
        """⚠️ A PROMPT NEM ELEG. A nyelvi modell nem determinisztikus: eleg,
        ha tizbol egyszer hozzatold egy kovetkeztetest, es az sablonos masodik
        mondatkent megy ki. A vagas ingyenes es biztos."""
        import inspect

        from leadgen import score

        forras = inspect.getsource(score._personalization)
        assert "ROVID_KAMPANYOK" in forras and "elso_mondat" in forras
