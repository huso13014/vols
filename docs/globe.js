(() => {
  const byId = id => document.getElementById(id);
  const canvas = byId("globe");
  const ctx = canvas.getContext("2d");
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const TAU = Math.PI * 2;
  const RAD = Math.PI / 180;
  const state = {
    data: null, guide: null, flights: [], destinations: [], selected: null,
    month: "", rotation: -Math.PI / 2 + .25, tilt: .18, zoom: 1,
    dragging: false, moved: 0, lastX: 0, lastY: 0,
    hitPoints: [], dealOffset: 0, width: 0, height: 0,
  };
  const colors = { cheap: "#69e4df", medium: "#b39af5", high: "#ff9b78" };
  const clamp = (n, min, max) => Math.max(min, Math.min(max, n));
  const priceColor = price => price < 100 ? colors.cheap : price < 300 ? colors.medium : colors.high;
  const cityName = code => state.data?.villes[code]?.[0] || code;
  const countryName = code => state.data?.villes[code] ? nomPays(state.data.villes[code][1]) : code;
  const make = (tag, props = {}, ...children) => {
    const { dataset, ...attributes } = props;
    const node = Object.assign(document.createElement(tag), attributes);
    if (dataset) Object.assign(node.dataset, dataset);
    node.append(...children.filter(child => child != null));
    return node;
  };
  const formatMonth = month => new Date(`${month}-15T12:00`).toLocaleDateString("fr-FR", { month: "short", year: "numeric" });
  const formatDay = iso => new Date(`${iso.slice(0, 10)}T12:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "short" });

  function vector(lat, lon) {
    const phi = lat * RAD, lambda = lon * RAD;
    return { x: Math.cos(phi) * Math.cos(lambda), y: Math.sin(phi), z: Math.cos(phi) * Math.sin(lambda) };
  }
  function rotate(v) {
    const cy = Math.cos(state.rotation), sy = Math.sin(state.rotation);
    const x = v.x * cy + v.z * sy;
    const z = -v.x * sy + v.z * cy;
    const ct = Math.cos(state.tilt), st = Math.sin(state.tilt);
    return { x, y: v.y * ct - z * st, z: v.y * st + z * ct };
  }
  function project(v, lift = 1) {
    const r = rotate(v), radius = Math.min(state.width, state.height) * .385 * state.zoom;
    return {
      x: state.width / 2 + r.x * radius * lift,
      y: state.height / 2 - r.y * radius * lift,
      z: r.z,
    };
  }
  function projectCity(city, lift = 1) {
    return project(vector(city[2], city[3]), lift);
  }
  function lineVisible(points, color, width, dash = []) {
    ctx.beginPath();
    let drawing = false;
    for (const point of points) {
      if (point.z <= 0) { drawing = false; continue; }
      if (!drawing) { ctx.moveTo(point.x, point.y); drawing = true; }
      else ctx.lineTo(point.x, point.y);
    }
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.setLineDash(dash);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  function drawGrid() {
    ctx.save();
    ctx.globalAlpha = .16;
    for (let lat = -60; lat <= 60; lat += 30) {
      const points = [];
      for (let lon = -180; lon <= 180; lon += 4) points.push(projectCity(["", "", lat, lon]));
      lineVisible(points, "#8bd8db", .7);
    }
    for (let lon = -180; lon < 180; lon += 30) {
      const points = [];
      for (let lat = -90; lat <= 90; lat += 4) points.push(projectCity(["", "", lat, lon]));
      lineVisible(points, "#8bd8db", .7);
    }
    ctx.restore();
  }
  function drawArc(origin, destination, color, selected) {
    const a = vector(origin[2], origin[3]), b = vector(destination[2], destination[3]);
    const dot = clamp(a.x * b.x + a.y * b.y + a.z * b.z, -1, 1);
    const omega = Math.acos(dot);
    if (omega < .001) return;
    const sinOmega = Math.sin(omega), points = [];
    for (let i = 0; i <= 55; i++) {
      const t = i / 55;
      const aa = Math.sin((1 - t) * omega) / sinOmega;
      const bb = Math.sin(t * omega) / sinOmega;
      const v = { x: a.x * aa + b.x * bb, y: a.y * aa + b.y * bb, z: a.z * aa + b.z * bb };
      points.push(project(v, 1 + Math.sin(Math.PI * t) * .13));
    }
    ctx.save();
    ctx.globalAlpha = selected ? .95 : .42;
    ctx.shadowColor = color;
    ctx.shadowBlur = selected ? 13 : 5;
    lineVisible(points, color, selected ? 2.2 : 1.1, selected ? [] : [4, 7]);
    ctx.restore();
  }
  function drawSphere() {
    const radius = Math.min(state.width, state.height) * .385 * state.zoom;
    const cx = state.width / 2, cy = state.height / 2;
    ctx.clearRect(0, 0, state.width, state.height);
    const glow = ctx.createRadialGradient(cx, cy, radius * .5, cx, cy, radius * 1.35);
    glow.addColorStop(0, "#2b8b9630");
    glow.addColorStop(.7, "#2b8b9610");
    glow.addColorStop(1, "#2b8b9600");
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, state.width, state.height);
    const sphere = ctx.createRadialGradient(cx - radius * .35, cy - radius * .4, radius * .05, cx, cy, radius);
    sphere.addColorStop(0, "#1d5967");
    sphere.addColorStop(.48, "#103b4b");
    sphere.addColorStop(1, "#071c2a");
    ctx.beginPath(); ctx.arc(cx, cy, radius, 0, TAU); ctx.fillStyle = sphere; ctx.fill();
    ctx.strokeStyle = "#69e4df55"; ctx.lineWidth = 1.2; ctx.stroke();
    ctx.save(); ctx.beginPath(); ctx.arc(cx, cy, radius, 0, TAU); ctx.clip();
    drawGrid();
    ctx.restore();
  }
  function drawDestinations() {
    state.hitPoints = [];
    const visible = [];
    for (const item of state.destinations) {
      const point = projectCity(item.city);
      if (point.z <= 0) continue;
      visible.push({ item, point });
      state.hitPoints.push({ code: item.code, x: point.x, y: point.y });
    }
    visible.sort((a, b) => a.item.price - b.item.price);
    for (const [index, { item, point }] of visible.entries()) {
      const selected = state.selected?.code === item.code;
      const top = index < 45;
      const radius = selected ? 7 : item.price < 100 ? 4.5 : item.price < 300 ? 3.5 : 2.8;
      ctx.save();
      ctx.globalAlpha = selected ? 1 : top ? .95 : .55;
      ctx.shadowColor = priceColor(item.price); ctx.shadowBlur = selected ? 18 : 8;
      ctx.beginPath(); ctx.arc(point.x, point.y, radius, 0, TAU);
      ctx.fillStyle = priceColor(item.price); ctx.fill();
      if (selected) {
        ctx.shadowBlur = 0; ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.arc(point.x, point.y, 13, 0, TAU); ctx.stroke();
      }
      ctx.restore();
    }
    const labels = visible.slice(0, 8);
    ctx.save();
    ctx.font = "600 11px Gabarito, system-ui, sans-serif";
    ctx.textBaseline = "middle";
    for (const [index, { item, point }] of labels.entries()) {
      const selected = state.selected?.code === item.code;
      if (!selected && index > 5) continue;
      const label = `${item.city[0]}  ${item.price} €`;
      const width = ctx.measureText(label).width;
      const x = clamp(point.x + 12, 5, state.width - width - 12);
      const y = clamp(point.y - 12, 15, state.height - 15);
      ctx.fillStyle = "#07151fdd";
      ctx.fillRect(x - 5, y - 10, width + 10, 20);
      ctx.fillStyle = selected ? "#ffffff" : priceColor(item.price);
      ctx.fillText(label, x, y);
    }
    ctx.restore();
  }
  function draw() {
    if (!state.width || !state.height) return;
    drawSphere();
    const routes = state.destinations.slice(0, 42);
    for (const item of routes) {
      const origin = state.data.villes[item.best.de], destination = item.city;
      if (!origin) continue;
      drawArc(origin, destination, priceColor(item.price), state.selected?.code === item.code);
    }
    drawDestinations();
  }
  function setZoom(value) {
    state.zoom = clamp(value, .65, 2.5);
    const label = byId("zoom-level");
    if (label) label.textContent = `${Math.round(state.zoom * 100)} %`;
    draw();
  }
  function resize() {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    state.width = rect.width; state.height = rect.height;
    canvas.width = Math.round(rect.width * dpr); canvas.height = Math.round(rect.height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    draw();
  }
  function buildDestinations(flights) {
    const map = new Map();
    for (const flight of flights) {
      const city = state.data.villes[flight.vers];
      if (!city) continue;
      if (!map.has(flight.vers)) map.set(flight.vers, { code: flight.vers, city, best: flight, count: 0, monthly: {} });
      const item = map.get(flight.vers);
      item.count++;
      const month = flight.aller.slice(0, 7);
      item.monthly[month] = Math.min(item.monthly[month] ?? Infinity, flight.prix);
      if (flight.prix < item.best.prix) item.best = flight;
    }
    return [...map.values()].map(item => ({ ...item, price: item.best.prix })).sort((a, b) => a.price - b.price || a.city[0].localeCompare(b.city[0], "fr"));
  }
  function applyFilters() {
    const flights = state.month ? state.flights.filter(flight => flight.aller.startsWith(state.month)) : state.flights;
    state.destinations = buildDestinations(flights);
    if (!state.destinations.some(item => item.code === state.selected?.code)) state.selected = state.destinations[0] || null;
    updateStats();
    renderDeals();
    renderTrip();
    draw();
  }
  function updateStats() {
    const cheapest = state.destinations[0]?.price;
    const direct = state.destinations.filter(item => item.best.escales === 0).length;
    byId("stat-destinations").textContent = state.destinations.length.toLocaleString("fr-FR");
    byId("stat-price").textContent = cheapest == null ? "—" : euros(cheapest);
    byId("stat-direct").textContent = direct.toLocaleString("fr-FR");
    byId("globe-count").textContent = `${state.destinations.length} destinations à explorer`;
  }
  function renderDeals() {
    const list = byId("deal-list");
    list.replaceChildren();
    const items = state.destinations.slice(state.dealOffset, state.dealOffset + 6);
    const shown = items.length ? items : state.destinations.slice(0, 6);
    for (const item of shown) {
      const button = make("button", { type: "button", className: `deal-card${state.selected?.code === item.code ? " selected" : ""}`, dataset: { code: item.code } },
        make("span", { className: "deal-arrow", ariaHidden: "true" }, "↗"),
        make("span", { className: "deal-country" }, countryName(item.city[1])),
        make("strong", {}, item.city[0]),
        make("span", { className: "deal-price" }, euros(item.price)),
        make("span", { className: "deal-route" }, `${cityName(item.best.de)} → ${item.city[0]}`));
      list.append(button);
    }
  }
  function renderChart(item) {
    const chart = byId("trip-chart"); chart.replaceChildren();
    const entries = Object.entries(item.monthly).sort(([a], [b]) => a.localeCompare(b)).slice(-8);
    const max = Math.max(...entries.map(([, price]) => price), 1);
    const min = Math.min(...entries.map(([, price]) => price), max);
    for (const [month, price] of entries) {
      const height = 12 + 38 * (1 - (price - min) / Math.max(1, max - min));
      const bar = make("i", { title: `${formatMonth(month)} : ${euros(price)}`, style: `height:${height}px` });
      chart.append(bar);
    }
  }
  function renderTrip() {
    const item = state.selected;
    byId("trip-empty").hidden = !!item;
    byId("trip-content").hidden = !item;
    if (!item) return;
    const flight = item.best, origin = state.data.villes[flight.de], travelers = clamp(state.data.voyageurs || 1, 1, 9);
    byId("trip-country").textContent = countryName(item.city[1]);
    byId("trip-city").textContent = item.city[0];
    byId("trip-price").textContent = euros(flight.prix);
    byId("trip-route").textContent = `${origin?.[0] || flight.de} (${flight.de}) → ${item.city[0]} (${flight.vers})`;
    byId("trip-dates").textContent = `${formatDay(flight.aller)} → ${formatDay(flight.retour)}`;
    byId("trip-duration").textContent = `${flight.nuits} nuit${flight.nuits > 1 ? "s" : ""}`;
    byId("trip-stops").textContent = texteEscales(flight.escales);
    byId("trip-airline").textContent = state.data.compagnies[flight.compagnie] || flight.compagnie;
    byId("card-stamp").textContent = flight.reference ? "BON PLAN" : "IDÉE VOYAGE";
    renderChart(item);
    const actions = byId("trip-actions"); actions.replaceChildren();
    actions.append(lienGoogle(flight, travelers, "primary"), lienHotels(item.city, flight.arrivee, flight.retour, travelers, 1));
    const assistantLink = byId("trip-assistant-link");
    if (state.guide?.[item.code]) {
      const params = new URLSearchParams({ destination: item.code, aller: flight.aller.slice(0, 10), retour: flight.retour.slice(0, 10) });
      assistantLink.href = `voyage.html?${params}`;
      assistantLink.textContent = "Créer mon voyage avec ce vol →";
    } else {
      assistantLink.href = `recherche.html?vers=${item.code}`;
      assistantLink.textContent = "Voir tous les vols vers cette ville →";
    }
    for (const button of document.querySelectorAll(".deal-card")) button.classList.toggle("selected", button.dataset.code === item.code);
  }
  function selectDestination(code, scroll = false) {
    const item = state.destinations.find(destination => destination.code === code);
    if (!item) return false;
    state.selected = item;
    renderTrip(); renderDeals(); draw();
    if (scroll && matchMedia("(max-width: 800px)").matches) byId("trip-card").scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "start" });
    return true;
  }
  function findDestination(query) {
    const sought = simple(query);
    if (!sought) return null;
    const exact = item => simple(item.city[0]) === sought || simple(item.code) === sought || ALIAS[item.code]?.includes(sought) || simple(nomPays(item.city[1])) === sought;
    const begins = item => simple(item.city[0]).startsWith(sought) || simple(nomPays(item.city[1])).startsWith(sought);
    const all = Object.entries(state.data.villes).map(([code, city]) => ({ code, city })); // villes sans prix relevé comprises
    return state.destinations.find(exact) || all.find(exact) || state.destinations.find(begins) || all.find(begins);
  }
  function showWithoutPrice(item) {
    const day = n => new Date(Date.now() + n * 864e5).toLocaleDateString("sv");
    const start = state.month ? [`${state.month}-10`, day(1)].sort()[1] : day(30);
    const end = new Date(new Date(`${start}T12:00Z`).getTime() + 7 * 864e5).toISOString().slice(0, 10);
    const near = state.destinations.map(d => [distance(d.city, item.city), d]).filter(([km]) => km <= 300).sort((a, b) => a[0] - b[0]).slice(0, 3);
    byId("search-feedback").replaceChildren(
      `Aucun prix relevé pour ${item.city[0]}${state.month ? " ce mois-ci" : ""}, mais il existe sûrement des vols. Regarde les prix en direct (dates à changer sur place) : `,
      make("span", { className: "feedback-links" }, make("a", { className: "principal", href: `recherche.html?vers=${item.code}&rayonDe=0&direct=1&aller=${start}&retour=${end}` }, "Voir les prix ici"), ...liensRecherche(state.data.depart, item.code, start, end, clamp(state.data.voyageurs || 1, 1, 9)),
        ...near.map(([km, d]) => make("button", { type: "button", onclick: () => selectDestination(d.code, true) }, `${d.city[0]}, à ${Math.round(km)} km : ${euros(d.price)}`))));
  }
  function setupData(data) {
    state.data = data;
    state.flights = lireVols(data);
    const months = [...new Set(state.flights.map(flight => flight.aller.slice(0, 7)))].sort();
    byId("month").append(...months.map(month => new Option(formatMonth(month), month)));
    byId("destination-list").append(...Object.values(state.data.villes).map(city => new Option(`${city[0]} (${nomPays(city[1])})`, city[0])));
    byId("departure-note").textContent = `Départs autour de ${cityName(data.depart)} · ${data.departs.length} aéroports de ville dans le rayon.`;
    byId("globe-loading").hidden = true;
    applyFilters();
    const initial = location.hash.slice(1);
    if (initial) selectDestination(initial);
  }
  function showError(error) {
    console.error(error);
    byId("globe-loading").textContent = "Les prix ne sont pas disponibles pour le moment.";
    byId("trip-empty").querySelector("p").textContent = "La recherche classique reste disponible pendant que nous réessayons.";
  }
  function pointerPosition(event) {
    const rect = canvas.getBoundingClientRect();
    return { x: event.clientX - rect.left, y: event.clientY - rect.top };
  }
  canvas.addEventListener("pointerdown", event => {
    state.dragging = true; state.moved = 0; state.lastX = event.clientX; state.lastY = event.clientY;
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", event => {
    if (!state.dragging) return;
    const dx = event.clientX - state.lastX, dy = event.clientY - state.lastY;
    state.moved += Math.abs(dx) + Math.abs(dy);
    state.rotation += dx * .008;
    state.tilt = clamp(state.tilt + dy * .005, -1.1, 1.1);
    state.lastX = event.clientX; state.lastY = event.clientY;
    draw();
  });
  canvas.addEventListener("pointerup", event => {
    if (!state.dragging) return;
    state.dragging = false;
    if (state.moved < 7) {
      const point = pointerPosition(event);
      const hit = state.hitPoints.filter(p => Math.hypot(p.x - point.x, p.y - point.y) < 18).sort((a, b) => Math.hypot(a.x - point.x, a.y - point.y) - Math.hypot(b.x - point.x, b.y - point.y))[0];
      if (hit) selectDestination(hit.code);
    }
  });
  canvas.addEventListener("pointercancel", () => { state.dragging = false; });
  canvas.addEventListener("keydown", event => {
    if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) {
      event.preventDefault();
      if (event.key === "ArrowLeft") state.rotation -= .12;
      if (event.key === "ArrowRight") state.rotation += .12;
      if (event.key === "ArrowUp") state.tilt = clamp(state.tilt - .08, -1.1, 1.1);
      if (event.key === "ArrowDown") state.tilt = clamp(state.tilt + .08, -1.1, 1.1);
      draw();
    }
    if (["+", "=", "-", "0"].includes(event.key)) {
      event.preventDefault();
      if (event.key === "+" || event.key === "=") setZoom(state.zoom + .2);
      if (event.key === "-") setZoom(state.zoom - .2);
      if (event.key === "0") setZoom(1);
    }
  });
  byId("rotate-left").addEventListener("click", () => { state.rotation -= .35; draw(); });
  byId("rotate-right").addEventListener("click", () => { state.rotation += .35; draw(); });
  byId("zoom-out").addEventListener("click", () => setZoom(state.zoom - .2));
  byId("zoom-in").addEventListener("click", () => setZoom(state.zoom + .2));
  byId("reset-globe").addEventListener("click", () => { state.rotation = -Math.PI / 2 + .25; state.tilt = .18; setZoom(1); });
  canvas.addEventListener("wheel", event => {
    event.preventDefault();
    setZoom(state.zoom * Math.exp(-event.deltaY * .001));
  }, { passive: false });
  byId("month").addEventListener("change", event => { state.month = event.target.value; state.dealOffset = 0; applyFilters(); });
  byId("search").addEventListener("submit", event => {
    event.preventDefault();
    const item = findDestination(byId("destination").value);
    byId("search-feedback").textContent = item ? "" : "Destination introuvable. Essaie une ville, un pays ou un code.";
    if (item && !selectDestination(item.code, true)) showWithoutPrice(item);
  });
  byId("destination").addEventListener("input", () => { byId("search-feedback").textContent = ""; });
  byId("deal-list").addEventListener("click", event => {
    const button = event.target.closest("[data-code]");
    if (button) selectDestination(button.dataset.code, true);
  });
  byId("shuffle").addEventListener("click", () => {
    if (state.destinations.length <= 6) return;
    state.dealOffset = (state.dealOffset + 6) % state.destinations.length;
    renderDeals();
  });
  window.addEventListener("resize", resize);
  if ("ResizeObserver" in window) new ResizeObserver(resize).observe(byId("globe-wrap"));
  Promise.all([charger("donnees.json"), charger("guide.json").catch(() => ({}))])
    .then(([data, guide]) => { state.guide = guide; setupData(data); })
    .catch(showError);
})();
