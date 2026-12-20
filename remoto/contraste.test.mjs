// Todos los horarios y enlaces de venta son sintéticos. Ninguna prueba sale a la red.
import assert from "node:assert/strict";
import test from "node:test";
import { identify, guided, mergeGuide, supplement } from "./contraste.mjs";
import { calendar, data, validate, sessions } from "./consulta.mjs";
import { cacheFor, normalize, page, boundedCache } from "./fuentes.mjs";
import { guideFilm } from "./exhibidores.mjs";

const date = "2026-12-15";
const q = validate(
  "buscar_sesiones",
  { ciudad: "Salamanca", fecha: date },
  false,
  Date.parse("2026-12-14T18:00:00+01:00"),
);
const cinema = {
  id: 17103629,
  nombre: "Megarama Salamanca",
  localidad_nombre: "Salamanca",
  codigo_postal: "37003",
  direccion: "CC Vialia Estación de Salamanca, Paseo de la Estación s/n",
  distancia_km: 1.41,
};
const url = "https://tucine.app/cine/1894-megarama-salamanca/";
const meridiano = {
  id: 179,
  nombre: "Cine Yelmo Meridiano",
  localidad_nombre: "Santa Cruz de Tenerife",
  codigo_postal: "38005",
  direccion: "Avda. La Salle",
  distancia_km: 1,
};
const main = (extra = {}) => ({
  id: cinema.id,
  film: 1,
  title: "Faro",
  hour: "19:00",
  minutes: 90,
  version: "",
  ticket: "https://venta.invalid/1",
  ...extra,
});
const ref = (extra = {}) => main({ date, source: url, checked: "2026-12-14T00:00:00Z", ...extra });
test("Axion conserva el pase de la otra guía salvo sustitución única y avisa de ambas horas", () => {
  const site = {
    id: 706,
    nombre: "Cines Axion Cordoba",
    fuente_pases: "https://tucine.app/cine/1968-cines-axion-cordoba/",
  };
  for (const n of [8, 9, 10, 11]) {
    const rows = Array.from({ length: 10 }, (_, i) => main({ id: 706, title: String(i) }));
    const guide = Array.from({ length: n }, (_, i) =>
      ref({ id: 706, source: site.fuente_pases, title: String(i < 9 ? i : i + 1) }),
    );
    const notices = [];
    mergeGuide(rows, guide, site, date, notices);
    assert.equal(
      rows.some((r) => r.title === "9"),
      n !== 10,
    );
    if (n === 10) {
      assert.match(notices[0], /9 19:00/);
      const replacement = rows.find((r) => r.title === "10");
      assert.ok(replacement.unverified);
      assert.ok(!replacement.ticket);
    }
  }
});

function parallel() {
  const rows = [
    main({ hour: "22:00", film: 7, minutes: 95, room: "4", version: "VOSE" }),
    main({ hour: "22:00", film: 7, minutes: 95, room: "8", ticket: "https://venta.invalid/2" }),
  ];
  const refs = [
    ref({ hour: "22:00", film: 11, minutes: 115, version: "ESPAÑOL · 2D" }),
    ref({ hour: "22:00", film: 11, minutes: 115, version: "VOSE · 2D" }),
  ];
  return { rows, refs };
}

