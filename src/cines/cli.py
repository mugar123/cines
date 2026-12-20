"""Punto de entrada de la terminal. MCP se importa solo al iniciar el servidor."""

import argparse
import asyncio
import json
import math
import os
import re
import subprocess
import sys
import time
from datetime import UTC, datetime

from . import __version__, cartelera, catalogo
from .app import App
from .ayuda import HELP, MCP_URL, guide, query_help
from .catalogo import valid_time
from .coincidencias import key
from .errors import UsageError, status

ENGLISH = {"search", "cinemas", "releases", "watchlist", "alerts", "open", "watch"}
SPANISH = {"buscar", "hoy", "cartelera", "estrenos", "pendientes", "cerca", "alertas"}
QUERIES = ENGLISH | SPANISH | {"cinema", "prices", "ficha", "precios"}
HELP_FLAGS = {"-h", "--help"}


class Parser(argparse.ArgumentParser):
    def __init__(self, cmd: str):
        self.cmd = cmd
        self.options = {}
        super().__init__(prog=f"cines {cmd}", allow_abbrev=False, argument_default=argparse.SUPPRESS)

    def format_help(self) -> str:
        return query_help(self.cmd, self.options, self.cmd not in SPANISH | {"ficha", "precios"})

    def add_argument(self, *args, **kwargs):
        action = super().add_argument(*args, **kwargs)
        for flag in action.option_strings:
            self.options[flag.lstrip("-")] = action
        return action

    def query_args(self, args):
        """Respeta la sintaxis de flag de Go sin interpretar -demo como -d emo."""
        normalized = []
        switches = {}
        rest = []
        tokens = iter(args)
        for token in tokens:
            if token == "--":
                rest = list(tokens)
                break
            if not token.startswith("-") or token == "-":
                normalized.append(token)
                continue
            name, eq, value = token.removeprefix("-").removeprefix("-").partition("=")
            action = self.options.get(name)
            if action is None:
                raise UsageError(f"flag provided but not defined: -{name}")
            if action.dest == "help":
                self.print_help()
                self.exit()
            if action.nargs == 0:
                if eq and value.lower() not in ("true", "t", "1", "false", "f", "0"):
                    raise UsageError(f"valor booleano no válido para --{name}")
                switches[action.dest] = not eq or value.lower() in ("true", "t", "1")
                continue
            if not eq:
                value = next(tokens, None)
                if value is None:
                    raise UsageError(f"flag needs an argument: -{name}")
            normalized.append(f"{action.option_strings[0]}={value}")
        values = vars(self.parse_intermixed_args(normalized))
        values.update(switches)
        values.setdefault("pos", []).extend(rest)
        return values

    def error(self, message):
        raise UsageError(message)


