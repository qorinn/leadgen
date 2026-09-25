"""Az export visszafordithatatlan kapuinak tesztjei."""
import pytest
from types import SimpleNamespace

from leadgen import export


def _row(campaign: str) -> dict:
    return {
        "email": "info@pelda.invalid",
        "company": "Pelda Kft.",
        "campaign": campaign,
        "lead_source_type": "profession",
        "lead_source_url": "https://profession.hu/allas/123",
        "contact_source_url": "https://pelda.invalid/kapcsolat",
        "source_url": "https://profession.hu/allas/123",
        "local_check": "pass",
        "verify_result": "valid",
        "signal_score": 50,
        "company_id": "company-1",
        "contact_id": "contact-1",
    }


def _setup(monkeypatch, *, inflight=None, candidates=None):
    inflight = list(inflight or [])
    candidates = list(candidates or [])

    def fake_query(sql, params=None):
        if sql == export.SQL_INFLIGHT:
            return inflight
        if sql == export.SQL_NEW:
            return candidates
        if "select email, verify_result" in sql:
            return [{"email": r["email"], "verify_result": "valid",
                     "local_check": "pass"} for r in candidates]
        raise AssertionError(f"varatlan SQL: {sql[:80]}")

    monkeypatch.setattr(export.db, "query", fake_query)
    monkeypatch.setattr(export, "_dnc_emails", lambda: set())
    monkeypatch.setattr(export.config, "EMAIL_VALIDATION", "off")
    monkeypatch.setattr(
        export.validate, "ensure_verified",
        lambda *a, **k: SimpleNamespace(lekerdezve=0, cache_talalat=0,
                                        helyi_bukas=0),
    )


def test_followup_nelkul_a_sent_sor_nem_kerul_vissza_a_leads_csv_be():
    """A mar kikuldott lead lezart elozmeny, nem ujabb kuldemeny alapja."""
    assert "where o.status = 'queued'" in export.SQL_INFLIGHT
    assert "'sent'" not in export.SQL_INFLIGHT


def test_ures_kampany_nem_esik_vissza_alap_sablonra(monkeypatch):
    _setup(monkeypatch, candidates=[_row("")])
    rows, stats, queued, _ = export.collect()
    assert rows == [] and queued == []
    assert stats.skipped_campaign == 1
    assert "(ures)" in stats.blocked_campaigns


def test_nem_jovahagyott_folyamatban_levo_kampany_sem_exportalodik(monkeypatch):
    """A kapu a FOLYAMATBAN LEVO leadre is all, nem csak az ujakra.

    (Peldakampany: `dead_dev` -- 2026-09-07-ig itt az `ops_pain` allt, de az
    azota jovahagyottra valtott. A teszt targya nem a konkret kampany, hanem
    hogy a jova nem hagyott sablon a `leads.csv`-be sem kerulhet be.)
    """
    _setup(monkeypatch, inflight=[_row("dead_dev")])
    rows, stats, _, _rel = export.collect()
    assert rows == []
    assert stats.skipped_campaign == 1


def test_a_webshop_growth_vazlat_nem_exportalodik(monkeypatch):
    """A 8.3 sablon szovege a felhasznaloe -- amig at nem irja, nem megy ki."""
    _setup(monkeypatch, candidates=[_row("webshop_growth")])
    rows, stats, queued, _ = export.collect()
    assert rows == [] and queued == []
    assert "webshop_growth" in stats.blocked_campaigns


# ─── A mar sorban allo (queued) cim ujra-validalasa (2026-09-04) ───────────


def _inflight_row(outreach_status: str, verify_result: str = "valid") -> dict:
    row = _row("agency_partner")
    row.update({
        "outreach_status": outreach_status,
        "outreach_id": "outreach-1",
        "verify_result": verify_result,
    })
    return row


