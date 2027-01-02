"""Planifica sesiones de cine, incluida la ida y el regreso."""

import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from .coincidencias import check_format as check_format
from .coincidencias import has_tags, match_listings
from .coincidencias import key as key
from .errors import NoRoute, UsageError
from .tiempos import (
    Constraints,
    constraints,
    parse_local,
    shift,
    stamp,
    validate_filters,
)
from .tiempos import day as day

SOURCE_NAME = "CarteleraCines.es"
DEMO_SOURCE = "Demostración ficticia en Madrid"
MAX_CITIES = 6
_MAX_ROUTED_SESSIONS = 5


class Source(Protocol):
    def nearby(self, q: dict) -> list[dict]: ...
    def listings(self, city: str, day: str, film: str, releases: bool) -> list[dict]: ...


class Services(Protocol):
    def free_busy(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]: ...
    def travel(
        self,
        q: dict,
        cinema: dict,
        mode: str,
        start: datetime,
        end: datetime,
    ) -> tuple[int, int]: ...


def coords(s: str) -> tuple[float, float]:
    try:
        lat, lon = map(float, s.split(","))
        if abs(lat) <= 90 and abs(lon) <= 180:
            return lat, lon
    except (AttributeError, ValueError):
        pass
    raise UsageError("usa --coords latitud,longitud, por ejemplo 40.4168,-3.7038")


def validate_place(q: dict) -> dict:
    q = q.copy()
    if "ciudad" in q:
        q["ciudad"] = q["ciudad"].strip()
    if bool(q.get("ciudad")) == bool(q.get("coords")):
        raise UsageError("indica una sola ubicación con --ciudad o --coords")
    if q.get("coords"):
        coords(q["coords"])
    if q.get("radio", 0) == 0:
        q["radio"] = 10
    if not 0 < q["radio"] <= 200:
        raise UsageError("el radio debe estar entre 0 y 200 km, sin incluir 0")
    return q


def zone(q: dict, cinemas: list[dict]) -> ZoneInfo:
    if q.get("coords") and coords(q["coords"])[0] < 31:
        return ZoneInfo("Atlantic/Canary")
    for cinema in cinemas:
        code = str(cinema.get("codigo_postal") or "").strip()
        if len(code) == 5 and code.isascii() and code.isdecimal() and "01" <= code[:2] <= "52":
            return ZoneInfo("Atlantic/Canary" if code.startswith(("35", "38")) else "Europe/Madrid")
    # Una ficha incompleta tampoco debe cambiar el día civil de la consulta.
    if q.get("ciudad"):
        from . import geografia

        if (town := geografia.resolve(q["ciudad"])) and town["ine"][:2] in {"35", "38"}:
            return ZoneInfo("Atlantic/Canary")
    return ZoneInfo("Europe/Madrid")


def _place(q: dict) -> dict:
    # Los proveedores de ubicación y rutas no necesitan la agenda ni los títulos.
    return {k: q[k] for k in ("ciudad", "coords", "radio") if q.get(k)}


def nearby(q: dict, source: Source, demo: bool = False) -> dict:
    place = _place(validate_place(q))
    rows = source.nearby(place)
    notices = list(getattr(rows, "notices", ()))
    if len(rows) >= 50:
        notices.append("El proveedor devuelve como máximo 50 cines cercanos.")
    seen = set()
    cinemas = []
    for row in rows:
        if q.get("recinto_id") and row.get("recinto_id") != q["recinto_id"]:
            continue
        km = row["distancia_km"]
        if km > place["radio"] or row["id"] in seen:
            continue
        seen.add(row["id"])
        # Al medio metro se redondea hacia arriba, también en los empates.
        cinema = dict(row, distancia_km=math.floor(km * 1000 + 0.5) / 1000)
        if not cinema.get("codigo_postal"):
            cinema.pop("codigo_postal", None)
        cinemas.append(cinema)
    cinemas.sort(key=lambda c: c["distancia_km"])
    if place.get("ciudad"):
        notices.append("Distancias desde la referencia de la localidad, no desde tu posición.")
    result = {"fuente": DEMO_SOURCE if demo else SOURCE_NAME, "cines": cinemas}
    if not demo and any(c.get("url_cartelera") for c in cinemas):
        result["fuente"] = "CINES · catálogo local y CarteleraCines.es"
    if notices:
        result["avisos"] = notices
    return result