test("los pases simultáneos conservan salas, ventas y hora de vuelta", () => {
  const { rows, refs } = parallel();
  const originals = rows.slice();
  const notes = [];
  mergeGuide(rows, refs, { ...cinema, fuente_pases: url }, date, notes);
  assert.deepEqual(originals, parallel().rows);
  const args = { ciudad: "Salamanca", fecha: date, ida: 0, vuelta: 5 };
  const plan = validate("plan_movie", args, false, q.now);
  const result = sessions(plan, rows, [cinema], notes);
  assert.match(notes.join(" "), /más larga/);
  assert.deepEqual(result.sesiones.map((s) => [s.entrada, s.version, s.sala]).sort(), [
    ["https://venta.invalid/1", "VOSE", "4"],
    ["https://venta.invalid/2", "", "8"],
  ]);
  for (const item of result.sesiones) {
    assert.equal(item.pelicula_id, 7);
    assert.equal(item.duracion_min, 115);
    assert.deepEqual(item.duraciones_publicadas, { "CarteleraCines.es": 95, "Tu Cine": 115 });
    assert.equal(item.fuente_contraste, url);
    assert.equal(item.regreso_estimado, "2026-12-16T00:15:00+01:00");
  }
  const late = validate("plan_movie", { ...args, antes_de: "23:59" }, false, q.now);
  assert.equal(sessions(late, rows, [cinema], []).total_encontrado, 0);
});

test("no cruza metrajes de grupos incompatibles", () => {
  for (const [left, right] of [
    [{ film: 8 }, {}],
    [{}, { film: 12 }],
    [{}, { minutes: 101 }],
    [{ minutes: 0 }, {}],
    [{ year: 1970 }, { year: 1988 }],
    [{ original: "Cita" }, { original: "Faro" }],
    [{ version: "CAT" }, {}],
    [{}, { room: "2" }],
    [{}, { duration_source: url }],
    [{}, { after_note: "Debate" }],
    [{}, { date: "2026-12-16" }],
  ]) {
    const { rows, refs } = parallel();
    Object.assign(rows[1], left);
    Object.assign(refs[0], right);
    const original = structuredClone(rows);
    mergeGuide(rows, refs, { ...cinema, fuente_pases: url }, date, []);
    assert.deepEqual(rows, original);
  }
  for (const label of ["VOSE · 3D", ""]) {
    const { rows, refs } = parallel();
    rows[0].version = label;
    if (!label) refs[1].version = "";
    mergeGuide(rows, refs, { ...cinema, fuente_pases: url }, date, []);
    assert.deepEqual(
      rows.map((r) => r.minutes),
      [95, 95],
    );
  }
});

test("dos guías con minutos distintos conservan los datos y protegen la hora límite", () => {
  for (const [a, b] of [
    [90, 106],
    [106, 90],
  ]) {
    const rows = [main({ minutes: a })];
    mergeGuide(rows, [ref({ minutes: b })], { ...cinema, fuente_pases: url }, date, []);
    const notes = [];
    const [item] = sessions(q, rows, [cinema], notes).sesiones;
    assert.equal(item.duracion_min, 106);
    assert.deepEqual(item.duraciones_publicadas, { "CarteleraCines.es": a, "Tu Cine": b });
    assert.equal(item.fuente_contraste, url);
    assert.match(notes.join(" "), /más larga/);
    const cutoff = validate(
      "buscar_sesiones",
      { ciudad: "Salamanca", fecha: date, antes_de: "21:00", vuelta: 0 },
      false,
      q.now,
    );
    assert.equal(sessions(cutoff, rows, [cinema], []).total_encontrado, 0);
  }
  const doc = guideFilm({ title: "Kiro", slug: "4919-kiro" }, cinema.id, date);
  assert.equal(doc.minutes, 92);
  assert.match(doc.duration_source, /142624$/);
});

test("la duración del cine y los avisos de coloquio respetan la sede, el día y la hora", () => {
  const film = { title: "Ana y los lobos", slug: "1784-ana-y-los-lobos", hour: "19:00" };
  assert.deepEqual(guideFilm(film, 700, date), film);
  const local = guideFilm(film, 15040700, date);
  assert.equal(local.minutes, 95);
  assert.match(local.duration_source, /academiadecine/);
  assert.match(local.after_note, /encuentro posterior/);
  assert.equal(guideFilm(film, 15040700, "2026-12-16").after_note, undefined);
  assert.equal(guideFilm({ ...film, hour: "19:10" }, 15040700, date).after_note, undefined);
  const rows = [main({ minutes: 0, version: "VOSE" })];
  mergeGuide(rows, [ref({ minutes: 106, version: "doblada" })], { ...cinema, fuente_pases: url }, date, []);
  assert.equal(rows[0].minutes, 0);
  assert.equal(rows[0].ticket, undefined);
  assert.equal(rows[0].unverified, true);
});

