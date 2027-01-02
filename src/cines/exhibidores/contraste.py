"""Segunda cartelera pública por sede. Una guía no certifica disponibilidad de venta."""

import json
import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from functools import lru_cache
from importlib.resources import files

from .. import programacion, registro
from ..coincidencias import key
from ..plazo import remaining
from . import tucine

ROOT = "https://tucine.app/cine/"
MAX_GUIDES = 5
# En estas sedes el contraste directo dio la razón a la guía en los
# desacuerdos de hora. Si la jornada no concuerda se conservan ambas versiones.
PREFER_GUIDE = (706, 2626342, 16988765)
# Estos rótulos nombran un ciclo o una versión local. Solo equivalen a la
# película si también coinciden cine, fecha y minuto con la otra fuente.
EVENTS = {
    "2185-madoka-magica": (
        "Madoka Magica",
        "Puella Magi Madoka Magica. La película: La noche de Walpurgis - El ascenso",
    ),
    "4818-quiero-tu-sexo": ("Quiero tu sexo", "I Want Your Sex"),
    "5155-la-invasion-de-los-barbaros": ("La invasión de los bárbaros", "La invasió dels bàrbars"),
    "5096-homenaje-a-michael-caine-hannah-y-sus-hermanas": (
        "Homenaje a Michael Caine: Hannah y Sus Hermanas",
        "Hannah y sus hermanas",
    ),
    "5097-homenaje-a-michael-caine-el-hombre-que-pudo-reinar": (
        "Homenaje a Michael Caine: El Hombre Que Pudo Reinar",
        "Hombre Que Pudo Reinar, El",
    ),
    "5123-disonancia-espejismos": (
        "Disonancia + Espejismos",
        "Disonancia + Espejismos + Coloquio con Rafa Linares, productor - Cine y Derechos Humanos 2026",
    ),
}
UNNAMED = re.compile(
    r"preestreno (?:lunes|martes|miercoles|jueves|viernes|sabado|domingo) [0-9]{1,2} de [a-z]+"
)


@lru_cache(maxsize=1)
def sites():
    return {
        int(i): t
        for i, t in json.loads(files("cines").joinpath("datos/contrastes.json").read_bytes()).items()
    }


def identify(cinema):
    record = sites().get(cinema.get("id"))
    if not record:
        return None
    address, slug, proof = record
    actual = tucine.fingerprint(
        cinema.get("nombre"),
        cinema.get("localidad_nombre"),
        cinema.get("codigo_postal"),
        cinema.get("direccion"),
    )
    if actual != address or len(slug) > 160 or not re.fullmatch(tucine._SLUG, slug):
        return None
    return dict(cinema, fuente_pases=ROOT + slug + "/", huella_guia=proof)


def _language(text):
    words = key(text).replace("v o s e", "vose").split()
    if "vose" in words:
        return "vose"
    if "doblada" in words or "doblado" in words:
        return "doblada"
    return ""


def _index(rows, main=None):
    by_slot = defaultdict(list)
    for row in rows:
        name, hour = key(row["title"]), row["hour"][:5]
        if main is not None and (name, hour) not in main:
            event = EVENTS.get(row.get("slug"))
            if event and name == key(event[0]) and (key(event[1]), hour) in main:
                name = key(event[1])
            if UNNAMED.fullmatch(name):
                continue
        by_slot[name, hour].append(row)
    return by_slot


def _uniform_minutes(rows):
    """Un solo identificador y metraje dentro de una fuente, sin excepciones por pase."""
    film, minutes = rows[0].get("film_id"), rows[0].get("minutes")
    if not film or (minutes or 0) <= 0:
        return None
    if any(
        r.get("film_id") != film
        or r.get("minutes") != minutes
        or r.get("duration_source")
        or r.get("after_note")
        for r in rows
    ):
        return None
    return minutes