def parser(cmd: str) -> Parser:
    p = Parser(cmd)
    p.add_argument("pos", nargs="*", metavar="ARG")
    p.add_argument("--ciudad", "--city", help="centro de una localidad española")
    p.add_argument("--coords", help="latitud,longitud de referencia")
    p.add_argument("--radio", "--radius", type=float, help="radio en km (10 de forma predeterminada)")
    p.add_argument("--json", action="store_true", help="salida JSON")
    p.add_argument("--demo", action="store_true", help="ejemplo ficticio sin red")
    p.add_argument(
        "--recinto", "--venue", dest="recinto_id", help="identificador estable devuelto por cinemas"
    )
    if cmd not in {"watch", "open"}:
        p.add_argument("--texto", "--text", action="store_true", help="salida legible en la terminal")
    if cmd in {"cerca", "cinemas"}:
        p.add_argument("--cine", "--cinema", help="parte del nombre del cine")
        return p
    if cmd == "watch":
        p.add_argument("--interval", default="10m", help="cada 10m por defecto, mínimo 5m")
        p.add_argument("--once", action="store_true", help="emitir una sola consulta y terminar")
        p.add_argument(
            "--watchlist",
            dest="pendientes",
            action="store_true",
            help="cruzar con los pendientes de Letterboxd",
        )
    if cmd == "open":
        p.add_argument("--time", help="hora de inicio exacta HH:MM")
        p.add_argument("--browser", action="store_true", help="abrir el enlace de una sesión única")
        p.add_argument("--no-browser", action="store_true", help="devolver el enlace sin abrirlo")
    if cmd in {"search", "open", "watch"}:
        p.add_argument("--movie", dest="pelicula", help="título de la película")
    p.add_argument("--cine", "--cinema", help="parte del nombre del cine")
    if cmd != "hoy":
        p.add_argument("--fecha", "-d", "--date", help="today, tomorrow, hoy, mañana o YYYY-MM-DD")
    if cmd in {"cinema", "ficha", "prices", "precios"}:
        if cmd in {"cinema", "ficha"}:
            p.add_argument("--cine-id", "--cinema-id", type=int, help="ID numérico del cine")
        return p
    p.add_argument("--desde", "--after", help="sesiones que empiezan a partir de esa hora")
    p.add_argument("--hasta", "--before", help="sesiones que empiezan hasta esa hora")
    p.add_argument("--antes-de", "--arrive-by", help="regreso máximo en HH:MM o YYYY-MM-DDTHH:MM")
    p.add_argument("--vose", action="store_true", help="exigir VOSE")
    p.add_argument(
        "--formato",
        "--format",
        help='VOSE, "SUB ESP", IMAX, 4DX, Dolby, doblada o 3D. Combina con comas',
    )
    p.add_argument(
        "--limite", "--limit", type=int, default=10, help="de 1 a 100 sesiones, 10 por defecto"
    )
    p.add_argument(
        "--max-guias",
        "--max-guides",
        dest="guias",
        type=int,
        help="cines que se contrastan con Tu Cine, de 0 a 20, 5 por defecto",
    )
    if cmd not in {"watch", "open", "alerts", "alertas"}:
        p.add_argument("--inicio", "--offset", type=int, help="sesiones que se saltan, de 0 a 10000")
    p.add_argument("--ida", "--outbound", type=int, help="minutos para llegar al cine")
    p.add_argument("--vuelta", "--return", type=int, help="minutos para volver")
    p.add_argument(
        "--antelacion",
        "--arrive-early",
        type=int,
        help="minutos para estar en el cine antes del pase, de 0 a 180",
    )
    p.add_argument(
        "--margen", "--buffer", type=int, help="minutos de anuncios y tráileres (15 por defecto)"
    )
    p.add_argument(
        "--ocupado", "--busy", action="append", help="HH:MM-HH:MM o RFC3339/RFC3339. Se puede repetir"
    )
    p.add_argument(
        "--agenda", "--calendar", action="store_true", help="evitar horas ocupadas de Google Calendar"
    )
    p.add_argument(
        "--modo",
        "--mode",
        help="walk, drive o transit (pie, coche o transporte). Requiere --coords y Google Routes. Puede tener coste",
    )
    if cmd in {"pendientes", "watchlist", "alertas", "alerts", "watch"}:
        p.add_argument(
            "--estrenos", "--releases", action="store_true", help="solo estrenos según la cartelera"
        )
    return p


def parse(cmd, args):
    p = parser(cmd)
    q = p.query_args(args)
    pos = q.pop("pos", [])
    if cmd in ENGLISH | {"cinema", "prices"} and pos and not q.get("ciudad") and not q.get("coords"):
        q["ciudad"] = pos.pop(0)
    if cmd in {"search", "watch", "open", "buscar"} and pos and not q.get("pelicula"):
        q["pelicula"] = pos.pop(0)
    if pos:
        raise UsageError("argumentos inesperados. Escribe el título entre comillas")
    if q.pop("json", False) and q.get("texto"):
        raise UsageError("elige --text o --json")
    if cmd == "buscar" and not q.get("pelicula", "").strip():
        raise UsageError('uso: cines buscar "Título" [opciones]')
    if cmd == "hoy":
        q["fecha"] = "hoy"
    if cmd in {"watchlist", "pendientes", "alertas", "alerts"}:
        q["pendientes"] = True
    if cmd in {"releases", "estrenos"}:
        q["estrenos"] = True
    if not 1 <= q.get("limite", 10) <= 100:
        raise UsageError("usa --limit o --limite de 1 a 100")
    if not 0 <= q.get("guias", 0) <= 20:
        raise UsageError("usa --max-guides o --max-guias de 0 a 20")
    if q.pop("vose", False):
        q["formato"] = (q.get("formato", "") + ",VOSE").strip(",")
    if "modo" in q:
        q["modo"] = {"walk": "pie", "drive": "coche", "transit": "transporte"}.get(q["modo"], q["modo"])
    return q


