#!/usr/bin/env python3
"""A Google Maps actor-reteg: mezoterkep, ar, es a mar lefutott lekerdezesek.

MIERT VAN EZ A FAJL (2026-09-06, actorvaltas a bake-off utan):
egy rossz mezoterkep NEM DOB HIBAT. A cegek bekerulnek, csak epp iparag
nelkul, vagy rossz telefonszammal, vagy a "mar lefutott" konyveles csuszik el
-- es mindez hetekkel kesobb, a kuldesnel derulne ki. Ugyanaz az indok, amiert
a normalizalo retegre van teszt, mashova pedig nincs.

A minta-rekordok VALODI mert adatok a bake-offbol (Pecs, "online marketing
ugynokseg", 2026-09-06), nem kitalalt szotarak -- kulonben pont azt a
kulonbseget nem fognak meg, ami miatt keszultek.
"""
from __future__ import annotations

import inspect

import pytest

from leadgen import config, pricing
from leadgen.engines import MapsSearch
from leadgen.normalize import normalize_phone
from leadgen.sources import gyujtes, maps

# Ugyanaz a hely (RG-STUDIO, Pecs), ahogy a ket actor visszaadta.
COMPASS_MINTA = {
    "title": "RG-STÚDIÓ Online Marketingügynökség",
    "website": "https://rgstudio.hu/",
    "city": "Pécs",
    "phone": "+36 30 539 3556",
    "categoryName": "Marketingügynökség",
    "placeId": "ChIJTV4_PZqxQkcRxrdzwSE9ZWU",
    "cid": "7306313185667299270",
    "url": "https://www.google.com/maps/search/?api=1&query_place_id=ChIJTV4_PZqxQkcRxrdzwSE9ZWU",
}

KAIX_MINTA = {
    "title": "RG-STÚDIÓ Online Marketingügynökség",
    "website": "https://rgstudio.hu/",
    "city": "Pécs",
    "phone": "06 30 539 3556",
    "phoneIntl": "+36 30 539 3556",
    "googleMapsTypeLabel": "Marketingügynökség",
    "primaryTypeDisplayName": "Szolgáltatások",
    "placeId": "ChIJTV4_PZqxQkcRxrdzwSE9ZWU",
}

MINTAK = {
    "compass/crawler-google-places": COMPASS_MINTA,
    "kaix/google-maps-places-scraper": KAIX_MINTA,
}


class TestMezoterkep:

    def test_minden_actornak_van_mintaja_a_tesztben(self):
        """Ha valaki uj actort vesz fel az ACTOROK-ba, ide is kell minta.

        Enelkul az uj actor mezoterkepe teszteletlen maradna, es pont az a
        fajta nema hiba csuszna at, ami miatt ez a fajl letezik.
        """
        assert set(maps.ACTOROK) == set(MINTAK), \
            "uj actor kerult az ACTOROK-ba minta nelkul (vagy forditva)"

    @pytest.mark.parametrize("actor_kulcs", sorted(MINTAK))
    def test_minden_kanonikus_mezo_kitoltodik(self, actor_kulcs):
        """Ugyanarrol a helyrol MINDEN actornak ugyanazt a hat mezot kell adnia."""
        mezok = maps.ACTOROK[actor_kulcs].mezok(MINTAK[actor_kulcs])
        assert set(mezok) == set(maps._KANONIKUS)
        for nev, ertek in mezok.items():
            assert ertek, f"{actor_kulcs}: a(z) {nev!r} mezo ures maradt"

    def test_a_ket_actor_ugyanarra_a_helyre_ugyanazt_adja(self):
        """A lenyeg nem az, hogy "van ertek", hanem hogy UGYANAZ az ertek.

        A telefonszam kulon figyelmet erdemel: a kaix magyar helyi alakban
        adja ("06 30 ..."), a compass nemzetkoziben ("+36 30 ..."). A
        `normalize_phone` mindkettot ugyanarra hozza -- ha ez elromlana, ugyanaz
        a ceg ket kulon kulcson landolna a `resolve_company_key`-ben.
        """
        a = maps.ACTOROK["compass/crawler-google-places"].mezok(COMPASS_MINTA)
        b = maps.ACTOROK["kaix/google-maps-places-scraper"].mezok(KAIX_MINTA)
        for mezo in ("title", "website", "city", "categoryName", "placeId"):
            assert a[mezo] == b[mezo], f"a(z) {mezo!r} mezo elter a ket actor kozott"
        assert normalize_phone(a["phone"]) == normalize_phone(b["phone"])

    def test_a_kaix_nem_a_primaryTypeDisplayName_mezot_hasznalja(self):
        """MERVE: a `primaryTypeDisplayName` tobbnyire "Szolgaltatasok".

        Az iparag a `companies.industry`-be megy, es a riportok abbol
        dolgoznak -- egy "Szolgaltatasok" cimke minden cegnel ugyanaz lenne,
        vagyis nulla informacio. A `googleMapsTypeLabel` adja azt a magyar
        kategoriat, amit a compass `categoryName`-je is.
        """
        mezok = maps.ACTOROK["kaix/google-maps-places-scraper"].mezok(KAIX_MINTA)
        assert mezok["categoryName"] == KAIX_MINTA["googleMapsTypeLabel"]
        assert mezok["categoryName"] != KAIX_MINTA["primaryTypeDisplayName"]


