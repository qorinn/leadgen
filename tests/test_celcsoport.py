"""KIKET KERESUNK MEG -- a celcsoport-kapu tesztjei (2026-09-16).

MIERT VAN ITT TESZT (CLAUDE.md: "csak a nema hibakra irunk tesztet"):

A rossz celzas NEM dob hibat. A rendszer vegigviszi a ceget a tolcseren,
kifizeti a domain-feloldast, az enrichmentet es az AI-hivast, es a vegen egy
egyetemnek vagy egy fuvarozo cegnek kuld levelet -- olyan projektre, amit a
felhasznalo nem is vallal el. Mindez zolden fut.

⚠️ ES VAN EGY MASODIK, MEG NEMABB HIBA: a szigoritast a "kezenfekvo" helyre
irni. Az `OPS_PAIN.qualifier` SOHA nem fut le (a `run_qualify` csak az
`agency_partner` es az `ops_lookalike` utjan hivodik), tehat az
`_OPS_PAIN_EXCLUDE` lista bovitese semmit nem valtoztatna. Ezert a kapu az
INGESTBEN van, es ezert orzi tesztsor, hogy ott is maradjon.

Minden itteni pelda VALODI, a 2026-09-15-i kikuldott listarol.
"""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

from leadgen import engines

REPO = Path(__file__).resolve().parent.parent


class TestAllamiEsKozintezmeny:
    """A felhasznalo szo szerint: "nem akarok ilyen nagyvallalatoknak es
    allami cegeknek irni"."""

    @pytest.mark.parametrize("nev", [
        "Budapesti Műszaki és Gazdaságtudományi Egyetem",   # valodi talalat
        "Budavári Városüzemeltetési Kft.",                  # valodi talalat
        "Szegedi Tudományegyetem",
        "XY Önkormányzat",
        "Nemzeti Tankerületi Központ",
    ])
    def test_kizarjuk(self, nev):
        assert "allami" in engines.nem_celcsoport(nev)


class TestKulsoEszkoz:
    """"Az ilyen dolgok amelyek kulso eszkozoket is igenyelnek nem az en
    ligam" -- a hatar nem a meret, hanem a PROJEKT termeszete."""

    @pytest.mark.parametrize("nev,kategoria", [
        ("JámborBusz", ""),                                  # valodi talalat
        ("QUALITRANS-CARGO Kft.", "Szállítás, Logisztika"),  # valodi talalat
        ("Multi Alarm Zrt.", "Ügyfélszolgálat"),             # valodi talalat
        ("No Limit Logistics Kft.", ""),                     # valodi talalat
        ("Teszt Kft.", "Szállítás, Beszerzés, Logisztika"),
    ])
    def test_kizarjuk(self, nev, kategoria):
        assert "kulso eszkozt" in engines.nem_celcsoport(nev, kategoria)


class TestAkiketVISZONTAKARUNK:
    """⚠️ A MASIK IRANYU HIBA UGYANOLYAN DRAGA: egy tul tag szuro csendben
    kiuritene a kampanyt. Ezek mind VALODI, jo leadek a kikuldott listarol."""

    @pytest.mark.parametrize("nev,kategoria", [
        ("Kaptás Autószervíz Kft", "Szakmunka - Szerviz munkafelvevő"),
        ("Zila Kávéház Kft.", "Ügyfélszolgálat, Vevőszolgálat"),
        ("MaxKamin Kft", "Gyártás, Termelés - Projektvezető"),
        ("Dr. Nagy T. Viktória", "ügyvédi iroda"),
        ("Álomkert Szeged", "kertépítés"),
    ])
    def test_atmegy(self, nev, kategoria):
        assert engines.nem_celcsoport(nev, kategoria) == ""

    def test_a_web_audit_sajat_szakmai_mind_atmennek(self):
        """⚠️ EZ A TESZT EGY ONMAGAT KIURITO KAMPANYT ELOZ MEG: ha egy uj
        kizaro szo veletlenul a sajat keresokifejezeseinkre is illeszkedne,
        a `web_audit` csendben nulla leadet termelne."""
        eng = engines.ALL_ENGINES["web_audit"]
        for keres in eng.serp_searches:
            for szakma in keres.terms:
                assert engines.nem_celcsoport(szakma) == "", \
                    f"a sajat keresesunket zarjuk ki: {szakma}"


class TestOpsKisvallalatiKapu:

    def test_a_holding_altalanosan_cimke_de_opsnal_kizaras(self):
        assert engines.nagy_ceg_jel("Illés Holding Zrt.") == "holding"
        assert "nem kisvallalkozas" in engines.nem_celcsoport(
            "Illés Holding Zrt.", csak_kisvallalkozas=True)

    def test_a_meret_jel_nem_szerepel_a_kemeny_listaban(self):
        kemeny = set(engines.ALLAMI_KOZINTEZMENY) | set(engines.KULSO_ESZKOZT_IGENYEL)
        assert not (set(engines.NAGYVALLALAT_JELEK) & kemeny)

    @pytest.mark.parametrize("szoveg", [
        "Fémalk Zrt.", "OTP Bank Nyrt.", "Nemzetközi Shared Service Center",
        "Országos Biztosító",
    ])
    def test_eros_nagyvallalati_jel_opsnal_kizar(self, szoveg):
        assert "nem kisvallalkozas" in engines.nem_celcsoport(
            szoveg, csak_kisvallalkozas=True)

    @pytest.mark.parametrize("iparag", [
        "gépjárműjavítás és autószerviz",
        "építőipari kivitelezés",
        "cukrászda, kávéház és vendéglátás",
        "fogászati szolgáltatás",
    ])
    def test_engedelyezett_ops_iparag(self, iparag):
        assert engines.ops_iparag_nem_relevans(iparag) == ""

    @pytest.mark.parametrize("iparag", [
        "munkaerő-kölcsönzés és közvetítés",
        "üzleti és stratégiai tanácsadás",
        "alumínium alkatrészgyártás",
        "call center szolgáltatás",
    ])
    def test_nem_engedelyezett_ops_iparag(self, iparag):
        assert engines.ops_iparag_nem_relevans(iparag)