function markup() {
  const place = {
    "@type": "MovieTheater",
    "@id": url + "#theater",
    url,
    name: cinema.nombre,
    address: {
      addressLocality: "Salamanca",
      streetAddress: "Centro Comercial Vialia, Plaza de la Estación, 37004 Salamanca",
      addressCountry: "ES",
    },
  };
  return `<link rel="canonical" href="${url}"><script type="application/ld+json">${JSON.stringify({ "@graph": [place] })}</script>
    <h1><span class="page__title-em">Megarama Salamanca</span></h1>
    <div class="day-panel" data-day-panel="${date}"><h3 class="day-panel__heading">Martes 15/12/2026</h3>
    <article class="show-block"><h3 class="show-block__title"><a href="/pelicula/1-faro/">Faro</a></h3>
    <div class="show-variant"><span class="show-variant__label">VOSE</span>
      <div class="show-times"><button class="time-chip" datetime="${date}T19:00:00+01:00">19:00</button></div>
    </div></article></div>`;
}
function islandPage(site, day = date, offset = "+01:00", time = "19:00") {
  return markup()
    .replaceAll(url, site.fuente_pases)
    .replaceAll(cinema.nombre, "Meridiano")
    .replace(
      "Centro Comercial Vialia, Plaza de la Estación, 37004 Salamanca",
      "Centro Comercial Meridiano, Santa Cruz de Tenerife",
    )
    .replaceAll("Salamanca", "Santa Cruz de Tenerife")
    .replaceAll(date, day)
    .replace("15/12/2026", day.split("-").reverse().join("/"))
    .replaceAll("19:00", time)
    .replace("+01:00", offset);
}

test("Canarias admite el desfase local y marca el peninsular sin desplazar la hora", async () => {
  const site = await identify(meridiano);
  const read = (day, offset, time) =>
    guided(islandPage(site, day, offset, time), site, { date: day, cal: calendar("38", Date.parse(day)) });
  for (const [day, offset, flag] of [
    [date, "+01:00", true],
    [date, "Z", false],
    [date, "+00:00", false],
    ["2026-07-14", "+01:00", false],
    ["2026-07-14", "+02:00", true],
  ]) {
    const [item] = await read(day, offset);
    assert.equal(item.hour, "19:00");
    assert.equal(!!item.peninsula_clock, flag);
  }
  await assert.rejects(read(date, "+02:00"));
  await assert.rejects(read("2026-07-14", "Z"));
  await assert.rejects(read("2026-03-29", "+01:00", "01:30"));
  await assert.rejects(read("2026-10-25", "+00:00", "01:30"));
  await assert.rejects(guided(islandPage(site), site, q));
  assert.equal(await identify({ ...meridiano, codigo_postal: "28005" }), null);
});

