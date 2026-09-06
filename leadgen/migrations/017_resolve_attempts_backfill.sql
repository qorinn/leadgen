-- 017: a mar bizonyitottan feloldhatatlan cegek szamlalojanak feltoltese.
--
-- A 016 hozta letre a `resolve_attempts` oszlopot, `default 0` ertekkel. Ez az
-- UJ cegekre helyes, a MAR BERAGADTAKRA viszont nem: azok 2026-08-22 ota
-- minden nap lefutottak es minden nap elbuktak -- a szamlalo nullarol inditasa
-- ujabb harom fizetos korre kuldene oket, hogy ugyanoda erjenek.
--
-- A `status_note = 'Maps-feloldas sikertelen'` a REGI kod szovege (az uj mar
-- '(N. kiserlet)' alakban ir). Vagyis ez a feltetel pontosan azokat a sorokat
-- fogja meg, amiket a szamlalo bevezetese ELOTT irtunk -- se tobbet, se
-- kevesebbet.
--
-- Ez NEM vegleges kizaras: a `resolve-domains --retry-failed` nullazza a
-- szamlalot, es a ceg visszakerul a munkalistaba.

update companies
   set resolve_attempts = 3
 where normalized_domain is null
   and campaign = 'ops_pain'
   and status = 'error'
   and status_note = 'Maps-feloldas sikertelen';
