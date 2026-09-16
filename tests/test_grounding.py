"""Evidence grounding + offer arbitration tesztje.

MIERT ER EZ TESZTET (a repo szabalya: csak a NEMA hibak helyere irunk):

A terv szerint ez "a legveszelyesebb pont az egesz pipeline-ban". Ha az AI
kitalal egy tenyt, es az bekerul az emailbe, a hatas NEGATIV -- a cimzett
azonnal latja, hogy gepi es pontatlan. Egy generikus level unalmas; egy
magabiztosan TEVES szemelyre szabott level hiteltelenne tesz.

Es mindez NEMA: az AI ugyanolyan magabiztosan adja vissza a kitalalt idezetet,
mint a valodit. Semmi nem dob hibat.
"""
import pytest

from leadgen import grounding, score

FORRAS = ("Főbb feladatok: Munkalapok felvétele,  kezelése\nés nyomon követése. "
          "Kapcsolattartás a szerelőkkel a javítások menetéről.")


class TestIdezetEllenorzes:
    def test_szo_szerinti_idezet_atmegy(self):
        ok, _ = grounding.idezet_ervenyes(
            "Munkalapok felvétele, kezelése és nyomon követése", FORRAS)
        assert ok

    def test_mas_tordeles_atmegy(self):
        """Ugyanaz a mondat mas sortoressel NEM hallucinacio -- formazasi
        kulonbseg. Ha ezt bukasnak vennenk, minden modell megbukna."""
        ok, _ = grounding.idezet_ervenyes(
            "kezelése és nyomon követése", FORRAS)
        assert ok

    def test_kis_nagybetu_nem_szamit(self):
        ok, _ = grounding.idezet_ervenyes(
            "MUNKALAPOK FELVÉTELE, KEZELÉSE", FORRAS)
        assert ok

    def test_KITALALT_idezet_bukik(self):
        """A terv sajat peldaja: az AI a 'tobb megyeben vallalunk munkat'
        mondatbol kovetkeztetett harom telephelyre."""
        ok, indok = grounding.idezet_ervenyes(
            "kollégáink napi szinten 8-12 helyszínen végeznek karbantartást",
            FORRAS)
        assert not ok
        assert "NEM SZEREPEL" in indok

    def test_atfogalmazas_bukik(self):
        """Az atfogalmazas mar kovetkeztetes, nem idezet -- pontosan az,
        amit ki akarunk szurni."""
        ok, _ = grounding.idezet_ervenyes(
            "táblázatban vezetik a munkalapokat", FORRAS)
        assert not ok

    def test_reszleges_egyezes_atmegy(self):
        """A terv engedmenye: a modellek gyakran hozzatoldanak egy fel
        tagmondatot a vegehez. Az ELEJE viszont pontos szokott lenni."""
        idezet = "Munkalapok felvétele, kezelése és nyomon követése, továbbá EZ MAR NINCS BENNE"
        ok, indok = grounding.idezet_ervenyes(idezet, FORRAS)
        assert ok
        assert "reszleges" in indok

    def test_tul_rovid_idezet_bukik(self):
        """Egy 8 karakteres toredek szinte barmilyen szovegben megtalalhato,
        tehat atmenne az ellenorzesen anelkul, hogy barmit alatamasztana."""
        ok, indok = grounding.idezet_ervenyes("Munkalap", FORRAS)
        assert not ok
        assert "rovid" in indok

    @pytest.mark.parametrize("q", ["", None, "   "])
    def test_ures_idezet_bukik(self, q):
        assert grounding.idezet_ervenyes(q, FORRAS)[0] is False

    def test_ures_forras_eseten_bukik(self):
        # Ha nincs mihez hasonlitani, NEM allitjuk, hogy ervenyes.
        assert grounding.idezet_ervenyes("barmi hosszu idezet ide", "")[0] is False


class TestEllenorzoFuttatas:
    def test_a_rossz_allitast_dobja_el_nem_a_leadet(self):
        """Elsore az ALLITAS esik ki, nem a lead. A lead csak akkor, ha
        egyetlen alatamasztott allitas sem marad."""
        g = grounding.ellenoriz([
            {"claim": "jo", "quote": "Munkalapok felvétele, kezelése"},
            {"claim": "kitalalt", "quote": "harminc telephelyen dolgoznak naponta"},
        ], FORRAS)
        assert len(g.megtartott) == 1
        assert len(g.eldobott) == 1
        assert g.van_bizonyitek is True

    def test_ha_semmi_nem_marad_nincs_bizonyitek(self):
        g = grounding.ellenoriz(
            [{"claim": "x", "quote": "ez sehol nem szerepel a szovegben soha"}], FORRAS)
        assert g.van_bizonyitek is False
        assert g.bukas_arany == 1.0

    def test_ures_evidence_nem_dob(self):
        for bemenet in ([], None):
            assert grounding.ellenoriz(bemenet, FORRAS).van_bizonyitek is False

    def test_hibas_formatumot_nem_fogad_el(self):
        # Ha a modell stringet ad dict helyett, az NEM bizonyitek.
        g = grounding.ellenoriz(["csak egy string"], FORRAS)
        assert g.van_bizonyitek is False