def _notices(q: dict, rules: Constraints, notices: list[str]) -> None:
    if q.get("pendientes"):
        notices.append(
            "Solo coincidencias inequívocas por título y año o ID confirmado. "
            "Para traducciones usa letterboxd alias."
        )
    mode = q.get("modo")
    if not (mode or q.get("ida") or q.get("vuelta")):
        notices.append("Sin desplazamiento. Indica ida y vuelta para incluirlos.")
    if mode:
        notices.append("Trayectos estimados por Google Maps. No se incluye el aparcamiento.")
    if mode == "pie":
        notices.append("Las rutas a pie están en beta y pueden omitir aceras o caminos peatonales.")
    if mode == "coche":
        notices.append("El cálculo en coche no tiene en cuenta el tráfico en tiempo real.")
    if rules.tags:
        notices.append("Solo se incluyen etiquetas confirmadas por la cartelera.")


def _listings(q: dict, source: Source, cities: list[str], date: str, notices: list[str]) -> list[dict]:
    if len(cities) > MAX_CITIES:
        cities = cities[:MAX_CITIES]
        notices.append(
            f"Cobertura parcial. Solo se han consultado las {MAX_CITIES} localidades más cercanas."
        )
    rows = []
    failures = []
    for city in cities:
        try:
            batch = source.listings(city, date, q.get("pelicula", ""), q.get("estrenos", False))
            rows.extend(batch)
            notices.extend(getattr(batch, "notices", ()))
        except (RuntimeError, OSError) as exc:
            failures.append(exc)
            notices.append(f"Cobertura parcial. No se pudo consultar {city}.")
    if failures and len(failures) == len(cities):
        raise failures[0]
    return rows


def show_key(show: dict) -> tuple:
    """Un horario puede tener varias versiones, salas o entradas distintas."""
    hour = show.get("hour", "")
    return (
        show["cinema_id"],
        show.get("film_id", 0),
        show.get("title", ""),
        show["date"],
        hour + ":00" if len(hour) == 5 else hour,
        show.get("version", ""),
        str(show.get("room") or ""),
        show.get("url") or "",
    )


@dataclass
class _Candidate:
    show: dict
    cinema: dict
    start: datetime
    end: datetime | None

    def order(self) -> tuple:
        return (
            self.start,
            self.cinema["distancia_km"],
            self.cinema["id"],
            self.show["title"],
            self.show.get("version", ""),
            str(self.show.get("room") or ""),
            self.show.get("url") or "",
        )

    def session(self, out: int, back: int, leave: datetime, arrival: datetime | None) -> dict:
        row = {
            "cine_id": self.cinema["id"],
            "pelicula_id": self.show.get("film_id", 0),
            "pelicula": self.show["title"],
            "cine": self.cinema["nombre"],
            "ciudad": self.cinema["localidad_nombre"],
            "km": self.cinema["distancia_km"],
            "version": self.show.get("version", ""),
            "ida_min": out,
            "vuelta_min": back,
            "salir": stamp(leave),
            "inicio": stamp(self.start),
        }
        if self.cinema.get("recinto_id"):
            row["recinto_id"] = self.cinema["recinto_id"]
        if self.show.get("cycle"):
            row["ciclo"] = self.show["cycle"]
        if self.show.get("room"):
            row["sala"] = str(self.show["room"])
        if self.cinema.get("url_cartelera"):
            row["url_cartelera"] = self.cinema["url_cartelera"]
        if self.show.get("source_url"):
            row.update(fuente_sesion=self.show["source_url"], comprobado_en=self.show["checked"])
        if self.show.get("film_page"):
            row["ficha_cine"] = self.show["film_page"]
        if self.show.get("version_source"):
            row.update(
                fuente_version=self.show["version_source"],
                version_comprobada_en=self.show["version_checked"],
            )
        if self.show.get("references"):
            row["fichas_origen"] = self.show["references"]
        if self.show.get("possible_duplicate"):
            row["posible_duplicado"] = True
        if self.show.get("unverified"):
            row["sin_confirmar"] = True
        if self.show.get("minutes"):
            row["duracion_min"] = self.show["minutes"]
            if self.show.get("durations"):
                row["duraciones_publicadas"] = self.show["durations"]
                if self.show.get("guide_url"):
                    row["fuente_contraste"] = self.show["guide_url"]
                if self.show.get("cinema_minutes_source"):
                    row["fuente_duracion_cine"] = self.show["cinema_minutes_source"]
                    row["fecha_duracion_cine"] = self.show["cinema_minutes_date"]
            if self.show.get("duration_source"):
                row["fuente_duracion"] = self.show["duration_source"]
        if self.end and arrival:
            row.update(fin_estimado=stamp(self.end), regreso_estimado=stamp(arrival))
        if self.show.get("url") and not row.get("sin_confirmar") and not row.get("posible_duplicado"):
            row["entrada"] = self.show["url"]
        return row