class TestArak:

    def test_minden_actornak_van_ara(self):
        """Ismeretlen ar eseten a becsles "ISMERETLEN AR"-t irna ki. Az egy
        valid vegallapot egy uj actornal, de a BEALLITHATO actoroknak legyen
        aruk -- kulonben a felulet koltseg-megerosito parbeszede ures."""
        for kulcs in maps.ACTOROK:
            assert pricing.maps_talalat_usd(kulcs) is not None, \
                f"{kulcs}: nincs ar a pricing.APIFY_MAPS_ARAK tablaban"

    def test_ismeretlen_actornal_nem_talalunk_ki_arat(self):
        assert pricing.maps_talalat_usd("nincs/ilyen-actor") is None


class TestActorValasztas:

    def test_az_alapertelmezett_actor_letezik(self):
        assert config.MAPS_ACTOR in maps.ACTOROK
        assert maps.aktiv_actor().actor == config.MAPS_ACTOR

    def test_ismeretlen_actornal_beszedes_hiba(self, monkeypatch):
        """Elgepelt `.env` erteknel ne egy KeyError fogadja a felhasznalot."""
        monkeypatch.setattr(config, "MAPS_ACTOR", "elgepelt/actor-nev")
        with pytest.raises(SystemExit) as hiba:
            maps.aktiv_actor()
        uzenet = str(hiba.value)
        assert "MAPS_ACTOR" in uzenet
        # A valaszthato ertekek is legyenek benne -- kulonben a felhasznalo
        # nem tudja, mit irjon a helyere.
        for kulcs in maps.ACTOROK:
            assert kulcs in uzenet


class TestPayload:

    def test_a_kaix_payload_atveszi_a_sugarat(self):
        """A sugar az engine definiciojabol jon, nem az actor
        alapertelmezesebol -- a kaixe 50 km, amivel a pecsi kereses a
        szomszed varosokba szivargott at (merve: 20 talalatbol 13 volt pecsi)."""
        search = MapsSearch(terms=("x",), locations=("Pécs, Hungary",), radius_km=10)
        payload = maps.ACTOROK["kaix/google-maps-places-scraper"].payload(
            "x", "Pécs, Hungary", 20, search)
        assert payload["radius"] == 10
        assert payload["radiusUnit"] == "km"
        assert payload["maxResults"] == 20

    def test_a_compass_szuroje_az_engine_dontesetol_fugg(self):
        """A `withWebsite` szuro talalatonkent +$0.001 -- ne menjen ki
        automatikusan, ha az engine nem kerte."""
        keszit = maps.ACTOROK["compass/crawler-google-places"].payload
        keres = MapsSearch(terms=("x",), locations=("y",))
        assert keszit("x", "y", 20, keres)["website"] == "withWebsite"
        nincs = MapsSearch(terms=("x",), locations=("y",), only_with_website=False)
        assert "website" not in keszit("x", "y", 20, nincs)


