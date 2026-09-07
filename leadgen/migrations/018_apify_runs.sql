-- 018: a KIFIZETETT Apify-futasok nyilvantartasa.
--
-- ⚠️ MIERT KELL EZ -- HAROM ELES ESET UGYANARRA A MINTARA:
--
--   2026-09-04, 09-06: az actor lefutott, a talalatokat kifizettuk, es a
--       DB-iras szallt el. (Ezt a `sources` tabla `discovered` allapota
--       mentette meg -- lasd `maps.potlas()`.)
--   2026-09-07: az actor lefutott, kifizettuk, es MAG A LETOLTES szallt el.
--       Itt a `sources` tablaba SEMMI nem kerult be, tehat a fenti mentoov
--       sem fogta meg: 15 ceg egy datasetben maradt, es semmi nem tudott
--       rola. Ugyanaznap egy MASIK futas arvan maradt (az inditas valasza
--       nem ert vissza), es arrol meg annyit sem tudtunk, hogy letezik.
--
-- A kozos tanulsag: a `sources` tabla csak azt orzi meg, ami MAR ATJOTT a
-- halozaton. Ami kifizetve, de meg az Apify-nal all, arrol eddig semmilyen
-- nyomunk nem volt -- csak a napi naplo szovegeben, amit senki nem olvas.
--
-- Ez a tabla a FIZETES pillanataban keletkezik (a futas elindult), nem a
-- sikeres letolteskor. Az `imported_at` mondja meg, hogy az adat tenyleg
-- megerkezett-e. Ami itt van, de `imported_at is null`, azt az
-- `ingest potlas` behozza -- letoltes UJRA FIZETES NELKUL.

create table if not exists apify_runs (
  run_id       text primary key,
  dataset_id   text not null,
  actor        text not null,
  engine_key   text not null,
  term         text,
  location     text,
  started_at   timestamptz not null default now(),
  imported_at  timestamptz,
  items        integer
);

-- A potlas munkalistaja: ami kifizetve, de meg nem jott at.
create index if not exists apify_runs_behozando_idx
    on apify_runs (started_at)
 where imported_at is null;

comment on table apify_runs is
  'Elinditott (= kifizetett) Apify-futasok. Az `imported_at is null` sorok '
  'adata meg az Apify-nal all; az `ingest potlas` hozza be, ujra fizetes nelkul.';