test("la hora de las islas requiere dos películas y dos horas de la misma sede y fecha", async () => {
  const site = await identify(meridiano);
  const first = main({ id: 179 }),
    second = main({ id: 179, title: "Sol", hour: "20:15" }),
    third = main({ id: 179, title: "Mar", hour: "21:45" });
  const local = [first, second, third].map((r) => ref({ ...r, peninsula_clock: true, version: "VOSE" }));
  for (const input of [
    [],
    [first, { ...second, date: "2026-12-16" }],
    [first, { ...second, id: 207 }],
    [first, { ...second, hour: "19:15" }],
    [first, second, { ...first, hour: "18:00" }, { ...second, hour: "19:15" }],
  ]) {
    const notes = [],
      rows = structuredClone(input);
    assert.equal(mergeGuide(rows, local, site, date, notes), false);
    assert.match(notes[0], /hora local/);
    assert.deepEqual(rows, input);
  }
  const rows = [first, second];
  const mixed = [local[0], local[1], { ...local[2], peninsula_clock: false }];
  assert.equal(mergeGuide(rows, mixed, site, date, []), false);
  assert.ok(mergeGuide(rows, local, site, date, []));
  assert.deepEqual(
    rows.map((x) => x.hour),
    ["19:00", "20:15", "21:45"],
  );
  assert.equal(rows[2].unverified, true);
  assert.equal(rows[2].ticket, undefined);
  const notes = [];
  const cache = async () => ({ rows: local });
  assert.equal(await supplement([], [meridiano], q, cache, notes), false);
  assert.match(notes[0], /hora local/);
});