def clock(stamp, day):
    if not stamp:
        return "sin dato"
    when = datetime.fromisoformat(stamp)
    return when.strftime("%H:%M" if day == when.date().isoformat() else "%d/%m %H:%M")


def render(data, alert=False):
    if "cines" in data:
        count = len(data["cines"])
        print(f"{data['fuente']} · {count} {'cine' if count == 1 else 'cines'}")
        for c in data["cines"]:
            print(
                f"{c['distancia_km']:5.2f} km  {c['nombre']} · {c['direccion']} · {c['localidad_nombre']}"
            )
    else:
        caption = "novedades de tu lista" if alert else "sesiones"
        day = data["fecha"]
        print(
            f"{data['fuente']} · {day} · {data['zona']} · {len(data['sesiones'])} de {data['total_encontrado']} {caption}"
        )
        if data.get("fecha_exportacion_local"):
            print("Exportación local de Letterboxd ·", data["fecha_exportacion_local"])
        for s in data["sesiones"]:
            note = ""
            if s.get("fichas_origen"):
                note = " · 2 fichas, 1 pase confirmado"
            elif s.get("posible_duplicado"):
                note = " · posible duplicado"
            elif s.get("sin_confirmar"):
                note = " · pase sin confirmar"
            print(
                f"\n{clock(s['inicio'], day)}  {s['pelicula']} · {s['version'] or 'versión sin confirmar'}{note}"
            )
            room = f" · Sala {s['sala']}" if s.get("sala") else ""
            print(f"      {s['cine']}{room} · {s['ciudad']} · {s['km']:.2f} km")
            details = []
            if s["ida_min"] > 0:
                details.append(f"Salir {clock(s['salir'], day)} ({s['ida_min']} min)")
            if s.get("llegar_antes_de"):
                details.append(f"Estar en el cine a las {clock(s['llegar_antes_de'], day)}")
            shown = s.get("duraciones_publicadas", {}).get("Cine")
            if shown and shown != s["duracion_min"]:
                details.append(f"El cine indica {shown} min · Cálculo con {s['duracion_min']} min")
            details.append(f"Fin previsto {clock(s.get('fin_estimado'), day)}")
            if s["vuelta_min"] > 0:
                details.append(f"Vuelta {clock(s.get('regreso_estimado'), day)} ({s['vuelta_min']} min)")
            print("      " + " · ".join(details))
            if s.get("entrada"):
                print("      Entradas", s["entrada"])
            elif s.get("url_cartelera"):
                print("      Cartelera", s["url_cartelera"])
            elif s.get("fuente_sesion"):
                print("      Cartelera", s["fuente_sesion"])
        if data["sesiones"]:
            print(f"\nMargen de tráileres y anuncios · {data['margen_min']} min")
    for notice in data.get("avisos", []):
        print("·", notice)


def encode(data):
    print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))


def _open_ticket(url):
    if not cartelera.valid_ticket(url):
        raise ValueError("Enlace de entrada no válido")
    if sys.platform == "win32":
        os.startfile(url)
        return
    subprocess.run(
        ["open" if sys.platform == "darwin" else "xdg-open", url],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=15,
    )


