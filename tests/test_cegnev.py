"""A cegnev kinyerese a letoltott oldalbol.

MIERT VAN ITT TESZT (CLAUDE.md: "csak a nema hibakra irunk tesztet"):

A rossz cegnev NEM dob hibat. Vegigmegy az egesz pipeline-on, es a
kikuldott level elso soraban jelenik meg:

    "Tisztelt Rolunk Csapata!"

A `serp.py` a Google TALALAT CIMEBOL veszi a nevet, mert az ingest
pillanataban nincs mas -- es az gyakran oldalcim. Ez a modul javitja a
letoltott oldalbol.
"""
from __future__ import annotations

import pytest

from leadgen.enrich import cegnev_a_crawlbol, gyanus_cegnev


class TestGyanusNev:
    @pytest.mark.parametrize("nev", [
        "", "Rólunk", "Szerviz", "Kezdőlap", "Kapcsolat", "Impresszum",
        "Megbízható partner a mezőgazdasági gépek világában",   # szlogen
        "Kecskeméti Területi Központ",                          # telephely
    ])
    def test_gyanus(self, nev):
        assert gyanus_cegnev(nev), f"nem ismertuk fel oldalcimkent: {nev!r}"

    @pytest.mark.parametrize("nev", [
        "Auditker Kft.", "Cezár Tours", "Kocsis Fivérek Mezőgazdasági Gépszerviz",
        # ⚠️ EZEK MAPSROL JONNEK, ES HELYESEK. Az elso valtozat a 4 szonal
        # hosszabb nevet gyanusnak vette, es ezeket lecserelte volna egy
        # `<title>`-darabra -- rosszabbra.
        "Kontraszt Web és Videó Stúdió",
        "Online Marketing Wings Digitális Ügynökség",
        "PPC Média Google Ads ügynökség",
        "Hi!Agency Online marketing ügynökség",   # a "!" markanev kozepen
    ])
    def test_nem_gyanus(self, nev):
        assert not gyanus_cegnev(nev), f"tevesen gyanusnak vettuk: {nev!r}"


class TestNevKinyeres:
    @pytest.mark.parametrize("title,domain,vart", [
        # A DOMAIN-EGYEZES dont, nem a sorrend: hol az elso, hol a masodik
        # darab a ceg.
        ("Buszbérlés Debrecen | Jámbor Busz", "jamborbusz.hu", "Jámbor Busz"),
        ("Kecskeméti Területi Központ - AGROTEC Magyarország", "agrotec.hu",
         "AGROTEC"),
        ("Cezár Tours - Autóbuszos személyszállítás", "cezartours.hu",
         "Cezár Tours"),
        # Elvalaszto NELKUL osszefuzott markanev + szolgaltatas.
        ("JámborBusz Buszbérlés Buszrendelés Debrecen", "jamborbusz.hu",
         "JámborBusz"),
        # Jogi forma, ha a domain nem segit.
        ("Szerviz - Auditker Kft.", "auditker.hu", "Auditker"),
        # Vegso tartalek: a domain torzse. MINDIG jobb, mint a "Rolunk".
        ("Rólunk - Megbízható partner a gépek világában", "agrider.co",
         "Agrider"),
        ("Kezdőlap", "tihibusz.com", "Tihibusz"),
    ])
    def test_a_valodi_nevet_talaljuk_meg(self, title, domain, vart):
        assert cegnev_a_crawlbol("", title, domain) == vart

    def test_az_og_site_name_eloz(self):
        """Az `og:site_name` literalisan erre valo meta-tag."""
        assert cegnev_a_crawlbol(
            "Cezár Tours", "Buszbérlés Debrecen és környéke",
            "cezartours.hu") == "Cezár Tours"

    def test_a_gyanus_og_site_name_NEM_eloz(self):
        """Ha az `og:site_name` maga is oldalcim, ne fogadjuk el."""
        assert cegnev_a_crawlbol(
            "Kezdőlap", "Kocsis Fivérek Gépszerviz",
            "kocsisfiverek.hu") == "Kocsis Fivérek"

    def test_soha_nem_ad_ures_nevet(self):
        """A megszolitas nem maradhat ures: a `_greeting()` ilyenkor
        "Udvozlet!"-re esne vissza, ami egy hideg levelben gyenge."""
        assert cegnev_a_crawlbol("", "", "valamicег.hu")


