# Trabajar en CINES

Aquí va solo lo que no se deduce del código. La instalación y los comandos están en el [README](README.md), el estado y los criterios de cada fase en el [plan](PLAN.md) y la distribución en la [guía de desarrollo](docs/compilacion.md). El texto del proyecto (documentación, mensajes, commits) va en castellano.

## Comprobar un cambio

- `make check` ejecuta formato, pruebas y la prueba del MCP. Las comprobaciones de `remoto/` solo se añaden solas en GitHub Actions: si tocas `remoto/`, ejecuta también `make check-remoto` (necesita Node.js 22.12 o posterior).
- Las pruebas no consultan carteleras reales. Usa respuestas sintéticas o anonimizadas y el modo `--demo`; las pruebas en vivo son voluntarias y van aparte, porque gastan el cupo de fuentes de terceros.
- `remoto/municipios.json` lo genera `remoto/generar.py`. No lo edites a mano.

## Datos personales

El perfil (`config.json`, alertas, pendientes de Letterboxd, calendario, ubicación de origen) y las credenciales de Google son del usuario. No los leas para probar, no los copies a pruebas, ejemplos, registros ni a la caché de carteleras, y no mezcles los datos de la demo con los reales. Para probar, usa un perfil sintético con `CINES_HOME` en una carpeta temporal. La conexión de Google es única por usuario del sistema aunque cambies `CINES_HOME` ([calendario](docs/calendario.md)), así que las pruebas de calendario y rutas van con dobles o con una cuenta de ensayo.

## Decisiones que un cambio no debe romper

- La salida estándar de `cines mcp` solo lleva JSON-RPC. Cualquier otro texto rompe a los clientes.
- Una selección ambigua nunca abre la taquilla. `create_alert` instala solo con confirmación, y la demo nunca instala.
- Lo desconocido se queda desconocido: un fallo de la fuente no es un cierre ni una cancelación, 2D no significa doblada, y un equipamiento del cine (IMAX, 3D) no se atribuye a una sesión sin que la fuente lo acredite. No inventes precios ni disponibilidad.
- No se da de alta un cine cerrado ni sin verificar para aumentar la cobertura. Cada alta lleva evidencia, fecha y estado.
- Respeta los límites y `Retry-After` de cada fuente. Si una falla, se conserva la última copia con aviso de antigüedad y se desactiva solo ese conector.
- Se mantienen los valores de `cine_id` ya publicados, el nombre `cines`, los comandos en los dos idiomas y los códigos de salida.

## Publicar

El MCP público es un Worker de Cloudflare (`remoto/`). Desplegarlo o publicar una versión nueva cambia lo que usan otras personas: hazlo solo cuando se pida expresamente.
