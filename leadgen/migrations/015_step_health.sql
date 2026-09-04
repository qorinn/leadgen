-- 015_step_health.sql — a napi lanc lepeseinek egeszsege, 2026-09-04
--
-- ELOZMENY: az `ingest` lepes tobb egymast koveto napon elszallt (elobb
-- Apify-timeout, majd egy Supabase-kapcsolat megszakadasa fel-inzertes
-- kozben). Egyik eset sem allitotta meg a lancot -- helyesen, hiszen ez
-- SZANDEKOS viselkedes (lasd schedule.py fejlece: "egy kulso szolgaltatas
-- kimaradasa ne essen ki egy egesz napot"). A hiba csak a naplofajlban
-- latszott, amit senki nem olvas naponta.
--
-- EZ A TABLA NEM UJ RIASZTAS-TIPUS, hanem a MEGLEVO harom
-- (leadgen/alerts.py fejlece) mellett a NEGYEDIK mod, ahogy a rendszer
-- csendben elromolhat: "a napi lanc egyik lepese ujra es ujra elszall".
--
-- SZANDEKOSAN NEM TAROLJUK A TELJES HIBASZOVEGET. A `_futtat()` a
-- gyerekfolyamat stdout/stderr-jet a SZULO folyamatnak oroklve hagyja
-- (PYTHONUNBUFFERED miatt ez a naplofajlba folyik elo idobelyeggel) --
-- ha itt is elkapnank es tarolnank, ket masolat lenne ugyanarrol,
-- es a DB-beli valna elavulttá, ha valaki csak a naplot nezi at.
create table if not exists step_health (
  step                 text primary key,
  consecutive_failures integer not null default 0,
  last_ok_at           timestamptz,
  last_fail_at         timestamptz,
  updated_at           timestamptz not null default now()
);
