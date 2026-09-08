"""A DB-kapcsolat ujraprobalasanak tesztjei.

MIERT VAN ITT TESZT (CLAUDE.md: "csak a nema hibakra irunk tesztet"):

Ez a hiba KILENC NAPIG ment (2026-08-29 -- 09-08), harom kulonbozo
hibauzenettel, es minden reggel MAS lepest vitt el. A kozos ok csak a
`pmset` naplobol latszott: a napi lanc egy laptopon fut, es a gep ELALSZIK
KOZBEN -- 2026-09-08-an 07:31-tol 07:48-ig, egy ingest-lepes kozepen.
Alvaskor minden nyitott TCP-kapcsolat meghal.

A kar nem "nem gyujtottunk" volt, hanem "gyujtottunk, KIFIZETTUK, eldobtuk":
a 09-08-i futasnal 27 allashirdetes ara ($0.063) ment el ugy, hogy ketto
kerult be belole.

A visszajatszas viszont csak addig biztonsagos, amig NEM commitoltunk -- az
alabbi tesztek nagy resze pontosan ezt a hatart orzi.
"""
from __future__ import annotations

import psycopg
import pytest

from leadgen import db


class _HamisKurzor:
    def __init__(self, conn):
        self._conn = conn
        self.description = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql, params=None):
        self._conn.naplo.append("execute")
        hiba = self._conn.execute_hiba
        if hiba is not None:
            self._conn.execute_hiba = None if self._conn.egyszer else hiba
            raise hiba
        return self

    def fetchall(self):
        return []

    @property
    def rowcount(self):
        return 1


class _HamisKapcsolat:
    def __init__(self, *, execute_hiba=None, commit_hiba=None,
                 rollback_hiba=None, egyszer=True, naplo=None):
        self.execute_hiba = execute_hiba
        self.commit_hiba = commit_hiba
        self.rollback_hiba = rollback_hiba
        self.egyszer = egyszer
        self.naplo = naplo if naplo is not None else []

    def cursor(self):
        return _HamisKurzor(self)

    def commit(self):
        self.naplo.append("commit")
        if self.commit_hiba is not None:
            raise self.commit_hiba

    def rollback(self):
        self.naplo.append("rollback")
        if self.rollback_hiba is not None:
            raise self.rollback_hiba

    def close(self):
        self.naplo.append("close")


@pytest.fixture(autouse=True)
def _ne_varjunk(monkeypatch):
    """A teszt ne aludjon 2 es 4 masodpercet a probak kozott."""
    monkeypatch.setattr(db.time, "sleep", lambda _mp: None)


def _kapcsolatok(monkeypatch, sorozat):
    """A `_uj_kapcsolat` a megadott sorrendben ad vissza kapcsolatokat."""
    maradek = list(sorozat)

    def _uj():
        elem = maradek.pop(0)
        if isinstance(elem, Exception):
            raise elem
        return elem

    monkeypatch.setattr(db, "_uj_kapcsolat", _uj)
    return maradek


class TestUjraprobalas:
    def test_az_elveszett_kapcsolat_utan_ujraprobalunk(self, monkeypatch):
        """A 2026-09-08-i eles hiba: a gep elaludt ket utasitas kozott."""
        naplo: list[str] = []
        rossz = _HamisKapcsolat(
            execute_hiba=psycopg.OperationalError(
                "consuming input failed: server closed the connection unexpectedly"),
            naplo=naplo)
        jo = _HamisKapcsolat(naplo=naplo)
        _kapcsolatok(monkeypatch, [rossz, jo])

        assert db.query("select 1") == []
        assert naplo.count("execute") == 2, "nem jatszottuk ujra a muveletet"
        assert naplo.count("commit") == 1

    def test_a_kapcsolodas_maga_is_ujraprobalt(self, monkeypatch):
        """Ebredes utan mar a `connect` sem megy at elsore."""
        jo = _HamisKapcsolat()
        _kapcsolatok(monkeypatch, [
            psycopg.OperationalError("connection timeout expired"), jo])

        with db.connect() as conn:
            assert conn is jo

    def test_van_felso_hatar_a_probakra(self, monkeypatch):
        """Egy VALODI kimaradasnal hangosan alljunk meg, ne probalkozzunk vegtelenul."""
        hiba = psycopg.OperationalError("the connection is lost")
        _kapcsolatok(monkeypatch, [
            _HamisKapcsolat(execute_hiba=hiba, egyszer=False)
            for _ in range(db._UJRAPROBA)])

        with pytest.raises(psycopg.OperationalError):
            db.query("select 1")


class TestAmitSohaNemJatszunkUjra:
    """A visszajatszas hatarai. Ezek nelkul a javitas duplikalna az adatot."""

    def test_a_commit_hibajat_NEM_probaljuk_ujra(self, monkeypatch):
        """Ha a `commit` szall el, NEM tudjuk, vegrehajtotta-e a szerver.

        Egy ujrajatszas ilyenkor MASODSZOR is beirna ugyanazt a sort -- pl.
        ugyanazt a ceget vagy ugyanazt a `source_runs` bejegyzest. Inkabb
        alljunk meg hangosan: a felbeszakadt lepest a lanc holnap ugyis
        ujra futtatja.
        """
        naplo: list[str] = []
        kapcsolatok = [
            _HamisKapcsolat(commit_hiba=psycopg.OperationalError("connection lost"),
                            naplo=naplo)
            for _ in range(db._UJRAPROBA)]
        _kapcsolatok(monkeypatch, kapcsolatok)

        with pytest.raises(psycopg.OperationalError):
            db.execute("insert into companies (company_name) values ('x')")

        assert naplo.count("execute") == 1, \
            "a commit hibaja utan ujrajatszottuk a muveletet -- ez duplan irhat"

    def test_a_nem_kapcsolati_hibat_NEM_probaljuk_ujra(self, monkeypatch):
        """Egy elgepelt oszlopnev harom probalkozastol sem lesz jo."""
        naplo: list[str] = []
        kapcsolatok = [
            _HamisKapcsolat(execute_hiba=psycopg.errors.UndefinedColumn(
                'column "nincsilyen" does not exist'), egyszer=False, naplo=naplo)
            for _ in range(db._UJRAPROBA)]
        _kapcsolatok(monkeypatch, kapcsolatok)

        with pytest.raises(psycopg.errors.UndefinedColumn):
            db.query("select nincsilyen from companies")

        assert naplo.count("execute") == 1


class TestHibaelnyomas:
    def test_a_rollback_hibaja_nem_nyomja_el_az_eredetit(self, monkeypatch):
        """ELES ESET (2026-09-08): a naplo vegen "the connection is lost" allt,
        ami a ROLLBACK hibaja volt -- a valodi ok ("server closed the
        connection unexpectedly") moge kerult. Egy halott kapcsolaton nincs
        mit visszagorgetni, tehat a rollback hibaja kovetkezmeny, nem ok.
        """
        eredeti = ValueError("ez a valodi hiba")
        kapcsolat = _HamisKapcsolat(
            rollback_hiba=psycopg.OperationalError("the connection is lost"))
        _kapcsolatok(monkeypatch, [kapcsolat])

        with pytest.raises(ValueError) as info:
            with db.connect():
                raise eredeti

        assert info.value is eredeti