class TestOfferArbitration:
    """A terv szabalya: egy ceg EGY kampanyba kerul."""

    def test_a_terv_peldaja(self):
        """website=75, webapp=92, mobile=38 -> WEBAPP nyer."""
        ajanlat, kampany, pont = score.arbitral(92, 75, 38)
        assert ajanlat == "webapp"
        assert kampany == "ops_pain"

    def test_a_website_is_tud_nyerni(self):
        ajanlat, kampany, _ = score.arbitral(20, 85, 0)
        assert ajanlat == "website"
        assert kampany == "dead_dev"

    def test_nincs_automatikus_fit_kuszob(self):
        """A pontszam rangsorol, de nem dob ki egy groundolt lehetoseget."""
        ajanlat, kampany, _ = score.arbitral(50, 40, 10)
        assert (ajanlat, kampany) == ("webapp", "ops_pain")

    def test_dontetlennel_a_webapp_nyer(self):
        # A terv legerosebb engine-je, ott a legmagasabb a projekt-ertek.
        ajanlat, _, _ = score.arbitral(80, 80, 80)
        assert ajanlat == "webapp"

    def test_a_mobile_nem_kap_kampanyt(self):
        """Az app-store engine nincs megepitve, tehat nincs sablonja sem.
        Ha kampanyt adnank neki, a templates.for_campaign visszaesne az
        ALAPERTELMEZETT (ugynoksegi) sablonra -- egy KKV-nak teljesen
        ertelmetlen levelet kuldve."""
        ajanlat, kampany, _ = score.arbitral(10, 10, 95)
        assert ajanlat == "mobile"
        assert kampany == "", "sablon nelkuli ajanlatbol nem mehet level"

    def test_hianyzo_ertekek_nem_dobnak(self):
        assert score.arbitral(None, None, None)[1] == ""

    def test_a_landing_page_megmarad_kampany_nelkul(self):
        ajanlat, kampany, _ = score.arbitral(0, 0, 0, 65)
        assert ajanlat == "landing_page"
        assert kampany == ""


class TestOpportunityAngles:
    def test_tobb_iranyt_is_megoriz(self):
        angles = score._szogek({"opportunity_angles": [
            {"type": "webapp", "score": 42, "pain": "kezi admin",
             "claim": "kezi", "quote": "Munkalapok kezelese es kovetese",
             "confidence": 0.8},
            {"type": "mobile", "score": 31, "pain": "terepi munka",
             "claim": "terep", "quote": "Helyszini felmeresek elvegzese",
             "confidence": 0.6},
        ]})
        assert [a["type"] for a in angles] == ["webapp", "mobile"]

    def test_regi_valaszt_nem_veszit_el(self):
        angles = score._szogek({
            "webapp_fit": 80, "pain": "kezi admin", "confidence": 0.9,
            "evidence": [{"claim": "x", "quote": "Munkalapok kezelese es kovetese"}],
        })
        assert angles[0]["type"] == "webapp"
        assert angles[0]["score"] == 80

    def test_ismetelt_tipusbol_a_erossebb_marad(self):
        angles = score._szogek({"opportunity_angles": [
            {"type": "webapp", "score": 31, "pain": "elso",
             "claim": "elso", "quote": "Elso, eleg hosszu forrasszoveg"},
            {"type": "webapp", "score": 74, "pain": "masodik",
             "claim": "masodik", "quote": "Masodik, eleg hosszu forrasszoveg"},
        ]})
        assert len(angles) == 1
        assert angles[0]["score"] == 74


class TestWebsiteFit:
    """A weboldal-fit NEM AI-bol jon -- a 8.2 halott fejleszto jelbol."""

    def test_a_dead_fejleszto_eros_jel(self):
        assert score.website_fit({"dev_state": "DEAD"}) >= score.FIT_KUSZOB

    def test_a_dormant_gyengebb(self):
        assert (score.website_fit({"dev_state": "DORMANT"})
                < score.website_fit({"dev_state": "DEAD"}))

    def test_az_alive_nem_ad_pontot(self):
        assert score.website_fit({"dev_state": "ALIVE"}) == 0

    def test_hianyzo_ertek_nem_dob(self):
        assert score.website_fit({}) == 0