def test_a_queued_cim_ujra_validalodik_es_felszabadul_ha_ervenytelen(monkeypatch):
    """ELES ESET: a `hello@airanking.pro` 2026-09-01-en allt sorba, MIELOTT
    az EMAIL_VALIDATION=full bekapcsolt volna. A regi kod a mar sorban allo
    cimeket SOSEM validalta ujra -- a lead minden exportnal validacio
    nelkul kerult vissza a leads.csv-be, amig ki nem ment es visszapattant.

    Ezt a tesztet a `hello@airanking.pro` VALODI, elesben megfigyelt esete
    inditotta.
    """
    _setup(monkeypatch, inflight=[_inflight_row("queued", verify_result="invalid")])
    monkeypatch.setattr(export.config, "EMAIL_VALIDATION", "full")
    monkeypatch.setattr(export.validate, "kikuldheto", lambda *a, **k: (False, "invalid"))

    rows, stats, _queue, to_release = export.collect()

    assert rows == [], "egy ervenytelenre validalt cim nem kerulhet a leads.csv-be"
    assert stats.released_invalid == 1
    assert to_release == ["outreach-1"], \
        "a felszabaditando outreach-sor azonositoja hianyzik"


def test_a_sent_cimet_nem_validaljuk_ujra(monkeypatch):
    """A MAR KIKULDOTT cimekhez nem nyulunk -- ott a bounce-eszleles
    (guards.py) a helyes vedelmi reteg, nem egy utolagos Reoon-hivas."""
    _setup(monkeypatch, inflight=[_inflight_row("sent", verify_result="invalid")])
    monkeypatch.setattr(export.config, "EMAIL_VALIDATION", "full")
    monkeypatch.setattr(export.validate, "kikuldheto",
                        lambda *a, **k: (_ for _ in ()).throw(
                            AssertionError("egy 'sent' sort nem szabad validalni")))

    rows, stats, _queue, to_release = export.collect()

    assert len(rows) == 1
    assert stats.released_invalid == 0
    assert to_release == []


def test_a_release_csak_meg_ki_nem_kuldott_sort_zar_le():
    """A `_release()` a `status = 'queued'` felteteltel a WHERE-ben --
    egy `sent` outreach-sorhoz akkor sem nyulhatna, ha valahogy odakerulne
    az azonositoja."""
    import inspect
    forras = inspect.getsource(export._release)
    assert "status = 'queued'" in forras

# ═══════════════════════════════════════════════════════════════════════════
#  ELONEZET JOVAHAGYAS NELKUL  (2026-09-15)
# ═══════════════════════════════════════════════════════════════════════════
#
# A felhasznalo epp a sablonokat irja, es latni akarja a rendered levelet
# valodi adattal. Eddig ehhez jova kellett hagynia a kampanyt -- amitol a
# masnap reggeli lanc `export` lepese CSENDBEN kikuldesre sorba allitotta
# volna a vazlat szoveggel keszult leveleket.
#
# Az `export.preview_sorok()` ezt a kort bontja fel. A ket teszt azt orzi,
# hogy a felbontas ne gyengitse a kaput.

def test_az_elonezet_nem_ir_a_leads_csv_be():
    """⚠️ EZ A TESZT VAZLAT SZOVEGGEL KIKULDOTT LEVELET ELOZ MEG.

    A sablon-kapu helye az EXPORT: ami nincs a `leads.csv`-ben, arra a
    `sender.py` ra sem nez. Ha az elonezet valaha oda irna, a jovahagyas
    megkerulheto lenne."""
    from pathlib import Path as _P

    from leadgen import config, export

    with pytest.raises(ValueError):
        export.preview_kiiras([], _P(config.SENDER_DATA / "leads.csv"))


def test_az_elonezet_nem_allit_sorba_semmit():
    """Az elonezet csak OLVAS: nincs `queued` statusz, nincs `outreach` sor,
    nincs validacio-hivas (az penzbe kerulne)."""
    import ast
    from pathlib import Path as _P

    from leadgen import export

    fa = ast.parse(_P(export.__file__).read_text(encoding="utf-8"))
    kod = []
    for n in fa.body:
        if not (isinstance(n, ast.FunctionDef)
                and n.name in ("preview_sorok", "preview_kiiras")):
            continue
        # A DOCSTRING NELKUL: az epp azt magyarazza el, amit a fuggveny NEM
        # csinal, tehat a tiltott szavak ott szandekosan szerepelnek.
        torzs = [x for x in n.body if not (isinstance(x, ast.Expr)
                                           and isinstance(x.value, ast.Constant))]
        kod += [ast.unparse(x) for x in torzs]
    kod = "\n".join(kod)
    for tiltott in ("queued", "insert into outreach", "ensure_verified",
                    "_write_csv", "_queue"):
        assert tiltott not in kod, f"az elonezet tul sokat csinal: {tiltott}"