test("la guía verifica ambas fichas, el enlace canónico y el instante local", async () => {
  const site = await identify(cinema);
  assert.equal(site.fuente_pases, url);
  for (const field of ["nombre", "id", "direccion", "localidad_nombre", "codigo_postal"])
    assert.equal(await identify({ ...cinema, [field]: "Otro" }), null);
  const rows = await guided(markup(), site, q);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].version, "VOSE");
  assert.equal(rows[0].source, url);
  for (const [a, b] of [
    ["Plaza de la Estación", "Otra plaza"],
    ["37004", "37005"],
    ["1894-", "1984-"],
    ["+01:00", "+02:00"],
  ])
    await assert.rejects(guided(markup().replaceAll(a, b), site, q));
  assert.deepEqual(await guided(markup(), site, { ...q, date: "2026-12-16" }), []);
});
test("solo avisa del último día con pases si la petición lo supera y la fecha está verificada", async (t) => {
  const day = "2026-12-22";
  const later = validate(
    "buscar_sesiones",
    { ciudad: "Salamanca", fecha: day, pelicula: "Dune" },
    false,
    q.now,
  );
  const empty = `<div class="day-panel" data-day-panel="2026-12-23"><h3 class="day-panel__heading">Miércoles 23/12/2026</h3></div>`;
  const panel = markup().slice(markup().indexOf('<div class="day-panel"'));
  const future = panel.replaceAll(date, "2026-12-24").replace("Martes 15/12", "Jueves 24/12");
  let html = markup() + empty;
  const fetch = t.mock.method(
    globalThis,
    "fetch",
    async () => new Response(html, { headers: { "Content-Type": "text/html" } }),
  );
  async function check(rows = []) {
    const notes = [];
    const original = structuredClone(rows);
    assert.equal(await supplement(rows, [cinema], later, (_key, _ttl, read) => read(), notes), false);
    assert.deepEqual(rows, original);
    assert.equal(notes.length, 1);
    return notes[0];
  }
  const notice = await check();
  assert.equal(fetch.mock.callCount(), 1);
  assert.match(notice, /Megarama Salamanca el 2026-12-22/);
  assert.match(notice, /último día con pases en esa guía es el 2026-12-15/);
  assert.ok(notice.endsWith(url));
  assert.doesNotMatch(notice, /ocinetormes/);
  html += future;
  const inside = await check([main({ date: day })]);
  assert.match(inside, /incompleta/);
  assert.doesNotMatch(inside, /último día/);
  for (const invalid of [
    markup().replace("15/12/2026", "16/12/2026"),
    markup().replace("19:00</button>", "19:05</button>"),
    markup() + panel,
    markup() + empty.replace("2026-12-23", "2026-11-31"),
  ]) {
    html = invalid;
    assert.match(await check(), /No se pudo contrastar/);
  }
});
test("no reutiliza una guía en otra sede y verifica las fichas del catálogo integrado", async () => {
  const list = Object.values(data.guides);
  assert.equal(new Set(list.map((v) => v[1])).size, list.length);
  for (const [a, slug, b] of list) {
    assert.match(a, /^[0-9a-f]{16}$/);
    assert.match(b, /^[0-9a-f]{16}$/);
    assert.match(slug, /^[1-9]\d{0,9}-[a-z0-9]+(?:-[a-z0-9]+)*$/);
  }
  for (const v of data.venues) if (data.guides[v.id]) assert.ok(await identify(v));
  const eix = {
    id: 16750110,
    nombre: "Eix Macià",
    localidad_nombre: "Sant Cugat del Vallès",
    direccion: "Francesc Macià 39",
    codigo_postal: "08206",
  };
  const fixed = await normalize(eix);
  assert.equal(fixed.localidad_nombre, "Sabadell");
  assert.ok(await identify(fixed));
  assert.equal(await identify(await normalize({ ...eix, direccion: "Otra" })), null);
});
test("la guía recupera un cine sin pases, cita la fuente y no crea ventas", async (t) => {
  const rows = [],
    notes = [];
  t.mock.method(globalThis, "fetch", async (href) => {
    assert.equal(href, url);
    return new Response(markup(), { headers: { "Content-Type": "text/html" } });
  });
  const load = (_key, _ttl, fn) => fn();
  assert.ok(await supplement(rows, [cinema], q, load, notes));
  const result = sessions(q, rows, [cinema], notes);
  assert.equal(result.total_encontrado, 1);
  assert.equal(result.sesiones[0].sin_confirmar, true);
  assert.equal(result.sesiones[0].fuente_sesion, url);
  assert.equal(result.sesiones[0].entrada, undefined);
  assert.ok(notes.some((n) => n.includes(url)));
  const copy = structuredClone(rows);
  assert.equal(await supplement(rows, [cinema], q, load, notes), false);
  assert.equal(globalThis.fetch.mock.callCount(), 1);
  assert.deepEqual(rows, copy);
});
test("mantiene la fuente oficial y rechaza otro día o cine", async () => {
  const site = await identify(cinema);
  const rows = [main()];
  mergeGuide(rows, [ref({ id: 654 }), ref({ date: "2026-12-16" })], site, date, []);
  assert.deepEqual(rows, [main()]);
  const official = [main({ source: "https://cine.invalid/" })];
  mergeGuide(official, [ref({ hour: "21:30" })], site, date, []);
  assert.equal(official.length, 1);
  let calls = 0;
  const notes = [];
  const failed = async () => {
    calls++;
    throw new Error();
  };
  assert.equal(await supplement(official, [cinema], q, failed, notes), false);
  assert.equal(calls, 0);
  assert.equal(await supplement(rows, [cinema], q, failed, notes), false);
  assert.equal(calls, 1);
  assert.ok(notes[0].includes("No se pudo contrastar"));
  assert.deepEqual(rows, [main()]);
});
test("dos ventas distintas no se asignan al mismo idioma", async () => {
  const site = await identify(cinema);
  const rows = [main(), main({ ticket: "https://venta.invalid/2" })];
  mergeGuide(rows, [ref({ version: "VOSE" })], site, date, []);
  assert.equal(new Set(rows.map((r) => r.ticket)).size, 2);
  assert.deepEqual(
    rows.map((r) => r.version),
    ["", ""],
  );
  const ambiguous = [main()];
  mergeGuide(ambiguous, [ref({ version: "VOSE" }), ref({ version: "DOBLADA" })], site, date, []);
  assert.deepEqual(
    ambiguous.map((r) => r.version),
    ["VOSE", "DOBLADA"],
  );
  assert.ok(ambiguous.every((r) => !r.ticket && r.unverified));
});
test("si discrepa un idioma o una hora no reasigna el enlace y no altera otros títulos", async () => {
  const site = await identify(cinema);
  const notes = [];
  const rows = [main({ version: "V.O.S.E." }), main({ title: "Teatro" }), main({ title: "Luna" })];
  const previous = structuredClone(rows);
  mergeGuide(
    rows,
    [ref({ version: "Doblada" }), ref({ title: "Sol" }), ref({ title: "Luna", hour: "19:10" })],
    site,
    date,
    notes,
  );
  assert.equal(rows[0].version, "");
  assert.ok(!rows[0].ticket && rows[0].unverified);
  assert.deepEqual(rows[1], previous[1]);
  assert.ok(rows.slice(2).every((r) => !r.ticket && r.unverified));
  assert.match(notes[0], /discrepan/);
  assert.equal(previous[0].version, "V.O.S.E.");
});
test("los alias exigen identificador y nombre y no se toma un preestreno sin título por una película", async () => {
  const source = {
    title: "La bola negra (sin subtítulos)",
    slug: "2814-la-bola-negra-sin-subtitulos",
    version: "2D",
  };
  assert.equal(guideFilm(source).title, "La bola negra");
  assert.match(guideFilm(source).version, /Sin subtítulos/);
  assert.equal(guideFilm({ ...source, title: "Otra obra" }).title, "Otra obra");
  const rows = [main()];
  mergeGuide(rows, [ref({ title: "Preestreno Martes 15 de Diciembre" })], await identify(cinema), date, []);
  assert.deepEqual(rows, [main()]);
});
test("una guía incompleta no permite suprimir varios horarios", () => {
  const id = 2626342;
  const run = (n) => {
    const rows = Array.from({ length: 10 }, (_, i) => main({ id, title: "Pase " + i }));
    const refs = rows.slice(0, n).map((x) => ref(x));
    const logs = [];
    mergeGuide(rows, refs, { ...cinema, id, fuente_pases: url }, date, logs);
    return { rows, logs };
  };
  assert.equal(run(8).rows.length, 10);
  assert.equal(run(9).rows.length, 9);
  assert.match(run(9).logs[0], /19:00/);
});
test("respeta el margen de lecturas y nunca cobra a otra petición la cuota agotada", async () => {
  const notes = [];
  let reads = 0;
  const store = async (_k, _ttl, fn) => {
    reads++;
    return fn();
  };
  const limited = boundedCache(store, 2);
  assert.equal(await supplement([], [cinema], q, limited, notes), false);
  assert.match(notes[0], /parcial/);
  assert.match(notes[0], /Sin comprobar: Megarama Salamanca\./);
  assert.equal(reads, 0);
  assert.throws(
    () => limited.extra(3),
    (e) => e.quota,
  );
  assert.equal(boundedCache(store).remaining(), 48);
});
test("la pausa del origen sobrevive a una respuesta de caché, incluida la fecha HTTP", async (t) => {
  const records = new Map();
  const previous = Object.getOwnPropertyDescriptor(globalThis, "caches");
  Object.defineProperty(globalThis, "caches", {
    configurable: true,
    value: {
      default: {
        match: async (req) => records.get(req.url)?.clone(),
        put: async (req, response) => records.set(req.url, response),
      },
    },
  });
  t.after(() =>
    previous ? Object.defineProperty(globalThis, "caches", previous) : delete globalThis.caches,
  );
  const cached = cacheFor("https://cines.invalid", { waitUntil: () => {} });
  t.mock.method(
    globalThis,
    "fetch",
    async () =>
      new Response("", {
        status: 429,
        headers: { "Retry-After": new Date(Date.now() + 120000).toUTCString() },
      }),
  );
  for (let k = 0; k < 2; k++)
    await assert.rejects(
      cached("pausa", 100, () => page(url)),
      (e) => e.retryAfter >= 118 && e.retryAfter <= 120,
    );
  assert.equal(globalThis.fetch.mock.callCount(), 1);
  await assert.rejects(
    boundedCache(cached, 1)("nueva", 100, async () => []),
    (e) => e.quota,
  );
  assert.equal(records.size, 1);
});
