"use strict";

const COLOURS = ["#d1495b", "#2e86ab", "#e09f3e", "#5a9367", "#7b4ea3", "#1b998b", "#b5651d", "#e377a2"];
const METHODS = {
  alns: "ALNS (best)",
  ruin_recreate: "Ruin and recreate",
  greedy: "Greedy",
  nearest: "Nearest street",
  random: "Random walks",
};
const NOTES = {
  loops: "Loops from one place that together cover the most new streets.",
  route: "One run from A to B with as many new streets as the distance allows.",
  everything: "As few loops as possible that together run every street that is left.",
};
const DONE = 0.9; // share of a street that must be run, as in street_sweeper.streets

const $ = (id) => document.getElementById(id);
const state = {
  map: null, // id of the map shown
  mode: "loops",
  picking: "start",
  start: null,
  stop: null,
  streets: [], // {id, name, length, latlngs}
  byName: new Map(),
  covered: new Set(),
  undo: null,
  total: 0,
  routes: [],
  open: -1, // the run that is highlighted
  busy: false,
};

const map = L.map("map", { zoomSnap: 0.25 });
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap contributors",
  className: "tiles",
}).addTo(map);
const streetLayer = L.layerGroup().addTo(map);
const routeLayer = L.layerGroup().addTo(map);
const spotLayer = L.layerGroup().addTo(map);
const pinLayer = L.layerGroup().addTo(map);
const frameLayer = L.layerGroup().addTo(map);

const km = (m) => `${(m / 1000).toFixed(m < 9950 ? 2 : 1)} km`;
const percent = (part, whole) => `${whole ? Math.floor((100 * part) / whole + 1e-6) : 0}%`;

function element(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children);
  return node;
}

function say(text, error = false) {
  state.said = text;
  $("message").textContent = text;
  $("message").className = error ? "error" : "";
}

async function api(path, body) {
  const raw = body instanceof Blob;
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: body && !raw ? { "Content-Type": "application/json" } : {},
    body: raw || !body ? body : JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join("; ") : data.detail;
    throw new Error(detail || response.statusText || "the server does not answer");
  }
  return data;
}

/* What the browser remembers: the streets run, by map. */

const key = () => `street-sweeper:${state.map}`;

function save() {
  try {
    localStorage.setItem(key(), JSON.stringify({ streets: state.streets.length, run: [...state.covered] }));
  } catch (error) {
    /* storage is optional */
  }
}

function saved() {
  try {
    const found = JSON.parse(localStorage.getItem(key()));
    // the ids mean nothing on another version of the map
    return found && found.streets === state.streets.length ? found.run : null;
  } catch (error) {
    return null;
  }
}

/* Drawing */

function drawStreets() {
  streetLayer.clearLayers();
  for (const done of [false, true]) {
    const lines = state.streets.filter((s) => state.covered.has(s.id) === done).map((s) => s.latlngs);
    L.polyline(lines, {
      color: done ? "#3d4a57" : "#8fa0b2",
      weight: done ? 5 : 3,
      opacity: 0.85,
      interactive: false,
    }).addTo(streetLayer);
  }
  let run = 0;
  for (const s of state.streets) if (state.covered.has(s.id)) run += s.length;
  const names = [...state.byName.values()].map((streets) => {
    const length = streets.reduce((sum, s) => sum + s.length, 0);
    const done = streets.reduce((sum, s) => sum + (state.covered.has(s.id) ? s.length : 0), 0);
    return { name: streets[0].name, length, share: done / length };
  });
  const finished = names.filter((n) => n.share >= DONE).length;
  $("bar-fill").style.width = `${(100 * run) / state.total}%`;
  $("coverage").textContent = `${km(run)} of ${km(state.total)} (${percent(run, state.total)}), ${finished} of ${names.length} streets done`;
  names.sort((a, b) => b.share - a.share || a.name.localeCompare(b.name));
  $("street-list").replaceChildren(
    ...names.map((n) => {
      const button = element("button", { type: "button" }, element("span", { textContent: n.name }), element("b", { textContent: percent(n.share, 1) }));
      button.style.setProperty("--share", `${100 * n.share}%`);
      button.addEventListener("click", () => showStreet(n.name));
      return element("li", {}, button);
    }),
  );
  $("clear").disabled = state.covered.size === 0;
}

