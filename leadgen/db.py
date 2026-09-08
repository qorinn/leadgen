#!/usr/bin/env python3
"""Adatbazis-hozzaferes. EZ AZ EGYETLEN HELY, ahol psycopg-t hivunk.

Miert egy helyen: ha valaha ki kell koltozni a Supabase-bol (sajat Postgres,
vagy vesszhelyzetben SQLite), akkor egy fajl valtozik, nem husz. A tobbi modul
csak a lenti fuggvenyeket hasznalja, connection stringet sehol mashol ne olvass.

Migraciok: sima .sql fajlok a migrations/ alatt, nevsorrendben. Nincs ORM es
nincs migracio-keretrendszer -- egy hatarido elott az a legjobb sema-kezeles,
amit el lehet olvasni.
"""
from __future__ import annotations

import contextlib
import hashlib
import re
import time
from typing import Any, Callable, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Json  # noqa: F401  (a hivo oldalak db.Json-kent hasznaljak)

from . import config

# A migracios naplo. Ezt a runner hozza letre, mielott barmit olvasna.
_MIGRATIONS_TABLE = """
create table if not exists schema_migrations (
  filename   text primary key,
  checksum   text not null,
  applied_at timestamptz not null default now()
)
"""

# A sema tablai, a fuggosegek sorrendjeben (a `db check` ezeket szamolja).
TABLES = (
    "companies", "sources", "contacts", "suppression",
    "outreach", "reply_events", "feedback_watermark",
    "company_labels", "opportunity_angles", "alerts",
)


# ─── Elveszett kapcsolat ───────────────────────────────────────────────────
#
# MIERT KELL: a napi lanc egy laptopon fut, es a gep ELALSZIK KOZBEN. Merve
# (2026-09-08): a lanc 07:30-kor indult, a Mac 07:31-kor visszaaludt, es
# 07:48-kor ebredt fel -- 17 perc egyetlen lepes kozepen. Alvaskor MINDEN
# nyitott TCP-kapcsolat meghal, tehat ebredes utan az elso DB-muvelet
# `psycopg.OperationalError`-ral elszall:
#
#     server closed the connection unexpectedly
#     consuming input failed
#     the connection is lost
#
# Harom kulonbozo uzenet, EGY kozos ok. Ez nem Supabase-timeout: a szerveren
# az `idle_session_timeout` es az `idle_in_transaction_session_timeout` is 0,
# tehat a Postgres SOHA nem zarja le a tetlen kapcsolatot. Nincs mit atallitani
# a Supabase adminban -- a javitas ide tartozik.
#
# ⚠️ AMIT SOHA NEM PROBALUNK UJRA: a `commit()`. Ha az szall el, NEM tudjuk,
# hogy a szerver vegrehajtotta-e -- egy ujrajatszas ilyenkor duplan irna be
# ugyanazt. Minden mas eset biztonsagos, mert commit elott meg semmi nem
# tortent meg: a felbeszakadt tranzakcio magatol elveszik.
_UJRAPROBA = 3

# A kesleltetes 0 / 2 / 4 masodperc. A harmadik probanal a gep mar ~6
# masodperce ebren van; ha addig sem all helyre a halozat, a hiba valodi,
# es jobb hangosan elszallni, mint percekig probalkozni egy lanc kozepen.
_VARAKOZAS_MP = 2

# Egy kapcsolodasi kiserlet felso hatara. Enelkul egy alvo halozaton a
# `psycopg.connect` a rendszer TCP-idozitesere var -- macOS-en ez percekben
# merheto, es pont ugy nez ki, mint egy beragadt lanc.
_CONNECT_TIMEOUT = 10


def _uj_kapcsolat() -> psycopg.Connection:
    return psycopg.connect(config.require_database_url(), row_factory=dict_row,
                           connect_timeout=_CONNECT_TIMEOUT)