def ticket(app, q):
    browser, disabled = q.pop("browser", False), q.pop("no_browser", False)
    if browser and disabled:
        raise UsageError("elige --browser o --no-browser")
    if not key(q.get("pelicula", "")):
        raise UsageError("indica la película para buscar entradas")
    if at := q.pop("time", ""):
        if not valid_time(at):
            raise UsageError("usa --time HH:MM en la hora local del cine")
        if at < q.get("desde", "") or (q.get("hasta") and at > q["hasta"]):
            raise UsageError("--time está fuera del intervalo solicitado")
        q.update(desde=at, hasta=at)
    data = app.find(dict(q, _titulo_exacto=True))
    data["abierto"] = False
    for s in data["sesiones"]:
        if not catalogo.ticket_available(s):
            s.pop("entrada", None)
    if not data["total_encontrado"]:
        data["mensaje"] = (
            "Hay coincidencias parciales. Elige un título completo antes de pedir la entrada."
            if data.get("titulos_sugeridos")
            else "No hay sesiones que coincidan con los filtros. Comprueba el título completo, el cine y la hora."
        )
    elif data["total_encontrado"] != 1 or len(data["sesiones"]) != 1:
        data["mensaje"] = "Hay varias sesiones. Elige un pase con --cinema y --time HH:MM."
    elif not data["sesiones"][0].get("entrada"):
        data["mensaje"] = "La sesión no tiene un enlace de entrada válido del proveedor."
    elif not disabled and (browser or sys.stdout.isatty()):
        try:
            _open_ticket(data["sesiones"][0]["entrada"])
        except (OSError, subprocess.SubprocessError) as exc:
            data["mensaje"] = "No se pudo abrir el navegador. Usa el enlace de entrada."
            encode(data)
            raise RuntimeError("no se pudo abrir el navegador") from exc
        data.update(
            abierto=True, mensaje="Se ha solicitado abrir el enlace. No se ha comprado ninguna entrada."
        )
    else:
        data["mensaje"] = "Enlace disponible en sesiones[0].entrada."
    encode(data)


def duration(raw):
    sign = -1 if raw.startswith("-") else 1
    raw = raw[1:] if raw.startswith(("-", "+")) else raw
    parts = re.findall(r"([0-9]+(?:\.[0-9]*)?|\.[0-9]+)(ns|us|µs|μs|ms|s|m|h)", raw)
    if raw == "0":
        return 0
    units = {"ns": 1e-9, "us": 1e-6, "µs": 1e-6, "μs": 1e-6, "ms": 0.001, "s": 1, "m": 60, "h": 3600}
    seconds = sum(float(n) * units[u] for n, u in parts)
    if (
        not parts
        or "".join(n + u for n, u in parts) != raw
        or not math.isfinite(seconds)
        or seconds > 9223372036
    ):
        raise UsageError("usa un intervalo como 5m, 10m o 1h")
    return sign * seconds


def fingerprint(result):
    sessions = [{k: v for k, v in s.items() if k != "entrada"} for s in result["sesiones"]]
    return (
        sessions,
        *(result.get(k) for k in ("fuente", "zona", "fecha", "total_encontrado", "avisos")),
    )


def watch(app, q):
    once = q.pop("once", False)
    interval = duration(q.pop("interval"))
    if q.get("agenda") or q.get("modo"):
        raise UsageError("el seguimiento no admite --agenda ni --modo. Usa --ocupado, --ida y --vuelta")
    if not once and interval < 300:
        raise UsageError("el intervalo mínimo de seguimiento es de 5 minutos")
    previous = None
    while True:
        result = app.find(q)
        current = fingerprint(result)
        if current != previous:
            payload = dict(
                evento="inicial" if previous is None else "cambio",
                consultado_en=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
                **result,
            )
            print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), flush=True)
            previous = current
        if once:
            return
        time.sleep(interval)


def show_help(cmd: str) -> None:
    if cmd in QUERIES:
        parser(cmd).print_help()
    elif manual := guide(cmd):
        print(manual, end="")
    elif cmd in {"--version", "version"}:
        print("cines --version    Muestra la versión instalada.")
    else:
        raise UsageError(f'comando desconocido "{cmd}". Consulta cines --help')