def _parallel_minutes(main, guide):
    # Una duración uniforme se puede contrastar sin adjudicar una venta a una versión.
    # Los identificadores son propios de cada fuente, no se comparan entre ellas.
    if len(main) < 2 or len(main) != len(guide):
        return False
    left, right = _uniform_minutes(main), _uniform_minutes(guide)
    if not left or not right or left == right:
        return False
    all_rows = main + guide
    years = {r["year"] for r in all_rows if r.get("year")}
    originals = {key(r["original"]) for r in all_rows if r.get("original")}
    if len({key(r["title"]) for r in all_rows}) != 1 or len(years) > 1 or len(originals) > 1:
        return False

    def markers(rows):
        labels = [key(r.get("version") or "").replace("v o s e", "vose") for r in rows]
        languages = Counter(_language(v) for v in labels)
        other = Counter(v for v in labels if v not in {"", "vose", "doblada", "doblado"})
        rooms = Counter(str(r["room"]) for r in rows if r.get("room"))
        return languages, other, rooms

    a, formats_a, rooms_a = markers(main)
    b, formats_b, rooms_b = markers(guide)
    return (
        any(a)
        and a == b
        and not (formats_a and formats_b and formats_a != formats_b)
        and not (rooms_a and rooms_b and rooms_a != rooms_b)
    )


def _compare_minutes(row, other, url):
    remote = row["minutes"]
    row["durations"] = {"CarteleraCines.es": remote, "Tu Cine": other}
    row["minutes"] = max(remote, other)
    row["guide_url"] = url


def _local_clock(main, guide, common):
    """Un desfase incorrecto en el HTML no puede mover una sesión de hora."""
    if len({title for title, _ in common}) < 2 or len({hour for _, hour in common}) < 2:
        return False
    if 2 * len(common) <= min(len(main), len(guide)):
        return False
    # La hora visible debe explicar más coincidencias que adelantar o
    # retrasar una hora la guía. No se cruzan los límites de la jornada.
    for delta in (-1, 1):
        shifted = sum((title, f"{int(hour[:2]) + delta:02d}{hour[2:]}") in main for title, hour in guide)
        if shifted >= len(common):
            return False
    return True


def merge(rows, local, site, day):
    """La guía solo completa huecos. Nunca mover el enlace del proveedor a otro pase."""
    cid = site["id"]
    name, url = site["nombre"], site["fuente_pases"]
    group = [r for r in rows if r["cinema_id"] == cid and r["date"] == day]
    if any(r.get("source_url") for r in group):
        return False
    main = _index(group)
    candidates = [r for r in local if r["cinema_id"] == cid and r["date"] == day]
    guide = _index(candidates, main)
    if not guide:
        return False
    common = main.keys() & guide.keys()
    marked = sum(bool(r.get("peninsula_clock")) for r in candidates)
    if marked and (marked != len(candidates) or not _local_clock(main, guide, common)):
        rows.notices.append(
            f"No se pudo confirmar la hora local de {name} en Tu Cine el {day}. "
            f"Comprueba los pases en {site.get('url_cartelera') or url}"
        )
        return False
    prefer = (
        cid in PREFER_GUIDE
        # En Axion exigimos además una sustitución, nunca una mera ausencia.
        and (cid != 706 or len(main) == len(guide))
        and len(main) - len(common) == 1
        and len(common) >= 8
        and 10 * len(common) >= 9 * max(len(main), len(guide))
    )
    extra = 0
    removed = []
    compared = False
    for slot, items in guide.items():
        others = main.get(slot, [])
        # No adjudicar una etiqueta a dos ventas distintas a la misma hora.
        if len(others) == len(items) == 1:
            orig, ref = others[0], items[0]
            a, b = _language(orig.get("version", "")), _language(ref.get("version", ""))
            same_room = not ref.get("room") or orig.get("room") in (None, "", ref["room"])
            conflict = a and b and a != b
            if conflict:
                orig.update(version="", unverified=True, url="")
                rows.notices.append(f"Las fuentes discrepan sobre la versión en {name} a las {slot[1]}.")
            elif same_room and ref.get("version") and not orig.get("version"):
                orig.update(version=ref["version"], source_url=url, checked=ref["checked"])
                compared = True
            if (
                ref.get("version_source")
                and not conflict
                and same_room
                and (
                    orig.get("version") == ref["version"]
                    or (key(orig.get("version") or "") in {"vose", "v o s e"} and b == "vose")
                )
            ):
                orig.update(
                    version=ref["version"],
                    version_source=ref["version_source"],
                    version_checked=ref["version_checked"],
                )
                if ref.get("room"):
                    orig["room"] = ref["room"]
            remote, other = orig.get("minutes"), ref.get("minutes")
            if not conflict and ref.get("after_note"):
                orig["after_note"] = ref["after_note"]
            if other and not remote and not conflict:
                orig.update(
                    minutes=other, source_url=url, checked=ref["checked"], minutes_from_guide=True
                )
                if ref.get("duration_source"):
                    orig["duration_source"] = ref["duration_source"]
                compared = True
            elif other and remote != other and not ref.get("duration_source") and not conflict:
                # Si el exhibidor no ha dado minutos, dos guías pueden diferir.
                # Usar el fin más tardío evita recomendar un plan demasiado justo.
                _compare_minutes(orig, other, url)
                compared = True
            original = ref.get("original") or (
                ref["title"] if key(ref["title"]) != key(orig["title"]) else ""
            )
            if original and not orig.get("original"):
                orig["original"] = original
            continue
        if others:
            if _parallel_minutes(others, items):
                for orig in others:
                    _compare_minutes(orig, items[0]["minutes"], url)
                compared = True
                continue
            # Una ficha sin idioma no justifica asignar su venta al primer idioma publicado.
            versions = {_language(r.get("version", "")) for r in items}
            if not {"vose", "doblada"}.issubset(versions):
                continue
            existing = {_language(r.get("version", "")) for r in others}
            if "" in existing:
                if len(others) != 1:
                    continue
                rows.remove(others[0])
            items = [r for r in items if _language(r.get("version", "")) not in existing]
        for ref in items:
            rows.append(dict(ref, unverified=True, url=""))
            extra += 1
    for slot, existing in main.items():
        if slot in guide:
            continue
        if prefer:
            for orig in existing:
                rows.remove(orig)
            removed.append(existing[0]["title"] + " " + slot[1])
        elif extra and common and any(k[0] == slot[0] and k not in main for k in guide):
            # Solo una discrepancia sobre esa película puede afectar a su venta.
            for orig in existing:
                orig.update(unverified=True, url="")
    if removed:
        rows.notices.append(
            f"Horarios discrepantes en {name}. Solo CarteleraCines.es anuncia "
            + ", ".join(removed)
            + ". Confirma con el cine antes de desplazarte."
        )
    if extra or compared:
        rows.notices.append(
            f"Datos de {name} según Tu Cine. Los pases de una sola guía requieren confirmación del cine. {url}"
        )
    return True