def _kapcsolodas_ujraprobalva() -> psycopg.Connection:
    """Kapcsolodas, atmeneti halozati hiba eseten ujraprobalva."""
    utolso: Exception | None = None
    for proba in range(_UJRAPROBA):
        if proba:
            time.sleep(_VARAKOZAS_MP * proba)
        try:
            return _uj_kapcsolat()
        except psycopg.OperationalError as exc:
            utolso = exc
    raise utolso  # type: ignore[misc]


def _csendes_rollback(conn: psycopg.Connection) -> None:
    """Rollback, ami NEM nyomja el az eredeti hibat.

    ELES ESET (2026-09-08): a `cur.execute` elszallt azzal, hogy "server
    closed the connection unexpectedly" -- majd a hibakezelo `conn.rollback()`
    hivasa MAGA is elszallt ("the connection is lost"), es a naplo vegen az
    utobbi allt. A valodi ok igy egy masodlagos hiba moge kerult.

    Egy halott kapcsolaton nincs mit visszagorgetni: a szerver a felbeszakadt
    tranzakciot maga dobja el. A rollback hibaja tehat kovetkezmeny, nem ok.
    """
    try:
        conn.rollback()
    except Exception:
        pass


@contextlib.contextmanager
def connect() -> Iterator[psycopg.Connection]:
    """Egy tranzakcios kapcsolat. Kilepeskor commit, kivetelnel rollback.

    A KAPCSOLODAS ujraprobalt; a BLOKK TARTALMA nem az -- azt a hivo kodja
    adja, ide nem lehet visszajatszani. Ha egy blokkot teljes egeszeben
    ujra kell probalni, hasznald a `tranzakcio()`-t.
    """
    conn = _kapcsolodas_ujraprobalva()
    try:
        yield conn
        conn.commit()
    except Exception:
        _csendes_rollback(conn)
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass


def tranzakcio(muvelet: Callable[[psycopg.Cursor], Any]) -> Any:
    """Egy tranzakcio, elveszett kapcsolat eseten ELOLROL ujrajatszva.

    A `connect()` context managerrel szemben ez a fuggveny a MUVELETET is
    ismeri, tehat meg tudja ismetelni. Ezert kell fuggvenykent atadni:

        db.tranzakcio(lambda cur: cur.execute("insert into ...", ertekek))

    A visszajatszas azert biztonsagos, mert a megszakadt tranzakcio SOHA nem
    commitolt -- a szerver eldobta, mintha meg sem tortent volna. A `muvelet`
    viszont ne legyen mellekhatasos a DB-n kivul (ne kuldjon levelet, ne
    hivjon Apifyt), mert azt a visszajatszas megismetelne.
    """
    utolso: Exception | None = None
    for proba in range(_UJRAPROBA):
        if proba:
            time.sleep(_VARAKOZAS_MP * proba)
        try:
            conn = _uj_kapcsolat()
        except psycopg.OperationalError as exc:
            utolso = exc
            continue
        try:
            try:
                with conn.cursor() as cur:
                    eredmeny = muvelet(cur)
            except psycopg.OperationalError as exc:
                # Commit ELOTT vagyunk: semmi nem tortent meg, ujra lehet.
                utolso = exc
                _csendes_rollback(conn)
                continue
            except Exception:
                _csendes_rollback(conn)
                raise
            # A COMMIT KULON AG, es NEM ujraprobalt -- lasd a fenti figyelmeztetest.
            conn.commit()
            return eredmeny
        finally:
            try:
                conn.close()
            except Exception:
                pass
    raise utolso  # type: ignore[misc]


def query(sql: str, params: tuple | dict | None = None) -> list[dict[str, Any]]:
    """Egyszeru lekerdezes. Kis eredmenyhalmazokra valo (batch = 50 sor)."""
    def _muvelet(cur: psycopg.Cursor) -> list[dict[str, Any]]:
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else []
    return tranzakcio(_muvelet)


def execute(sql: str, params: tuple | dict | None = None) -> int:
    def _muvelet(cur: psycopg.Cursor) -> int:
        cur.execute(sql, params)
        return cur.rowcount
    return tranzakcio(_muvelet)


