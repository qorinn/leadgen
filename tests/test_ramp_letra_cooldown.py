"""A 2026-09-10-i harom valtoztatas orzese.

Mindharom NEMA hiba ellen keszult: a rendszer mukodik, a levelek kimennek,
csak valami csendben nem tortenik meg.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

import pytest

_KULDO = Path(__file__).resolve().parent.parent / "cold-email-starter"
if str(_KULDO) not in sys.path:
    sys.path.insert(0, str(_KULDO))


class TestRampBepotlas:
    """⚠️ ELES ESET (2026-09-10): a felhasznalo harom egymast koveto napon
    kuldott (09-07/08/09), a napi keret megis 15-on allt es a `clean_days`
    0 volt. Az ok: az `evaluate_ramp` CSAK akkor fut, ha valaki elinditja a
    `deliverability.py`-t, es az utolso futas 09-05 volt.

    Nema hiba: a levelek kimentek, a riport helyes volt, csak a keret nem
    nott -- es semmi nem jelezte, azon kivul, hogy a szam nem valtozott.
    """

    def test_a_bepotlas_letezik_es_a_lezart_napokat_nezi(self):
        import limits

        forras = inspect.getsource(limits.ramp_bepotlas)
        assert "tegnap" in forras, "a bepotlas nem zarja ki a mai napot"
        assert "timedelta(days=1)" in forras

    def test_a_MAI_napot_NEM_ertekeli(self):
        """A kuldesi ablak 17:00-ig tart, es a bounce-ok kesobb erkeznek.
        Egy felig kesz nap "tisztakent" beszamitva hamis biztonsagot adna."""
        import datetime

        import limits
        import store

        latott = []
        eredeti = limits.evaluate_ramp
        try:
            limits.evaluate_ramp = lambda **kw: latott.append(kw.get("nap")) or {}
            limits.ramp_bepotlas(lambda nap: {"sent": 0, "bounces_reputation": 0,
                                              "rejects": 0}, verbose=False)
        finally:
            limits.evaluate_ramp = eredeti
        ma = store.today()
        assert ma not in latott, "a bepotlas a MAI napot is ertekelte"

    def test_a_lancban_a_GUARDS_UTAN_van(self):
        """A guards frissiti a `bounces.csv`-t, amibol a ramp szamol.
        Elotte futva egy rossz napot "tisztanak" vennenk."""
        from leadgen import schedule

        nevek = [l.nev for l in schedule.lepesek()]
        assert nevek.index("guards") < nevek.index("ramp")

    def test_a_ramp_lepes_NEM_kuld_es_nem_nyit_IMAP_ot(self):
        """A KODOT nezzuk, nem a szoveget: a docstring eppen azt magyarazza,
        miert nem serul a "`--live`-ot ember inditja" szabaly -- egy sima
        string-kereses a sajat magyarazatunkon bukna el."""
        import ast

        from leadgen import send

        fa = ast.parse(inspect.getsource(send.ramp_futtat).lstrip())
        fv = fa.body[0]
        # A docstring a fuggveny torzsenek ELSO utasitasa. Az
        # `ast.get_docstring` normalizalja a behuzast, ezert a NYERS
        # csomopontot kell kihagyni, nem a tisztitott szoveget.
        torzs = fv.body[1:] if (fv.body and isinstance(fv.body[0], ast.Expr)
                                and isinstance(fv.body[0].value, ast.Constant)
                                and isinstance(fv.body[0].value.value, str)) else fv.body
        szovegek = {n.value for stmt in torzs for n in ast.walk(stmt)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        assert "--ramp-only" in szovegek
        assert not any("--live" in sz for sz in szovegek), \
            "a ramp-lepes eles kuldest inditana"


class TestLetra:
    """A 3. level 2026-09-10 ota nem megy ki (felhasznaloi dontes)."""

    def test_a_letra_KET_fokbol_all(self):
        import templates

        assert [nev for nev, _, _ in templates.LADDER] == ["cold", "follow_up_1"]

    def test_a_harmadik_level_SZOVEGE_megmarad(self):
        """A visszakapcsolas igy egyetlen sor, es a mar KIKULDOTT harmadik
        levelek nyoma sem valik ertelmezhetetlenne."""
        import templates

        assert len(templates.CAMPAIGNS["ops_pain"]) == 3

    def test_a_build_plan_a_LADDER_bol_olvas(self):
        """⚠️ 2026-09-10-IG NEM IGY VOLT, es a CLAUDE.md kulon jelezte: "a
        `templates.LADDER` konstans jelenleg deklarativ: a `build_plan` nem
        olvassa". Aki a LADDER-t rovidítette, azt hitte, kevesebb level megy
        ki -- kozben semmi nem valtozott."""
        import sender

        forras = inspect.getsource(sender.build_plan)
        assert "_kovetkezo_fok" in forras
        assert "follow_up_2" not in forras, \
            "a build_plan meg mindig bedrotozva ismeri a fokokat"

    @pytest.mark.parametrize("fok,vart_kovetkezo", [
        ("cold", "follow_up_1"),
        ("follow_up_1", None),      # ez volt az utolso fok
        ("follow_up_2", None),      # regi adat: mar eddig is "done"
    ])
    def test_a_kovetkezo_fok(self, fok, vart_kovetkezo):
        import sender

        kov = sender._kovetkezo_fok(fok)
        assert (kov[1] if kov else None) == vart_kovetkezo

    def test_a_mar_kikuldott_harmadik_level_done_marad(self):
        """A `_stage_of` a `sent.csv` template mezoibol dolgozik -- a regi
        `follow_up_2` sorokat tovabbra is fel kell ismernie."""
        import sender

        sorok = [{"email": "a@b.hu", "ts": "2026-08-01T10:00:00",
                  "template": "cold"},
                 {"email": "a@b.hu", "ts": "2026-08-06T10:00:00",
                  "template": "follow_up_1"},
                 {"email": "a@b.hu", "ts": "2026-08-11T10:00:00",
                  "template": "follow_up_2"}]
        assert sender._stage_of("a@b.hu", sorok)[0] == "done"


class TestCooldown:
    def test_a_not_now_365_nap_de_MARAD_cooldown(self):
        """⚠️ SZANDEKOSAN NEM SUPPRESSION. Egy ev mulva a helyzetuk mas
        lehet; a megorzo leadmodell szerint visszafordithatatlan tiltas csak
        leiratkozas, negativ valasz, hard bounce, meglevo ugyfel es kezi
        tiltas lehet."""
        from leadgen import classify

        assert classify._COOLDOWN_NAPOK["not_now"] == 365

    def test_az_auto_reply_MARAD_rovid(self):
        """Az out-of-office nem elutasitas, hanem idozitesi pech."""
        from leadgen import classify

        assert classify._COOLDOWN_NAPOK["auto_reply"] == 14

    def test_a_valasz_MAS_CIMROL_is_megtalalja_a_ceget(self):
        """⚠️ EZ A TESZT EGY MERT HIBAT OROZ. Het `not_now` valaszbol NEGY
        ugy erkezett, hogy a valaszolo cime NEM az volt, amire irtunk
        (`info@ceg.hu` -> `nev@ceg.hu`). Azok a cegek COOLDOWN NELKUL
        maradtak, tehat a dontes rajuk nem ervenyesult volna."""
        from leadgen import classify

        forras = inspect.getsource(classify._kovetkezmeny)
        assert "normalized_domain = %s" in forras, \
            "nincs domain-visszaeses -- a mas cimrol jott valasz elveszne"
        assert "blocklist.is_platform" in forras, \
            "a gmail.com-rol jott valasz minden gmailes ceget eltalalna"

    def test_a_UI_CIMKE_a_konstansbol_jon(self):
        """⚠️ ELES HIBA (2026-09-10): a cooldown 90-rol 365 napra valtozott,
        de a felulet tovabbra is "90 nap cooldown"-t irt -- a szam be volt
        drotozva a cimke SZOVEGEBE (`report._REPLY_LABEL`).

        A felhasznalo a badge-en vette eszre. Ez ugyanaz a hiba-osztaly, mint
        a frontendbe drotozott uzleti lista, csak egy szinttel beljebb: a
        Python "egy igazsag" ugyan, de KET helyen allt. Nem dob hibat, es a
        felulet magabiztosan mutatja a regi szamot.
        """
        from leadgen import classify, report

        for kulcs in ("not_now", "auto_reply"):
            napok = classify._COOLDOWN_NAPOK[kulcs]
            assert f"{napok} nap" in report._REPLY_LABEL[kulcs], (
                f"a(z) {kulcs!r} cimkeje nem a konstansbol szamol: "
                f"{report._REPLY_LABEL[kulcs]!r}")

    def test_a_meta_vegpont_is_a_frisset_adja(self):
        """A felulet a `/api/meta`-bol veszi a cimket -- a lancnak vegig
        egy forrasbol kell taplalkoznia."""
        from fastapi.testclient import TestClient

        from leadgen import classify
        from webui.api.main import app

        adat = TestClient(app).get("/api/meta").json()
        cimkek = {o["kulcs"]: o["cimke"] for o in adat["valasz_osztalyok"]}
        napok = classify._COOLDOWN_NAPOK["not_now"]
        assert f"{napok} nap" in cimkek["not_now"]
