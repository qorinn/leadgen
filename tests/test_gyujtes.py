"""A fizetos gyujtes kozos vazanak tesztjei.

MIERT VAN ITT TESZT (CLAUDE.md: "csak a nema hibakra irunk tesztet"):

Ez a modul ket dolgot kapcsol ossze, amik kulon-kulon helyesek, egyutt
viszont csendben rossz eredmenyt adnak:

  - a feldolgozas UJRAJATSZHATO (a gep elalhat a lanc kozben), es
  - a feldolgozas KOZBEN SZAMOLUNK es KOLTUNK.

Egy visszajatszott tranzakcio ujraszamolna a mar megszamolt cegeket (a napi
riport csendben hazudna), es ujra kifizetne a domain-feloldast. Egyik sem
dob hibat -- pont ezert kell rajuk teszt.
"""
from __future__ import annotations

import ast
import inspect

import psycopg
import pytest

from leadgen import db, storage
from leadgen.sources import apify, gyujtes, maps, profession


class _HamisKurzor:
    def __init__(self, conn):
        self._conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql, params=None):
        self._conn.naplo.append("execute")
        if self._conn.bukjon and self._conn.bukjon():
            raise psycopg.OperationalError(
                "server closed the connection unexpectedly")
        return self

    def fetchone(self):
        return {"id": "ceg-1"}

    def fetchall(self):
        return []

    @property
    def description(self):
        return None

    @property
    def rowcount(self):
        return 1


class _HamisKapcsolat:
    def __init__(self, naplo, bukjon=None):
        self.naplo = naplo
        self.bukjon = bukjon

    def cursor(self):
        return _HamisKurzor(self)

    def commit(self):
        self.naplo.append("commit")

    def rollback(self):
        self.naplo.append("rollback")

    def close(self):
        pass


@pytest.fixture
def kornyezet(monkeypatch):
    """Fake Apify + fake DB. A `db.tranzakcio` VALODI marad: eppen az a
    visszajatszas, amit merni akarunk."""
    monkeypatch.setattr(db.time, "sleep", lambda _mp: None)
    monkeypatch.setattr(storage, "stable_source_url",
                        lambda item, prefix, id_mezok=(): f"u:{item['id']}")
    monkeypatch.setattr(storage, "save_source",
                        lambda cur, *a, **kw: (f"src-{id(a)}", True))
    return {}


class _Engine:
    """A vaz az engine-bol CSAK a kulcsot hasznalja (konyveles a
    `source_runs`/`apify_runs` tablaba)."""
    key = "teszt_engine"


def _engine() -> _Engine:
    return _Engine()


def _forras(feldolgoz, elokeszit=None, naplo=None) -> gyujtes.Forras:
    def _payload(lek, maradek):
        if naplo is not None:
            naplo.append(("payload", lek.term, maradek))
        return {"q": lek.term, "maxResults": maradek}

    return gyujtes.Forras(
        source_type="teszt", actor="teszt/actor", rokon_actorok=("teszt/actor",),
        id_mezok=("id",), url_prefix="teszt",
        payload=_payload, feldolgoz=feldolgoz, elokeszit=elokeszit)


