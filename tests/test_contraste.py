"""Fusión de dos carteleras públicas con horarios sintéticos y sin red."""

import json
import unittest
from datetime import UTC, date, datetime
from unittest.mock import patch

from cines import identidades, planes, registro
from cines.errors import SchemaError
from cines.exhibidores import contraste, tucine
from cines.recintos import Combined, Rows, query_city

DAY = "2026-12-15"
VENUE = dict(
    id=17103629,
    nombre="Megarama Salamanca",
    direccion="CC Vialia Estación de Salamanca, Paseo de la Estación s/n",
    codigo_postal="37003",
    localidad_nombre="Salamanca",
    distancia_km=1.41,
)
SITE = contraste.identify(VENUE)
URL = "https://tucine.app/cine/1894-megarama-salamanca/"
ISLAND = dict(
    id=179,
    nombre="Cine Yelmo Meridiano",
    direccion="Avda. La Salle",
    codigo_postal="38005",
    localidad_nombre="Santa Cruz de Tenerife",
    distancia_km=1,
)


def html():
    venue = {
        "@type": "MovieTheater",
        "@id": URL + "#theater",
        "url": URL,
        "name": VENUE["nombre"],
        "address": {
            "addressCountry": "ES",
            "addressLocality": "Salamanca",
            "streetAddress": "Centro Comercial Vialia, Plaza de la Estación, 37004 Salamanca",
        },
    }
    graph = json.dumps({"@graph": [venue]}, ensure_ascii=False)
    return f"""<link rel="canonical" href="{URL}">
    <script type="application/ld+json">{graph}</script>
    <h1><span class="page__title-em">Megarama Salamanca</span></h1>
    <div class="day-panel" data-day-panel="{DAY}">
    <h3 class="day-panel__heading">Martes 15/12/2026</h3>
    <article class="show-block"><h3 class="show-block__title"><a href="/pelicula/1-faro/">Faro</a></h3>
    <div class="show-variant"><span class="show-variant__label">VOSE</span>
    <div class="show-times"><button class="time-chip" datetime="{DAY}T19:00:00+01:00">19:00</button></div>
    </div></article></div>"""


def island_page(day=DAY, hour="19:00", offset="+01:00"):
    return (
        html()
        .replace(URL, contraste.identify(ISLAND)["fuente_pases"])
        .replace("Megarama Salamanca", "Meridiano")
        .replace(
            "Centro Comercial Vialia, Plaza de la Estación, 37004 Salamanca",
            "Centro Comercial Meridiano, Santa Cruz de Tenerife",
        )
        .replace("Salamanca", "Santa Cruz de Tenerife")
        .replace(DAY, day)
        .replace("15/12/2026", date.fromisoformat(day).strftime("%d/%m/%Y"))
        .replace("19:00", hour)
        .replace("+01:00", offset)
    )


def show(title="Faro", hour="19:00", version="", **extra):
    return {
        "title": title,
        "hour": hour + ":00",
        "version": version,
        "date": DAY,
        "cinema_id": VENUE["id"],
        "url": "https://venta.invalid/1",
        "minutes": 90,
        "checked": "ahora",
        **extra,
    }


def guide(*args, **kwargs):
    return dict(show(*args, **kwargs), source_url=URL)


def parallel():
    rows = Rows(
        [
            show(hour="22:00", film_id=7, version="VOSE", minutes=95, room="4"),
            show(hour="22:00", film_id=7, minutes=95, room="8", url="https://venta.invalid/2"),
        ]
    )
    refs = [
        guide(hour="22:00", film_id=11, version="ESPAÑOL · 2D", minutes=115),
        guide(hour="22:00", film_id=11, version="VOSE · 2D", minutes=115),
    ]
    return rows, refs


