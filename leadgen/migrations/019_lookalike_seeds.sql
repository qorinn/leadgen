-- 019: a lookalike-kereses MAGJAI -- iparag es keresokifejezesek egy
-- mar azonositott ops_pain fajdalombol.
--
-- MIERT KELL TABLA, ES MIERT NEM SZAMOLJUK UJRA MINDEN FUTASNAL:
--
-- A keresokifejezeseket AI szarmaztatja (`leadgen/lookalike.py`). Az
-- AI-hivas olcso, de a KIMENETE NEM DETERMINISZTIKUS -- ugyanarra a
-- fajdalomra holnap "mezogazdasagi gepszerviz Kecskemet" helyett
-- "agrargep szerviz Kecskemet" johetne ki.
--
-- Ez onmagaban nem baj, de a `source_runs` dedup a KIFEJEZES SZOVEGERE
-- kulcsol: "mar kerestunk erre?" Egy elmozdult kifejezes uj keresesnek
-- latszana, es UJRA KIFIZETNENK gyakorlatilag ugyanazokat a cegeket.
-- Pontosan az a hiba, ami ellen a `source_runs` keszult (005), csak egy
-- szinttel feljebb.
--
-- Ezert a mag egyszer keletkezik, es utana STABIL marad. Ujraszamolas
-- kimondott dontes (`--ujraszamol`), nem mellekhatas.

create table if not exists lookalike_seeds (
  id            uuid primary key default gen_random_uuid(),
  -- Melyik ceg fajdalmabol szarmazik. A ceg torlese ne vigye magaval a
  -- magot: a kereses akkor is ervenyes marad.
  company_id    uuid references companies(id) on delete set null,
  -- A FORRAS fajdalom, szo szerint -- hogy kesobb vissza lehessen nezni,
  -- mibol lett ez a kereses.
  pain          text not null,
  iparag        text not null,
  -- A problema UGY megfogalmazva, hogy az egesz iparagra igaz legyen.
  -- ⚠️ EZ NEM ALLITAS EGY KONKRET CEGROL. A levelben csak altalanos
  -- megfigyeleskent jelenhet meg ("Szervizeknel gyakran latom, hogy...").
  problema      text,
  -- A szarmaztatott Google-keresesek.
  keresesek     jsonb not null default '[]'::jsonb,
  -- 0.0-1.0: mennyire biztos az AI az iparag-besorolasban.
  bizonyossag   numeric,
  model         text,
  -- Ember kapcsolhatja ki, ha a kereses rossz cegeket hoz.
  aktiv         boolean not null default true,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),

  -- Egy ceg fajdalmabol egy mag. Ujrafuttatas frissit, nem duplikal.
  constraint lookalike_seeds_ceg_uniq unique (company_id, pain)
);

create index if not exists lookalike_seeds_aktiv_idx
    on lookalike_seeds (created_at) where aktiv;

comment on table lookalike_seeds is
  'Az ops_pain fajdalmaibol szarmaztatott iparag + Google-keresesek. '
  'Szandekosan STABIL: az ujraszamolas kimondott dontes, kulonben az '
  'elmozdulo kifejezesek miatt ujra fizetnenk ugyanazokert a cegekert.';
