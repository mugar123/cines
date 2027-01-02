// Fuente complementaria. Solo una referencia inequívoca en ambos directorios
// permite añadir horarios, nunca generar o reasignar una URL de compra.
import { data, key, screeningKey } from "./consulta.mjs";
import { check, digest, page } from "./fuentes.mjs";
import { graph, guideBatch, guideFilm, noShowtimes, parseGuide } from "./exhibidores.mjs";

const root = "https://tucine.app/cine/";
const priority = new Set(data.preferredGuides);
const untitled = new RegExp("^" + data.untitled + "$");
const fingerprint = (...values) => digest(values.map(key).join("|"));

export async function identify(cinema) {
  const match = data.guides[cinema.id];
  if (!match) return null;
  const [stamp, slug, proof] = match;
  const actual = await fingerprint(
    cinema.nombre,
    cinema.localidad_nombre,
    cinema.codigo_postal,
    cinema.direccion,
  );
  if (actual !== stamp || slug.length > 160 || !/^[1-9]\d{0,9}-[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug))
    return null;
  return { ...cinema, fuente_pases: root + slug + "/", huella_guia: proof };
}

export async function guided(html, site, q) {
  const venue = graph(html)("MovieTheater");
  const { addressLocality: city, streetAddress: street } = venue.address ?? {};
  check(venue.name && city && street && (await fingerprint(venue.name, city, street)) === site.huella_guia);
  const items = parseGuide(
    html,
    { ...site, nombre: venue.name, localidad_nombre: city, referencia_pases: street },
    q,
    venue,
  );
  const checked = new Date().toISOString();
  const ids = new Map(),
    seen = new Set(),
    rows = [];
  for (const item of items) {
    if (!ids.has(item.slug)) {
      const code = await digest("tucine:" + item.slug);
      ids.set(item.slug, 8000000000000000 + parseInt(code.slice(0, 12), 16));
    }
    const row = {
      ...guideFilm(item, site.id, q.date),
      id: site.id,
      date: q.date,
      film: ids.get(item.slug),
      source: site.fuente_pases,
      checked,
    };
    const token = screeningKey(row, row.hour);
    if (!seen.has(token)) rows.push(row);
    seen.add(token);
  }
  return rows;
}

function language(version) {
  const words = key(version)
    .replace(/\bv o s e\b/g, "vose")
    .split(" ");
  if (words.includes("vose")) return "vose";
  if (words.includes("doblada") || words.includes("doblado")) return "doblada";
  return "";
}

function index(rows, main) {
  const slots = new Map();
  for (const row of rows) {
    const name = key(row.title);
    let slot = name + "|" + row.hour;
    if (main && !main.has(slot)) {
      const event = data.events[row.slug];
      if (event && name === key(event[0]) && main.has(key(event[1]) + "|" + row.hour))
        slot = key(event[1]) + "|" + row.hour;
      if (untitled.test(name)) continue;
    }
    if (!slots.has(slot)) slots.set(slot, []);
    slots.get(slot).push(row);
  }
  return slots;
}

function uniformMinutes(rows) {
  const { film, minutes } = rows[0];
  if (!film || !(minutes > 0)) return;
  if (rows.every((r) => r.film === film && r.minutes === minutes && !r.duration_source && !r.after_note))
    return minutes;
}

// Cada fuente usa sus propios identificadores. Si ambas dan un metraje uniforme,
// contrastarlo sin atribuir enlaces, versiones ni salas de una ficha a otra.
function parallelMinutes(main, guide) {
  if (main.length < 2 || main.length !== guide.length) return false;
  const left = uniformMinutes(main),
    right = uniformMinutes(guide);
  if (!left || !right || left === right) return false;
  const all = [...main, ...guide];
  if (
    new Set(all.map((r) => key(r.title))).size !== 1 ||
    new Set(all.map((r) => r.year).filter(Boolean)).size > 1 ||
    new Set(
      all
        .map((r) => r.original)
        .filter(Boolean)
        .map(key),
    ).size > 1
  )
    return false;
  const sorted = (values) => values.sort().join("|");
  function markers(rows) {
    const labels = rows.map((r) => key(r.version || "").replace(/\bv o s e\b/g, "vose"));
    return {
      labelled: labels.some(language),
      languages: sorted(labels.map(language)),
      formats: sorted(labels.filter((v) => !["", "vose", "doblada", "doblado"].includes(v))),
      rooms: sorted(rows.filter((r) => r.room).map((r) => String(r.room))),
    };
  }
  const a = markers(main),
    b = markers(guide);
  return (
    a.labelled &&
    a.languages === b.languages &&
    !(a.formats && b.formats && a.formats !== b.formats) &&
    !(a.rooms && b.rooms && a.rooms !== b.rooms)
  );
}