def _candidates(
    q: dict,
    cinemas: dict[int, dict],
    rows: list[dict],
    watchlist: dict,
    rules: Constraints,
    now: datetime,
    tz: ZoneInfo,
    notices: list[str],
) -> tuple[list[_Candidate], set[str]]:
    match = match_listings(watchlist, rows) if q.get("pendientes") else None
    ids = set(q.get("pelicula_ids", []))
    needs_end = rules.busy or q.get("agenda") or rules.deadline or q.get("modo")
    seen = set()
    options = []
    wanted = key(q["pelicula"]) if q.get("_titulo_exacto") else ""
    suggestions = set()
    invalid = unknown = 0
    for show in rows:
        if ids and show.get("film_id") not in ids:
            continue
        cinema = cinemas.get(show.get("cinema_id"))
        if not cinema or show.get("date") != rules.date:
            continue
        version = show.get("version", "")
        if not has_tags(version, rules.tags) or (match and not match(show)):
            continue
        try:
            start = parse_local(rules.date, show.get("hour", ""), tz)
        except UsageError:
            invalid += 1
            continue
        if not show.get("title"):
            invalid += 1
            continue
        if (
            start < now
            or (rules.earliest and start < rules.earliest)
            or (rules.latest and start > rules.latest)
        ):
            continue
        if wanted:
            names = (key(show["title"]), key(show.get("original", "")))
            if wanted not in names:
                # El filtro de título puede devolver secuelas o títulos más largos.
                # Nunca convertir una sugerencia en una sesión ni abrir su entrada.
                if any(wanted in name for name in names) and len(show["title"]) <= 512:
                    suggestions.add(show["title"])
                continue
        slot = show_key(show)
        if slot in seen:
            continue
        seen.add(slot)
        end = None
        if show.get("minutes", 0) > 0:
            end = shift(start, show["minutes"] + rules.extra)
            if not rules.fits(now, start, end):
                continue
        elif needs_end:
            unknown += 1
            continue
        options.append(_Candidate(show, cinema, start, end))
    if invalid:
        subject = "Una sesión omitida" if invalid == 1 else f"{invalid} sesiones omitidas"
        notices.append(f"{subject} por datos incompletos u hora ambigua.")
    if unknown:
        subject = "Una sesión omitida" if unknown == 1 else f"{unknown} sesiones omitidas"
        notices.append(f"{subject} por falta de duración confirmada.")
    options.sort(key=_Candidate.order)
    return options, suggestions


def _sessions(
    q: dict,
    options: list[_Candidate],
    rules: Constraints,
    now: datetime,
    services: Services | None,
    notices: list[str],
) -> list[dict]:
    mode = q.get("modo")
    if (mode or q.get("agenda")) and services is None:
        raise UsageError("servicios de agenda o rutas sin configurar")
    if q.get("agenda") and options:
        # Una única consulta incluye los dos trayectos y las vueltas tras medianoche.
        first = options[0].start
        last = max((o.end for o in options if o.end), key=datetime.timestamp)
        rules.busy.extend(services.free_busy(shift(first, -600 - rules.early), shift(last, 600)))

    sessions = []
    routed = no_route = 0
    missed = late = overlap = 0
    for option in options:
        out, back = q.get("ida", 0), q.get("vuelta", 0)
        target = shift(option.start, -rules.early)
        if mode:
            if not rules.fits(now, target, option.end):
                if target < now:
                    missed += 1
                else:
                    overlap += 1
                continue
            if routed >= _MAX_ROUTED_SESSIONS:
                notices.append(
                    "Cobertura parcial. Rutas limitadas a las cinco primeras sesiones "
                    "para controlar el coste."
                )
                break
            routed += 1
            try:
                out, back = services.travel(_place(q), option.cinema, mode, target, option.end)
            except NoRoute:
                no_route += 1
                continue
        leave = shift(target, -out)
        arrival = shift(option.end, back) if option.end else None
        if rules.fits(now, leave, arrival):
            session = option.session(out, back, leave, arrival)
            if rules.early:
                session["llegar_antes_de"] = stamp(target)
            sessions.append(session)
        elif mode or rules.early:
            if leave < now:
                missed += 1
            elif rules.deadline and arrival and arrival.astimezone(UTC) > rules.deadline:
                late += 1
            else:
                overlap += 1
    for count, reason in (
        (no_route, "sin ruta confirmada"),
        (missed, "porque ya tendrías que haber salido"),
        (late, "por volver después de la hora límite"),
        (overlap, "por coincidir con una franja ocupada"),
    ):
        if count:
            subject = "Se ha descartado un pase" if count == 1 else f"Se han descartado {count} pases"
            notices.append(f"{subject} {reason}.")
    return sessions