class Window:
    """Presupuesto compartido solo por los municipios de esta consulta."""

    def __init__(self, limit=None):
        self.left = MAX_GUIDES if limit is None else limit
        self.next_read = 0.0
        # Un recinto sin contrastar se nombra una sola vez, aunque vuelva a
        # aparecer en otro municipio de la misma consulta.
        self.unchecked = set()

    def _fetch(self, site):
        delay = self.next_read - time.monotonic()
        if delay > 0:
            time.sleep(remaining(delay))
        self.next_read = time.monotonic() + 1
        today = datetime.now(tucine.schedule_zone(site)).date()
        return tucine.Guide(site).schedule(today)

    def reconcile(self, rows, cinemas, day, film=""):
        official = {r["cinema_id"] for r in rows if r.get("source_url") and r["date"] == day}
        sites_to_read = [s for c in cinemas if c["id"] not in official and (s := identify(c))]
        seen = {r["cinema_id"] for r in rows}
        sites_to_read.sort(key=lambda c: (c["id"] in seen, c.get("distancia_km", 0)))
        supplemented = False
        for i, site in enumerate(sites_to_read):
            if not self.left or remaining() < 3:
                pending = [s for s in sites_to_read[i:] if s["id"] not in self.unchecked]
                if pending:
                    self.unchecked.update(s["id"] for s in pending)
                    rows.notices.append(
                        "Contraste parcial con Tu Cine. Sin comprobar: "
                        + ", ".join(s["nombre"] for s in pending)
                        + ". Indica un cine para comprobarlo en detalle."
                    )
                break
            self.left -= 1
            url = site["fuente_pases"]
            cache_key = f"guia:{site['id']}:{site['huella_guia']}:{url.split('/')[-2]}"
            try:
                items, when = registro.cached(
                    cache_key, 900, lambda site=site: self._fetch(site), domain="tucine.app"
                )
            except registro.Unavailable:
                rows.notices.append(f"No se pudo contrastar {site['nombre']} con Tu Cine. {url}")
                continue
            local = []
            for item in items:
                if item["date"] == day:
                    record = dict(
                        item, cinema_id=site["id"], source_url=url, checked=programacion.checked(when)
                    )
                    tucine.enrich(record, site["id"])
                    local.append(record)
            if local:
                supplemented = merge(rows, local, site, day) or supplemented
            else:
                rows.notices.append(tucine.no_showtimes(site, day, film, items))
        return supplemented