class TestBiztonsag:
    def test_a_MAPS_nevet_nem_irjuk_felul(self):
        """⚠️ ELES PROBA (2026-09-08): a "gyanus-e a nev" heurisztikara
        inditva 42 ceg jott vissza, es a tobbsegnek MAPSROL szarmazo, HELYES
        neve volt. A csere rosszabbat adott volna:

            "Kontraszt Web es Video Studio" -> "videofelvetel keszites"
            "Dog and Pony online marketing" -> "Marketingtanacsado"

        Ezert a javitas CSAK a `provisional_name` cimkere indul, amit a
        SERP-forras tesz ra -- ott biztosan tudjuk, hogy oldalcimbol jott.
        """
        import inspect
        from leadgen import pipeline

        forras = inspect.getsource(pipeline.run_enrich)
        blokk = forras.split("ideiglenes = ")[1].split("for email")[0]
        assert "if ideiglenes:" in blokk, \
            "a nevjavitas heurisztikara is indul -- a Maps-neveket rontana"

        munkalista = inspect.getsource(pipeline.nevek_javitasa)
        assert "provisional_name" in munkalista, \
            "a visszatoltes nem a cimkere szur -- a Maps-neveket rontana"
        # ⚠️ A SZURES AZ SQL-BEN LEGYEN, NE A CIKLUSBAN. Elobb Pythonban
        # szurtunk, a `limit` UTAN -- mivel a rendezes a legregebbi ceggel
        # kezd, a frissen bekerult (es eppen javitando) cegek a limiten kivul
        # estek, es a parancs "0 javitva"-t jelentett.
        assert "where exists" in munkalista.lower(), (
            "a cimke-szures a ciklusban van, a limit utan -- a legujabb "
            "cegek igy kimaradnak")

    def test_a_serp_megjeloli_az_ideiglenes_nevet(self):
        """A cimke nelkul a javitas sosem indulna el ezekre a cegekre."""
        import inspect
        from leadgen.sources import serp

        forras = inspect.getsource(serp._ceghez_kapcsol)
        assert "provisional_name" in forras


# ═══════════════════════════════════════════════════════════════════════════
#  AI-TISZTITAS (2026-09-15) -- amit a determinisztikus ut nem tud
# ═══════════════════════════════════════════════════════════════════════════
#
# A fenti tesztek az `enrich.cegnev_a_crawlbol` SZABALY-alapu utjat orzik.
# Az alabbiak a `leadgen/cegnev.py` AI-reteget: azt, hogy a modell CSAK
# ROVIDITHET, es
# hogy a hasznalhatatlan nevbol semleges megszolitas legyen.
#
# Merve 2026-09-15-en, 542 kesz leaden: a rossz nevek felebol pont az
# elvalaszto hianyzik ("SZG Egyedi butorgyartas Gyor es kornyeke"), amire a
# szabaly-alapu ut epul.

from pathlib import Path  # noqa: E402

from leadgen import cegnev  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


class TestTenyEllenorzes:
    """⚠️ EZ A TESZT KITALALT CEGNEVET ELOZ MEG A LEVEL ELSO SORABAN."""

    def test_a_kitalalt_nevet_elveti(self):
        assert not cegnev._ervenyes("Szabó Árnyékolástechnika Budapest",
                                    "Kovács és Társa Kft", "szaboredony.hu")

    def test_a_roviditest_atengedi(self):
        assert cegnev._ervenyes("SZG Egyedi bútorgyártás Győr és környéke",
                                "SZG", "szgbutor.hu")

    def test_a_domainbol_olvasott_nev_ERVENYES(self):
        """⚠️ MERESBOL JON (2026-09-15): az `arsnatura.hu` cime csak
        szolgaltatas-felsorolas, a ceg neve viszont ott all a domainben. A
        modell "Ars Natura"-t adott; az elso valtozat ezt elvetette, pedig ez
        a HELYES nev. A domain ugyanolyan ellenorizheto teny, mint a cim --
        amit a modell hozzatesz, az a szohatar, nem az informacio."""
        assert cegnev._ervenyes(
            "Kertépítés, Kerttervezés, öntözőrendszer, kerti tó",
            "Ars Natura", "arsnatura.hu")

    def test_a_puszta_domain_nem_nev(self):
        """"zoldsziget" -- ekezet nelkul, kisbetuvel, szohatar nelkul. Ez egy
        webcim, nem megszolitas."""
        assert cegnev._puszta_domain("zoldsziget", "zoldsziget.hu")
        assert not cegnev._puszta_domain("Ars Natura", "arsnatura.hu")

    def test_a_tul_hosszu_valaszt_elveti(self):
        hosszu = "Egy Kettő Három Négy Öt Hat Hét"
        assert not cegnev._ervenyes(hosszu, hosszu, "")