class TestAHOLAKAPUALL:
    """⚠️ A KAPU HELYE AZ, AMI A PENZT MEGSPOROLJA."""

    def test_az_ingest_ELOTT_szur_es_nem_a_qualifier(self):
        """A ceg letrejotte utan jon a domain-feloldas (~$0.005), az
        enrichment es a `score.py` AI-hivasa. A kapunak ezek ELE kell esnie.

        ⚠️ ES NEM az `OPS_PAIN.qualifier`-be: azt senki nem hivja."""
        from leadgen.sources import profession

        forras = inspect.getsource(profession._domaineket_felold)
        assert "ops_pain_nem_relevans" in forras
        assert forras.index("ops_pain_nem_relevans") < forras.index("_feloldas(")

    def test_a_kizart_hirdetes_ADATA_megmarad(self):
        """Nem adatot dobunk el, csak nem csinalunk belole leadet: a nyers
        sor `unmatched` lesz, a `raw_signal` pedig marad. Ha a celcsoport
        valaha valtozik, a `potlas` ujra feldolgozza."""
        from leadgen.sources import profession

        forras = inspect.getsource(profession._ceghez_kapcsol)
        reszlet = forras[forras.index("nem_celcsoport"):][:600]
        assert "unmatched" in reszlet
        assert "delete" not in reszlet.lower()

    def test_kizart_hirdetesre_nem_indul_domainfeloldas(self, monkeypatch):
        from leadgen.sources import gyujtes, profession

        rekord = gyujtes.NyersRekord(
            adat={
                "companyName": "Nagy Bank Nyrt.",
                "category": "Bank, Biztosítás",
                "title": "Irodai adminisztrátor",
                "description": "Általános adminisztráció",
            },
            source_id="teszt",
            uj_forras=True,
        )

        def tilos_feloldani(*args, **kwargs):
            raise AssertionError("kizart cegre fizetos feloldas indult")

        monkeypatch.setattr(profession, "_feloldas", tilos_feloldani)
        profession._domaineket_felold([rekord], maps=True, verbose=False)

        assert "nem_celcsoport" in rekord.extra
        assert "domain" not in rekord.extra

    def test_a_lookalike_MAG_szintjen_all_meg(self):
        """Egy sorral lejjebb mar keresest, crawlt es AI-hivast fizetnenk."""
        from leadgen import lookalike

        assert "nem_celcsoport" in inspect.getsource(lookalike._tiltott_iparag)

    def test_regi_tul_tag_aktiv_mag_sem_indit_keresest(self, monkeypatch):
        from leadgen import lookalike

        monkeypatch.setattr(lookalike.db, "query", lambda *a, **k: [
            {"iparag": "munkaerő-kölcsönzés és közvetítés",
             "keresesek": ["munkaerő közvetítő Budapest"]},
            {"iparag": "gépjárműjavítás és autószerviz",
             "keresesek": ["autószerviz Budapest"]},
        ])

        assert lookalike.keresesek() == ["autószerviz Budapest"]

    def test_regi_tul_tag_magra_ai_mondat_sem_keszul(self, monkeypatch):
        from leadgen import lookalike

        monkeypatch.setattr(lookalike.db, "query", lambda *a, **k: [{
            "id": "teszt", "iparag": "munkaerő-kölcsönzés",
            "problema": "", "pain": "adminisztráció",
        }])

        def tilos_ai(*args, **kwargs):
            raise AssertionError("kizart magra fizetos AI-hivas indult")

        monkeypatch.setattr(lookalike.llm, "bulk", tilos_ai)
        stats = lookalike.mondatok_frissitese(verbose=False)

        assert stats["elvetve"] == 1


class TestKeresokifejezesek:
    """A celzas FO kapcsoloja: mire keresunk egyaltalan."""

    def test_nincs_diszpecser_vilag_a_kereseseinkben(self):
        """A regi szavak ("diszpecser", "logisztikai koordinator") pontosan
        azt hoztak, amit a felhasznalo nem akar."""
        tiltott = ("diszpécser", "logisztikai", "munkairányító",
                   "irodai adminisztrátor", "recepciós", "irodai asszisztens")
        for kif in engines._OPS_PAIN_SEARCHES:
            for szo in tiltott:
                assert szo not in kif.lower(), f"{kif}: {szo}"

    def test_a_keresesek_nem_esnek_a_sajat_szuronkbe(self):
        for kif in engines._OPS_PAIN_SEARCHES:
            assert engines.nem_celcsoport(kif) == "", kif