def run(args):
    if not args or args[0] in HELP_FLAGS | {"help", "ayuda"}:
        if len(args) == 2 and args[1] not in HELP_FLAGS:
            return show_help(args[1])
        print(HELP, end="")
        return
    cmd, *rest = args
    if len(rest) == 1 and rest[0] in HELP_FLAGS:
        return show_help(cmd)
    if cmd in {"version", "--version"}:
        print(__version__)
        return
    if cmd == "mcp":
        if rest == ["--url"]:
            print(MCP_URL)
            return
        if rest not in ([], ["--demo"]):
            raise UsageError("uso: cines mcp [--url | --demo]")
        from .servidor import serve

        return asyncio.run(serve(App(demo=bool(rest))))
    if cmd in {"letterboxd", "config"}:
        from . import perfil

        return perfil.command(args)
    if cmd == "catalogo":
        from . import candidatos

        return candidatos.command(args)
    if cmd == "avisos":
        from . import avisos

        return avisos.command(args, App().find)
    if cmd == "calendario":
        from . import google

        return google.command(args)
    if cmd not in QUERIES:
        raise UsageError(f'comando desconocido "{cmd}". Consulta cines --help')
    q = parse(cmd, rest)
    app = App(demo=q.pop("demo", False))
    as_text = q.pop("texto", False)
    if cmd in {"cinema", "ficha", "prices", "precios"}:
        detail = cmd in {"cinema", "ficha"}
        if detail and not any(k in q for k in ("cine", "cine_id", "recinto_id")):
            found = app.near(q)["cines"]
            if len(found) == 1:
                q["cine_id"] = found[0]["id"]
            else:
                raise UsageError("Indica --cinema NOMBRE o --venue ID de la lista de cinemas.")
        data = catalogo.cinema(app, q) if detail else catalogo.prices(app, q)
        if not as_text:
            return encode(data)
        if detail:
            render(data)
            for c in data["cines"]:
                if c.get("url_cartelera"):
                    print("Cartelera", c["url_cartelera"])
            if "sesiones_publicadas" in data:
                print("Sesiones publicadas", data["sesiones_publicadas"])
            if info := data.get("instalaciones"):
                features = ", ".join(info.get("equipamiento", []))
                print(
                    "Salas",
                    info.get("numero_salas", "sin confirmar"),
                    *(["·", features] if features else []),
                )
                if info.get("aforo_total"):
                    print("  Aforo total", info["aforo_total"], "plazas")
                if info.get("tipo_fuente") and info.get("comprobado_en"):
                    print(" ", info["tipo_fuente"], "·", info["comprobado_en"][:10])
            for room in data.get("salas", []):
                print(f"Sala {room['numero']} · {room['aforo']} plazas · {room['sonido']}")
                print("  Movilidad reducida", room["movilidad_reducida"])
            if data.get("fuente_salas"):
                print("  Fuente", data["fuente_salas"])
        else:
            for price in data["precios"]:
                print(price["cine"], "·", price["condiciones"])
                if "euros_no_festivo" in price:
                    from .exhibidores.util import euros

                    holiday = (
                        euros(price["euros_festivo"]) if "euros_festivo" in price else "sin confirmar"
                    )
                    print(f"  No festivo {euros(price['euros_no_festivo'])} · Festivo {holiday}")
                if price.get("fuente"):
                    print("  Fuente", price["fuente"])
            for note in data["avisos"]:
                print("·", note)
        return
    if cmd == "open":
        return ticket(app, q)
    if cmd == "watch":
        return watch(app, q)
    alert = cmd in {"alerts", "alertas"}
    result = app.near(q) if cmd in {"cinemas", "cerca"} else app.find(q, alert=alert)
    return render(result, alert) if as_text else encode(result)


def main():
    if sys.platform == "win32":
        # La redirección de PowerShell puede utilizar una página de códigos local.
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")
    try:
        run(sys.argv[1:])
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        code, rc = status(exc)
        message = "context canceled" if isinstance(exc, KeyboardInterrupt) else str(exc)
        print(
            json.dumps(
                {"error": {"code": code, "message": message}}, ensure_ascii=False, separators=(",", ":")
            ),
            file=sys.stderr,
        )
        return rc
