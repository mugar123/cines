"""Regresiones de cobertura que comparten los clientes. Todas las fuentes son dobles locales."""

import json
import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from importlib.resources import files
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import jsonschema

from cines import catalogo, cli, perfil, planes, programacion, ranking, recintos, registro
from cines.app import App
from cines.errors import UsageError
from cines.exhibidores import bejar
from cines.exhibidores.util import RetryLater

DAY = "2026-12-15"
TIME = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
VENUE = "es-bejar-multicines"
Q = {"ciudad": "Béjar", "fecha": DAY}
SHOW = dict(
    film_id=8000000000000333,
    title="Película uno",
    original="",
    date=DAY,
    hour="20:30:00",
    version="",
    minutes=119,
    year=2026,
)
PRICES = dict(
    euros_no_festivo=5.0,
    euros_festivo=8.0,
    suplemento_gafas_3d_euros=1.0,
    fuente=bejar.PRICES,
    condiciones="Martes",
)
FACILITY = dict(
    numero_salas=4,
    equipamiento=["Digital", "3D"],
    direccion="Calle Obispo Zarranz 5",
    fuente=bejar.CONTACT,
)


def expire():
    with registro.connection() as db:
        db.execute("UPDATE cache SET vence=0")


class Integration(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, CINES_HOME=home))
        self.remote = Mock()
        self.remote.nearby.return_value = []
        self.remote.listings.return_value = []
        self.app = App(source=recintos.Combined(self.remote), now=TIME)
        self.schedule = self.enterContext(patch.object(bejar, "schedule", return_value=[SHOW]))
        self.prices = self.enterContext(patch.object(bejar, "price", return_value=PRICES))
        self.rooms = self.enterContext(patch.object(bejar, "facility", return_value=FACILITY))

    def test_search_passes_its_guide_budget_to_the_contrast(self):
        original = recintos.Combined.for_cinemas
        with patch.object(
            recintos.Combined, "for_cinemas", autospec=True, side_effect=original
        ) as scoped:
            self.app.find(dict(ciudad="Avilés", cine="Cine de los Martes", fecha=DAY, guias=3))
        self.assertEqual(scoped.call_args.args[2], 3)

    def test_venue_without_a_live_schedule_never_claims_an_empty_bill(self):
        q = dict(ciudad="Avilés", cine="Cine de los Martes", fecha=DAY)
        result = catalogo.cinema(self.app, q)
        self.assertEqual(result["cines"][0]["recinto_id"], "es-aviles-casa-de-cultura")
        self.assertNotIn("sesiones_publicadas", result)
        sessions = self.app.find(q)
        self.assertEqual(sessions["sesiones"], [])
        self.assertTrue(
            any(
                "solo figura en el directorio" in x and "turismoaviles.com/" in x
                for x in sessions["avisos"]
            )
        )
        self.remote.listings.assert_not_called()

    def test_origins_and_radius(self):
        for origin in (
            dict(ciudad="Bejar"),
            dict(ciudad="Béjar, Salamanca"),
            dict(coords="40.3849157,-5.75652"),
        ):
            (item,) = self.app.near(origin)["cines"]
            self.assertEqual(item["recinto_id"], VENUE)
            self.assertLess(item["distancia_km"], 2)
            self.assertIn("coords", self.remote.nearby.call_args.args[0])
        self.assertEqual(self.app.near(dict(Q, radio=1))["cines"], [])
        self.remote.nearby.side_effect = RuntimeError()
        self.assertEqual(len(self.app.near(Q)["cines"]), 1)
        self.assertEqual(str(planes.zone({"ciudad": "Telde"}, [])), "Atlantic/Canary")

    def test_far_closed_and_neighbour(self):
        other = dict(
            id=19, nombre="Otro", localidad_nombre="Bilbao", direccion="Calle Mayor", distancia_km=4.5
        )
        self.remote.nearby.return_value = [other]
        for town in (
            "Aguilar de Campoo",
            "Arévalo",
            "Baltanás",
            "Montemayor de Pililla",
            "Villarino de los Aires",
            "Zaratán",
        ):
            self.assertNotIn(19, [r["id"] for r in self.app.near({"ciudad": town})["cines"]])
        self.remote.nearby.return_value = [
            dict(other, id=16970702, localidad_nombre="Santa María del Páramo")
        ]
        self.assertFalse(self.app.near({"ciudad": "Santa María del Páramo"})["cines"])
        self.remote.nearby.return_value = [dict(other, localidad_nombre="Candelario")]
        self.assertIn(19, [r["id"] for r in self.app.near(Q)["cines"]])

    def test_contract(self):
        q = dict(Q, cine="Cine de Bejar", recinto_id=VENUE)
        purchase = catalogo.ticket(self.app, dict(q, pelicula=SHOW["title"]))
        self.assertEqual(purchase["estado"], "sin_enlace")
        self.assertEqual(purchase["sesiones"][0]["url_cartelera"], bejar.HOME)
        self.assertFalse(self.app.find(dict(q, formato="3D"))["sesiones"])
        outputs = {
            "cines_cerca": self.app.near(q),
            "buscar_sesiones": self.app.find(q),
            "get_ticket_link": purchase,
            "get_prices": catalogo.prices(self.app, q),
            "get_cinema": catalogo.cinema(self.app, q),
            "plan_movie": ranking.plan(self.app, q),
            "compare_sessions": ranking.plan(self.app, q, compare=True),
        }
        contract = json.loads(files("cines").joinpath("tools.json").read_text(encoding="utf-8"))
        for tool in contract["tools"]:
            if (name := tool["name"]) in outputs:
                with self.subTest(name=name):
                    jsonschema.validate(outputs[name], tool["outputSchema"])
        self.assertEqual(outputs["get_cinema"]["instalaciones"]["numero_salas"], 4)
        self.assertIn("T22:44", outputs["plan_movie"]["sesiones"][0]["fin_estimado"])
        self.remote.listings.assert_not_called()
        self.schedule.assert_called_once()

    def test_independent_clients(self):
        other = App(source=recintos.Combined(self.remote), now=TIME)
        self.assertEqual(catalogo.prices(self.app, Q)["precios"][0]["euros_no_festivo"], 5)
        self.assertEqual(self.app.find(Q)["total_encontrado"], 1)
        self.schedule.return_value = [dict(SHOW, hour="21:00:00")]
        self.prices.return_value = dict(PRICES, euros_no_festivo=6)
        self.assertIn("T20:30", other.find(Q)["sesiones"][0]["inicio"])
        self.assertEqual(catalogo.prices(other, Q)["precios"][0]["euros_no_festivo"], 5)
        expire()
        self.assertIn("T21:00", other.find(Q)["sesiones"][0]["inicio"])
        self.assertEqual(catalogo.prices(self.app, Q)["precios"][0]["euros_no_festivo"], 6)
        self.assertIn("T21:00", self.app.find(Q)["sesiones"][0]["inicio"])
        self.assertEqual(self.schedule.call_count, 2)

    def test_unknown_duration_and_failure(self):
        self.schedule.return_value = [dict(SHOW, minutes=0)]
        self.assertNotIn("fin_estimado", self.app.find(Q)["sesiones"][0])
        self.assertFalse(ranking.plan(self.app, Q)["sesiones"])
        self.assertFalse(self.app.find(dict(Q, antes_de="23:30"))["sesiones"])
        expire()
        self.schedule.side_effect = RuntimeError("HTML")
        result = self.app.find(Q)
        self.assertFalse(result["sesiones"])
        self.assertIn("Última comprobación", " ".join(result["avisos"]))
        detail = catalogo.cinema(self.app, dict(Q, recinto_id=VENUE))
        self.assertNotIn("sesiones_publicadas", detail)
        self.assertEqual(detail["instalaciones"]["numero_salas"], 4)
        self.assertEqual(self.schedule.call_count, 2)

    def test_merge_and_deliver(self):
        cinema = self.app.near(Q)["cines"][0]
        self.remote.nearby.return_value = [dict(cinema, id=321)]
        self.remote.listings.side_effect = lambda *args: [dict(SHOW, cinema_id=321, film_id=1)]
        for expected in [1, 0]:
            result = self.app.find(Q)
            self.assertEqual(result["total_encontrado"], 1)
            self.assertEqual(result["sesiones"][0]["pelicula_id"], 1)
            perfil.deliver(Q, result, False, 10)
            self.assertEqual(result["total_encontrado"], expected)

    def test_concurrency_and_retry_after(self):
        def read():
            time.sleep(0.05)
            return ["ok"]

        fetch = Mock(side_effect=read)
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = [pool.submit(registro.cached, "pases:test", 1800, fetch) for _ in range(3)]
            self.assertEqual([j.result()[0] for j in jobs], [["ok"]] * 3)
        fetch.assert_called_once()
        load = Mock(side_effect=RetryLater(429, "125"))
        for key, t in [("pases", 100), ("precios", 224)]:
            with self.assertRaises(registro.Unavailable):
                registro.cached(key, 10, load, domain="example.org", clock=lambda: t)
        load.assert_called_once()
        self.assertEqual(
            registro.cached("pases", 10, lambda: [], domain="example.org", clock=lambda: 225)[0], []
        )

    def test_version_rollback(self):
        registro.inventory()
        with self.assertRaises(ValueError):
            with registro.connection() as con:
                con.execute("DELETE FROM recintos")
                raise ValueError()
        self.assertTrue(registro.inventory())
        with registro.connection() as con:
            con.execute("PRAGMA user_version=127")
        with self.assertRaises(RuntimeError):
            registro.inventory()

    def test_title_variants_in_same_slot(self):
        remote = [
            dict(SHOW, title="Un regreso (The return)", cinema_id=610, film_id=4, year=2026, url="old")
        ]
        local = [
            dict(SHOW, title="Un regreso", cinema_id=610, year=2006, url=""),
            dict(SHOW, title="Un regreso", cinema_id=610, hour="22:00:00", year=2006),
        ]
        notices = []
        programacion.merge(remote, local, 610, notices)
        self.assertEqual(len(remote), 2)
        self.assertEqual(remote[0]["year"], 2006)
        self.assertFalse(remote[0]["url"])
        self.assertTrue(notices)

    def test_same_name_in_another_city_or_different_room(self):
        remote = [
            dict(SHOW, cinema_id=620),
            dict(SHOW, cinema_id=610, room=1),
            dict(SHOW, cinema_id=610, room=2),
        ]
        programacion.merge(remote, [dict(SHOW, cinema_id=610)], 610, [])
        self.assertEqual(len(remote), 3)

    def test_cancelled_and_updated(self):
        self.assertEqual(self.app.find(Q)["total_encontrado"], 1)
        self.schedule.return_value = [dict(SHOW, date="2026-12-17")]
        expire()
        self.assertFalse(self.app.find(Q)["sesiones"])
        self.assertEqual(catalogo.cinema(self.app, dict(Q, recinto_id=VENUE))["sesiones_publicadas"], 0)
        self.assertFalse(catalogo.releases(self.app, Q)["peliculas"])
        self.remote.releases.assert_not_called()

    def test_cli_separate_options(self):
        self.assertEqual(cli.parse("cinema", ["Béjar", "--venue", VENUE])["recinto_id"], VENUE)
        self.assertEqual(cli.parse("precios", ["--ciudad", "Béjar"])["ciudad"], "Béjar")
        with self.assertRaises(UsageError):
            cli.parse("prices", ["Béjar", "--agenda"])