function showStreet(name) {
  spotLayer.clearLayers();
  const lines = state.byName.get(name).map((s) => s.latlngs);
  const line = L.polyline(lines, { color: "#ffb000", weight: 9, opacity: 0.8, interactive: false }).addTo(spotLayer);
  map.fitBounds(line.getBounds().pad(0.6), { maxZoom: 17 });
}

function pin(latlng, label, colour, which) {
  const marker = L.marker(latlng, {
    draggable: true,
    autoPan: true,
    keyboard: false,
    icon: L.divIcon({
      className: "",
      iconSize: [28, 28],
      iconAnchor: [14, 33],
      html: `<div class="pin" style="background:${colour}"><span>${label}</span></div>`,
    }),
  });
  marker.on("dragend", () => {
    const p = marker.getLatLng();
    state[which] = [p.lat, p.lng];
    drawPins();
  });
  return marker;
}

function drawPins() {
  const route = state.mode === "route";
  pinLayer.clearLayers();
  if (state.start) pin(state.start, route ? "A" : "H", "#2b7a3d", "start").addTo(pinLayer);
  if (state.stop && route) pin(state.stop, "B", "#1d2733", "stop").addTo(pinLayer);
  const place = (p) => (p ? `${p[0].toFixed(4)}, ${p[1].toFixed(4)}` : "click the map");
  $("start-label").textContent = `${route ? "Start" : "Home"}: ${place(state.start)}`;
  $("stop-label").textContent = `Stop: ${place(state.stop)}`;
  $("plan").disabled = state.busy || !state.start || (route && !state.stop);
}

function arrows(coords, colour, every = 90) {
  // small arrow heads along a run, `every` screen pixels apart
  const out = [];
  let left = every / 2;
  for (let k = 1; k < coords.length; k++) {
    const a = map.latLngToLayerPoint(coords[k - 1]);
    const b = map.latLngToLayerPoint(coords[k]);
    const length = a.distanceTo(b);
    if (length < 1) continue;
    const angle = (Math.atan2(b.y - a.y, b.x - a.x) * 180) / Math.PI;
    let at = left;
    for (; at < length; at += every) {
      const p = map.layerPointToLatLng(a.add(b.subtract(a).multiplyBy(at / length)));
      const html = `<svg viewBox="-6 -6 12 12" style="transform:rotate(${angle}deg)"><path d="M-3-4 3 0-3 4" fill="none" stroke="white" stroke-width="4.5"/><path d="M-3-4 3 0-3 4" fill="none" stroke="${colour}" stroke-width="2.5"/></svg>`;
      out.push(L.marker(p, { interactive: false, keyboard: false, icon: L.divIcon({ className: "arrow", iconSize: [14, 14], html }) }));
    }
    left = at - length;
  }
  return out;
}

function drawRoutes() {
  routeLayer.clearLayers();
  state.routes.forEach((route, i) => {
    const colour = COLOURS[i % COLOURS.length];
    const shown = state.open < 0 || state.open === i;
    L.polyline(route.coords, { color: "white", weight: shown ? 8 : 0, opacity: 0.9, interactive: false }).addTo(routeLayer);
    const line = L.polyline(route.coords, { color: colour, weight: shown ? 4.5 : 3, opacity: shown ? 1 : 0.25 }).addTo(routeLayer);
    line.on("click", (event) => {
      L.DomEvent.stop(event);
      openRun(state.open === i ? -1 : i);
    });
    if (shown && (state.routes.length < 4 || state.open === i)) for (const a of arrows(route.coords, colour)) a.addTo(routeLayer);
  });
  if (state.open >= 0) routeLayer.eachLayer((l) => l.options.opacity === 1 && l.bringToFront && l.bringToFront());
}
map.on("zoomend", () => state.routes.length && drawRoutes());

