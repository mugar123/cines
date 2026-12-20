"""Pruebas de la interfaz pública sin navegadores, cuentas o red."""

import io
import json
import os
import shlex
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from cines import cli, errors
from cines.app import App


class TerminalTests(unittest.TestCase):
    def setUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"CINES_HOME": self.home}))
        self.upstream = self.enterContext(
            patch("cines.cartelera._post", side_effect=AssertionError("network"))
        )

    def invoke(self, *args, status=0):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["cines", *args]), redirect_stdout(out), redirect_stderr(err):
            code = cli.main()
        self.assertEqual(code, status, err.getvalue())
        if status:
            self.assertEqual(out.getvalue(), "")
            return json.loads(err.getvalue())["error"]
        self.assertEqual(err.getvalue(), "")
        return out.getvalue()

    def test_full_help_groups_examples_by_task(self):
        manual = self.invoke("--help")
        for args in ([], ["-h"], ["help"], ["ayuda"]):
            self.assertEqual(self.invoke(*args), manual)
        self.assertIn("cines search [CIUDAD]", manual)
        self.assertIn("cines cinema Madrid", manual)
        self.assertIn("cines prices Valladolid", manual)
        self.assertIn("cines open ", manual)
        self.assertIn("cines watchlist ", manual)
        self.assertIn("cines mcp --demo", manual)
        self.assertIn("--outbound", manual)
        self.assertIn("--return", manual)
        self.assertIn("JSON", manual)
        self.assertNotRegex(manual.casefold(), "b[eé]jar|en español")
        self.assertLessEqual(max(map(len, manual.splitlines())), 79)
        for line in manual.splitlines():
            if line.startswith("  cines ") and "[" not in line:
                _, cmd, *args = shlex.split(line)
                if cmd in cli.QUERIES and "--help" not in args:
                    cli.parse(cmd, args)
        self.upstream.assert_not_called()

    def test_mcp_recommends_cloudflare_without_reading_the_profile(self):
        url = "https://cines-mcp.papertok-mugar123.workers.dev/mcp"
        with patch("cines.cli.App", side_effect=AssertionError("app")):
            self.assertEqual(self.invoke("mcp", "--url"), url + "\n")
            text = self.invoke("mcp", "--help")
            self.assertIn(url, text)
            self.assertLess(text.index("--transport http"), text.index("--transport stdio"))
            self.assertIn("codex mcp add cines --url", text)
            self.assertIn("cines-local -- cines mcp", text)
            for args in (("--url", "--demo"), ("--url", "otra"), ("--demo", "--url")):
                self.invoke("mcp", *args, status=2)
        self.upstream.assert_not_called()

    def test_command_help_has_no_side_effects(self):
        commands = cli.QUERIES | {"mcp", "config", "catalogo", "avisos", "letterboxd", "calendario"}
        with (
            patch("cines.cli.App", side_effect=AssertionError("app")),
            patch("cines.perfil.config", side_effect=AssertionError("profile")),
        ):
            for cmd in sorted(commands):
                with self.subTest(cmd=cmd):
                    help_text = self.invoke(cmd, "--help")
                    self.assertEqual(help_text, self.invoke("help", cmd))
                    self.assertEqual(help_text, self.invoke("ayuda", cmd))
                    self.assertEqual(help_text, self.invoke(cmd, "-h"))
                    self.assertIn(f"cines {cmd}", help_text)
                    self.assertNotRegex(help_text.casefold(), "b[eé]jar|en español")
                    self.assertLessEqual(max(map(len, help_text.splitlines())), 79)
                    if cmd in cli.QUERIES:
                        for flag, action in cli.parser(cmd).options.items():
                            if cmd == "watch" and action.dest in {"agenda", "modo"}:
                                continue
                            self.assertIn("-" + flag, help_text)
            self.assertEqual(self.invoke("help", "inexistente", status=2)["code"], "usage")
        self.assertFalse(list(Path(self.home).iterdir()))
        self.upstream.assert_not_called()

    def test_arrive_early(self):
        scenario = [
            "Madrid",
            "La última órbita",
            "--demo",
            "--format",
            "IMAX",
            "--outbound",
            "15",
            "--return",
            "20",
        ]
        params = ["search", *scenario, "--arrive-early", "10"]
        english = json.loads(self.invoke(*params))
        spanish = json.loads(self.invoke("search", *scenario, "--antelacion", "10"))
        self.assertEqual(english, spanish)
        text = self.invoke(*params, "--text")
        self.assertIn("Salir 20:05", text)
        self.assertIn("Estar en el cine a las 20:20", text)
        self.assertIn("Vuelta 22:53", text)
        self.assertEqual(
            self.invoke("search", *scenario, "--arrive-early", "181", status=2)["code"], "usage"
        )

    def test_subtitulos_incluyen_los_pases_vose_en_ambos_idiomas_de_la_cli(self):
        phrase = ["Madrid", "--demo", "-d", "tomorrow"]
        expected = json.loads(self.invoke("search", *phrase, "--vose"))
        self.assertGreater(expected["total_encontrado"], 0)
        for flag in ("--format", "--formato"):
            result = json.loads(self.invoke("search", *phrase, flag, "SUB ESP"))
            self.assertEqual(result["sesiones"], expected["sesiones"])
        self.assertIn('cines search Sevilla --format "SUB ESP"', self.invoke("search", "--help"))

    def test_search_help_explains_positional_arguments_and_planning(self):
        text = self.invoke("search", "--help")
        self.assertIn('cines search [CIUDAD] ["PELÍCULA"]', text)
        self.assertIn("--after, --desde HH:MM", text)
        self.assertIn("--arrive-by", text)
        self.assertIn("--busy", text)
        self.assertIn("--calendar", text)
        self.assertNotIn("--calendar", self.invoke("watch", "--help"))
        self.assertNotIn("--date", self.invoke("hoy", "--help"))
        self.assertNotIn("--movie", self.invoke("cinemas", "--help"))
        self.assertIn("--desde, --after", self.invoke("buscar", "--help"))
        self.assertIn("--no-browser", self.invoke("open", "--help"))

    def test_aliases_and_syntax(self):
        a = self.invoke(
            "search",
            "Madrid",
            "La última órbita",
            "-d",
            "tomorrow",
            "--demo",
            "--after",
            "20:00",
            "--limit",
            "1",
        )
        b = self.invoke(
            "buscar",
            "La última órbita",
            "--ciudad",
            "Madrid",
            "--fecha",
            "mañana",
            "-demo",
            "--desde",
            "20:00",
            "--limite",
            "1",
        )
        self.assertEqual(json.loads(a), json.loads(b))
        self.assertIn("T20:30:", a)
        self.assertTrue(cli.parse("search", ["-demo", "--date", "tomorrow"])["demo"])
        self.assertEqual(
            cli.parse("search", ["--coords", "-40,-3", "--demo=true", "--", "-Título"])["pelicula"],
            "-Título",
        )
        self.assertIn(
            "VOSE · IMAX",
            self.invoke("buscar", "La última órbita", "--demo", "--texto", "--formato", "IMAX"),
        )
        self.assertEqual(
            len(json.loads(self.invoke("cinemas", "Madrid", "--radius", "1", "--demo"))["cines"]), 1
        )
        self.upstream.assert_not_called()

    def test_wrong_parameters(self):
        for args in [
            ["search", "Madrid", "--limit", "0", "--demo"],
            ["search", "Madrid", "--badflag", "--demo"],
            ["search", "Madrid", "--after", "27:35"],
            ["open", "Madrid", "--browser", "--no-browser"],
            ["watch", "Madrid", "--interval", "1s"],
            ["mcp", "--invalid"],
            ["hoy", "--fecha", "hoy"],
            ["buscar"],
            ["cerca", "--ciudad", "Madrid", "--radio", "nan"],
            ["search", "--demo", "--agenda", "--modo", "bus"],
            ["watch", "Madrid", "--once", "--calendar"],
            ["open", "Madrid", "Título", "--time", "9:15"],
            ["open", "Madrid", "Título", "--time", "22:00", "--before", "20:00"],
        ]:
            with self.subTest(args=args):
                self.assertEqual(self.invoke(*args, status=2)["code"], "usage")
        self.upstream.assert_not_called()

    def test_max_guides_goes_from_zero_to_twenty(self):
        self.assertEqual(cli.parse("search", ["--max-guides", "12"])["guias"], 12)
        self.assertEqual(cli.parse("buscar", ["Dune", "--max-guias", "0"])["guias"], 0)
        self.assertNotIn("guias", cli.parse("search", ["--demo"]))
        for value in ("-1", "21"):
            with self.subTest(value=value):
                args = ["search", "Madrid", "--max-guides", value, "--demo"]
                self.assertEqual(self.invoke(*args, status=2)["code"], "usage")
        self.upstream.assert_not_called()

    def test_text_for_venue_and_rates(self):
        data = json.loads(self.invoke("cinemas", "Madrid", "--demo"))
        with patch(
            "cines.catalogo.cinema",
            return_value={
                "fuente": "Prueba",
                "cines": data["cines"][:1],
                "salas": [
                    {"numero": 2, "aforo": 120, "movilidad_reducida": "Accesible", "sonido": "Estéreo"}
                ],
            },
        ):
            output = self.invoke("cinema", "Madrid", "--demo", "--cinema", "Prueba", "--text")
            self.assertIn("1 cine\n", output)
            self.assertIn("Sala 2 · 120 plazas", output)
        output = self.invoke("prices", "Madrid", "--demo", "--text")
        self.assertIn("No festivo 7,50 € · Festivo 8,50 €", output)
        self.assertIn("No festivo 8 € · Festivo 9 €", output)

    def test_error_codes(self):
        for exc, code, tag in [
            (KeyboardInterrupt(), 130, "cancelled"),
            (errors.UpstreamError(), 5, "upstream"),
            (TimeoutError(), 5, "upstream"),
            (errors.SchemaError(), 7, "api_changed"),
            (RuntimeError(), 1, "internal"),
        ]:
            with patch.object(cli, "run", side_effect=exc):
                self.assertEqual(self.invoke("search", status=code)["code"], tag)
        self.assertEqual(self.invoke("cartelera", "--demo", "--agenda", status=1)["code"], "internal")

    def test_profiles_confidential(self):
        file = Path(self.home) / "watchlist.csv"
        file.write_text("Name,Year\nThe Last Orbit,2026\nConfidencial,2024\n")
        self.invoke("letterboxd", "vincular", str(file))
        out = self.invoke(
            "pendientes", "--demo", "--margen", "0", "--vose", "--formato", "IMAX", "--json"
        )
        self.assertNotIn(self.home, out)
        self.assertNotIn("Confidencial", out)
        self.assertEqual(json.loads(out)["margen_min"], 0)
        self.assertEqual(len(json.loads(out)["sesiones"]), 1)
        self.invoke("letterboxd", "desvincular")
        self.assertTrue(file.is_file())

    def test_pagination_and_cinema_name(self):
        first = json.loads(self.invoke("search", "Madrid", "--demo", "--limit", "2", "--offset", "0"))
        last = json.loads(self.invoke("cartelera", "--demo", "--limite", "2", "--inicio", "2"))
        self.assertEqual((first["inicio"], first["hay_mas"]), (0, True))
        self.assertEqual((last["inicio"], last["hay_mas"]), (2, False))
        self.assertEqual(first["total_encontrado"], 4)
        self.assertEqual(
            first["sesiones"] + last["sesiones"], json.loads(self.invoke("search", "--demo"))["sesiones"]
        )
        for value in ("-1", "10001"):
            self.invoke("search", "--demo", "--offset", value, status=2)
        filtered = json.loads(self.invoke("cinemas", "Madrid", "--cinema", "mirador", "--demo"))
        self.assertEqual([c["id"] for c in filtered["cines"]], [2])
        self.invoke("open", "Madrid", "!!!", "--demo", status=2)

    def test_uncertain_ticket_never_opens(self):
        link = "https://www.carteleracines.es/tickets/click/demo/"
        for flag in ("sin_confirmar", "posible_duplicado"):
            data = {"total_encontrado": 1, "sesiones": [{"entrada": link, flag: True}]}
            with (
                patch.object(App, "find", return_value=data),
                patch("cines.cli._open_ticket") as browser,
            ):
                raw = self.invoke("open", "Madrid", "Título", "--browser")
            browser.assert_not_called()
            self.assertNotIn(link, raw)

    def test_open_ticket(self):
        link = "https://www.carteleracines.es/tickets/click/h/1234567890abcdef1234567890abcdef/s/mcp/l/madrid/"
        for found, url, launch, expected in [
            (1, link, True, True),
            (1, link, False, False),
            (2, link, True, False),
            (1, "https://other.invalid/", True, False),
        ]:
            data = {"total_encontrado": found, "sesiones": [{"entrada": url}]}
            with (
                patch.object(App, "find", return_value=data),
                patch("cines.cli._open_ticket") as browser,
            ):
                raw = self.invoke(
                    "open", "Madrid", "Título", "--browser" if launch else "--no-browser", "--limit", "1"
                )
                self.assertEqual(json.loads(raw)["abierto"], expected)
                self.assertEqual(browser.called, expected)
                self.assertNotIn("other.invalid", raw)
        with patch("cines.cli._open_ticket") as browser:
            data = json.loads(
                self.invoke(
                    "open", "Madrid", "La última órbita", "--time", "20:30", "--demo", "--browser"
                )
            )
            self.assertEqual(data["total_encontrado"], 1)
            browser.assert_not_called()

    def test_windows_only_opens_a_valid_ticket_in_default_browser(self):
        link = "https://www.carteleracines.es/tickets/click/demo/"
        with (
            patch.object(sys, "platform", "win32"),
            patch.object(os, "startfile", create=True) as launch,
        ):
            for url in ["file:///tmp/test", link + "?a=1", link + "&calc", "https://example.org"]:
                self.assertRaises(ValueError, cli._open_ticket, url)
            cli._open_ticket(link)
            launch.assert_called_once_with(link)

    def test_watch_changes_and_cancellation(self):
        def event(link):
            return {"fuente": "CINES", "sesiones": [{"entrada": link, "inicio": "22:30"}]}

        app = Mock()
        app.find.side_effect = [event("uno"), event("dos"), {"sesiones": []}, KeyboardInterrupt()]
        with (
            patch("time.sleep") as sleep,
            redirect_stdout(io.StringIO()) as out,
            self.assertRaises(KeyboardInterrupt),
        ):
            cli.watch(app, {"interval": "5m"})
        self.assertEqual(
            [json.loads(line)["evento"] for line in out.getvalue().splitlines()], ["inicial", "cambio"]
        )
        self.assertEqual(sleep.call_count, 3)
        once = self.invoke("watch", "Madrid", "--once", "--demo")
        self.assertEqual(once.count("\n"), 1)
        self.assertEqual(json.loads(once)["evento"], "inicial")
        self.assertEqual(cli.duration(".5h"), 1800)
        self.assertEqual(cli.duration("+5m"), 300)
        self.assertEqual(cli.duration("1h30m"), 5400)
        self.assertRaises(errors.UsageError, cli.duration, "15")

    def test_place_explicit_before_profile(self):
        cfg = {"ubicacion": {"coords": "40.4,-3.7", "radio": 4}}
        app = App()
        location = app.place({"ciudad": "Béjar"}, cfg)
        self.assertEqual(location["ciudad"], "Béjar")
        self.assertNotIn("coords", location)
        self.assertEqual(location["radio"], 4)
        self.assertEqual(app.place({"radio": 5}, cfg)["coords"], "40.4,-3.7")
        self.assertEqual(App(demo=True).place({}, cfg)["ciudad"], "Madrid")
