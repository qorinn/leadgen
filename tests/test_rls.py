"""Row-Level Security minden public tablan.

MIERT VAN ITT TESZT (CLAUDE.md: "csak a nema hibakra irunk tesztet"):

⚠️ EZ NEM ELMELETI KOCKAZAT VOLT. A Supabase 2026-09-06-an riasztott, es a
meres igazolta: harom tablan (`step_health`, `apify_runs`, `lookalike_seeds`)
nem volt bekapcsolva az RLS, az `anon` szerepnek viszont
SELECT/INSERT/UPDATE/DELETE/TRUNCATE joga volt rajuk. Az anon kulcs
SZANDEKOSAN publikus (bongeszobe valo) -- vagyis a projekt URL-jevel barki
olvashatta es TOROLHETTE volna ezeket a sorokat.

A HIBA NEMA VOLT: a `db migrate` lefutott, a rendszer mukodott, a tesztek
zoldek voltak. A hiany egyedul a szolgaltato riasztasabol derult ki, hetekkel
kesobb.

Az ok szimpla emberi mulasztas: a 006-os migracio bekapcsolta az RLS-t minden
AKKOR letezo tablara, a 007/010/012 kovette a mintat -- a 015/018/019 nem.
Egy uj tabla letrehozasakor errol semmi nem emlekeztetett.

EZ A TESZT AZ EMLEKEZTETO. Uj tabla eseten AZONNAL elbukik, nem hetekkel
kesobb egy emailben.
"""
from __future__ import annotations

from leadgen import db

# A `postgres` szerep a tablak TULAJDONOSA, es megkeruli az RLS-t (nincs
# `force row level security`) -- a scrapert tehat nem erinti. A vedelem az
# `anon` / `authenticated` szerep ellen szol, amit a Supabase alapbol
# felruhaz minden joggal.
_VESZELYES_SZEREPEK = ("anon", "authenticated")


def _public_tablak() -> list[dict]:
    return db.query("""
        select c.relname as tabla, c.relrowsecurity as rls
          from pg_class c
          join pg_namespace n on n.oid = c.relnamespace
         where n.nspname = 'public' and c.relkind = 'r'
         order by c.relname
    """)


def test_minden_public_tablan_van_rls():
    """RLS bekapcsolva + NULLA policy = teljes tiltas az anon szerepnek."""
    hianyzik = [r["tabla"] for r in _public_tablak() if not r["rls"]]
    assert not hianyzik, (
        "ezeken a tablakon NINCS row-level security, az anon kulcs pedig "
        f"publikus -- barki olvashatja es torolheti oket: {hianyzik}\n"
        "  Javitas: uj migracio `alter table <nev> enable row level security;`")


def test_egyetlen_tabla_sem_ad_policyt_az_anonnak():
    """⚠️ AZ RLS ONMAGABAN KEVES. Egy megengedo policy (`using (true)`)
    visszanyitna a lyukat, es a Supabase riasztasa NEM szolna, mert az csak
    a bekapcsolt RLS-t nezi.

    A rendszerben SEMMILYEN policy nem indokolt: a scraper tulajdonoskent
    csatlakozik, a leiratkozo oldal pedig `security definer` fuggvenyen at
    dolgozik (006-os migracio), nem kozvetlen tabla-hozzaferessel.
    """
    policyk = db.query("""
        select tablename, policyname, roles::text as roles
          from pg_policies where schemaname = 'public'
    """)
    gyanus = [p for p in policyk
              if any(sz in (p["roles"] or "") for sz in _VESZELYES_SZEREPEK)
              or "public" in (p["roles"] or "")]
    assert not gyanus, (
        "van policy, ami az anon/authenticated szerepnek ad hozzaferest: "
        f"{[(p['tablename'], p['policyname']) for p in gyanus]}")


def test_a_migraciok_kovetik_a_mintat():
    """Minden `create table` mellett legyen `enable row level security`.

    A DB-ellenorzes csak azt latja, ami MOST all. Ez a teszt a FORRASBAN
    nezi, hogy a minta kovetve van-e -- igy egy friss klonon (ures DB) is
    kiderul a hiany, nem csak az elesen.
    """
    import re
    from pathlib import Path

    mappa = Path(__file__).resolve().parent.parent / "leadgen" / "migrations"
    szoveg = "\n".join(p.read_text(encoding="utf-8")
                       for p in sorted(mappa.glob("*.sql")))
    letrehozott = set(re.findall(
        r"create table if not exists\s+(\w+)", szoveg, re.I))
    rls_kapott = set(re.findall(
        r"alter table\s+(\w+)\s+enable row level security", szoveg, re.I))

    hianyzik = sorted(letrehozott - rls_kapott - {"schema_migrations"})
    assert not hianyzik, (
        "ezekhez a tablakhoz nincs `enable row level security` egyetlen "
        f"migracioban sem: {hianyzik}")
