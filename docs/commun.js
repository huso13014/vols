// Fonctions partagées par les pages du site.
const $ = id => document.getElementById(id);
const simple = s => s.normalize("NFD").replace(/\p{M}/gu, "").trim().toLowerCase();
const euros = n => Math.round(n).toLocaleString("fr-FR") + " €";
const jour = iso => new Date(iso.slice(0, 10) + "T12:00").toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
const temps = m => m ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}` : "durée inconnue";
const pluriel = (n, mot) => `${n.toLocaleString("fr-FR")} ${mot}${n > 1 ? "s" : ""}`;
const texteEscales = n => n ? pluriel(n, "escale") : "Direct";
const nomPays = (d => c => { try { return d.of(c); } catch { return c; } })(new Intl.DisplayNames("fr", { type: "region" }));
function el(tag, props, ...enfants) { const e = Object.assign(document.createElement(tag), props); e.append(...enfants.filter(x => x != null)); return e; }
function distance(a, b) {
  const r = Math.PI / 180;
  return 12742 * Math.asin(Math.sqrt(Math.sin((b[2] - a[2]) * r / 2) ** 2
    + Math.cos(a[2] * r) * Math.cos(b[2] * r) * Math.sin((b[3] - a[3]) * r / 2) ** 2));
}
function lien(texte, base, params, className = "") {
  return el("a", { href: base + "?" + new URLSearchParams(params), target: "_blank", rel: "noopener", className }, texte);
}
function tfs(v, n) { // recherche Google Flights encodée en protobuf, comme lien_google dans vols.py
  const etape = (j, de, vers) => `\x1a\x1a\x12\x0a${j.slice(0, 10)}\x6a\x05\x12\x03${de}\x72\x05\x12\x03${vers}`;
  const trajets = etape(v.aller, v.aeroDe, v.aeroVers) + (v.retour ? etape(v.retour, v.aeroVers, v.aeroDe) : "");
  return btoa(trajets + "\x42" + String.fromCharCode(n) + "\x01".repeat(n) + "\x48\x01\x98\x01\x01")
    .replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}
const lienGoogle = (v, n, className) => lien("Google Flights", "https://www.google.com/travel/flights", { tfs: tfs(v, n), curr: "EUR", hl: "fr" }, className);
function lienHotels(ville, arrivee, depart, n, chambres, nflt) {
  return lien("Hôtels", "https://www.booking.com/searchresults.fr.html", { ss: `${ville[0]}, ${nomPays(ville[1])}`, checkin: arrivee, checkout: depart.slice(0, 10),
    group_adults: n, no_rooms: chambres, order: "price", ...(nflt && { nflt }) });
}
async function charger(fichier) { const r = await fetch(fichier, { cache: "no-cache" }); if (!r.ok) throw new Error(`${fichier} : ${r.status}`); return r.json(); }
function lireVols(d, type = "ar") {
  return d.vols.map(l => { const v = Object.fromEntries(d.champs.map((c, i) => [c, l[i]])); v.type = v.type || type; v.escales = Math.max(v.escalesAller, v.escalesRetour || 0); return v; });
}
// Recherche complète ailleurs, pour les trajets sans prix relevé. retour vide : aller simple
function liensRecherche(aeroDe, aeroVers, aller, retour, n) {
  const court = iso => iso.slice(2, 10).replaceAll("-", "");
  return [lienGoogle({ aller, retour, aeroDe, aeroVers }, n, "principal"),
    lien("Skyscanner", `https://www.skyscanner.fr/transport/vols/${aeroDe.toLowerCase()}/${aeroVers.toLowerCase()}/${court(aller)}/${retour ? court(retour) + "/" : ""}`, { adultsv2: n })];
}
// Adresse de la fonction Netlify, par exemple https://mon-site.netlify.app/.netlify/functions/recherche-vols. Vide : recherche en direct masquée
const SERVICE_LIVE = "https://vols-ga7w.netlify.app/.netlify/functions/recherche-vols";
// Autres noms courants des villes de la source
const ALIAS = { DPS: ["bali"], PMI: ["majorque"], MAH: ["minorque"], TCI: ["tenerife"], HER: ["crete"], HNL: ["hawai"], COV: ["adana"] };
