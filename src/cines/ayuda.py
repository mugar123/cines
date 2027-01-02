"""Ayuda de la terminal. Mostrarla no abre el perfil ni inicia conexiones."""

from textwrap import wrap

MCP_URL = "https://cines-mcp.papertok-mugar123.workers.dev/mcp"

HELP = """CINES · Cartelera y horarios de cine en España

Uso
  cines COMANDO [opciones]
  cines search [CIUDAD] ["PELÍCULA"] [opciones]

Primeros pasos
  cines search Madrid -d tomorrow --after 19:00 --text
  cines search Madrid "La última órbita" --demo --vose --text

Cines y precios
  cinemas      Encuentra cines por localidad o coordenadas.
  cinema       Consulta la ficha, las salas y los formatos de un cine.
  prices       Compara tarifas orientativas para una fecha.

  cines cinemas Sevilla --radius 4
  cines cinema Madrid --cinema "Renoir Retiro" --text
  cines prices Valladolid --cinema Broadway -d tomorrow

Cartelera y entradas
  search       Busca una película o consulta las próximas sesiones de la zona.
  releases     Consulta los estrenos anunciados para la fecha.
  open         Obtén el enlace del pase o abre la taquilla en el navegador.
  watch        Sigue los cambios de horario hasta pulsar Ctrl+C.

  cines search Madrid "La odisea" -d tomorrow --after 20:00 --limit 5
  cines search Barcelona --format VOSE,IMAX --arrive-by 23:30 --text
  cines search Sevilla --format "SUB ESP" --text
  cines search --coords 40.4168,-3.7038 --radius 3 --before 21:00
  cines releases Valencia -d tomorrow
  cines open Madrid "La odisea" --cinema Renoir --time 20:30 --no-browser
  cines watch Madrid "La odisea" --interval 10m

Planifica la salida
  --busy          Evita una franja ocupada. Puedes repetir la opción.
  --outbound      Minutos para llegar al cine. Usa --return para la vuelta.
  --arrive-early  Minutos de antelación para estar ya en el cine.
  --buffer        Minutos de anuncios y tráileres. El valor inicial es 15.
  --arrive-by     Hora límite para estar de vuelta, incluido el viaje.
  --mode          walk, drive o transit con --coords y Google Routes.

  cines search Madrid --busy 17:00-19:00 --vose --text
  cines search Bilbao --outbound 15 --return 20 --arrive-by 23:30

Pendientes y avisos
  letterboxd   Vincula una carpeta, un ZIP o un CSV exportado de Letterboxd.
  watchlist    Busca películas de tu lista con sesiones en la zona.
  alerts       Muestra coincidencias nuevas y las recuerda por película y zona.
  avisos       Configura avisos diarios en macOS o Windows.

  cines letterboxd vincular "./mis-pendientes"
  cines letterboxd estado
  cines watchlist Madrid -d tomorrow
  cines alerts Bilbao --releases
  cines avisos estado

Preferencias e integraciones
  config       Guarda tu ubicación habitual y el radio de búsqueda.
  calendario   Conecta Google Calendar para usar --calendar.
  catalogo     Consulta y revisa propuestas de recintos.
  mcp          Conecta tu agente a Cloudflare o inicia el servidor local.

  cines config set ciudad Málaga
  cines config set radio 5
  cines calendario estado
  cines catalogo listar
  cines mcp --url          Dirección pública para agentes, sin clave.
  cines mcp --demo

Fechas y salida
  -d, --date   today, tomorrow, hoy, mañana o una fecha YYYY-MM-DD.
  --limit      Máximo de sesiones visibles, de 1 a 100. Por defecto se ven 10.
  --offset     Omite las sesiones ya leídas. Usa 0 para la primera página.
  --text       Muestra un horario legible. La salida habitual es JSON.
  --demo       Prueba la cartelera ficticia de Madrid sin conexión.

  Para hoy se muestran los pases a los que aún puedes llegar.
  watch emite una línea JSON al arrancar y otra cuando hay cambios.
  open necesita una sesión única con enlace válido. Nunca compra entradas.

Ayuda
  cines search --help     Opciones y ejemplos de una búsqueda.
  cines help COMANDO      Guía de un comando, por ejemplo cines help mcp.
  cines --version         Versión instalada.
"""