class TestVisszajatszas:
    """A gep elalszik a feldolgozas kozben -- mi tortenik ujrainduláskor."""

    def test_a_szamlalok_nem_duplazodnak(self, monkeypatch, kornyezet):
        """⚠️ EZ A TESZT A NAPI RIPORT IGAZSAGAT ORZI.

        A `db.tranzakcio` egy elveszett kapcsolatnal ELOLROL futtatja a
        blokkot. Ha a szamlalok kozvetlenul a `stats`-ot novelnek, a
        visszajatszas MEGEGYSZER megszamolja ugyanazokat a rekordokat --
        es a "ma 4 uj ceg" szam ket ceget jelentene. Semmi nem dob hibat.
        """
        naplo: list[str] = []
        # A masodik (feldolgozo) tranzakcio ELSO kiserlete bukjon el.
        allapot = {"tranzakcio": 0}

        def _uj_kapcsolat():
            allapot["tranzakcio"] += 1
            # 1. = raw-first (menjen at), 2. = feldolgozas (bukjon),
            # 3. = a feldolgozas ujrajatszasa (menjen at).
            bukjon_e = allapot["tranzakcio"] == 2
            szamlalo = {"n": 0}

            def _bukjon():
                szamlalo["n"] += 1
                return bukjon_e and szamlalo["n"] == 3
            return _HamisKapcsolat(naplo, _bukjon)

        monkeypatch.setattr(db, "_uj_kapcsolat", _uj_kapcsolat)
        monkeypatch.setattr(apify, "run_actor",
                            lambda *a, **kw: [{"id": "1"}, {"id": "2"}])

        def _feldolgoz(cur, rekord, resz):
            cur.execute("insert into companies ...")
            resz["uj_ceg"] = resz.get("uj_ceg", 0) + 1

        stats = {"lekerdezes": 0, "talalat": 0}
        gyujtes.futtat(_forras(_feldolgoz), _engine(),
                       [gyujtes.Lekerdezes("a", "Pecs")], 50, stats, verbose=False)

        assert allapot["tranzakcio"] == 3, "nem jatszottuk ujra a tranzakciot"
        assert stats["talalat"] == 2, f"a talalat duplan szamolodott: {stats}"
        assert stats["uj_ceg"] == 2, f"az uj_ceg duplan szamolodott: {stats}"

    def test_az_elokeszites_NEM_jatszodik_ujra(self, monkeypatch, kornyezet):
        """⚠️ EZ A TESZT PENZT OR.

        Az `elokeszit` a domain-feloldas helye, ami `--resolve-maps` mellett
        FIZETOS Apify-hivas. A tranzakcion KIVUL kell futnia -- ha belul
        futna, minden visszajatszas ujra kifizetne.
        """
        naplo: list[str] = []
        allapot = {"tranzakcio": 0}

        def _uj_kapcsolat():
            allapot["tranzakcio"] += 1
            bukjon_e = allapot["tranzakcio"] == 2
            szamlalo = {"n": 0}

            def _bukjon():
                szamlalo["n"] += 1
                return bukjon_e and szamlalo["n"] == 1
            return _HamisKapcsolat(naplo, _bukjon)

        monkeypatch.setattr(db, "_uj_kapcsolat", _uj_kapcsolat)
        monkeypatch.setattr(apify, "run_actor", lambda *a, **kw: [{"id": "1"}])

        hivasok = {"n": 0}

        def _elokeszit(rekordok):
            hivasok["n"] += 1

        gyujtes.futtat(
            _forras(lambda cur, r, resz: None, elokeszit=_elokeszit),
            _engine(), [gyujtes.Lekerdezes("a", "Pecs")], 50,
            {"lekerdezes": 0, "talalat": 0}, verbose=False)

        assert allapot["tranzakcio"] == 3, "nem volt visszajatszas"
        assert hivasok["n"] == 1, \
            "az elokeszites a tranzakcion BELUL fut -- egy visszajatszas ujra fizetne"


class TestKeret:
    def test_a_payload_a_MARADEK_kerettel_keszul(self, monkeypatch, kornyezet):
        """A keret a TELJES futasra vonatkozik, nem lekerdezesenkent.

        Ha minden lekerdezes a teljes keretet kerne, ket lekerdezes a
        duplajat hozna -- es a duplajat fizetnenk.
        """
        naplo: list = []
        monkeypatch.setattr(db, "_uj_kapcsolat", lambda: _HamisKapcsolat([]))
        monkeypatch.setattr(apify, "run_actor",
                            lambda *a, **kw: [{"id": str(i)} for i in range(20)])

        gyujtes.futtat(
            _forras(lambda cur, r, resz: None, naplo=naplo), _engine(),
            [gyujtes.Lekerdezes("a", "X"), gyujtes.Lekerdezes("b", "Y")],
            30, {"lekerdezes": 0, "talalat": 0}, verbose=False)

        keretek = [n[2] for n in naplo if n[0] == "payload"]
        assert keretek == [30, 10], \
            f"a masodik lekerdezes nem a maradek kerettel keszult: {keretek}"

    def test_az_elfogyott_keret_megallit(self, monkeypatch, kornyezet):
        naplo: list = []
        monkeypatch.setattr(db, "_uj_kapcsolat", lambda: _HamisKapcsolat([]))
        monkeypatch.setattr(apify, "run_actor",
                            lambda *a, **kw: [{"id": str(i)} for i in range(30)])

        stats = {"lekerdezes": 0, "talalat": 0}
        gyujtes.futtat(
            _forras(lambda cur, r, resz: None, naplo=naplo), _engine(),
            [gyujtes.Lekerdezes("a", "X"), gyujtes.Lekerdezes("b", "Y")],
            30, stats, verbose=False)

        assert stats["lekerdezes"] == 1
        assert stats["hatralevo"] == 1, "nem jeleztuk, hogy maradt lekerdezes"


class TestNincsHalozatATranzakcioban:
    """A `feldolgoz` visszahivas ujrajatszhato tranzakcioban fut."""

    @pytest.mark.parametrize("fuggveny", [
        pytest.param(maps._ceghez_kapcsol, id="maps"),
        pytest.param(profession._ceghez_kapcsol, id="profession"),
    ])
    def test_a_feldolgozo_visszahivas_nem_hiv_apifyt(self, fuggveny):
        """A KODOT nezzuk, nem a szoveget: a docstring epp azt magyarazza,
        hogy nincs benne halozati hivas -- egy string-kereses a sajat
        magyarazatunkon bukna el."""
        fa = ast.parse(inspect.getsource(fuggveny).lstrip())
        nevek = {n.id for n in ast.walk(fa) if isinstance(n, ast.Name)}
        nevek |= {n.attr for n in ast.walk(fa) if isinstance(n, ast.Attribute)}
        tiltott = {"apify", "run_actor", "httpx", "_feloldas",
                   "_domain_a_searchbol", "_domain_a_mapsbol"}
        assert not (tiltott & {n.lower() for n in nevek}), \
            "a feldolgozo visszahivas halozatot hiv -- egy visszajatszas ujra fizetne"


