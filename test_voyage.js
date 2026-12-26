// node test_voyage.js
const assert = require("node:assert"), { estWeekend, joursSurPlace, baignade, construire, proposer } = require("./docs/voyage.js");
const vol = (autres = {}) => ({ de: "MRS", vers: "OPO", aller: "2027-03-05T08:00", arrivee: "2027-03-05", retour: "2027-03-07T18:00", nuits: 2, escales: 0, prix: 40, ...autres }); // vendredi à dimanche
const guide = { OPO: { hotel: [60, 120], repas: [20, 40], transport: 5, aeroport: 5, voiture: 40, envies: ["culture", "plage"], lieux: [["A", 0], ["B", 30], ["C", 500]], climat: { max: Array(12).fill(25), pluie: Array(12).fill(10), mer: [...Array(6).fill(15), ...Array(6).fill(22)] } } };
const choix = { n: 2, budget: 450, confort: 0, local: "transport", duree: "weekend", envies: [], mois: "", departs: null };

assert(estWeekend(vol())); assert(!estWeekend(vol({ aller: "2027-03-02T08:00", retour: "2027-03-04T18:00" })));
assert.equal(joursSurPlace(vol()), 3); assert.equal(joursSurPlace(vol({ aller: "2027-03-05T21:00", retour: "2027-03-07T09:00" })), 2);
assert(!baignade(guide.OPO, 2)); assert(baignade(guide.OPO, 7));

// 2 × 40 vol + 2 nuits à 60 + (5 × 3 jours + 5) × 2 + 20 × 3 × 2 = 360, puis 30 × 2 de visites
const t = construire(vol(), guide.OPO, 0, choix);
assert.equal(t.base, 360); assert.equal(t.total, 420);
assert.deepEqual(t.lieux.map(l => l.inclus), [true, true, false]);
assert.equal(t.postes.reduce((s, p) => s + p[1], 0), t.total);
assert.equal(construire(vol(), guide.OPO, 50, choix).base, 460); // trajet jusqu'à un autre aéroport
assert.equal(construire(vol(), guide.OPO, 0, { ...choix, n: 3 }).postes.find(p => p[0] === "Hôtel")[1], 240); // 2 chambres

assert.equal(proposer([vol()], guide, {}, choix).voyages.length, 1);
const cher = proposer([vol()], guide, {}, { ...choix, budget: 300 });
assert.equal(cher.voyages.length, 0); assert.equal(cher.minimum.base, 360);
assert.equal(proposer([vol()], guide, {}, { ...choix, envies: ["plage"] }).voyages.length, 0); // mer trop froide en mars
assert.equal(proposer([vol({ vers: "XXX" })], guide, {}, choix).minimum, null);
for (const [code, g] of Object.entries(JSON.parse(require("node:fs").readFileSync("docs/guide.json", "utf8")))) assert(g.lieux.length && g.hotel[0] < g.hotel[1] && g.climat.max.length === 12, code);
assert.equal(construire(vol(), guide.OPO, 0, { ...choix, fraisVisa: () => 20 }).base, 400);

const { visaPour } = require("./docs/visa.js"), visas = JSON.parse(require("node:fs").readFileSync("docs/visas.json", "utf8")), type = (...a) => visaPour(visas, ...a)?.type;
assert.equal(type("", "GB"), undefined);
for (const [passeport, pays, titre, attendu] of [["FR", "ES", false, "F"], ["FR", "DK", false, "F"], ["FR", "RE", false, "F"], ["FR", "GB", false, "T"], ["FR", "US", false, "T"], ["FR", "CA", false, "T"],
  ["FR", "MA", false, "F"], ["FR", "DZ", false, "R"], ["DZ", "ES", false, "R"], ["DZ", "ES", true, "F"], ["DZ", "GB", true, "R"], ["DZ", "IE", true, "R"], ["FR", "NY", false, "?"]]) assert.equal(type(passeport, pays, titre), attendu, passeport + pays);
assert.equal(visaPour(visas, "FR", "GB").frais.prix, 23); assert.equal(visaPour(visas, "TR", "DZ").frais, null); // tarif connu seulement pour un passeport français

const guideDeux = { ...guide, BCN: guide.OPO }, volsDeux = [vol(), vol({ vers: "BCN", prix: 50 })];
assert.equal(proposer(volsDeux, guideDeux, {}, { ...choix, destination: "BCN" }).voyages[0].v.vers, "BCN");
assert.equal(proposer(volsDeux, guideDeux, {}, { ...choix, aller: "2027-03-06" }).voyages.length, 0);
assert.equal(proposer(volsDeux, guideDeux, {}, { ...choix, aller: "2027-03-05", retour: "2027-03-07", duree: [1, 35] }).voyages.length, 2);
console.log("OK");
