"""Cruce local de los recintos verificados y la cartelera remota."""

from . import identidades, planes, programacion, registro


class Rows(list):
    def __init__(self, rows=(), notices=()):
        super().__init__(rows)
        self.notices = list(notices)
        self.unconfirmed = set()


def site_of(cinema):
    return registro.venues()[1].get(cinema.get("recinto_id"))


def _matches(site, other):
    if planes.key(site["localidad_nombre"]) != planes.key(other["localidad_nombre"]):
        return False
    if site["id"] == other["id"]:
        # Broadway aún figura con la calle y el código postal antiguos en la fuente general.
        return planes.key(other["nombre"]) in {
            planes.key(n) for n in [site["nombre"], *site.get("alias", [])]
        }
    if other.get("codigo_postal") and site.get("codigo_postal") != other["codigo_postal"]:
        return False
    return planes.key(other["nombre"]) in {
        planes.key(n) for n in [site["nombre"], *site.get("alias", [])]
    } and planes.key(site["direccion"]) == planes.key(other.get("direccion", ""))


def _public(site, km):
    return {
        k: site[k]
        for k in (
            "id",
            "nombre",
            "direccion",
            "localidad_nombre",
            "codigo_postal",
            "recinto_id",
            "url_cartelera",
            "precision",
            "verificado",
        )
        if k in site
    } | {"distancia_km": km}