class TestMindenForrasVedve:
    """Az uj forras ne felejthesse el a fizetes-vedelmet."""

    @pytest.mark.parametrize("modul", [
        pytest.param(maps, id="maps"),
        pytest.param(profession, id="profession"),
    ])
    def test_az_ingest_a_kozos_vazat_hasznalja(self, modul):
        """2026-09-08-ig ket masolat letezett, es a fizetes-vedelem csak az
        egyikbe kerult be -- aznap ez 27 kifizetett allashirdetesbol 25-ot
        vitt el. Ha egy jovobeli forras sajat ciklust ir, ugyanide jut."""
        forras = inspect.getsource(modul.ingest)
        assert "gyujtes.futtat" in forras, \
            f"a {modul.__name__} sajat ingest-ciklust hasznal a kozos vaz helyett"
        assert "apify.run_actor" not in forras, \
            f"a {modul.__name__} kozvetlenul hivja az actort, a vaz megkerulesevel"


@pytest.mark.usefixtures("ops_engine_bekapcsolva")
class TestPotlasMindenForrasra:
    """Amiert fizettunk, azt be KELL tudni hozni -- kulonben beragad."""

    def test_minden_fizetos_forrasnak_van_potlasa_a_lancban(self):
        """⚠️ EZ A TESZT ADATVESZTEST OR.

        A `_mar_futott` kizarja azokat a kereseseket, amikert mar fizettunk
        (`apify_runs`), hogy ne vegyuk meg oket megegyszer. Ennek az ara,
        hogy az adatot valakinek be kell hoznia. Ha egy forras potlasa
        kimarad a lancbol, a kifizetett adata CSENDBEN BERAGAD: a kereses
        tobbe nem fut le, es senki nem nezi a nyers sorokat.

        Egy uj leadforras felvetelekor ez a teszt bukik el elsokent.
        """
        from leadgen import schedule

        lepesek = schedule.lepesek()
        ingestek = {l.nev for l in lepesek if l.argv[0] == "ingest"
                    and l.argv[1] != "potlas"}
        potlasok = [l.argv for l in lepesek
                    if l.argv[:2] == ["ingest", "potlas"]]

        assert "ingest" in ingestek and "ingest-ops-pain" in ingestek, \
            f"valtozott a lanc ingest-lepeseinek neve: {ingestek}"
        # A Maps az alapertelmezett engine-en, az ops_pain kulon kapcsoloval.
        assert ["ingest", "potlas"] in potlasok, "a Maps potlasa hianyzik"
        assert ["ingest", "potlas", "--engine", "ops_pain"] in potlasok, \
            "az allashirdetesek potlasa hianyzik -- a kifizetett adat beragadna"

    def test_minden_potlas_lepeshez_van_BEKOTOTT_forras(self):
        """⚠️ A LANC-LEPES MEGLETE NEM ELEG -- ELES HIBA (2026-09-08).

        A `potlas-lookalike` lepes bekerult a lancba, es exit 0-val le is
        futott -- de a CLI feltetelekbol vezette le, melyik forrast potolja,
        es az `ops_lookalike` egyik agra sem illett. A lepes tehat CSENDBEN
        NEM CSINALT SEMMIT. A napi naplo egyetlen "Engine: ..." sort mutatott
        volna, ami megkulonboztethetetlen a "nincs mit potolni"-tol.

        Ezert nem a lepes letet nezzuk, hanem hogy a lepes altal hivott
        engine-hez tartozik-e tenylegesen forras.
        """
        from leadgen import cli, schedule

        for lepes in schedule.lepesek():
            if lepes.argv[:2] != ["ingest", "potlas"]:
                continue
            # `--engine X` vagy az alapertelmezes (agency_partner)
            engine_kulcs = "agency_partner"
            if "--engine" in lepes.argv:
                engine_kulcs = lepes.argv[lepes.argv.index("--engine") + 1]
            assert cli._POTLAS_FORRASOK.get(engine_kulcs), (
                f"a(z) {lepes.nev!r} lanc-lepes a {engine_kulcs!r} engine-t "
                "potolna, de ahhoz nincs bekotott forras a "
                "cli._POTLAS_FORRASOK tablaban -- a lepes csendben ures lenne")

    def test_a_potlas_az_ingest_utan_van(self):
        """A potlas azt szedi ossze, amit az AZNAPI ingest felig irt ki."""
        from leadgen import schedule

        kulcsok = [l.nev for l in schedule.lepesek()]
        assert kulcsok.index("ingest") < kulcsok.index("potlas")
        assert kulcsok.index("ingest-ops-pain") < kulcsok.index("potlas-ops-pain")