def page(sessions: list[dict], q: dict, limit: int) -> dict:
    """Paginar solo después de ordenar. Sin inicio se conserva la salida de la CLI anterior."""
    offset = q.get("inicio", 0)
    result = {"total_encontrado": len(sessions), "sesiones": sessions[offset : offset + limit]}
    if "inicio" in q:
        result.update(inicio=offset, hay_mas=offset + limit < len(sessions))
    return result


def search(
    q: dict,
    source: Source,
    *,
    demo: bool = False,
    watchlist: dict | None = None,
    services: Services | None = None,
    all_results: bool = False,
    now: datetime | None = None,
) -> dict:
    """Busca sesiones y conserva el recuento completo antes de limitar la respuesta."""
    q = validate_place(q)
    if demo and (q.get("modo") or q.get("agenda")):
        raise UsageError(
            "la demostración funciona sin servicios externos. Usa --ida, --vuelta y --ocupado"
        )
    validate_filters(q)
    now = (now or datetime.now(UTC)).astimezone(UTC)
    area = nearby(q, source, demo)
    tz = zone(q, area["cines"])
    rules = constraints(q, tz, now)
    notices = area.get("avisos", [])
    _notices(q, rules, notices)
    watchlist = watchlist or {}
    from .recintos import query_city, scoped, selected

    ids = set(q.get("cine_ids", []))
    cinemas = {c["id"]: c for c in area["cines"] if (not ids or c["id"] in ids) and selected(q, c)}
    sessions = []
    suggestions = set()
    if cinemas:
        cities = list(dict.fromkeys(query_city(c) for c in cinemas.values()))
        rows = _listings(
            q, scoped(source, cinemas.values(), q.get("guias")), cities, rules.date, notices
        )
        options, suggestions = _candidates(q, cinemas, rows, watchlist, rules, now, tz, notices)
        sessions = _sessions(q, options, rules, now, services, notices)
        for opt in options:
            note = opt.show.get("after_note")
            if note and note not in notices:
                notices.append(note)
    if any(s.get("duraciones_publicadas") for s in sessions):
        notices.append(
            "Las fuentes indican duraciones distintas. Para esos pases, el fin estimado usa la más larga. Confirma la duración con el cine."
        )
    if any(
        s.get("fuente_sesion") or s.get("sin_confirmar") or s.get("fuente_contraste") for s in sessions
    ):
        from .exhibidores import vandyck

        area["fuente"] = vandyck.describe(sessions, notices, area["fuente"], bool(q.get("modo")))
        if any(
            s.get("fuente_sesion", "").startswith("https://tucine.app/") or s.get("fuente_contraste")
            for s in sessions
        ):
            area["fuente"] += " y Tu Cine"
        if any(
            s.get("fuente_sesion")
            and not s["fuente_sesion"].startswith(
                ("https://tucine.app/", "https://salamanca.cinesvandyck.com/")
            )
            for s in sessions
        ):
            area["fuente"] += " y carteleras oficiales"
    result = {
        "fuente": area["fuente"],
        "zona": str(tz),
        "fecha": rules.date,
        "margen_min": rules.extra,
    }
    if all_results:
        result.update(total_encontrado=len(sessions), sesiones=sessions)
    else:
        result.update(page(sessions, q, q.get("limite") or 10))
    if not sessions and suggestions:
        result["titulos_sugeridos"] = sorted(suggestions)[:3]
    if q.get("pendientes") and watchlist.get("updated"):
        result["fecha_exportacion_local"] = stamp(watchlist["updated"])
    # La demostración reproduce el contrato publicado, incluido el aviso de ejemplo.
    if demo and sessions:
        notices.append(
            "El fin es una estimación. Los enlaces de CarteleraCines.es pueden ser de afiliación."
        )
    else:
        if any(not s.get("version") for s in result["sesiones"]):
            notices.append("Cuando falta la versión, comprueba el idioma con el cine.")
        if any(not s.get("duracion_min") for s in result["sesiones"]):
            notices.append("Sin duración confirmada no se puede estimar el fin de ese pase.")
        if any(s.get("fin_estimado") for s in result["sesiones"]):
            notices.append("El fin es una estimación.")
        if any(s.get("entrada") for s in result["sesiones"]):
            notices.append("Los enlaces de CarteleraCines.es pueden ser de afiliación.")
    if notices:
        result["avisos"] = notices
    return result
