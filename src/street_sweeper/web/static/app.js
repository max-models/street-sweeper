"use strict";

const COLOURS = ["#d1495b", "#2e86ab", "#edae49", "#6a994e", "#7b4ea3"];
const $ = (id) => document.getElementById(id);
const state = {
  mode: "route",
  picking: "start",
  start: null,
  stop: null,
  covered: new Set(),
  lengths: [],
  total: 0,
  routes: [],
};

const map = L.map("map", { zoomControl: true }).setView([48.148, 11.569], 16);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap contributors",
}).addTo(map);
const streetLayer = L.layerGroup().addTo(map);
const routeLayer = L.layerGroup().addTo(map);
const pinLayer = L.layerGroup().addTo(map);
let segments = [];

function pin(latlng, label, colour, which) {
  const marker = L.marker(latlng, {
    draggable: true,
    icon: L.divIcon({
      className: "",
      iconSize: [28, 28],
      iconAnchor: [4, 28],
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

function km(m) {
  return (m / 1000).toFixed(2) + " km";
}


function say(text, error = false) {
  $("message").textContent = text;
  $("message").className = error ? "error" : "";
}

async function api(path, body) {
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join("; ") : data.detail;
    throw new Error(detail || response.statusText);
  }
  return data;
}

function drawStreets() {
  streetLayer.clearLayers();
  for (const s of segments) {
    const done = state.covered.has(s.id);
    L.polyline(s.latlngs, {
      color: done ? "#4a5967" : "#aab6c2",
      weight: done ? 5 : 3,
      opacity: done ? 0.9 : 0.75,
      interactive: false,
    }).addTo(streetLayer);
  }
  let run = 0;
  for (const id of state.covered) run += state.lengths[id];
  $("bar-fill").style.width = `${(100 * run) / state.total}%`;
  $("coverage").textContent = state.covered.size
    ? `${km(run)} of ${km(state.total)} run (${((100 * run) / state.total).toFixed(0)}%)`
    : "Nothing run yet.";
}

function drawPins() {
  pinLayer.clearLayers();
  if (state.start) pin(state.start, state.mode === "loops" ? "H" : "A", "#4c9a2a", "start").addTo(pinLayer);
  if (state.stop && state.mode === "route") pin(state.stop, "B", "#d1495b", "stop").addTo(pinLayer);
  $("start-label").textContent = state.start
    ? (state.mode === "loops" ? "Home" : "Start") + `: ${state.start[0].toFixed(5)}, ${state.start[1].toFixed(5)}`
    : (state.mode === "loops" ? "Home" : "Start") + ": click the map";
  $("stop-label").textContent = state.stop
    ? `Stop: ${state.stop[0].toFixed(5)}, ${state.stop[1].toFixed(5)}`
    : "Stop: click the map";
  const ready = state.start && (state.mode === "loops" || state.stop);
  $("plan").disabled = !ready;
}

function setPicking(which) {
  state.picking = which;
  $("pick-start").classList.toggle("on", which === "start");
  $("pick-stop").classList.toggle("on", which === "stop");
}

function setMode(mode) {
  state.mode = mode;
  $("mode-route").classList.toggle("on", mode === "route");
  $("mode-loops").classList.toggle("on", mode === "loops");
  $("pick-stop").hidden = mode === "loops";
  $("runs-row").hidden = mode === "route";
  $("budget-note").textContent = mode === "loops" ? "per run" : "per route";
  $("plan").textContent = mode === "loops" ? "Plan loops" : "Plan route";
  setPicking("start");
  drawPins();
}

map.on("click", (event) => {
  const point = [event.latlng.lat, event.latlng.lng];
  if (state.picking === "start") {
    state.start = point;
    if (state.mode === "route" && !state.stop) setPicking("stop");
  } else {
    state.stop = point;
  }
  drawPins();
});

function showResult(result) {
  state.routes = result.routes;
  routeLayer.clearLayers();
  $("cards").innerHTML = "";
  result.routes.forEach((route, i) => {
    const colour = COLOURS[i % COLOURS.length];
    const fresh = new Set(route.new_ids);
    for (const s of segments) {
      if (fresh.has(s.id)) L.polyline(s.latlngs, { color: colour, weight: 11, opacity: 0.35, interactive: false }).addTo(routeLayer);
    }
    L.polyline(route.coords, { color: colour, weight: 4, opacity: 0.95 }).addTo(routeLayer);
    const card = document.createElement("div");
    card.className = "card";
    card.style.borderLeftColor = colour;
    const title = result.routes.length > 1 ? `Run ${i + 1}` : "Route";
    card.innerHTML = `<h3>${title}</h3><p>${km(route.length_m)} run, ${km(route.new_m)} of new streets</p>
      <div class="buttons"><button type="button" data-gpx="${i}">Download GPX</button>
      <button type="button" data-mark="${i}">Mark as run</button></div>`;
    $("cards").appendChild(card);
  });
  const all = L.latLngBounds(result.routes.flatMap((r) => r.coords));
  map.fitBounds(all.pad(0.15));
  $("results").hidden = false;
  say(
    `Planned in ${result.seconds.toFixed(1)} s: ${km(result.total_new_m)} of new streets` +
      (result.routes.length > 1 ? ` in ${result.routes.length} runs.` : "."),
  );
}

const STORE = "street-sweeper-covered";
function save() {
  try {
    localStorage.setItem(STORE, JSON.stringify([...state.covered]));
  } catch (error) {
    /* storage is optional */
  }
}

function markRun(indices) {
  state.undo = new Set(state.covered);
  for (const i of indices) for (const id of state.routes[i].used_ids) state.covered.add(id);
  drawStreets();
  save();
  $("undo").hidden = false;
  say("Marked as run. Plan again to cover what is left.");
}

function download(index) {
  const blob = new Blob([state.routes[index].gpx], { type: "application/gpx+xml" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `street-sweeper-${index + 1}.gpx`;
  link.click();
  URL.revokeObjectURL(link.href);
}

$("cards").addEventListener("click", (event) => {
  const target = event.target.closest("button");
  if (!target) return;
  if (target.dataset.gpx !== undefined) download(Number(target.dataset.gpx));
  if (target.dataset.mark !== undefined) markRun([Number(target.dataset.mark)]);
});
$("mark-all").addEventListener("click", () => markRun(state.routes.map((_, i) => i)));

$("plan").addEventListener("click", async () => {
  const button = $("plan");
  button.disabled = true;
  say("Planning…");
  try {
    const point = (p) => ({ lat: p[0], lon: p[1] });
    const result = await api("/api/plan", {
      mode: state.mode,
      start: point(state.start),
      stop: state.stop ? point(state.stop) : null,
      runs: Number($("runs").value),
      budget_m: Number($("budget").value) * 1000,
      method: $("method").value,
      iterations: Number($("effort").value),
      avoid_busy: $("avoid").checked,
      covered: [...state.covered],
    });
    showResult(result);
  } catch (error) {
    say(error.message, true);
  } finally {
    drawPins();
  }
});

$("load").addEventListener("click", () => $("files").click());
$("files").addEventListener("change", async () => {
  const files = [...$("files").files];
  $("files").value = "";
  let tracks = 0;
  let distance = 0;
  let loaded = 0;
  const failed = [];
  const before = new Set(state.covered);
  for (const [i, file] of files.entries()) {
    say(`Matching ${file.name} (${i + 1} of ${files.length})…`);
    try {
      const response = await fetch(`/api/tracks?name=${encodeURIComponent(file.name)}`, { method: "POST", body: file });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : response.statusText);
      data.covered.forEach((id) => state.covered.add(id));
      tracks += data.tracks;
      distance += data.track_km;
      loaded += 1;
    } catch (error) {
      failed.push(error.message);
    }
  }
  state.undo = before;
  $("undo").hidden = loaded === 0;
  drawStreets();
  save();
  let added = 0;
  for (const id of state.covered) if (!before.has(id)) added += state.lengths[id];
  const text = loaded
    ? `Loaded ${tracks} tracks, ${distance.toFixed(1)} km: ${km(added)} of streets newly marked as run.`
    : "No file could be loaded.";
  say(failed.length ? `${text} ${failed.join("; ")}` : text, failed.length > 0 && loaded === 0);
});

$("history").addEventListener("click", async () => {
  if (!state.start) {
    say("Click the map to place the start first; the example runs begin there.", true);
    return;
  }
  try {
    const { covered } = await api("/api/history", {
      home: { lat: state.start[0], lon: state.start[1] },
      seed: Math.floor(Math.random() * 1000),
    });
    covered.forEach((id) => state.covered.add(id));
    drawStreets();
    save();
    say("Added made-up earlier runs.");
  } catch (error) {
    say(error.message, true);
  }
});
$("undo").addEventListener("click", () => {
  state.covered = state.undo;
  $("undo").hidden = true;
  drawStreets();
  save();
  say("Undone.");
});
$("clear").addEventListener("click", () => {
  state.covered.clear();
  save();
  $("undo").hidden = true;
  routeLayer.clearLayers();
  $("results").hidden = true;
  drawStreets();
  say("");
});

$("budget").addEventListener("input", () => {
  $("budget-out").textContent = `${Number($("budget").value).toFixed(1)} km`;
});
$("runs").addEventListener("input", () => {
  $("runs-out").textContent = $("runs").value;
});
$("mode-route").addEventListener("click", () => setMode("route"));
$("mode-loops").addEventListener("click", () => setMode("loops"));
$("pick-start").addEventListener("click", () => setPicking("start"));
$("pick-stop").addEventListener("click", () => setPicking("stop"));

(async function init() {
  try {
    const network = await api("/api/network");
    state.total = network.total_m;
    segments = network.features.map((f) => ({
      id: f.properties.id,
      latlngs: f.geometry.coordinates.map(([lon, lat]) => [lat, lon]),
    }));
    network.features.forEach((f) => (state.lengths[f.properties.id] = f.properties.length));
    for (const m of network.methods) {
      const option = document.createElement("option");
      option.value = m;
      option.textContent = { alns: "ALNS (best)", ruin_recreate: "Ruin and recreate", greedy: "Greedy", nearest: "Nearest street", random: "Random walks" }[m] || m;
      $("method").appendChild(option);
    }
    map.setView(network.center, 16);
    try {
      const saved = JSON.parse(localStorage.getItem(STORE) || "[]");
      saved.filter((id) => id < state.total && state.lengths[id] !== undefined).forEach((id) => state.covered.add(id));
    } catch (error) {
      /* ignore a broken store */
    }
    drawStreets();
    drawPins();
    say("Click the map to place the start and the stop.");
  } catch (error) {
    say(`Could not load the network: ${error.message}`, true);
  }
})();
