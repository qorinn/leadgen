-- 021: RLS a kimaradt tablakra.
--
-- ⚠️ VALODI KITETTSEG VOLT, nem elmeleti. A Supabase 2026-09-06-an riasztott,
-- es a merés igazolta: az `anon` es `authenticated` szerepnek
-- SELECT/INSERT/UPDATE/DELETE/TRUNCATE joga volt mind a harom tablara, RLS
-- nelkul pedig nincs mogotte semmi. Az anon kulcs SZANDEKOSAN publikus
-- (bongeszobe valo), tehat a projekt URL-jevel barki olvashatta -- es
-- torolhette -- volna ezeket a sorokat.
--
-- MIERT MARADT KI HAROM TABLA: a 006-os migracio bekapcsolta az RLS-t minden
-- AKKOR LETEZO tablara, es a 007 / 010 / 012 kovette a mintat az ujaknal.
-- A 015 (`step_health`), a 018 (`apify_runs`) es a 019 (`lookalike_seeds`)
-- viszont elfelejtette. Semmi nem jelezte: a `db migrate` lefutott, a
-- rendszer mukodott, es a hiany csak a szolgaltato riasztasabol derult ki.
--
-- ⚠️ EZ NEM EGYSZERI JAVITAS, HANEM MINTAKOVETES. Egy tesztsor
-- (`test_minden_public_tablan_van_rls`) mostantol MINDEN public tablat
-- ellenoriz, tehat a kovetkezo uj tabla mar a fejlesztes kozben elbukna,
-- nem hetekkel kesobb egy emailben.
--
-- A SCRAPERT EZ NEM ERINTI: `postgres` szerepkorrel csatlakozik, ami a tablak
-- TULAJDONOSA, a tulajdonos pedig megkeruli az RLS-t (nincs `force row level
-- security`). RLS bekapcsolva + NULLA policy = teljes tiltas az
-- `anon`/`authenticated` szerepnek.

alter table step_health     enable row level security;
alter table apify_runs      enable row level security;
alter table lookalike_seeds enable row level security;