class TestSzolgaltatasSzavak:
    def test_a_szakma_neve_nem_cegnev(self):
        assert cegnev._csak_szolgaltatas("Fogorvos")
        assert cegnev._csak_szolgaltatas("Kertépítés, kerttervezés")

    def test_a_tulajdonnevet_tartalmazo_nev_jo(self):
        assert not cegnev._csak_szolgaltatas("Pécsi Ablak")
        assert not cegnev._csak_szolgaltatas("Jeges Autósiskola")


class TestKoltseg:
    """⚠️ EZ A TESZT PENZT OR: minden felesleges jelolt egy AI-hivas."""

    def test_a_jogi_formas_nevre_nem_koltunk(self):
        assert not cegnev.erdemes_tisztitani("Auditker Kft.")
        assert not cegnev.erdemes_tisztitani("Példa Zrt.")

    def test_a_rovid_tiszta_nevre_sem(self):
        assert not cegnev.erdemes_tisztitani("Budapest Dental")

    def test_a_gyanus_nevet_viszont_megnezi(self):
        for nev in ("SZG Egyedi bútorgyártás Győr és környéke",
                    "Kertépítés, Kerttervezés, öntözőrendszer",
                    "Fogorvos [Miskolc]", "Kert�p�t�s"):
            assert cegnev.erdemes_tisztitani(nev), nev

    def test_a_szaraz_futas_NEM_hiv_modellt(self):
        """A `--dry` igerete az egesz repoban az, hogy nem kolt."""
        import ast
        fa = ast.parse(Path(cegnev.__file__).read_text(encoding="utf-8"))
        fv = next(n for n in fa.body if isinstance(n, ast.FunctionDef)
                  and n.name == "feldolgoz")
        kod = ast.unparse(fv)
        elag = kod.split("if dry:")[1].split("konyv =")[0]
        assert "tisztit(" not in elag, "a szaraz futas modellt hiv"


class TestAdatbazis:
    def test_a_nevet_SOSEM_nullazzuk(self):
        """⚠️ ELES HIBA (2026-09-15): a "nincs nev" esetben a kod NULL-ra
        allitotta a `company_name`-et, es a `companies_has_key` megszoritas
        a futas KOZEPEN allitotta meg -- akinek nincs domainje es adoszama,
        annak a nev az egyetlen kulcsa. A nev emellett a riportban es az
        emberi atnezesben is kell."""
        import ast
        fa = ast.parse(Path(cegnev.__file__).read_text(encoding="utf-8"))
        fv = next(n for n in fa.body if isinstance(n, ast.FunctionDef)
                  and n.name == "_atvezet")
        torzs = [n for n in fv.body if not (isinstance(n, ast.Expr)
                                            and isinstance(n.value, ast.Constant))]
        kod = "\n".join(ast.unparse(n) for n in torzs)
        assert "nullif" not in kod and "= NULL" not in kod.upper()
        assert "CIMKE_NINCS_NEV" in kod, "nem cimkezi a nev nelkuli ceget"

    def test_az_export_ures_nevet_ad_at_a_cimkezett_cegnel(self):
        """A DB tudja a legjobb ismert nevet (riport, atnezes), a LEVELBE
        viszont nem adjuk at -- ott semleges megszolitas lesz."""
        forras = (REPO / "leadgen" / "export.py").read_text(encoding="utf-8")
        assert "nev_nem_hasznalhato" in forras
        assert "else c.company_name end" in forras

    def test_nev_varos_utkozesnel_nem_all_meg_es_nem_olvaszt_ossze(self,
                                                                      monkeypatch):
        """ELES ESET (2026-09-22): ket domain nelkuli Debrecen-rekordot
        ugyanarra a tisztitott nevra vitt volna a modell. A DB jogosan tiltja
        az egyedi kulcsot; a napi lancnak ettol meg folytatodnia kell.
        """
        hivasok = []
        cimkek = []

        class Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql, params=None):
                hivasok.append((" ".join(sql.split()), params))

            def fetchone(self):
                return {"id": "mar-meglevo-ceg"}

        class Conn:
            def __init__(self):
                self.cur = Cursor()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def cursor(self):
                return self.cur

        monkeypatch.setattr(cegnev.db, "connect", Conn)
        monkeypatch.setattr(
            cegnev.labels, "set_label",
            lambda cur, company_id, label, details: cimkek.append(
                (company_id, label, details)),
        )
        monkeypatch.setattr(
            cegnev.labels, "clear_label",
            lambda *args: pytest.fail("utkozesnel nem torlunk cimket"),
        )

        assert not cegnev._atvezet("jelolt-ceg", "OnlineAnalitkus: Google",
                                    "OnlineAnalitkus")
        assert cimkek == [("jelolt-ceg", cegnev.CIMKE_NEV_UTKOZES, {
            "cel_company_id": "mar-meglevo-ceg",
            "javasolt_nev": "OnlineAnalitkus",
            "nyers_nev": "OnlineAnalitkus: Google",
        })]
        assert any("set name_raw = coalesce(name_raw, company_name)" in sql
                   for sql, _ in hivasok)
        assert not any("set name_raw = coalesce(name_raw, company_name),"
                       " company_name" in sql for sql, _ in hivasok)


