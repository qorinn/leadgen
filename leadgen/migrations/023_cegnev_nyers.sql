-- 023_cegnev_nyers.sql — a cegnev EREDETI alakja, 2026-09-15.
--
-- MIERT KELL: a `companies.company_name` mezot tobb lepes is felulirja (a
-- SERP-cim, majd az `enrich.cegnev_a_crawlbol`, mostantol pedig az
-- AI-tisztitas). Ha nem tartjuk meg, hogy MIBOL lett a mai nev:
--
--   * nem tudjuk, melyik ceget tisztitottuk mar meg (minden futas ujra
--     fizetne egy AI-hivast ugyanarra a nevre),
--   * nem lehet visszanezni, hogy a tisztitas rontott-e,
--   * egy javitott tisztito-logika nem tud ujra nekifutni az EREDETI
--     szovegnek -- csak a sajat korabbi kimenetenek, ami mar informaciot
--     vesztett.
--
-- Ugyanaz a minta, mint a `sources.raw_signal->title_clean`-nel a
-- pozicio-cimeknel: a nyers adat megmarad a szarmaztatott mellett.
alter table companies
  add column if not exists name_raw text;

comment on column companies.name_raw is
  'A cegnev ugy, ahogy a forras adta (SERP-cim / Maps). A company_name ebbol '
  'szarmazik; ha ki van toltve, a nev-tisztitas mar lefutott.';
