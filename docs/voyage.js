// Assistant : construit des voyages complets à partir d'un budget. Les calculs sont testés par test_voyage.js.
const COULEURS = { "Aller à l'aéroport": "#8a6fb0", Vol: "#00707f", Hôtel: "#e9795f", Déplacements: "#3b8ed0", Repas: "#e0a100", Visites: "#4b9a5f", Visa: "#b0548c" };
const COUT_KM = 0.25; // comme COUT_KM dans vols.py

const estWeekend = v => {
  const j = iso => new Date(iso.slice(0, 10) + "T12:00Z").getUTCDay();
  return v.nuits >= 2 && v.nuits <= 3 && [4, 5, 6].includes(j(v.aller)) && [0, 1, 2].includes(j(v.retour));
};
// Une demi-journée compte si on part le matin, ou si on rentre après 15 h
const joursSurPlace = v => v.nuits + (v.aller.slice(11, 13) < 12 ? 0.5 : 0) + (v.retour.slice(11, 13) >= 15 ? 0.5 : 0);
const moisDe = v => +v.arrivee.slice(5, 7) - 1;
const baignade = (g, m) => !!g.climat.mer && g.climat.mer[m] >= 20 && g.climat.max[m] >= 24;

// choix : {fraisVisa: (ville) => euros par personne ou rien, n, budget (total du groupe), confort: 0|1, local: "transport"|"voiture"}
function construire(v, g, acces, choix) {
  const { n, confort } = choix, jours = joursSurPlace(v), chambres = Math.ceil(n / 2), voitures = Math.ceil(n / 4);
  const postes = [["Vol", v.prix * n, `${n} × ${v.prix} €`]];
  if (acces) postes.unshift(["Aller à l'aéroport", acces * n, "trajet aller-retour estimé"]);
  postes.push(["Hôtel", g.hotel[confort] * chambres * v.nuits, `${v.nuits} nuits, ${chambres} chambre${chambres > 1 ? "s" : ""} à environ ${g.hotel[confort]} €`]);
  postes.push(["Déplacements", choix.local === "voiture" ? g.voiture * voitures * Math.ceil(jours) : Math.round((g.transport * jours + g.aeroport) * n),
    choix.local === "voiture" ? `voiture à environ ${g.voiture} € par jour, essence en plus` : "aéroport et transports en commun"]);
  postes.push(["Repas", Math.round(g.repas[confort] * jours * n), `environ ${g.repas[confort]} € par jour et par personne`]);
  const visa = choix.fraisVisa?.(v.vers);
  if (visa) postes.push(["Visa", visa * n, `environ ${visa} € par personne`]);
  let total = postes.reduce((s, p) => s + p[1], 0);
  const base = total, lieux = [], maximum = Math.floor(jours * 2);
  for (const [nom, prix] of g.lieux) { // du plus au moins incontournable, tant que le budget le permet
    const inclus = lieux.filter(l => l.inclus).length < maximum && total + prix * n <= choix.budget;
    if (inclus) total += prix * n;
    lieux.push({ nom, prix, inclus });
  }
  postes.push(["Visites", total - base, `${lieux.filter(l => l.inclus).length} lieux choisis pour ton budget`]);
  return { v, jours, postes, lieux, total, base };
}

// Le meilleur vol de chaque ville : celui qui donne le plus de temps sur place pour son prix
function proposer(vols, guide, acces, choix) {
  const parVille = new Map(); let minimum = null;
  for (const v of vols) {
    const g = guide[v.vers];
    if (choix.destination && v.vers !== choix.destination) continue;
    if (choix.aller && v.aller.slice(0, 10) !== choix.aller) continue;
    if (choix.retour && v.retour.slice(0, 10) !== choix.retour) continue;
    if (!g || (choix.departs && !choix.departs.includes(v.de)) || v.escales > 1) continue;
    if (choix.duree === "weekend" ? !estWeekend(v) : v.nuits < choix.duree[0] || v.nuits > choix.duree[1]) continue;
    if (choix.mois && !v.aller.startsWith(choix.mois)) continue;
    const plage = choix.envies.includes("plage");
    if (!choix.envies.every(e => g.envies.includes(e)) || (plage && !baignade(g, moisDe(v)))) continue;
    const t = construire(v, g, acces[v.de] || 0, choix);
    if (!minimum || t.base < minimum.base) minimum = t;
    if (t.base > choix.budget) continue;
    const autre = parVille.get(v.vers);
    if (!autre || t.base / t.jours < autre.base / autre.jours) parVille.set(v.vers, t);
  }
  return { voyages: [...parVille.values()].sort((a, b) => a.base / a.jours - b.base / b.jours), minimum };
}

