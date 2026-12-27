const assert = require("node:assert");
const { handler, construireParams, normaliserResultat } = require("./netlify/functions/recherche-vols.js");

const paramsAR = construireParams({ de: "mrs", vers: "osa", aller: "2027-02-10", retour: "2027-02-17", type: "ar", voyageurs: "2", escales: "1" });
assert.equal(paramsAR.departure_id, "MRS");
assert.equal(paramsAR.arrival_id, "OSA");
assert.equal(paramsAR.type, "1");
assert.equal(construireParams({ de: "MRS", vers: "KIX,ITM", aller: "2027-02-10", type: "as" }).arrival_id, "KIX,ITM");
assert.throws(() => construireParams({ de: "MRS", vers: "KIX,", aller: "2027-02-10", type: "as" }));
assert.equal(paramsAR.return_date, "2027-02-17");
assert.equal(paramsAR.adults, "2");
assert.equal(paramsAR.stops, "2");
assert.equal(paramsAR.sort_by, "2");

const libre = construireParams({ de: "MRS", vers: "GZT", type: "ar", libre: "1", sejour: "3" });
assert.equal(libre.engine, "google_travel_explore");
assert.equal(libre.travel_duration, "3");

const paramsAS = construireParams({ de: "MRS", vers: "GZT", aller: "2027-02-10", type: "as", escales: "0" });
assert.equal(paramsAS.type, "2");
assert.equal(paramsAS.stops, "1");
assert.equal("return_date" in paramsAS, false);
assert.throws(() => construireParams({ de: "MRS", vers: "GZT", aller: "2027-02-30", type: "as" }));
assert.throws(() => construireParams({ de: "MRS", vers: "GZT", aller: "2027-02-10", type: "ar" }));

const volBrut = {
  price: 520, type: "One way", layovers: [{ id: "LHR" }],
  flights: [
    { departure_airport: { id: "MRS", name: "Marseille", time: "2027-02-10 08:00" }, arrival_airport: { id: "IST", name: "Istanbul", time: "2027-02-10 11:00" }, duration: 180, airline: "Turkish Airlines", flight_number: "TK 1" },
    { departure_airport: { id: "IST", name: "Istanbul", time: "2027-02-10 13:00" }, arrival_airport: { id: "OSA", name: "Osaka", time: "2027-02-11 08:00" }, duration: 600, airline: "Turkish Airlines", flight_number: "TK 2" },
  ],
};
const donnees = { search_metadata: { google_flights_url: "https://www.google.com/travel/flights?test=1" }, best_flights: [volBrut], other_flights: [] };
const normalise = normaliserResultat(donnees);
assert.equal(normalise.vols.length, 1);
assert.equal(normalise.vols[0].prix, 520);
assert.equal(normalise.vols[0].escales, 1);
assert.equal(normalise.vols[0].trajets[0].aller, "2027-02-10T08:00");
assert.equal(normalise.vols[0].lien, donnees.search_metadata.google_flights_url);

(async () => {
  const cleAvant = process.env.SERPAPI_API_KEY, fetchAvant = global.fetch, erreurAvant = console.error;
  try {
    delete process.env.SERPAPI_API_KEY;
    const sansCle = await handler({ httpMethod: "GET", queryStringParameters: {} });
    assert.equal(sansCle.statusCode, 503);

    process.env.SERPAPI_API_KEY = "cle-test";
    let urlAppele = "";
    global.fetch = async url => { urlAppele = url; return { ok: true, json: async () => donnees }; };
    console.error = () => {};
    const succes = await handler({ httpMethod: "GET", queryStringParameters: { de: "MRS", vers: "OSA", aller: "2027-02-10", type: "as" } });
    assert.equal(succes.statusCode, 200);
    assert.equal(JSON.parse(succes.body).vols.length, 1);
    assert.equal(new URL(urlAppele).searchParams.get("api_key"), "cle-test");

    global.fetch = async () => ({ ok: true, json: async () => ({ error: "Google Flights hasn't returned any results for this query." }) });
    const vide = await handler({ httpMethod: "GET", queryStringParameters: { de: "MRS", vers: "GZT", aller: "2027-02-10", type: "as" } });
    assert.equal(vide.statusCode, 200); assert.deepEqual(JSON.parse(vide.body).vols, []);

    global.fetch = async () => ({ ok: false, status: 401, text: async () => "cle-test" });
    const refuse = await handler({ httpMethod: "GET", queryStringParameters: { de: "MRS", vers: "OSA", aller: "2027-02-10", type: "as" } });
    assert.equal(refuse.statusCode, 502);
    assert.equal(refuse.body.includes("cle-test"), false);
    console.log("OK");
  } finally {
    if (cleAvant === undefined) delete process.env.SERPAPI_API_KEY; else process.env.SERPAPI_API_KEY = cleAvant;
    global.fetch = fetchAvant; console.error = erreurAvant;
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