# La sintaxis de los argumentos posicionales depende del comando elegido.
_QUERIES = {
    "cinemas": ("[CIUDAD]", "Busca cines por distancia.", "Sevilla --radius 4 --text"),
    "cinema": (
        "[CIUDAD]",
        "Consulta la ficha y las salas de un cine.",
        'Madrid --cinema "Renoir Retiro" --text',
    ),
    "prices": (
        "[CIUDAD]",
        "Consulta tarifas orientativas para la fecha elegida.",
        "Valladolid --cinema Broadway -d tomorrow",
    ),
    "search": (
        '[CIUDAD] ["PELÍCULA"]',
        "Busca sesiones que encajen en tu horario.",
        'Madrid "La odisea" -d tomorrow --after 20:00 --limit 5',
    ),
    "releases": ("[CIUDAD]", "Consulta estrenos de la zona.", "Valencia -d tomorrow --text"),
    "open": (
        '[CIUDAD] "PELÍCULA"',
        "Obtén el enlace de taquilla de una sesión concreta.",
        'Madrid "La odisea" --cinema Renoir --time 20:30 --no-browser',
    ),
    "watch": (
        '[CIUDAD] ["PELÍCULA"]',
        "Sigue los cambios de la cartelera en JSON por línea.",
        'Madrid "La odisea" --interval 10m',
    ),
    "watchlist": (
        "[CIUDAD]",
        "Cruza tus pendientes de Letterboxd con la cartelera.",
        "Madrid -d tomorrow --vose",
    ),
    "alerts": (
        "[CIUDAD]",
        "Muestra y registra las coincidencias nuevas por película y zona.",
        "Bilbao --releases",
    ),
    "cerca": ("", "Busca cines por distancia.", "--ciudad Sevilla --radio 4"),
    "ficha": ("", "Consulta la ficha y las salas de un cine.", '--ciudad Madrid --cine "Renoir Retiro"'),
    "precios": (
        "",
        "Consulta tarifas orientativas para una fecha.",
        "--ciudad Valladolid --cine Broadway --fecha mañana",
    ),
    "buscar": (
        '"PELÍCULA"',
        "Busca sesiones de una película.",
        '"La odisea" --ciudad Madrid --desde 20:00 --vose',
    ),
    "cartelera": (
        "",
        "Consulta las próximas sesiones de la zona.",
        "--coords 40.4168,-3.7038 --radio 3",
    ),
    "hoy": ("", "Consulta la cartelera de hoy.", "--ciudad Barcelona --desde 18:00 --texto"),
    "estrenos": ("", "Consulta los estrenos anunciados.", "--ciudad Valencia --fecha mañana"),
    "pendientes": (
        "",
        "Cruza tu lista local con las sesiones de la zona.",
        "--ciudad Madrid --ocupado 18:00-20:00",
    ),
    "alertas": (
        "",
        "Muestra y registra las coincidencias nuevas por película y zona.",
        "--ciudad Bilbao --estrenos",
    ),
}