class TestSablonKapu:
    """Vazlat sablonnal nem mehet ki eles level."""

    def test_csak_az_atnezett_kampany_van_jovahagyva(self):
        """A kapu NEM az, hogy "van sablon", hanem hogy EMBER ATNEZTE.

        Ezt gepileg nem lehet ellenorizni, ezert a teszt a jovahagyott
        halmazt rogziti: egy uj kampany felvetele IDE IS irast igenyel,
        vagyis kimondott dontes, nem egy `contract.py` sor mellekhatasa.

        Az `ops_pain` 2026-09-07-en kerult be, miutan a felhasznalo mind a
        harom sablonjat atirta. Az `ops_lookalike` 2026-09-10-en, miutan a
        felhasznalo atirta a `lookalike_cold` szoveget.

        A weboldal-audit harom kampanya 2026-09-15-en, miutan a felhasznalo
        mindharom ELSO levelet atirta es a `leadgen preview` paranccsal
        valodi leadeken ellenorizte. (A masodik leveleik ekkor meg vazlatok
        voltak -- azok 5 nappal a cold utan esedekesek, lasd TEENDOK 3.12.)

        ⚠️ Az `ops_pain` es az `ops_lookalike` engine-je 2026-09-14 ota KI van
        kapcsolva, a kampanyuk megis bent van: a mar megkeresett cegek
        follow-upjai miatt. 09-17 utan kivehetok.
        """
        from leadgen.contract import APPROVED_CAMPAIGNS
        assert APPROVED_CAMPAIGNS == {"agency_partner", "ops_pain",
                                     "ops_lookalike", "seo_gap",
                                     "web_modern", "web_funkciok"}, (
            "valtozott a jovahagyott kampanyok halmaza -- ha ez szandekos, "
            "irdd at ITT is, hogy a valtozas kimondott dontes legyen")
        assert "dead_dev" not in APPROVED_CAMPAIGNS, (
            "a dead_dev sablon meg VAZLAT -- a felhasznalonak at kell irnia")

    def test_minden_jovahagyott_kampanynak_van_sablonja(self):
        """Ha egy jovahagyott kampanyhoz nincs sablon, a
        templates.for_campaign csendben az alapertelmezettre esne vissza --
        es rossz szoveg menne ki."""
        import ast
        from pathlib import Path
        from leadgen.contract import APPROVED_CAMPAIGNS
        src = (Path(__file__).resolve().parent.parent
               / "cold-email-starter" / "templates.py").read_text(encoding="utf-8")
        for kampany in APPROVED_CAMPAIGNS:
            assert f'"{kampany}"' in src, f"nincs sablon a {kampany} kampanyhoz"


# ─── A score.py kapcsolat-szurese (2026-09-04) ─────────────────────────────


class TestScoreKapcsolatSzures:
    """MIERT ITT VAN TESZT: mindket lehetseges hiba NEMA.

    Ha a szures kikerul, csendben AI-t koltunk olyan cegekre, akiknek sosem
    kuldhetunk levelet. Ha a szures Pythonba kerul vissza (`continue`), a
    kapcsolat nelkuli cegek minden nap ujra elfoglaljak a `limit` helyeit --
    es egy ido utan EGYETLEN jo ceg sem jut el az AI-ig. Egyik sem dob hibat.
    """

    def test_a_lekerdezes_kapcsolatot_kovetel(self):
        """A szures az SQL-BEN van, nem a cikluson beluli `continue`-ban."""
        import inspect

        from leadgen import score, validate

        forras = inspect.getsource(score.run)
        assert "from contacts ct" in forras, \
            "a score lekerdezese nem koveteli meg a hasznalhato kapcsolatot"
        # A KOZOS forrasra HIVATKOZIK (f-string helyorzo), nem masolja be a
        # feltetelt. A nyers forrasban a helyorzo meg behelyettesitetlen,
        # ezert a hivatkozast keressuk, nem az erteket.
        assert "validate.CONTACT_USABLE_SQL" in forras, \
            "a score sajat masolatot hasznal a 'hasznalhato kapcsolat' feltetelre"
        # ...es a hivatkozott konstans tenyleg letezik es nem ures
        assert validate.CONTACT_USABLE_SQL.strip()

    def test_a_kapcsolat_feltetel_egyetlen_forrasbol_jon(self):
        """Az export es a score UGYANAZT a kerdest teszi fel.

        Ha ket kulon masolat lenne, egy szigoritas (uj bounce-tipus, uj
        verify_result ertek) csak az egyiken futna at -- es a ket lepes
        csendben maskepp dontene ugyanarrol a cegrol.
        """
        from leadgen import export, validate

        assert export._CONTACT_USABLE is validate.CONTACT_USABLE_SQL

    def test_a_szures_nem_allit_scored_at_ot(self):
        """A kihagyott ceg NEM esik ki veglegesen.

        A `scored_at` NULL marad, tehat a ceg automatikusan elokerul, amint
        kap egy hasznalhato cimet. Ha a szures egy "megneztuk es elutasitottuk"
        jelolest irna be, a `resolve-domains` -> `enrich` uton kesobb szerzett
        cim mar nem hozna vissza a leadet.
        """
        import inspect

        from leadgen import score

        forras = inspect.getsource(score.run)
        # A lekerdezes maga szuri ki oket -- a fuggveny torzseben nincs olyan
        # ag, ami a kihagyott cegekre `scored_at`-ot irna.
        assert "scored_at is null" in forras
