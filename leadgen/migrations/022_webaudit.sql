-- 022_webaudit.sql — weboldal-audit (SEO-hiany / elavult oldal / hianyzo
-- uzleti funkciok), 2026-09-11.
--
-- MI EZ: a `web_audit` engine Google-keresessel hozza be a cegeket (az elso
-- KET talalati oldal), majd a MAR LETOLTOTT HTML-bol eldonti, hogy melyik
-- problemaval lehet oket megkeresni. Harom kampanyra oszt:
--
--   seo        -> `seo_gap`        a 2. talalati oldalon van + on-page hianyok
--   modern     -> `web_modern`     elavult oldal (nem mobilbarat, legacy jelek)
--   funkciok   -> `web_funkciok`   nincs ajanlatkero / kalkulator / foglalas
--
-- MIERT KELL OSZLOP, ES MIERT PONT EZ A NEGY:
--
--   audit_angle      -- melyik szog nyert. Ez donti el a KAMPANYT, tehat a
--                       level szoveget is. Emberileg ellenorizhetonek kell
--                       lennie, hogy miert azt kapta.
--   audit_evidence   -- a SZO SZERINTI bizonyitek, amit az ember atnez
--                       (ugyanaz a szerep, mint a `dev_evidence`-e a 8.2-ben).
--   audit_signals    -- MINDEN megtalalt jel, kategoriankent. Nem csak a
--                       nyertes szog: ha kesobb masik kampany kell, ez mar
--                       megvan, ujra-letoltes nelkul.
--   audit_bonus      -- ⚠️ KULON OSZLOP, ES NEM A `signal_score`-BA IRVA.
--                       A `signal_score` KUMULATIV: `signal_score + 15`
--                       alakban irva minden ujrafuttatas ujra hozzaadna, es
--                       a rangsor csendben elromlana. Ugyanaz a minta, mint
--                       a `financial_bonus`-nal: regi le, uj fel.
--   audit_checked_at -- a batch-eles kulcsa (`where audit_checked_at is null
--                       limit N`), ugyanugy, ahogy a 8.2 es a 8.3 lepese.

alter table companies
  add column if not exists audit_angle      text,
  add column if not exists audit_evidence   text,
  add column if not exists audit_signals    jsonb,
  add column if not exists audit_bonus      numeric not null default 0,
  add column if not exists audit_checked_at timestamptz;

-- Elgepelt szog csendben kiesne a riportbol -- ugyanaz az indok, mint a
-- `companies_dev_state_check`-nel (008).
do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'companies_audit_angle_check') then
    alter table companies add constraint companies_audit_angle_check
      check (audit_angle is null or audit_angle in ('seo', 'modern', 'funkciok'));
  end if;
end $$;

-- A meg nem auditalt cegek gyors megtalalasa (batch-elt futas).
create index if not exists companies_audit_unchecked
  on companies (first_seen_at)
  where audit_checked_at is null;

comment on column companies.audit_signals is
  'Minden megtalalt audit-jel kategoriankent (seo/modern/funkciok), nem csak '
  'a nyertes szoge. Egy kesobbi kampany igy ujra-letoltes nelkul valaszthat.';