function openRun(index) {
  state.open = index;
  [...$("cards").children].forEach((card, i) => {
    card.classList.toggle("open", i === index);
    card.querySelector(".select").setAttribute("aria-pressed", String(i === index));
  });
  drawRoutes();
}

function card(route, i) {
  const title = state.mode === "route" ? "Route" : `Run ${i + 1}`;
  const select = element(
    "button",
    { type: "button", className: "select", title: "Show only this run" },
    element("strong", { textContent: title }),
    element("span", { textContent: `${(route.length_m / 1000).toFixed(1)} km, ${(route.new_m / 1000).toFixed(1)} new` }),
  );
  select.setAttribute("aria-pressed", "false");
  select.addEventListener("click", () => openRun(state.open === i ? -1 : i));
  const get = element("button", { type: "button", textContent: "GPX", title: "Download as a GPX file" });
  get.addEventListener("click", () => download(i));
  const mark = element("button", { type: "button", textContent: "Mark as run" });
  mark.addEventListener("click", () => {
    markRun([i]);
    mark.disabled = true;
  });
  const list = element("ol");
  for (const step of route.directions) list.append(element("li", {}, element("b", { textContent: (step.at_m / 1000).toFixed(2) }), ` ${step.text}`));
  const steps = element("details", {}, element("summary", { textContent: "Directions" }), list);
  const out = element("div", { className: "card" }, select, element("div", { className: "buttons" }, get, mark), steps);
  out.style.setProperty("--colour", COLOURS[i % COLOURS.length]);
  return out;
}

function showResult(result) {
  state.routes = result.routes;
  state.open = -1;
  spotLayer.clearLayers();
  $("cards").replaceChildren(...result.routes.map(card));
  $("results").hidden = result.routes.length === 0;
  $("download-all").hidden = $("mark-all").hidden = result.routes.length < 2;
  const count = result.routes.length;
  $("results-title").textContent = count > 1 ? `${count} runs, ${km(result.total_m)}` : "Run";
  drawRoutes();
  if (!count) {
    say(result.too_far_m > 0 ? "The streets that are left are too far away for this distance." : "Every street is run. Well done!");
    return;
  }
  map.fitBounds(L.latLngBounds(result.routes.flatMap((r) => r.coords)).pad(0.06));
  let text = `${km(result.total_new_m)} of new streets`;
  if (result.fewest_runs) {
    text = `Every street in ${count} ${count > 1 ? "runs" : "run"}. `;
    text += count === result.fewest_runs ? "Fewer are not possible." : `At least ${result.fewest_runs} are needed.`;
    if (result.too_far_m > 0) text += ` ${km(result.too_far_m)} of streets are too far away for this distance.`;
  } else {
    text += `, planned in ${result.seconds.toFixed(1)} s.`;
  }
  say(text);
}

function clearRoutes() {
  state.routes = [];
  state.open = -1;
  routeLayer.clearLayers();
  spotLayer.clearLayers();
  $("cards").replaceChildren();
  $("results").hidden = true;
}

/* Streets run */

function cover(ids) {
  state.undo = new Set(state.covered);
  for (const id of ids) state.covered.add(id);
  $("undo").hidden = false;
  drawStreets();
  save();
  let added = 0;
  for (const s of state.streets) if (state.covered.has(s.id) && !state.undo.has(s.id)) added += s.length;
  return added;
}

function markRun(indices) {
  const added = cover(indices.flatMap((i) => state.routes[i].used_ids));
  say(`Marked as run: ${km(added)} of new streets. Plan again to cover what is left.`);
}