class Combined:
    """El único estado compartido es la caché del proveedor. Cada consulta acota sus recintos."""

    def __init__(self, remote, selected=(), guides=None):
        self.remote = remote
        self.selected = tuple(selected)
        from .exhibidores.contraste import Window

        self.contrast = Window(guides)

    def for_cinemas(self, cinemas, guides=None):
        return Combined(self.remote, cinemas, guides)

    def nearby(self, q):
        from . import candidatos, geografia

        origin = None
        city = q.get("ciudad", "").strip()
        if q.get("coords"):
            origin = planes.coords(q["coords"])
        elif location := geografia.resolve(city):
            origin = (location["lat"], location["lng"])
        radius = q.get("radio") or 10
        query = {"radio": radius}
        if origin is not None:
            query["coords"] = f"{origin[0]},{origin[1]}"
        else:
            query["ciudad"] = city
        results = Rows()
        if warning := candidatos.refresh_if_due():
            results.notices.append(warning)
        sites = registro.inventory()
        inactive = {
            v["id"] for v in registro.venues()[1].values() if v.get("estado", "activo") != "activo"
        }
        if origin is not None:
            for site in sites:
                if "lat" not in site:
                    continue
                km = geografia.distance(*origin, site["lat"], site["lng"])
                if km <= radius:
                    results.append(_public(site, km))
        try:
            rows = self.remote.nearby(query)
        except (RuntimeError, OSError):
            if not results:
                raise
            results.notices.append(
                "Cobertura parcial. Solo están disponibles los recintos del catálogo local."
            )
            rows = []
        skipped = False
        remote_rows = (dict(row, recinto_id=f"cc-{row['id']}") for row in rows)
        for row in identidades.apply(remote_rows, results.notices):
            if row["id"] in inactive:
                results.notices.append("Se ha descartado un recinto con cierre documentado.")
                continue
            if row["distancia_km"] > radius:
                continue
            if origin is None and planes.key(city) != planes.key(row["localidad_nombre"]):
                skipped = True
                continue
            if origin is not None:
                # El centro de un término municipal puede estar lejos del cine.
                # Solo se vetan contradicciones geográficas claras.
                try:
                    town = geografia.resolve(row["localidad_nombre"])
                except ValueError:
                    town = None
                if town and geografia.distance(*origin, town["lat"], town["lng"]) > radius + 60:
                    skipped = True
                    continue
            site = next((v for v in sites if _matches(v, row)), None)
            if site is not None:
                if "lat" in site and origin is not None:
                    # La ficha local ya se evaluó incluso si la distancia remota no coincide.
                    for current in results:
                        if current["recinto_id"] == site["recinto_id"]:
                            current["id"] = row["id"]
                    continue
                results.append(_public(site, row["distancia_km"]))
            else:
                if any(v["id"] == row["id"] for v in sites):
                    skipped = True
                    continue
                results.append(row)
        if origin is None:
            results.notices.append(
                "Origen sin referencia geográfica local. Solo se admiten coincidencias exactas de municipio."
            )
        if skipped:
            results.notices.append(
                "Se descartaron cines de otras localidades sin distancia verificable."
            )
        if not results:
            results.notices.append("Sin cines verificados dentro del radio solicitado.")
        if any(c.get("precision") for c in results):
            results.notices.append(
                "La distancia al recinto es aproximada. Comprueba el acceso en la ficha oficial."
            )
        return results

    def movie(self, title):
        return self.remote.movie(title)

    def releases(self, city, first, last):
        return self.remote.releases(city, first, last)

    def listings(self, city, day, film="", releases=False):
        cinemas = [c for c in self.selected if query_city(c) == city]
        result = Rows()
        failure = None
        ids = {c["id"] for c in cinemas if general_source(c)}
        if not self.selected or ids:
            try:
                result.extend(
                    dict(row)
                    for row in self.remote.listings(city, day, film if releases else "", releases)
                    if not self.selected or row["cinema_id"] in ids
                )
            except (OSError, RuntimeError) as exc:
                failure = exc
        official = False
        for cinema in cinemas:
            site = site_of(cinema)
            if not site:
                continue
            if site.get("adaptador") == "directorio":
                result.unconfirmed.add(cinema["id"])
                result.notices.append(
                    f"{cinema['nombre']} solo figura en el directorio. Consulta los horarios en {site['url_cartelera']}"
                )
                continue
            if releases:
                if not general_source(cinema):
                    result.unconfirmed.add(cinema["id"])
                    result.notices.append(
                        f"{cinema['nombre']} no permite confirmar estrenos. Consulta la cartelera normal."
                    )
                continue
            try:
                local = programacion.programmed(site, cinema["id"], day, film, result.notices)
            except registro.Unavailable as exc:
                if not any(r["cinema_id"] == cinema["id"] for r in result):
                    result.unconfirmed.add(cinema["id"])
                result.notices.append(f"{cinema['nombre']}. {exc}. {site['url_cartelera']}")
                continue
            if local is not None:
                official = True
                programacion.merge(result, local, cinema["id"], result.notices)
                if site.get("adaptador") == "broadway":
                    from .exhibidores import broadway

                    broadway.check_times(result, local, day, result.notices)
        if not releases and planes.key(city) == "logrono":
            from .exhibidores import infantes

            if infantes.applies(cinemas):
                official = infantes.reconcile(result, day, film) or official
        if not releases:
            from .exhibidores import autor, diarias, independientes, metrajes, norte, verdi

            if planes.key(city) == "madrid" and verdi.applies(cinemas):
                official = verdi.reconcile(result, day, film, cinemas) or official
            official = autor.reconcile(result, cinemas, day, "") or official
            official = diarias.reconcile(result, cinemas, day, "") or official
            official = independientes.reconcile(result, cinemas, day, "") or official
            official = norte.reconcile(result, cinemas, day, "") or official
        if not releases and planes.key(city) == "salamanca":
            from .exhibidores import vandyck

            if vandyck.applies(cinemas):
                official = vandyck.reconcile(result, day, film) or official
        if not releases:
            official = self.contrast.reconcile(result, cinemas, day, film) or official
            metrajes.reconcile(result, cinemas, day)
        if failure and not official:
            raise failure
        if failure:
            result.notices.append(
                f"Cobertura parcial. No se pudo consultar la fuente general para {city}."
            )
        # Filtrar después del cruce para conservar títulos parciales, idiomas
        # y pases simultáneos incluso si el buscador externo elige otra película.
        target = planes.key(film)
        if target:
            result[:] = [
                r
                for r in result
                if target in planes.key(r["title"]) or target in planes.key(r.get("original", ""))
            ]
        return result


def scoped(source, cinemas, guides=None):
    return source.for_cinemas(cinemas, guides) if isinstance(source, Combined) else source


def general_source(cinema):
    # Una fuente propia de pases evita búsquedas aproximadas por municipio
    # cuando el proveedor aún utiliza otra localidad u otro operador.
    return cinema["id"] < 2_000_000_000 and not (site_of(cinema) or {}).get("fuente_pases")


def query_city(cinema):
    """Conservar la clave publicada para consultar horarios al corregir una localidad."""
    city = cinema["localidad_nombre"]
    rule = identidades.rules().get(cinema["id"])
    if (
        rule
        and rule.get("municipio") == city
        and rule["actual"] == cinema["nombre"]
        and not site_of(cinema)
        and identidades.verified_address(cinema, rule)
    ):
        return rule["localidad"]
    return city


def selected(q, c):
    if q.get("recinto_id") and q["recinto_id"] != c.get("recinto_id"):
        return False
    name = planes.key(q.get("cine", ""))
    if name == "o cine" or name.startswith("o cine "):
        name = name[0] + name[2:]
    if not name or name in planes.key(c["nombre"]) or identidades.alias(name, c):
        return True
    site = site_of(c)
    return bool(site and any(name in planes.key(n) for n in site.get("alias", [])))