class TestMarLefutott:

    def test_a_dedup_nem_szur_EGY_actorra(self):
        """⚠️ EZ A TESZT PENZT OR.

        Ha a `_mar_lefutott` az EPPEN AKTIV actorra szurne, egy actorvaltas
        utan minden korabbi lekerdezes "meg nem futottnak" latszana, es ujra
        kifizetnenk ugyanazokat a cegeket. Pontosan az a hiba, ami ellen a
        `source_runs` tabla keszult (005_source_runs.sql).
        """
        # A lekerdezes a KOZOS vazban el (`gyujtes.mar_lefutott`), az
        # actor-halmazt viszont a `maps._mar_lefutott` adja at neki --
        # mindketto szamit, ezert mindkettot nezzuk.
        kozos = inspect.getsource(gyujtes.mar_lefutott)
        assert "actor = any(" in kozos, \
            "a dedup nem az actorok HALMAZARA szur"

        forras = inspect.getsource(maps._mar_lefutott)
        assert "config.MAPS_ACTOR" not in forras and "aktiv_actor" not in forras, \
            "a dedup az aktiv actorra szur -- actorvaltas utan ujrafizetnenk"

    def test_a_dedup_nem_szamitja_bele_a_profession_futasait(self):
        """Ugyanabban a tablaban vannak a Profession.hu futasai is. Egy
        allashirdetes-kereses nem szamit elvegzett Maps-keresesnek."""
        forras = inspect.getsource(maps._mar_lefutott)
        assert "sorted(ACTOROK)" in forras


class TestNyersRekord:

    def test_az_ingest_beleirja_az_actort_a_kontextusba(self):
        """A `potlas` ebbol tudja, melyik mezoterkeppel olvassa a nyers sort.

        Enelkul egy actorvaltas utan a beragadt (mar KIFIZETETT) talalatok
        rossz mezoterkeppel dolgoznanak fel -- vagyis csendben ures cegnevvel
        es domain nelkul, tehat `unmatched`-kent kiesnenek.
        """
        # A nyers rekord mentese a kozos vaz `_egy_kereses` fuggvenyeben
        # tortenik -- azt hivja a per-lekerdezes ES a kotegelt ut is.
        forras = inspect.getsource(gyujtes._egy_kereses)
        assert '"actor": forras.actor' in forras
        assert '"engine": engine.key' in forras

    def test_a_potlas_a_rekord_sajat_actorat_hasznalja(self):
        """NEM az epp aktiv actort: a beragadt sor attol szarmazik, ami AKKOR
        futott. A regi (actor-jeloles nelkuli) sorok a compasstol jottek."""
        # A mezoterkep-valasztas a feldolgozo visszahivasban van -- ugyanaz
        # a kod fut az `ingest` es a `potlas` alatt is.
        forras = inspect.getsource(maps._ceghez_kapcsol)
        assert '_ingest_context' in forras
        assert '"compass/crawler-google-places"' in forras, \
            "nincs visszaesesi ertek a regi, actor-jeloles nelkuli sorokhoz"
        assert "aktiv_actor" not in forras, \
            "a potlas az epp aktiv actor mezoterkepevel olvasna a regi sorokat"


def test_az_uj_ceg_statisztika_nem_a_nyers_rekordbol_jon():
    """A `stats['uj_ceg']` a CEGET szamolja, nem a nyers rekordot.

    A ketto addig esett egybe, amig egyetlen actor futott. Actorvaltas utan a
    `stable_source_url` mas kulcsot ad (a compass a Maps `url`-jet hasznalja,
    a kaixnak nincs `url` mezoje), tehat MINDEN mar ismert ceg is uj nyers
    rekordot kapna -- es az elso futas azt jelentene, hogy csupa uj ceget
    talaltunk. Egy hamis "ma 50 uj ceg" szam pont azt a jelzest rontja el,
    amibol a riasztas es a napi riport dolgozik.
    """
    # A ceghez kapcsolas kikerult az `ingest`-bol a visszahivasba, amit a
    # kozos vaz hiv -- a szamlalas viszont valtozatlanul a CEGBOL jon.
    forras = inspect.getsource(maps._ceghez_kapcsol)
    assert "company_id, uj_ceg = _upsert_company" in forras
    assert "if uj_ceg:" in forras
    assert "uj_forras" not in forras, \
        "a statisztika meg mindig a nyers rekord ujdonsagabol dolgozik"