_DETAILS = {
    "config": """Guarda tus preferencias en este equipo.

Uso
  cines config ver
  cines config set ciudad "Santiago de Compostela"
  cines config set coords 40.4168,-3.7038
  cines config set radio 5

La ciudad y las coordenadas se sustituyen entre sí. El radio se indica en km.
Una ubicación que indiques al buscar tiene prioridad sobre la guardada.""",
    "letterboxd": """Vincula una exportación de Letterboxd guardada en tu equipo.

Uso
  cines letterboxd vincular RUTA
  cines letterboxd estado
  cines letterboxd alias ORIGINAL LOCAL
  cines letterboxd desvincular

RUTA admite una carpeta, un ZIP o watchlist.csv. En una carpeta se lee la
exportación más reciente. Al desvincular se conservan los archivos originales.

Ejemplos
  cines letterboxd vincular "./mis-pendientes"
  cines letterboxd alias "The Odyssey" "La odisea"
  cines watchlist Madrid -d tomorrow --text""",
    "calendario": """Conecta Google Calendar para consultar tus franjas ocupadas.

Uso
  cines calendario conectar RUTA_JSON
  cines calendario estado
  cines calendario desconectar

Utiliza un cliente OAuth de escritorio. El acceso se guarda en el llavero de
macOS o con DPAPI en Windows. Con --calendar se comprueba la disponibilidad
del calendario principal. También puedes indicar intervalos con --busy.

Ejemplos
  cines search Madrid --calendar --outbound 15 --return 20
  cines search Madrid --busy 17:00-19:00 --busy 22:30-23:00""",
    "catalogo": """Revisa propuestas de cines en el catálogo local.

Uso
  cines catalogo listar
  cines catalogo proponer NOMBRE MUNICIPIO URL
  cines catalogo revisar ID ESTADO URL_EVIDENCIA
  cines catalogo actualizar [--csv RUTA]
  cines catalogo activar
  cines catalogo desactivar

Estados admitidos
  regular, estacional, ocasional, sin_confirmar, cerrado

La actualización consulta el registro de Castilla y León o un CSV local.
Las propuestas necesitan revisión antes de aparecer en las búsquedas.""",
    "avisos": """Gestiona los avisos diarios de pendientes en macOS o Windows.

Uso
  cines avisos previsualizar [opciones]
  cines avisos activar [opciones]
  cines avisos estado
  cines avisos pausar
  cines avisos borrar-historial

Opciones
  --hora HH:MM             Hora local de la comprobación.
  --silencio HH:MM-HH:MM   Franja en la que se omiten avisos.
  --estrenos               Limita los avisos a estrenos.

Guarda una ubicación y vincula la exportación de Letterboxd antes de activar
los avisos. Al borrar el historial volverás a ver coincidencias anteriores.

Ejemplos
  cines avisos previsualizar --hora 10:00 --estrenos
  cines avisos activar --hora 10:00 --silencio 22:00-08:00 --estrenos""",
    "mcp": f"""Conecta un agente a CINES.

Opción por defecto para agentes · Cloudflare
  {MCP_URL}

Pega esta URL en el cliente MCP con transporte HTTP. Funciona con el
ordenador apagado y ofrece nueve herramientas de lectura. Para planificar,
tu agente puede enviar minutos de viaje y franjas ocupadas con permiso.
Evita enviar cuentas, credenciales, direcciones o detalles de eventos.
Para agentes que solo abren enlaces, consulta la guía de Instinct.
  https://cines-mcp.papertok-mugar123.workers.dev/developers/instinct.md

Uso
  cines mcp --url          Imprime solo la URL pública. No abre la red.
  cines mcp                Inicia el MCP local por entrada y salida estándar.
  cines mcp --demo         Inicia el MCP local con datos ficticios.

Registro público desde la terminal con CINES instalado
  codex mcp add cines --url "$(cines mcp --url)"
  claude mcp add --transport http --scope user cines "$(cines mcp --url)"

Servidor local opcional · 11 herramientas
  codex mcp add cines-local -- cines mcp
  claude mcp add --transport stdio --scope user cines-local -- cines mcp

Usa cines-local si necesitas tu perfil, Letterboxd, agenda, rutas o avisos.
Si el cliente no encuentra cines, indica la ruta completa del ejecutable.
Con --demo se bloquea el alta de avisos.""",
}