function compareMinutes(item, other, url) {
  item.durations = { "CarteleraCines.es": item.minutes, "Tu Cine": other };
  item.minutes = Math.max(item.minutes, other);
  item.guide_url = url;
}

// Si la guía de Canarias marca el huso peninsular necesitamos corroborar
// dos películas y dos horas, y descartar una coincidencia igual a ±1 hora.
function localClock(main, guide, common) {
  if (common < 2 || common * 2 <= Math.min(main.size, guide.size)) return false;
  const titles = new Set(),
    times = new Set();
  let earlier = 0,
    later = 0;
  for (const slot of guide.keys()) {
    const [title, hour] = slot.split("|");
    if (main.has(slot)) {
      titles.add(title);
      times.add(hour);
    }
    const match = (h) => main.has(title + "|" + String(h).padStart(2, "0") + hour.slice(2));
    const h = Number(hour.slice(0, 2));
    if (match(h - 1)) earlier++;
    if (match(h + 1)) later++;
  }
  return titles.size >= 2 && times.size >= 2 && common > Math.max(earlier, later);
}

export function mergeGuide(rows, local, site, day, notices) {
  const { id, nombre: name, fuente_pases: url } = site;
  const selected = (row) => row.id === id && (!row.date || row.date === day);
  const group = rows.filter(selected);
  if (group.some((r) => r.source)) return false;
  const main = index(group),
    candidates = local.filter(selected),
    guide = index(candidates, main);
  if (!guide.size) return false;
  const common = [...main.keys()].filter((k) => guide.has(k)).length;
  const marked = candidates.filter((r) => r.peninsula_clock).length;
  if (marked && (marked !== candidates.length || !localClock(main, guide, common))) {
    notices.push(
      `No se pudo confirmar la hora local de ${name} en Tu Cine el ${day}. Comprueba los pases en ${site.url_cartelera || url}`,
    );
    return false;
  }
  const prefer =
    priority.has(id) &&
    (id !== 706 || main.size === guide.size) &&
    main.size - common === 1 &&
    common >= 8 &&
    10 * common >= 9 * Math.max(main.size, guide.size);
  const removed = [],
    replace = new Map(),
    add = [];
  let compared = false;
  for (const [slot, refs] of guide) {
    const prev = main.get(slot) ?? [];
    if (prev.length === 1 && refs.length === 1) {
      const old = prev[0],
        item = { ...old },
        ref = refs[0];
      const a = language(item.version),
        b = language(ref.version);
      const sameRoom = !ref.room || !item.room || item.room === ref.room;
      const conflict = a && b && a !== b;
      if (conflict) {
        item.version = "";
        item.unverified = true;
        delete item.ticket;
        notices.push("Las fuentes discrepan sobre la versión en " + name + " a las " + item.hour + ".");
      } else if (sameRoom && ref.version && !item.version) {
        Object.assign(item, { version: ref.version, source: url, checked: ref.checked });
        compared = true;
      }
      if (
        ref.version_source &&
        !conflict &&
        sameRoom &&
        (item.version === ref.version || (["vose", "v o s e"].includes(key(item.version)) && b === "vose"))
      ) {
        Object.assign(item, {
          version: ref.version,
          version_source: ref.version_source,
          version_checked: ref.version_checked,
        });
        if (ref.room) item.room = ref.room;
      }
      if (!conflict && ref.after_note) item.after_note = ref.after_note;
      if (ref.minutes && !item.minutes && !conflict) {
        Object.assign(item, {
          minutes: ref.minutes,
          source: url,
          checked: ref.checked,
          minutes_from_guide: true,
        });
        if (ref.duration_source) item.duration_source = ref.duration_source;
        compared = true;
      } else if (ref.minutes && ref.minutes !== item.minutes && !ref.duration_source && !conflict) {
        // El cine no ha indicado una duración. Calcular el fin más tardío.
        compareMinutes(item, ref.minutes, url);
        compared = true;
      }
      const original = ref.original || (key(ref.title) !== key(item.title) ? ref.title : "");
      if (original && !item.original) item.original = original;
      replace.set(old, item);
      continue;
    }
    let pending = refs;
    if (prev.length) {
      if (parallelMinutes(prev, refs)) {
        for (const old of prev) {
          const item = { ...old };
          compareMinutes(item, refs[0].minutes, url);
          replace.set(old, item);
        }
        compared = true;
        continue;
      }
      const versions = new Set(refs.map((r) => language(r.version)));
      if (!(versions.has("vose") && versions.has("doblada"))) continue;
      const existing = new Set(prev.map((r) => language(r.version)));
      if (existing.has("")) {
        if (prev.length !== 1) continue;
        replace.set(prev[0], null);
      }
      pending = refs.filter((r) => !existing.has(language(r.version)));
    }
    for (const ref of pending) {
      const extra = { ...ref, unverified: true };
      delete extra.ticket;
      add.push(extra);
    }
  }
  for (const [slot, earlier] of main) {
    if (guide.has(slot)) continue;
    if (prefer) {
      for (const row of earlier) replace.set(row, null);
      removed.push(earlier[0].title + " " + earlier[0].hour);
    } else if (add.length && common && add.some((x) => key(x.title) === key(earlier[0].title))) {
      for (const row of earlier) {
        const labelled = { ...row, unverified: true };
        delete labelled.ticket;
        replace.set(row, labelled);
      }
    }
  }
  const next = rows.map((r) => (replace.has(r) ? replace.get(r) : r)).filter(Boolean);
  rows.splice(0, rows.length, ...next, ...add);
  if (removed.length)
    notices.push(
      "Horarios discrepantes en " +
        name +
        ". Solo CarteleraCines.es anuncia " +
        removed.join(", ") +
        ". Confirma con el cine antes de desplazarte.",
    );
  if (add.length || compared)
    notices.push(
      "Datos de " +
        name +
        " según Tu Cine. Los pases de una sola guía requieren confirmación del cine. " +
        url,
    );
  return true;
}