def _checksum(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def migrate(verbose: bool = True) -> list[str]:
    """Lefuttatja a meg nem alkalmazott migraciokat, nevsorrendben.

    Idempotens: ujra futtatva nem csinal semmit. Ha egy MAR ALKALMAZOTT fajl
    tartalma megvaltozott, hibaval megall -- ilyenkor uj migracios fajl kell,
    nem a regi atirasa. (Kulonben a te gepeden mas sema lenne, mint az elesben.)
    """
    files = sorted(config.MIGRATIONS_DIR.glob("*.sql"))
    if not files:
        raise SystemExit(f"HIBA: nincs migracios fajl itt: {config.MIGRATIONS_DIR}")

    applied: list[str] = []
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute(_MIGRATIONS_TABLE)
            cur.execute("select filename, checksum from schema_migrations")
            known = {row["filename"]: row["checksum"] for row in cur.fetchall()}

        for path in files:
            body = path.read_text(encoding="utf-8")
            digest = _checksum(body)

            if path.name in known:
                if known[path.name] != digest:
                    raise SystemExit(
                        f"HIBA: a {path.name} mar le van futtatva, de a tartalma megvaltozott.\n"
                        "  Egy alkalmazott migraciot nem irunk at -- vegy fel egy uj fajlt\n"
                        "  (pl. 002_valami.sql) a modositassal."
                    )
                if verbose:
                    print(f"  = {path.name} (mar alkalmazva)")
                continue

            with conn.cursor() as cur:
                cur.execute(body)
                cur.execute(
                    "insert into schema_migrations (filename, checksum) values (%s, %s)",
                    (path.name, digest),
                )
            applied.append(path.name)
            if verbose:
                print(f"  + {path.name}")

    return applied


def check() -> dict[str, int | None]:
    """Tablankenti sorszam. None = a tabla nem letezik (migracio hianyzik)."""
    counts: dict[str, int | None] = {}
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                select table_name from information_schema.tables
                 where table_schema = 'public'
            """)
            existing = {row["table_name"] for row in cur.fetchall()}

        for table in TABLES:
            if table not in existing:
                counts[table] = None
                continue
            with conn.cursor() as cur:
                cur.execute(f"select count(*) as n from {table}")
                counts[table] = cur.fetchone()["n"]
    return counts


def server_info() -> dict[str, Any]:
    rows = query("select version() as version, current_database() as db, now() as now")
    return rows[0] if rows else {}


def migrations_adat() -> list[dict[str, Any]]:
    """Az alkalmazott migraciok listaja, fajlnev szerint (webui F10,
    'Diagnosztika' -- a `schema_migrations` a `migrate()` sajat naploja)."""
    return query("select filename, applied_at from schema_migrations order by filename")


def feedback_watermark_adat() -> list[dict[str, Any]]:
    """A feedback-import allasa kuldo-CSV-nkent (webui F10, 'Diagnosztika').

    A `feedback.py` ezt hasznalja az inkrementalis olvasashoz -- itt csak
    megmutatjuk, hol tart, nem irjuk."""
    return query(
        "select file, last_ts, last_row, updated_at from feedback_watermark "
        "order by file"
    )


def suppression_reasons() -> list[str]:
    """A `suppression.reason` engedelyezett ertekei.

    A CHECK CONSTRAINT (001_init.sql) az egyetlen hely, ahol ez a lista le
    van irva -- innen olvassuk vissza, nem masoljuk at kezzel egy masodik
    Python listaba (az `/api/meta`-nak ezt kell mutatnia, es egy kezi masolat
    csendben elavulna, ha egy uj migracio bovitene a listat).
    """
    rows = query(
        "select pg_get_constraintdef(oid) as def from pg_constraint "
        "where conname = 'suppression_reason_check'"
    )
    if not rows:
        return []
    # Postgres a CHECK (reason in (...))-t `= ANY (ARRAY['a'::text, ...])`
    # alakra normalizalja -- innen szedjuk ki az idezojelbe zart ertekeket.
    return re.findall(r"'([^']*)'", rows[0]["def"])