class TestKarakterkodolas:
    """⚠️ A HIBA A LETOLTESNEL KELETKEZIK, ES VEGIGMEGY A RENDSZEREN."""

    def test_a_html_sajat_charsetjet_hasznaljuk(self):
        """Eles eset (arsnatura.hu): a szerver `Content-Type: text/html`-t
        kuld charset NELKUL, az oldal viszont `iso-8859-2`-t deklaral. A
        httpx ilyenkor UTF-8-ra esik vissza, es a nev
        "Kert?p?t?s"-kent kerul a DB-be."""
        from leadgen import enrich

        class Valasz:
            charset_encoding = None
            content = ('<meta http-equiv="Content-Type" content="text/html; '
                       'charset=iso-8859-2"><title>Kertépítés</title>'
                       ).encode("iso-8859-2")
            text = "ROSSZ"

        assert "Kertépítés" in enrich._dekodol(Valasz())

    def test_a_fejlec_charsetje_eroesebb(self):
        from leadgen import enrich

        class Valasz:
            charset_encoding = "utf-8"
            content = b"<meta charset=iso-8859-2>"
            text = "A FEJLEC SZERINTI"

        assert enrich._dekodol(Valasz()) == "A FEJLEC SZERINTI"


class TestMegszolitas:
    """A kuldo oldali VEGSO halo (`templates._greeting`)."""

    def _templates(self):
        import sys
        kuldo = REPO / "cold-email-starter"
        if str(kuldo) not in sys.path:
            sys.path.insert(0, str(kuldo))
        import templates
        return templates

    @pytest.mark.parametrize("nev", ["Kert�p�t�s", "nyirstop.hu",
                                     "vinczeugyved", "A" * 60, ""])
    def test_a_hasznalhatatlan_nev_helyett_semleges_megszolitas(self, nev):
        t = self._templates()
        assert t._greeting({"company": nev}) == "Tisztelt címzett!"

    def test_a_varos_lekerul_a_nev_vegerol(self):
        t = self._templates()
        assert t._greeting({"company": "Szabó Árnyékolástechnika Budapest",
                            "city": "Budapest"}) == "Tisztelt Szabó Árnyékolástechnika!"

    def test_a_nev_ELEJEN_allo_varos_marad(self):
        """"Budapest Dental" -- ott a varosnev a marka resze."""
        t = self._templates()
        assert t._greeting({"company": "Budapest Dental",
                            "city": "Budapest"}) == "Tisztelt Budapest Dental!"

    def test_a_nagybetuvel_irt_egyszavas_nev_MARAD(self):
        """⚠️ Merve (2026-09-15): az 580 kesz leadbol 334-nek a neve
        megegyezik a domain torzsevel, es majdnem mind HELYES
        ("RegalDental", "Tarkabarkakert"). Nem az egyezes a hiba, hanem a
        csupa kisbetus irasmod."""
        t = self._templates()
        assert t._greeting({"company": "Tarkabarkakert"}) \
            == "Tisztelt Tarkabarkakert!"

    def test_a_csak_varosbol_allo_nev_nem_urul_ki(self):
        t = self._templates()
        assert t._greeting({"company": "Budapest", "city": "Budapest"}) \
            == "Tisztelt Budapest!"
