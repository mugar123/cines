# Cambios de nombre, operador y recinto

La CLI, el MCP local y el [servicio público](remoto.md) comparten las correcciones del directorio. Los horarios se consultan por fecha y no forman parte del catálogo de nombres.

## Buscar un cine

```sh
cines cinemas Salamanca
cines cinema "Santa Marta de Tormes" --cinema "OCINE Tormes"
cines search Salamanca --cinema "Van Dyck Tormes" -d tomorrow
cines search Vigo --cinema "OCINE Premium Gran Vía" -d tomorrow
```

El [centro comercial El Tormes](https://ocinetormes.es/cartellera) pasó a estar gestionado por OCINE [el 1 de octubre de 2026](https://www.tribunasalamanca.com/noticias/460999/ocine-toma-desde-hoy-el-relevo-de-van-dyck-en-los-cines-de-el-tormes). `Van Dyck Tormes` sigue funcionando como nombre anterior completo. `Van Dyck` busca los cines del centro de Salamanca. `O Cine Tormes` es otra forma de buscar OCINE Tormes.

La ficha de cada cine enlaza con el exhibidor. Los horarios de [OCINE Tormes](https://tucine.app/cine/1893-ocine-tormes/) y [OCINE Premium Gran Vía](https://tucine.app/cine/754-ocine-premium-gran-via/) proceden de Tu Cine. Se comprueban la URL canónica, el nombre, el municipio, el centro comercial, la fecha y la hora visible. Se leen hasta seis fichas de películas por consulta y recinto para completar duraciones.

El cine puede abrir la preventa para más fechas de las que muestra Tu Cine. Si el día solicitado queda más allá del último pase de la guía, CINES indica en `avisos` hasta qué fecha encontró horarios para ese recinto. El cálculo ignora las fechas vacías del selector y también se aplica al usar Tu Cine como segunda fuente. Se conserva cualquier pase de la fuente principal. Si hay una ficha del exhibidor que coincide de forma inequívoca con la película consultada, el aviso incluye el enlace para comprobar la fecha.

Como segunda fuente, Tu Cine se consulta en un máximo de cinco recintos por consulta, mientras quede tiempo: primero los que no tienen pases en la fuente principal y después los más cercanos. En la CLI, `--max-guides` cambia ese máximo entre 0 y 20. El MCP mantiene cinco. `avisos` nombra los recintos que quedan sin contrastar. Para comprobar uno, indícalo con `--cinema`.

En [Vigo](https://ocinepremiumgranvia.es/) y Santa Marta se usa la referencia geográfica del centro comercial que publica la guía. En [Sevilla](https://sevilla.cinesaxion.com/index?pag=contacto), Axión Aleste tiene su propia dirección y su propio identificador de cartelera. Su [posición aproximada](https://mapcarta.com/es/N13650354859) procede de [OpenStreetMap y sus colaboradores](https://www.openstreetmap.org/copyright). Es un recinto diferente al antiguo [cine de Zona Este](https://www.diariodesevilla.es/sevilla/sevilla-pierde-cine-barato-cierre_0_2005066806.html).

## Fuentes locales y atribución

Las siguientes referencias se revisaron el 14 de diciembre de 2026. CINES normaliza nombres y direcciones, convierte los puntos a coordenadas geográficas cuando procede y selecciona las sesiones por recinto y día. La atribución de cada fuente se conserva con independencia de la licencia del código.

- **Cineteca Madrid.** Información obtenida del Sitio Web. [Cineteca Madrid, Madrid Destino](https://www.cinetecamadrid.com/programacion?to=today) y [condiciones de uso](https://www.cinetecamadrid.com/aviso-legal), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Se extraen fecha, hora, título, duración y sala cuando están publicados. La dirección y el punto de referencia proceden del [Ayuntamiento de Madrid, salas de ocio, registro 6963310](https://datos.madrid.es/dataset/208862-7650046-ocio_salas/resource/208862-13-ocio_salas-json/download/208862-7650164-ocio_salas.json).
- **Filmoteca de Zaragoza.** El [Ayuntamiento de Zaragoza](https://www.zaragoza.es/sede/servicio/equipamiento/934) publica la dirección y el punto del equipamiento 934, actualizado el 26 de septiembre de 2023. El punto se ha convertido de ETRS89 / UTM 30N a WGS84. Los eventos [317269](https://www.zaragoza.es/sede/servicio/cultura/evento/317269) y [317270](https://www.zaragoza.es/sede/servicio/cultura/evento/317270), actualizados el 19 de noviembre de 2026, identifican los títulos en castellano. Las horas se consultan en la [Filmoteca](https://filmotecazaragoza.com/programacion/).
- **Teatro Principal de Donostia.** [Dirección de Donostia Kultura](https://www.donostiakultura.eus/es/direcciones-contacto). La [Agenda Cultural Kulturklik del Gobierno Vasco](https://opendata.euskadi.eus/catalogo/-/kulturklik-agenda-cultural/) se distribuye con licencia [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Se filtra la [API de eventos](https://api.euskadi.eus/culture/events/v1.0/events/) por municipio, día, recinto y tipo de evento. Un programa doble con una entrada cuenta como una sesión.
- **Auditorio de la Casa de Cultura de Avilés.** El directorio enlaza la [programación municipal](https://turismoaviles.com/cine-casa-cultura/). La ubicación se obtuvo con [CartoCiudad, Instituto Geográfico Nacional](https://www.cartociudad.es/web/portal), a partir de la dirección de la plaza Domingo Álvarez Acebal, 2. La ficha orienta al usuario para consultar el programa. No se repiten automáticamente las sesiones de los martes.
- **Otras correcciones.** [El Ayuntamiento de Sabadell](https://web.sabadell.cat/index.php?id=99590&option=com_content&view=article) sitúa los cines de Eix Macià en Sabadell. En Arroyo de la Encomienda se ha contrastado la dirección de OCINE con el [centro comercial RÍO Shopping](https://www.rioshopping.com/es/tiendas/ocine/).

## Identidad de las sesiones

En Salamanca, `cinemas` conserva las dos fichas de Van Dyck. Si ambas están en la búsqueda y [el cine](https://salamanca.cinesvandyck.com/cartelera) confirma un único pase compatible, CINES lo cuenta una vez antes de aplicar el límite. Se mantienen los pases exclusivos y se avisa de posibles duplicados. [OCINE Tormes](https://ocinetormes.es/cartellera) es otro recinto.

Para contrastar una segunda guía se validan las identidades de los dos directorios. Los [datos de versión](../src/cines/datos/versiones.json) de un pase concreto solo completan una ficha vigente al coincidir el recinto, la película, el identificador de sesión, la fecha y la hora. Aparecen el enlace al cine y la hora de la comprobación. Estos datos no se trasladan a otro día ni a otra sesión de la misma película.

## Criterios de corrección

1. **Mismo recinto y nueva marca.** La [tabla de correcciones](../src/cines/datos/identidades.json) comprueba el identificador de origen, el nombre, la localidad y la huella de la dirección y el código postal. Conserva el identificador y permite buscar el nombre anterior completo. Una identidad que ha cambiado exige revisión.
2. **El proveedor tiene dos fichas de operadores sucesivos.** Se usa el identificador del cine actual. Cada sesión y cada entrada pertenecen a la ficha que las publica. El cine anterior no aporta entradas, horarios ni distancias al nuevo.
3. **Cierre documentado.** Se omite la ficha antigua si coincide su identidad. Una cartelera vacía o la ausencia del cine en una lista de participantes no justifican una baja.
4. **Cines próximos y homónimos.** Se contrastan las sesiones con los identificadores seleccionados en cada localidad. Las coincidencias de nombre o calle son indicios para revisar, no una prueba de que dos salas sean la misma.

El catálogo de [recintos verificados](../src/cines/datos/recintos.json) permite localizar sedes que faltan en la búsqueda de proximidad. Para comprobar un cambio de operador, consulta la fuente enlazada por cada regla y confirma la dirección en la web del exhibidor. Las carteleras se actualizan con las consultas. Los cambios de identidad requieren actualizar los datos verificados y publicar una versión.

## Comprobar si una ficha necesita revisión

```sh
uv run python scripts/auditar_identidades.py --ciudad Barcelona --fecha mañana
```

El comando consulta el directorio en un radio de 10 km y la programación del municipio indicado. Señala fichas que han cambiado, posibles duplicados y bajas que vuelven a publicar pases. Solo escribe en la salida estándar. No modifica el catálogo.

El contraste incluye dos precauciones. Una dirección puede corresponder a salas diferentes, como explica [Mooby](https://www.moobycinemas.com/quienes-somos). También puede haber reaperturas, como la del [Cine Cervantes de Sevilla](https://www.diariodesevilla.es/sevilla/cine-cervantes-balance-reapertura-no_0_2004425896.html). Antes de modificar el catálogo hay que comprobar cuál es la situación actual.