_NOTES = {
    "search": """Omite el título para consultar toda la cartelera. Para una película usa
el título completo. La hora de regreso incluye anuncios, película y vuelta.

  cines search Barcelona --format VOSE,IMAX --arrive-by 23:30 --text
  cines search Sevilla --format "SUB ESP" --text
  cines search Madrid --busy 17:00-19:00 --outbound 15 --return 20
  cines search Madrid "La última órbita" --demo --vose --text""",
    "watch": """La primera consulta se imprime siempre. Después solo se emiten los cambios.
Pulsa Ctrl+C para terminar. Usa --busy, --outbound y --return para planificar.
El seguimiento no consulta Google Calendar ni Google Routes.

  cines watch Madrid --once --demo""",
    "open": """Hace falta una sesión única con enlace válido. --limit 1 no resuelve empates.
En una terminal interactiva se abre la taquilla salvo que uses --no-browser.
CINES nunca compra entradas.""",
    "cinema": """Si hay varios resultados, consulta cines cinemas y selecciona uno mediante
--cinema-id o --venue. Las instalaciones dependen de la información publicada.""",
    "prices": "Confirma la tarifa final y los suplementos en la taquilla del cine.",
    "watchlist": "Vincula la exportación local con cines letterboxd vincular RUTA.",
    "alerts": """La primera consulta incluye las coincidencias actuales. Las siguientes solo
muestran novedades. Para consultar sin guardar el resultado, usa watchlist.""",
}

# Los indicadores disponibles y sus descripciones se leen del analizador real.
_GROUPS = (
    ("Ubicación y cine", ("ciudad", "coords", "radio", "cine", "cine_id", "recinto_id")),
    (
        "Película y horario",
        (
            "pelicula",
            "fecha",
            "desde",
            "hasta",
            "time",
            "vose",
            "formato",
            "limite",
            "inicio",
            "guias",
            "estrenos",
        ),
    ),
    (
        "Disponibilidad y trayectos",
        ("ocupado", "ida", "vuelta", "antelacion", "margen", "antes_de", "agenda", "modo"),
    ),
    ("Seguimiento", ("interval", "once", "pendientes")),
    ("Taquilla", ("browser", "no_browser")),
    ("Salida y ayuda", ("texto", "json", "demo", "help")),
)

_VALUES = {
    "ciudad": "CIUDAD",
    "coords": "LAT,LON",
    "radio": "KM",
    "cine": "NOMBRE",
    "cine_id": "ID",
    "recinto_id": "ID",
    "pelicula": "TÍTULO",
    "fecha": "FECHA",
    "desde": "HH:MM",
    "hasta": "HH:MM",
    "antes_de": "HORA",
    "time": "HH:MM",
    "formato": "LISTA",
    "limite": "N",
    "inicio": "N",
    "guias": "N",
    "ida": "MIN",
    "vuelta": "MIN",
    "antelacion": "MIN",
    "margen": "MIN",
    "ocupado": "FRANJA",
    "modo": "MODO",
    "interval": "DURACIÓN",
}


def guide(cmd: str) -> str | None:
    if cmd in _DETAILS:
        return f"CINES · {cmd}\n{_DETAILS[cmd]}\n"
    return None


def query_help(cmd: str, options: dict, english_flags: bool) -> str:
    syntax, description, example = _QUERIES[cmd]
    usage = " ".join(x for x in ("cines", cmd, syntax, "[opciones]") if x)
    lines = [f"CINES · {cmd}", description, "", "Uso", f"  {usage}"]
    actions = {a.dest: a for a in options.values()}
    for heading, names in _GROUPS:
        group = [actions[name] for name in names if name in actions]
        if cmd == "watch":
            group = [a for a in group if a.dest not in {"agenda", "modo"}]
        if not group:
            continue
        lines.extend(("", heading))
        for action in group:
            flags = action.option_strings
            if english_flags and action.dest != "help":
                flags = sorted(reversed(flags), key=len) if action.dest == "fecha" else flags[::-1]
            label = ", ".join(flags)
            if action.nargs != 0:
                label += " " + _VALUES.get(action.dest, action.dest.upper())
            detail = "Muestra esta ayuda." if action.dest == "help" else action.help
            left = f"  {label}"
            if len(left) > 31:
                lines.append(left)
                left = ""
            lines.extend(
                wrap(
                    detail,
                    width=79,
                    initial_indent=left.ljust(33),
                    subsequent_indent=" " * 33,
                    break_on_hyphens=False,
                )
            )
    lines.extend(("", "Ejemplos", f"  cines {cmd} {example}"))
    if cmd in _NOTES:
        lines.extend(("", _NOTES[cmd]))
    return "\n".join(lines) + "\n"
