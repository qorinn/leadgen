-- 016: a domain-feloldas probalkozasainak szamlaloja.
--
-- MIERT KELL:
--
-- A `resolve_pending()` munkalistaja eddig egyetlen feltetelbol allt: "nincs
-- domainje es `error` allapotban van". Ez azt jelentette, hogy egy feloldhatatlan
-- ceg MINDEN NAP ujra lekerdezodott -- fizetos Google Maps hivassal, orokre.
--
-- Merve (2026-09-06): 5 ceg ragadt be igy 2026-08-22 ota. Ezek nevebol
-- (`24/7 Hungary Zrt.`, `BP BSC`) elvileg sem azonosithato a cegoldal, tehat a
-- kovetkezo probalkozas ugyanazt az eredmenyt adja, mint az elozo huszonot.
-- A kar nem is elsosorban a penz (~$0.025/nap), hanem hogy a naplo minden
-- reggel ugyanazt az ot kudarcot irja ki, es ez elnyomja a VALODI uj munkat.
--
-- A szamlalo nem "feladas": a `--retry-failed` kapcsolo nullazza. Erre azert
-- van szukseg, mert a feloldas logikaja valtozik (1 lepcsorol 5-re bovult), es
-- egy jovobeli javitas kulonben soha nem erne el ezeket a cegeket.

alter table companies
  add column if not exists resolve_attempts integer not null default 0;

comment on column companies.resolve_attempts is
  'Hany domain-feloldasi kiserlet futott le sikertelenul. A munkalista egy '
  'felso hatar felett kihagyja a ceget; a `resolve-domains --retry-failed` nullaz.';