class CrossCheckTests(unittest.TestCase):
    def test_guia_insular_valida_la_hora_visible_y_el_desfase_de_cada_fecha(self):
        site = contraste.identify(ISLAND)

        def clock(day=DAY, **kw):
            page = island_page(day, **kw)
            (row,) = tucine.parse_schedule(page, date.fromisoformat(day), site)
            self.assertEqual(row["hour"], "19:00:00")
            return row.get("peninsula_clock", False)

        self.assertTrue(clock())
        self.assertFalse(clock(offset="Z"))
        self.assertFalse(clock(offset="+00:00"))
        self.assertFalse(clock("2026-07-14"))
        self.assertTrue(clock("2026-07-14", offset="+02:00"))
        for day, h, offset in [
            (DAY, "19:00", "+02:00"),
            ("2026-07-14", "19:00", "Z"),
            ("2026-03-29", "01:30", "+01:00"),
            ("2026-10-25", "01:30", "+00:00"),
        ]:
            with self.subTest(day=day), self.assertRaises(SchemaError):
                clock(day, hour=h, offset=offset)
        self.assertIsNone(contraste.identify(dict(ISLAND, codigo_postal="28005")))
        with self.assertRaises(SchemaError):
            tucine.parse_schedule(
                island_page().replace("19:00<", "18:00<"), date.fromisoformat(DAY), site
            )

    def test_reloj_peninsular_necesita_coincidencias_de_la_misma_sede_y_jornada(self):
        site = contraste.identify(ISLAND)
        first = show(cinema_id=179)
        second = show("Sol", "20:15", cinema_id=179)
        third = show("Mar", "21:45", cinema_id=179)
        local = [dict(r, peninsula_clock=True, version="VOSE") for r in (first, second, third)]
        for base in (
            [],
            [first, dict(second, date="2026-12-16")],
            [first, dict(second, cinema_id=207)],
            [first, dict(second, hour="19:15:00")],
            [first, second, dict(first, hour="18:00:00"), dict(second, hour="19:15:00")],
        ):
            with self.subTest(count=len(base)):
                rows = Rows([r.copy() for r in base])
                self.assertFalse(contraste.merge(rows, local, site, DAY))
                self.assertIn("hora local", rows.notices[0])
                self.assertEqual(rows, base)
        rows = Rows([first.copy(), second.copy()])
        mixed = [*local[:2], dict(local[2], peninsula_clock=False)]
        self.assertFalse(contraste.merge(rows, mixed, site, DAY))
        self.assertTrue(contraste.merge(rows, local, site, DAY))
        self.assertEqual([x["hour"] for x in rows], ["19:00:00", "20:15:00", "21:45:00"])
        self.assertTrue(rows[-1]["unverified"])
        self.assertFalse(rows[-1]["url"])

    def test_una_hora_no_corrobora_el_reloj_de_toda_la_sede(self):
        site = contraste.identify(ISLAND)
        local = tucine.parse_schedule(island_page(), date.fromisoformat(DAY), site)
        rows = Rows()
        with patch.object(contraste.registro, "cached", return_value=(local, 1)):
            self.assertFalse(contraste.Window().reconcile(rows, [ISLAND], DAY))
        self.assertIn("hora local", rows.notices[0])
        self.assertFalse(rows)

    def test_two_independent_proofs_and_canonical_link(self):
        self.assertEqual(SITE["fuente_pases"], URL)
        for k in ("id", "nombre", "direccion", "localidad_nombre", "codigo_postal"):
            self.assertIsNone(contraste.identify(dict(VENUE, **{k: "otra sede"})))
        page = html()
        today = date.fromisoformat(DAY)
        self.assertEqual(tucine.parse_schedule(page, today, SITE)[0]["version"], "VOSE")
        for a, b in (
            ("Plaza de la Estación", "Otra plaza"),
            ("37004", "37005"),
            ("1894-", "1984-"),
            ("19:00<", "18:00<"),
        ):
            with self.subTest(a=a), self.assertRaises(SchemaError):
                tucine.parse_schedule(page.replace(a, b), today, SITE)

    def test_distinct_slugs_and_addresses_for_local_cinemas(self):
        links = list(contraste.sites().values())
        self.assertEqual(len({x[1] for x in links}), len(links))
        for first, slug, second in links:
            self.assertRegex(first, r"^[0-9a-f]{16}$")
            self.assertRegex(second, r"^[0-9a-f]{16}$")
            self.assertRegex(slug, "^" + tucine._SLUG + "$")
        for site in registro.venues()[1].values():
            if site["id"] in contraste.sites():
                self.assertIsNotNone(contraste.identify(site))

    def test_sabadell_keeps_the_provider_lookup_key(self):
        raw = dict(
            id=16750110,
            nombre="Eix Macià",
            localidad_nombre="Sant Cugat del Vallès",
            direccion="Francesc Macià 39",
            codigo_postal="08206",
        )
        (correct,) = identidades.apply([raw], [])
        self.assertEqual(correct["localidad_nombre"], "Sabadell")
        self.assertEqual(query_city(correct), raw["localidad_nombre"])
        self.assertIsNotNone(contraste.identify(correct))
        (other,) = identidades.apply([dict(raw, direccion="Otra")], [])
        self.assertEqual(other["localidad_nombre"], raw["localidad_nombre"])
        self.assertIsNone(contraste.identify(other))

    def test_no_program_and_title_fragment(self):
        class Remote:
            def listings(self, city, day, film, releases):
                if film:
                    raise AssertionError("El filtro parcial es posterior")
                return []

        def cached(_key, _ttl, fetch, **_):
            return fetch(), 1

        with (
            patch.object(tucine, "fetch", return_value=html()) as fetch,
            patch.object(contraste.registro, "cached", side_effect=cached),
            patch.object(contraste, "datetime") as clock,
        ):
            clock.now.return_value.date.return_value = date.fromisoformat(DAY)
            rows = Combined(Remote(), [VENUE]).listings("Salamanca", DAY, "áro")
        fetch.assert_called_once_with(URL)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_url"], URL)
        self.assertTrue(rows[0]["unverified"])
        self.assertFalse(rows[0].get("url"))

    def test_se_indica_hasta_cuando_hay_pases_sin_reutilizarlos(self):
        day = "2026-12-22"
        rows = Rows([])
        with patch.object(registro, "cached", return_value=([{"date": DAY}], 1)):
            self.assertFalse(contraste.Window().reconcile(rows, [VENUE], day, "Dune"))
        self.assertEqual(rows, [])
        self.assertEqual(len(rows.notices), 1)
        note = rows.notices[0]
        self.assertIn(f"Megarama Salamanca el {day}", note)
        self.assertIn(f"último día con pases en esa guía es el {DAY}", note)
        self.assertIn(URL, note)
        self.assertNotIn("ocinetormes", note)

    def test_un_hueco_no_recorta_el_calendario_ni_borra_la_fuente_principal(self):
        rows = Rows([show()])
        guide_days = [{"date": "2026-12-16"}, {"date": "2026-12-14"}]
        with patch.object(registro, "cached", return_value=(guide_days, 1)):
            self.assertFalse(contraste.Window().reconcile(rows, [VENUE], DAY))
        self.assertEqual(rows, [show()])
        self.assertIn("incompleta", rows.notices[-1])
        self.assertNotIn("último día", rows.notices[-1])

    def test_wrong_date_venue_or_missing_guide(self):
        rows = Rows([show()])
        contraste.merge(
            rows, [guide("Otro", cinema_id=1), guide("Mañana", date="2026-12-16")], SITE, DAY
        )
        self.assertEqual(rows, [show()])
        with patch.object(registro, "cached", side_effect=registro.Unavailable()):
            self.assertFalse(contraste.Window().reconcile(rows, [VENUE], DAY))
        self.assertEqual(rows, [show()])
        self.assertIn("No se pudo contrastar", rows.notices[-1])

    def test_official_information_wins_without_another_request(self):
        official = show(source_url="https://cine.invalid")
        rows = Rows([official])
        with patch.object(registro, "cached") as cache:
            contraste.Window().reconcile(rows, [VENUE], DAY)
            cache.assert_not_called()
        contraste.merge(rows, [guide("Otro")], SITE, DAY)
        self.assertEqual(rows, [official])

    def test_simultaneous_sales_and_languages(self):
        rows = Rows([show(), show(url="https://venta.invalid/2")])
        contraste.merge(rows, [guide(version="VOSE")], SITE, DAY)
        self.assertEqual(len({r["url"] for r in rows}), 2)
        self.assertEqual([r["version"] for r in rows], ["", ""])
        rows = Rows([show()])
        contraste.merge(rows, [guide(version="VOSE"), guide(version="Doblada")], SITE, DAY)
        self.assertEqual({r["version"] for r in rows}, {"VOSE", "Doblada"})
        self.assertTrue(all(not r["url"] and r["unverified"] for r in rows))

    def test_pases_simultaneos_conservan_salas_ventas_y_hora_de_vuelta(self):
        rows, refs = parallel()
        contraste.merge(rows, refs, SITE, DAY)

        class Source:
            def nearby(self, q):
                return [VENUE]

            def listings(self, city, day, film, releases):
                return rows

        now = datetime(2026, 12, 14, 9, tzinfo=UTC)
        args = dict(ciudad="Salamanca", fecha=DAY, ida=0, vuelta=5)
        result = planes.search(args, Source(), now=now)
        self.assertIn("más larga", " ".join(result["avisos"]))
        self.assertCountEqual(
            [(s["entrada"], s["version"], s["sala"]) for s in result["sesiones"]],
            [("https://venta.invalid/1", "VOSE", "4"), ("https://venta.invalid/2", "", "8")],
        )
        for item in result["sesiones"]:
            self.assertEqual(item["pelicula_id"], 7)
            self.assertEqual(item["duracion_min"], 115)
            self.assertEqual(item["duraciones_publicadas"], {"CarteleraCines.es": 95, "Tu Cine": 115})
            self.assertEqual(item["fuente_contraste"], URL)
            self.assertEqual(item["regreso_estimado"], "2026-12-16T00:15:00+01:00")
        late = planes.search(dict(args, antes_de="23:59"), Source(), now=now)
        self.assertEqual(late["total_encontrado"], 0)

    def test_no_cruza_metrajes_de_grupos_incompatibles(self):
        for changes in (
            ({"film_id": 8}, {}),
            ({}, {"film_id": 12}),
            ({}, {"minutes": 101}),
            ({"minutes": 0}, {}),
            ({"year": 1970}, {"year": 1988}),
            ({"original": "Cita"}, {"original": "Faro"}),
            ({"version": "CAT"}, {}),
            ({}, {"room": "2"}),
            ({}, {"duration_source": URL}),
            ({}, {"after_note": "Debate"}),
            ({}, {"date": "2026-12-16"}),
        ):
            with self.subTest(changes=changes):
                rows, refs = parallel()
                rows[1].update(changes[0])
                refs[0].update(changes[1])
                original = [dict(r) for r in rows]
                contraste.merge(rows, refs, SITE, DAY)
                self.assertEqual(rows, original)
        for label in ("VOSE · 3D", ""):
            rows, refs = parallel()
            rows[0]["version"] = label
            if not label:
                refs[1]["version"] = ""
            contraste.merge(rows, refs, SITE, DAY)
            self.assertEqual([r["minutes"] for r in rows], [95, 95])

    def test_no_reassignment_and_no_damage_to_unrelated_films(self):
        rows = Rows([show("Faro", version="V.O.S.E."), show("Teatro"), show("Luna")])
        contraste.merge(
            rows, [guide(version="Doblada"), guide("Sol"), guide("Luna", "19:10")], SITE, DAY
        )
        self.assertFalse(rows[0]["url"])
        self.assertEqual(rows[0]["version"], "")
        self.assertTrue(rows[1]["url"])
        self.assertTrue(rows[2]["unverified"])
        self.assertTrue(all(not r["url"] for r in rows[3:]))
        self.assertIn("discrepan", rows.notices[0])

    def test_duracion_mas_larga_solo_si_dos_guias_identifican_el_mismo_pase(self):
        for first, second in [(90, 106), (106, 90)]:
            rows = Rows([show(minutes=first)])
            contraste.merge(rows, [guide(minutes=second)], SITE, DAY)
            self.assertEqual(rows[0]["minutes"], 106)
            self.assertEqual(rows[0]["durations"], {"CarteleraCines.es": first, "Tu Cine": second})
            self.assertEqual(rows[0]["guide_url"], URL)
        rows = Rows([show(minutes=90, version="VOSE")])
        contraste.merge(rows, [guide(minutes=106, version="doblada")], SITE, DAY)
        self.assertNotIn("durations", rows[0])
        film = guide("Kiro", slug="4919-kiro", minutes=0)
        tucine.enrich(film, VENUE["id"])
        self.assertEqual(film["minutes"], 92)
        self.assertTrue(film["duration_source"].endswith("=142624"))

    def test_version_discrepante_no_presta_duracion_ni_enlace(self):
        rows = Rows([show(minutes=0, version="VOSE")])
        contraste.merge(rows, [guide(minutes=106, version="doblada")], SITE, DAY)
        self.assertFalse(rows[0]["minutes"])
        self.assertFalse(rows[0]["url"])
        self.assertTrue(rows[0]["unverified"])

    def test_duracion_limitada_a_su_sede_y_actividad_limitada_a_su_pase(self):
        for venue, day, minutes, meeting in [
            (15040700, DAY, 95, True),
            (15040700, "2026-12-16", 95, False),
            (700, DAY, 0, False),
        ]:
            film = guide("Ana y los lobos", slug="1784-ana-y-los-lobos", minutes=0, date=day)
            tucine.enrich(film, venue)
            self.assertEqual(film["minutes"], minutes)
            self.assertEqual(bool(film.get("after_note")), meeting)
            self.assertEqual("duration_source" in film, bool(minutes))
        film = guide("Dune: Parte III (Preestrena)", slug="5225-dune-parte-iii-preestrena", minutes=0)
        tucine.enrich(film, 16970699)
        self.assertEqual(
            (film["title"], film["version"], film["minutes"]), ("Dune: Parte Tres", "Preestreno", 150)
        )

    def test_axion_requires_a_replacement_and_warns_about_the_original(self):
        venue = dict(
            SITE,
            id=706,
            nombre="Cines Axion Cordoba",
            fuente_pases="https://tucine.app/cine/1968-cines-axion-cordoba/",
        )
        for count in (8, 9, 10, 11):
            with self.subTest(count=count):
                rows = Rows([show(str(i), cinema_id=706) for i in range(10)])
                refs = [guide(str(i if i < 9 else i + 1), cinema_id=706) for i in range(count)]
                for r in refs:
                    r.update(source_url=venue["fuente_pases"])
                contraste.merge(rows, refs, venue, DAY)
                titles = {r["title"] for r in rows}
                self.assertEqual("9" in titles, count != 10)
                if count == 10:
                    self.assertIn("9 19:00", rows.notices[0])
                    replacement = next(r for r in rows if r["title"] == "10")
                    self.assertTrue(replacement["unverified"])
                    self.assertFalse(replacement["url"])

    def test_limited_preference_never_suppresses_for_an_incomplete_guide(self):
        venue = dict(SITE, id=2626342)

        def run(count):
            rows = Rows([show(str(i), cinema_id=venue["id"]) for i in range(10)])
            refs = [guide(str(i), cinema_id=venue["id"]) for i in range(count)]
            contraste.merge(rows, refs, venue, DAY)
            return rows

        self.assertEqual(len(run(8)), 10)
        self.assertEqual(len(run(9)), 9)
        self.assertIn("19:00", run(9).notices[0])

    def test_alias_needs_id_and_title(self):
        row = guide(
            "La bola negra (sin subtítulos)", slug="2814-la-bola-negra-sin-subtitulos", version="2D"
        )
        tucine.enrich(row, VENUE["id"])
        self.assertEqual(row["title"], "La bola negra")
        self.assertIn("Sin subtítulos", row["version"])
        other = guide("Otra obra", slug=row["slug"])
        tucine.enrich(other, VENUE["id"])
        self.assertEqual(other["title"], "Otra obra")
        rows = Rows([show("Una película")])
        contraste.merge(rows, [guide("Preestreno Martes 15 de Diciembre")], SITE, DAY)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["url"])

    def test_check_is_bounded_and_prefers_missing_venues(self):
        rows = Rows([show()])
        window = contraste.Window()
        window.left = 1
        second = dict(SITE, id=42)
        with (
            patch.object(contraste, "identify", side_effect=lambda c: c),
            patch.object(registro, "cached", return_value=([], 1)) as cache,
        ):
            window.reconcile(rows, [SITE, second], DAY)
            window.reconcile(rows, [SITE], DAY)
        self.assertEqual(cache.call_count, 1)
        self.assertIn("guia:42:", cache.call_args.args[0])
        self.assertEqual(len(rows.notices), 2)
        self.assertIn("no muestra pases", rows.notices[0])
        self.assertIn("Contraste parcial", rows.notices[1])

    def test_partial_check_names_each_unchecked_venue_once(self):
        rows = Rows([])
        window = contraste.Window()
        window.left = 1
        a, b, c, d = (dict(SITE, id=41 + i, nombre=f"Cine {n}") for i, n in enumerate("ABCD"))
        with (
            patch.object(contraste, "identify", side_effect=lambda cinema: cinema),
            patch.object(registro, "cached", return_value=([], 1)),
        ):
            window.reconcile(rows, [a, b, c], DAY)
            window.reconcile(rows, [c, d], DAY)
        partial = [n for n in rows.notices if n.startswith("Contraste parcial")]
        self.assertEqual(len(partial), 2)
        self.assertIn("Sin comprobar: Cine B, Cine C.", partial[0])
        self.assertNotIn("Cine A", partial[0])
        self.assertIn("Sin comprobar: Cine D.", partial[1])

    def test_guide_budget_defaults_to_five_and_zero_names_every_venue(self):
        self.assertEqual(contraste.Window().left, contraste.MAX_GUIDES)
        self.assertEqual(contraste.Window(12).left, 12)
        rows = Rows([])
        with (
            patch.object(contraste, "identify", side_effect=lambda cinema: cinema),
            patch.object(registro, "cached") as cache,
        ):
            contraste.Window(0).reconcile(rows, [SITE], DAY)
        cache.assert_not_called()
        self.assertIn(f"Sin comprobar: {SITE['nombre']}.", rows.notices[0])
