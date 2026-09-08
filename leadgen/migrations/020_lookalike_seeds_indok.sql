-- 020: az ELUTASITOTT magok is nyomot hagynak.
--
-- ⚠️ ELES MERES (2026-09-08, az elso ket futas): az elso kor 15 fajdalmat
-- nezett meg, ebbol 7-bol lett mag es 8-at elutasitott (nem KKV, tiltott
-- iparag, bizonytalan besorolas). A masodik futas UGYANAZT A 8-AT UJRA
-- feldolgozta -- mert csak a SIKERES magok hagytak nyomot.
--
-- A kar ketszeres, es mindketto nema:
--   1. minden napi lanc ujra kifizetne ugyanazokat az AI-hivasokat;
--   2. a lepes egyre lassabb lenne (merve: 20 hivas > 2 perc), es a lanc
--      tobbi lepese emiatt csuszna.
--
-- Ugyanaz a minta, mint a `source_runs`-nal (005) es az `apify_runs`-nal
-- (018): amit egyszer eldontottunk, azt ne dontsuk el megegyszer penzert.
-- Az elutasitas is DONTES.

alter table lookalike_seeds add column if not exists indok text;

-- Az elutasitott magnal nincs iparag, ezert a NOT NULL nem tarthato.
alter table lookalike_seeds alter column iparag drop not null;

comment on column lookalike_seeds.indok is
  'Miert nem lett ebbol a fajdalombol kereses. Ha kitoltott, a sor egy '
  'ELUTASITAS nyoma: aktiv=false, ures keresesek. Azert kell, hogy a '
  'kovetkezo futas ne fizesse ki ujra ugyanazt az AI-hivast.';