export async function supplement(rows, cinemas, q, cached, notices) {
  const found = new Set(rows.map((r) => r.id));
  const official = new Set(rows.filter((r) => r.source && (!r.date || r.date === q.date)).map((r) => r.id));
  // Ordenar antes de calcular huellas permite leer primero los recintos sin
  // pases y los más cercanos. Las huellas no piden nada a la red.
  const candidates = cinemas.filter((c) => !official.has(c.id) && data.guides[c.id]);
  candidates.sort(
    (a, b) => Number(found.has(a.id)) - Number(found.has(b.id)) || a.distancia_km - b.distancia_km,
  );
  let next = 0,
    used = 0,
    any = false;
  for (const [i, candidate] of candidates.entries()) {
    const site = await identify(candidate);
    if (!site) continue;
    if (used >= 5 || cached.remaining?.() < 3) {
      const unchecked = [site.nombre];
      for (const rest of candidates.slice(i + 1)) if (await identify(rest)) unchecked.push(rest.nombre);
      notices.push(
        "Contraste parcial con Tu Cine. Sin comprobar: " +
          unchecked.join(", ") +
          ". Indica un cine para comprobarlo en detalle.",
      );
      break;
    }
    used++;
    const url = site.fuente_pases;
    try {
      const { rows: local, last } = await cached("guia-" + site.id + "-" + q.date, 900, async () => {
        if (next > Date.now()) await new Promise((r) => setTimeout(r, next - Date.now()));
        next = Date.now() + 1000;
        const html = await page(url);
        return guideBatch(html, await guided(html, site, q), site, q);
      });
      if (local.length) {
        any = mergeGuide(rows, local, site, q.date, notices) || any;
      } else notices.push(noShowtimes(site, q, last));
    } catch (e) {
      notices.push("No se pudo contrastar " + site.nombre + " con Tu Cine. " + url);
      if (e.retryAfter || e.quota) break;
    }
  }
  return any;
}