if (typeof module !== "undefined") module.exports = { estWeekend, joursSurPlace, baignade, construire, proposer };
else Promise.all([charger("donnees.json"), charger("guide.json")]).then(([d, guide]) => {
  const f = $("f").elements, vols = lireVols(d), { villes } = d, CLE = "voyages";
  const acces = Object.fromEntries(d.departs.map(c => [c, Math.round(COUT_KM * distance(villes[c], villes[d.depart]))]));
  const ENVIES = { plage: "Plage et baignade", culture: "Culture", nature: "Nature", fete: "Fête", gastronomie: "Bien manger", foot: "Ville de foot" };
  $("envies").append(...Object.entries(ENVIES).map(([value, t]) => el("label", { className: "puce" }, el("input", { type: "checkbox", name: "envie", value }), el("span", {}, t))));
  f.mois.append(...[...new Set(vols.map(v => v.aller.slice(0, 7)))].sort().map(m => new Option(new Date(m + "-15T12:00").toLocaleDateString("fr-FR", { month: "long", year: "numeric" }), m)));
  f.destination.append(...Object.keys(guide).sort((a, b) => (villes[a]?.[0] || a).localeCompare(villes[b]?.[0] || b, "fr")).map(code => new Option(`${villes[code]?.[0] || code} (${code})`, code)));
  const params = new URLSearchParams(location.search), requestedDestination = params.get("destination");
  if (requestedDestination && guide[requestedDestination]) f.destination.value = requestedDestination;
  for (const [key, name] of [["aller", "dateAller"], ["retour", "dateRetour"]]) {
    const value = params.get(key);
    if (value && /^\d{4}-\d{2}-\d{2}$/.test(value)) f[name].value = value;
  }
  const requestedFlight = vols.find(v => v.vers === f.destination.value && v.escales <= 1 && (!f.dateAller.value || v.aller.startsWith(f.dateAller.value)) && (!f.dateRetour.value || v.retour.startsWith(f.dateRetour.value)));
  if (requestedFlight) {
    f.mois.value = requestedFlight.aller.slice(0, 7);
    const estimation = construire(requestedFlight, guide[requestedFlight.vers], acces[requestedFlight.de] || 0, { n: 2, confort: 0, local: "transport", budget: Infinity });
    f.budget.value = Math.max(50, Math.ceil(estimation.base / 2 / 10) * 10);
  }
  for (const o of f.depart.options) o.textContent = o.textContent.replace("Marseille", villes[d.depart][0]);

  let regleVisa = () => null;
  let gardes = []; try { gardes = JSON.parse(localStorage.getItem(CLE)) || []; } catch (e) { console.error(e); }
  function enregistrer() { try { localStorage.setItem(CLE, JSON.stringify(gardes)); } catch (e) { console.error(e); alert("Ce navigateur refuse d'enregistrer le voyage."); } }

  const barres = (postes, budget) => el("div", { className: "barres", ariaHidden: "true" }, ...postes.map(([nom, prix]) => { const i = el("i"); i.style.cssText = `background:${COULEURS[nom] || "#777"};width:${Math.min(100, 100 * prix / budget)}%`; return i; }));
  const pastille = nom => { const i = el("i"); i.style.background = COULEURS[nom] || "#777"; return i; };
  const reste = (budget, total) => el("p", { className: "reste" + (total > budget ? " trop" : "") }, total > budget ? `Dépasse le budget de ${euros(total - budget)}` : `Il te reste ${euros(budget - total)} sur ${euros(budget)}`);
  const liens = (v, n, chambres) => [lienGoogle(v, n), lienHotels(villes[v.vers], v.arrivee, v.retour, n, chambres), lien("Activités", "https://www.getyourguide.fr/s/", { q: villes[v.vers][0] })];
  const dates = v => `${jour(v.aller)}, ${v.aller.slice(11)} → ${jour(v.retour)}, ${v.retour.slice(11)}`;
  const listeLieux = lieux => el("ul", { className: "lieux" }, ...lieux.map(l => el("li", { className: l.inclus ? "" : "non" }, el("span", {}, l.nom + (l.inclus ? "" : " (en option)")), el("b", {}, l.prix ? "≈ " + euros(l.prix) : "gratuit"))));
  function meteo(v) {
    const c = guide[v.vers]?.climat, m = moisDe(v); if (!c) return null;
    return el("p", { className: "note" }, `En général ${c.max[m]}° l'après-midi, pluie ${c.pluie[m]} % des jours${c.mer ? `, mer à ${c.mer[m]}°` : ""}`);
  }

  function carte(t, choix) {
    const { v } = t, { n } = choix;
    return el("li", { className: "voyage" },
      el("div", { className: "haut" }, el("div", {}, el("h3", {}, villes[v.vers][0]), el("p", { className: "note" }, nomPays(villes[v.vers][1]))),
        el("div", {}, el("p", { className: "prix" }, euros(t.total)), el("p", { className: "note" }, n > 1 ? `pour ${n}, soit ${euros(t.total / n)} chacun` : "tout compris, estimé"))),
      el("div", {}, el("p", {}, dates(v)), el("p", { className: "note" }, `Depuis ${villes[v.de][0]} (${v.aeroDe}), ${texteEscales(v.escales).toLowerCase()}, ${d.compagnies[v.compagnie] || v.compagnie}`), meteo(v)),
      ligneVisa(regleVisa(villes[v.vers][1]), v.aller),
      barres(t.postes, choix.budget),
      el("ul", { className: "postes" }, ...t.postes.map(([nom, prix, detail]) => el("li", {}, pastille(nom), el("span", {}, nom, el("small", {}, detail)), el("b", {}, (nom === "Vol" ? "" : "≈ ") + euros(prix))))),
      reste(choix.budget, t.total),
      el("div", {}, el("h4", {}, "À voir, prix par personne"), listeLieux(t.lieux)),
      el("div", { className: "actions" }, el("button", { type: "button", className: "garder", onclick: () => {
        gardes.unshift({ id: Date.now(), nom: villes[v.vers][0], n, budget: choix.budget, v, postes: t.postes.map(([nom, prix]) => [nom, prix]), lieux: t.lieux });
        enregistrer(); afficherGardes(); $("mes").scrollIntoView({ block: "start" });
      } }, "Garder ce voyage"), ...liens(v, n, Math.ceil(n / 2))));
  }

  function carteGardee(g) {
    const resume = el("div"), maj = () => { const total = g.postes.reduce((s, p) => s + p[1], 0); resume.replaceChildren(el("p", { className: "prix" }, euros(total)), barres(g.postes, g.budget), reste(g.budget, total)); };
    const champ = (nom, valeur, onchange) => { const i = el("input", { type: "number", min: 0, value: valeur, oninput: () => { onchange(Math.max(0, +i.value || 0)); enregistrer(); maj(); } }); i.setAttribute("aria-label", `${nom}, €`); return i; };
    maj();
    return el("li", { className: "voyage" }, el("div", { className: "haut" }, el("div", {}, el("h3", {}, g.nom), el("p", { className: "note" }, `${dates(g.v)}, ${pluriel(g.n, "personne")}`))), resume,
      el("ul", { className: "postes" }, el("li", {}, el("i"), el("span", {}, "Budget total"), champ("Budget total", g.budget, x => g.budget = x)),
        ...g.postes.map(p => el("li", {}, pastille(p[0]), el("span", {}, p[0]), champ(p[0], p[1], x => p[1] = x)))),
      el("div", {}, el("h4", {}, "À voir, prix par personne"), listeLieux(g.lieux)),
      el("div", { className: "actions" }, el("button", { type: "button", className: "discret", onclick: () => {
        const nom = prompt("Quelle dépense veux-tu ajouter ? Par exemple : bagages"); if (nom?.trim()) { g.postes.push([nom.trim().slice(0, 40), 0]); enregistrer(); afficherGardes(); }
      } }, "Ajouter une dépense"), el("button", { type: "button", className: "discret", onclick: () => { if (confirm(`Supprimer le voyage à ${g.nom} ?`)) { gardes = gardes.filter(x => x !== g); enregistrer(); afficherGardes(); } } }, "Supprimer"), ...liens(g.v, g.n, Math.ceil(g.n / 2))));
  }
  function afficherGardes() { $("mes").hidden = !gardes.length; $("gardes").replaceChildren(...gardes.map(carteGardee)); }

  function majSelection() {
    const destination = f.destination.value ? villes[f.destination.value]?.[0] || f.destination.value : "";
    const aller = f.dateAller.value, retour = f.dateRetour.value, active = destination || aller || retour;
    $("selection-voyage").hidden = !active;
    $("selection-texte").textContent = active ? `Sélection : ${destination || "toutes destinations"}${aller ? `, ${aller}` : ""}${retour ? ` → ${retour}` : ""}` : "";
  }
  $("effacer-selection").addEventListener("click", () => {
    f.destination.value = ""; f.dateAller.value = ""; f.dateRetour.value = ""; f.mois.value = ""; f.duree.value = "weekend";
    afficher();
  });

  function afficher() {
    const n = Math.min(9, Math.max(1, Math.trunc(f.n.value) || 1)), budget = (+f.budget.value || 0) * (f.mode.value === "personne" ? n : 1);
    const exactDates = f.dateAller.value || f.dateRetour.value;
    const choix = { n, budget, fraisVisa: c => regleVisa(villes[c][1])?.frais?.prix, confort: +f.confort.value, local: f.local.value, mois: exactDates ? "" : f.mois.value, departs: f.depart.value === "un" ? [d.depart] : null,
      destination: f.destination.value || null, aller: f.dateAller.value || null, retour: f.dateRetour.value || null,
      duree: exactDates ? [1, 35] : f.duree.value === "weekend" ? "weekend" : f.duree.value.split("-").map(Number), envies: [...document.querySelectorAll("input[name=envie]:checked")].map(i => i.value) };
    majSelection();
    const { voyages, minimum } = proposer(vols, guide, acces, choix);
    const destinationNom = choix.destination ? villes[choix.destination]?.[0] || choix.destination : "";
    $("titre").textContent = voyages.length ? `${pluriel(voyages.length, "voyage")} possible${voyages.length > 1 ? "s" : ""} avec ${euros(budget)}` : destinationNom ? `Aucun voyage pour ${destinationNom} avec ces critères` : "Aucun voyage dans ce budget";
    $("bilan").textContent = voyages.length ? `Budget de ${euros(budget / n)} par personne. En premier, ceux qui donnent le plus de temps sur place pour leur prix.`
      : minimum ? `Le moins cher avec ces envies : ${villes[minimum.v.vers][0]}, environ ${euros(minimum.base)} pour ${pluriel(n, "personne")}. Il manque ${euros(minimum.base - budget)}.`
      : destinationNom || exactDates ? "Aucun vol relevé avec cette destination ou ces dates. Essaie d’enlever les dates exactes." : choix.envies.includes("plage") ? "Aucune plage assez chaude pour ces dates. Essaie de mai à octobre, ou enlève une envie." : "Aucun vol relevé avec ces critères. Enlève une envie ou change la date.";
    $("propositions").replaceChildren(...voyages.slice(0, 12).map(t => carte(t, choix)));
  }
  $("f").addEventListener("input", afficher); $("f").addEventListener("submit", e => e.preventDefault());
  afficherGardes(); afficher();
  champPasseport(afficher).then(r => { regleVisa = r; afficher(); }).catch(e => { console.error(e); $("passeport").closest("label").hidden = true; });
}).catch(e => { console.error(e); $("titre").textContent = "Les prix ne sont pas disponibles pour le moment"; $("bilan").textContent = "Réessaie dans quelques minutes."; });