function download(index) {
  const blob = new Blob([state.routes[index].gpx], { type: "application/gpx+xml" });
  const link = element("a", { href: URL.createObjectURL(blob), download: `street-sweeper-${index + 1}.gpx` });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

/* Choosing */

function setPicking(which) {
  state.picking = which;
  $("pick-start").classList.toggle("on", which === "start");
  $("pick-stop").classList.toggle("on", which === "stop");
}

function setMode(mode) {
  state.mode = mode;
  document.querySelectorAll("[data-mode]").forEach((b) => {
    b.classList.toggle("on", b.dataset.mode === mode);
    b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
  });
  $("mode-note").textContent = NOTES[mode];
  $("pick-stop").hidden = mode !== "route";
  $("runs-row").hidden = mode !== "loops";
  $("options").hidden = mode === "everything";
  setPicking(mode === "route" && state.start && !state.stop ? "stop" : "start");
  drawPins();
}

function setBusy(busy) {
  state.busy = busy;
  document.body.classList.toggle("busy", busy);
  for (const id of ["maps", "new-area", "load", "history"]) $(id).disabled = busy;
  drawPins();
}

async function work(text, task) {
  setBusy(true);
  say(text);
  const start = Date.now();
  const clock = setInterval(() => {
    $("message").textContent = `${state.said} ${Math.round((Date.now() - start) / 1000)} s`;
  }, 1000);
  try {
    await task();
  } catch (error) {
    say(error.message, true);
  } finally {
    clearInterval(clock);
    setBusy(false);
  }
}

async function openMap(id) {
  const network = await api(`/api/maps/${id}`);
  state.map = id;
  state.streets = network.features.map((f) => ({
    id: f.properties.id,
    name: f.properties.name,
    length: f.properties.length,
    latlngs: f.geometry.coordinates.map(([lon, lat]) => [lat, lon]),
  }));
  state.total = state.streets.reduce((sum, s) => sum + s.length, 0);
  state.byName = new Map();
  for (const s of state.streets) {
    if (!s.name) continue;
    if (!state.byName.has(s.name)) state.byName.set(s.name, []);
    state.byName.get(s.name).push(s);
  }
  state.covered = new Set([...network.run, ...(saved() || [])]);
  state.undo = null;
  $("undo").hidden = true;
  state.start = network.home;
  state.stop = null;
  $("maps").value = id;
  clearRoutes();
  map.fitBounds(network.bounds);
  drawStreets();
  setMode(state.mode);
  say("Click the map or drag the pin to move the start.");
}

map.on("click", (event) => {
  if (state.busy || !$("area-form").hidden) return;
  const point = [event.latlng.lat, event.latlng.lng];
  state[state.picking] = point;
  if (state.mode === "route" && !state.stop) setPicking("stop");
  drawPins();
});

$("maps").addEventListener("change", () => work("Loading the map…", () => openMap($("maps").value)));
document.querySelectorAll("[data-mode]").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
$("pick-start").addEventListener("click", () => setPicking("start"));
$("pick-stop").addEventListener("click", () => setPicking("stop"));

$("plan").addEventListener("click", () =>
  work("Planning…", async () => {
    const point = (p) => ({ lat: p[0], lon: p[1] });
    showResult(
      await api(`/api/maps/${state.map}/plan`, {
        mode: state.mode,
        start: point(state.start),
        stop: state.mode === "route" ? point(state.stop) : null,
        runs: Number($("runs").value),
        budget_m: Number($("budget").value) * 1000,
        method: $("method").value,
        iterations: Number($("effort").value),
        avoid_busy: $("avoid").checked,
        covered: [...state.covered],
      }),
    );
  }),
);

$("load").addEventListener("click", () => $("files").click());
$("files").addEventListener("change", () => {
  const files = [...$("files").files];
  $("files").value = "";
  if (!files.length) return;
  work("Matching…", async () => {
    const found = new Set();
    const failed = [];
    let tracks = 0;
    let distance = 0;
    for (const [i, file] of files.entries()) {
      say(`Matching ${file.name} (${i + 1} of ${files.length})…`);
      try {
        const data = await api(`/api/maps/${state.map}/tracks?name=${encodeURIComponent(file.name)}`, file);
        data.covered.forEach((id) => found.add(id));
        tracks += data.tracks;
        distance += data.track_km;
      } catch (error) {
        failed.push(error.message);
      }
    }
    if (failed.length === files.length) throw new Error(failed.join("; "));
    const added = cover(found);
    const count = `${tracks} ${tracks === 1 ? "track" : "tracks"}`;
    say([`Loaded ${count}, ${distance.toFixed(1)} km: ${km(added)} of streets are new on the map.`, ...failed].join(" "));
  });
});
$("history").addEventListener("click", () =>
  work("Making up runs…", async () => {
    const { covered } = await api(`/api/maps/${state.map}/history`, {
      home: { lat: state.start[0], lon: state.start[1] },
      seed: Math.floor(Math.random() * 1000),
    });
    say(`Added 8 made-up runs from home, on ${km(cover(covered))} of streets.`);
  }),
);
$("undo").addEventListener("click", () => {
  state.covered = state.undo;
  $("undo").hidden = true;
  drawStreets();
  save();
  say("Undone.");
});
$("clear").addEventListener("click", () => {
  state.undo = state.covered;
  state.covered = new Set();
  $("undo").hidden = false;
  drawStreets();
  save();
  say("No street is marked as run any more.");
});
$("mark-all").addEventListener("click", () => markRun(state.routes.map((_, i) => i)));
$("download-all").addEventListener("click", () => state.routes.forEach((_, i) => setTimeout(() => download(i), 300 * i)));
$("discard").addEventListener("click", () => {
  clearRoutes();
  say("");
});

function showNumbers() {
  $("budget-out").textContent = `${Number($("budget").value).toFixed(1)} km`;
  $("runs-out").textContent = $("runs").value;
  $("area-out").textContent = `${((2 * $("area-radius").value) / 1000).toFixed(1)} km wide`;
}
for (const id of ["budget", "runs", "area-radius"]) $(id).addEventListener("input", showNumbers);

/* A new area */

function drawFrame() {
  frameLayer.clearLayers();
  if ($("area-form").hidden) return;
  L.rectangle(map.getCenter().toBounds(2 * $("area-radius").value), { color: "#d1495b", weight: 2, dashArray: "6 6", fillOpacity: 0.05, interactive: false }).addTo(frameLayer);
}

function showAreaForm(show) {
  $("area-form").hidden = !show;
  $("plan-section").hidden = show;
  $("results").hidden = show || state.routes.length === 0;
  drawFrame();
}
map.on("move", drawFrame);
$("area-radius").addEventListener("input", drawFrame);
$("new-area").addEventListener("click", () => showAreaForm(true));
$("area-cancel").addEventListener("click", () => showAreaForm(false));
$("area-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const center = map.getCenter().wrap();
  showAreaForm(false);
  work("Downloading the streets…", async () => {
    const added = await api("/api/maps", {
      center: { lat: center.lat, lon: center.lng },
      radius_m: Number($("area-radius").value),
      title: $("area-title").value,
      footpaths: $("area-paths").checked,
    });
    $("maps").prepend(element("option", { value: added.id, textContent: added.title }));
    await openMap(added.id);
  });
});

(async function init() {
  showNumbers();
  try {
    const { maps, methods, can_add: canAdd } = await api("/api/maps");
    $("maps").replaceChildren(...maps.map((m) => element("option", { value: m.id, textContent: m.title })));
    $("method").replaceChildren(...methods.map((m) => element("option", { value: m, textContent: METHODS[m] || m })));
    $("new-area").hidden = !canAdd;
    await openMap(maps[0].id);
  } catch (error) {
    map.setView([48.15, 11.57], 14);
    say(`Could not load the map: ${error.message}`, true);
  }
})();
