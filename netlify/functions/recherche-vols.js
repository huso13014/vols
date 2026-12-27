const LIMITE_VOLS = 30;
const SITE = "https://huso13014.github.io"; // seul site autorisé à appeler cette fonction depuis un navigateur

const reponse = (statusCode, corps) => ({
  statusCode,
  // Une même recherche est gardée 6 h par Netlify : le plan gratuit de SerpApi est limité à 250 recherches par mois
  headers: { "Content-Type": "application/json", "Access-Control-Allow-Origin": SITE, "Cache-Control": "no-store",
    ...(statusCode === 200 && { "Netlify-CDN-Cache-Control": "public, max-age=21600", "Netlify-Vary": "query" }) },
  body: JSON.stringify(corps),
});

const dateValide = valeur => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(valeur || "")) return false;
  const date = new Date(`${valeur}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === valeur;
};

const entier = (valeur, defaut, minimum, maximum) => {
  const nombre = Number(valeur ?? defaut);
  return Number.isInteger(nombre) && nombre >= minimum && nombre <= maximum ? nombre : defaut;
};

function construireParams(query = {}) {
  const type = query.type === "ar" ? "ar" : query.type === "as" ? "as" : null;
  const de = String(query.de || "").toUpperCase(), vers = String(query.vers || "").toUpperCase();
  if (!type || !CODES.test(de) || !CODES.test(vers) || de === vers)
    throw new Error("Choisis un départ et une destination valides.");
  if (query.libre) return { // meilleures dates des 6 prochains mois ; sejour : 1 week-end, 2 une semaine, 3 deux semaines
    engine: "google_travel_explore", departure_id: de, arrival_id: vers, currency: "EUR", hl: "fr", gl: "fr", type: "1",
    travel_duration: String(entier(query.sejour, 2, 1, 3)), ...(query.mode && { travel_mode: "1" }), adults: String(entier(query.voyageurs, 1, 1, 9)),
  };
  if (!dateValide(query.aller)) throw new Error("Choisis une date de départ valide.");

  const params = {
    engine: "google_flights", departure_id: de, arrival_id: vers,
    outbound_date: query.aller, currency: "EUR", hl: "fr", gl: "fr",
    type: type === "ar" ? "1" : "2", adults: String(entier(query.voyageurs, 1, 1, 9)), sort_by: "2", show_hidden: "true",
  };
  if (type === "ar") {
    if (!dateValide(query.retour) || query.retour < query.aller)
      throw new Error("Choisis une date de retour valide, après le départ.");
    params.return_date = query.retour;
  }
  const escales = String(query.escales ?? "9");
  const correspondances = { "9": "0", "0": "1", "1": "2", "2": "3" };
  if (!(escales in correspondances)) throw new Error("Filtre d'escales invalide.");
  params.stops = correspondances[escales];
  return params;
}

const CODES = /^[A-Z0-9]{3}(,[A-Z0-9]{3}){0,6}$/; // Google veut des aéroports (KIX,ITM), pas un code de ville (OSA)
const dateHeure = valeur => typeof valeur === "string" ? valeur.replace(" ", "T").slice(0, 16) : "";

function normaliserVol(item, index, lien) {
  const trajets = (Array.isArray(item?.flights) ? item.flights : []).map(leg => ({
    de: leg?.departure_airport?.id || "", vers: leg?.arrival_airport?.id || "",
    nomDe: leg?.departure_airport?.name || leg?.departure_airport?.id || "",
    nomVers: leg?.arrival_airport?.name || leg?.arrival_airport?.id || "",
    aller: dateHeure(leg?.departure_airport?.time), arrivee: dateHeure(leg?.arrival_airport?.time),
    duree: Number(leg?.duration) || 0, compagnie: leg?.airline || "", numero: leg?.flight_number || "",
  })).filter(t => t.de && t.vers && t.aller);
  const prix = Number(item?.price);
  if (!trajets.length || !Number.isFinite(prix)) return null;
  const escales = Array.isArray(item?.layovers) ? item.layovers.length : Math.max(0, trajets.length - (item?.type === "One way" ? 1 : 2));
  return { id: index, prix, type: item?.type || "", trajets, escales, lien };
}

function normaliserResultat(data) {
  const lien = data?.search_metadata?.google_flights_url || "";
  const bruts = [...(Array.isArray(data?.best_flights) ? data.best_flights : []),
    ...(Array.isArray(data?.other_flights) ? data.other_flights : [])];
  const vus = new Set();
  const vols = [];
  for (const [index, item] of bruts.entries()) {
    const vol = normaliserVol(item, index, lien);
    if (!vol) continue;
    const cle = JSON.stringify([vol.prix, vol.trajets.map(t => [t.de, t.vers, t.aller, t.arrivee])]);
    if (!vus.has(cle)) { vus.add(cle); vols.push(vol); }
    if (vols.length >= LIMITE_VOLS) break;
  }
  return { source: "Google Flights via SerpApi", lien_recherche: lien, vols };
}

const masquer = (texte, cle) => String(texte).split(cle).join("[clé masquée]");

async function handler(event = {}) {
  if (event.httpMethod && event.httpMethod !== "GET") return reponse(405, { error: "Méthode non autorisée." });
  const cle = process.env.SERPAPI_API_KEY;
  if (!cle) return reponse(503, { error: "La recherche en direct n'est pas configurée pour le moment." });
  let params;
  try { params = construireParams(event.queryStringParameters || {}); }
  catch (e) { return reponse(400, { error: e.message }); }

  const controller = new AbortController(), minute = setTimeout(() => controller.abort(), 20000);
  try {
    const url = "https://serpapi.com/search.json?" + new URLSearchParams({ ...params, api_key: cle });
    const reponseAPI = await fetch(url, { signal: controller.signal });
    if (reponseAPI.status === 429) return reponse(429, { error: "Les recherches gratuites du mois sont épuisées." });
    if (!reponseAPI.ok) {
      const detail = await reponseAPI.text();
      console.error("SerpApi HTTP", reponseAPI.status, masquer(detail, cle).slice(0, 300));
      return reponse(502, { error: "Le service de vols en direct a renvoyé une erreur.", detail: masquer(detail, cle).slice(0, 300) });
    }
    const data = await reponseAPI.json();
    if (/any results/i.test(data?.error)) return reponse(200, { ...normaliserResultat(data), vols: [] }); // aucun vol n'est pas une panne
    if (data?.error) {
      console.error("SerpApi", masquer(String(data.error), cle).slice(0, 300));
      return reponse(502, { error: "Le service de vols en direct a refusé la recherche.", detail: masquer(data.error, cle).slice(0, 300) });
    }
    if (params.engine === "google_travel_explore") {
      const { search_metadata, search_parameters, ...resultat } = data;
      return reponse(200, resultat);
    }
    return reponse(200, normaliserResultat(data));
  } catch (e) {
    console.error("Recherche live", masquer(e?.message || e, cle).slice(0, 300));
    return reponse(502, { error: "Le service de vols en direct est indisponible. Réessaie dans quelques instants." });
  } finally { clearTimeout(minute); }
}

module.exports = { handler, construireParams, normaliserResultat };
