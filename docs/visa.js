// Règles d'entrée selon le passeport. visaPour est testée par test_voyage.js.
const EUROPE = "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IS IT LV LI LT LU MT NL NO PL PT RO SK SI ES SE CH".split(" ");
const OUTRE_MER = "GP MQ GF RE YT BL MF PM PF NC WF".split(" ");

function visaPour(d, passeport, pays, titreSejour) {
  if (!passeport) return null;
  if (passeport === pays || (EUROPE.includes(passeport) && EUROPE.includes(pays)) || (passeport === "FR" && OUTRE_MER.includes(pays))) return { type: "F", identite: true };
  if (titreSejour && d.schengen.includes(pays)) return { type: "F", titre: true, jours: 90 };
  const i = d.pays.indexOf(pays), p = d.passeports[passeport], r = i >= 0 && p ? p[0][i] : "?", type = r.toUpperCase(), f = d.frais[pays + type];
  return { type, doute: r !== type, jours: p?.[1][i] || 0, frais: f && (!f.passeports || f.passeports.includes(passeport)) ? f : null };
}

if (typeof module !== "undefined") module.exports = { visaPour };

const REGLES = { F: "Pas de visa", T: "Autorisation à demander en ligne avant de partir", A: "Visa à l'arrivée", E: "E-visa à demander en ligne avant de partir", R: "Visa à demander avant de partir", N: "Entrée refusée avec ce passeport", "?": "Règle d'entrée inconnue" };
function ligneVisa(r, aller) {
  if (!r) return null;
  const { frais } = r, reste = aller ? Math.floor((new Date(aller.slice(0, 10)) - new Date()) / 864e5) : Infinity;
  const texte = [REGLES[r.type] + (r.identite ? ", une carte d'identité ou un passeport valide suffit" : r.titre ? " avec ton titre de séjour et ton passeport valides" : ""),
    r.jours && r.type !== "N" ? `Séjour jusqu'à ${r.jours} jours` : "",
    frais ? `Prix : ${frais.texte}` : "FN".includes(r.type) ? "" : "Prix et délai à vérifier",
    frais ? `Délai : ${frais.delai}` : ""].filter(Boolean).join(". ") + ". ";
  return el("p", { className: "visa" + (r.type === "F" && !r.doute ? "" : " attention") }, texte,
    frais && reste < frais.jours ? el("b", {}, "Le départ est trop proche pour ce délai. ") : null, r.doute ? "Mes sources ne se confirment pas entre elles : vérifie bien. " : null,
    r.identite ? null : el("a", { href: frais?.lien || "https://www.diplomatie.gouv.fr/fr/conseils-aux-voyageurs/conseils-par-pays-destination/", target: "_blank", rel: "noopener" }, frais ? "Site officiel" : "Vérifier sur France Diplomatie"));
}
// Ajoute les champs au formulaire et renvoie la fonction (pays) => règle. Le choix reste dans ce navigateur.
async function champPasseport(rafraichir) {
  const d = await charger("visas.json"), CLE = "passeport";
  let garde = {}; try { garde = JSON.parse(localStorage.getItem(CLE)) || {}; } catch (e) { console.error(e); }
  const s = $("passeport"), t = $("titreSejour"), noms = Object.keys(d.passeports).map(c => [nomPays(c), c]).sort((a, b) => a[0].localeCompare(b[0], "fr"));
  s.append(...noms.map(([n, c]) => new Option(n, c, c === garde.passeport, c === garde.passeport))); t.defaultChecked = !!garde.titre;
  const maj = () => {
    t.closest("label").hidden = !s.value || EUROPE.includes(s.value);
    for (const o of s.options) if (o.defaultSelected !== o.selected) o.defaultSelected = o.selected; // « Tout effacer » garde le passeport
    try { localStorage.setItem(CLE, JSON.stringify({ passeport: s.value, titre: t.checked })); } catch (e) { console.error(e); }
  };
  s.addEventListener("change", () => { maj(); rafraichir(); }); t.addEventListener("change", () => { t.defaultChecked = t.checked; maj(); rafraichir(); }); maj();
  return pays => visaPour(d, s.value, pays, t.checked && !EUROPE.includes(s.value));
}
