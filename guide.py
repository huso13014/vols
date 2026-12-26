"""Génère docs/guide.json : coûts estimés, lieux à visiter et climat des villes proposées par l'assistant.

À relancer à la main après une modification : python guide.py
Les prix sont des ordres de grandeur en euros, écrits à la main fin 2026 : à corriger dès qu'un écart est constaté.
"""
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean
from urllib.parse import urlencode
from urllib.request import urlopen

ANNEES = (2023, 2025)
# code: (hôtel double/nuit éco, confort, repas/jour éco, confort, transports/jour, aéroport A/R, voiture/jour,
#        envies, point en mer ou None, lieux [(nom, prix par adulte)] du plus au moins incontournable)
VILLES = {
    "OPO": (65, 120, 25, 45, 5, 5, 40, "culture fete gastronomie plage", (41.15, -8.75), [("Quartier de la Ribeira et pont Dom-Luís", 0), ("Librairie Lello", 10), ("Caves de Porto à Gaia, avec dégustation", 20), ("Tour des Clérigos", 10), ("Église São Francisco", 11), ("Plage de Matosinhos", 0)]),
    "BCN": (95, 170, 30, 55, 7, 12, 45, "culture fete gastronomie plage", (41.35, 2.25), [("Sagrada Família", 26), ("Quartier gothique et El Born", 0), ("Parc Güell", 18), ("Plage de la Barceloneta", 0), ("Casa Batlló", 29), ("Bunkers del Carmel", 0)]),
    "LON": (110, 200, 38, 70, 11, 30, 60, "culture fete foot", None, [("British Museum", 0), ("Westminster, Big Ben et la Tamise", 0), ("Tour de Londres", 42), ("Camden Market", 0), ("Tate Modern", 0), ("London Eye", 38)]),
    "LIS": (80, 150, 27, 50, 7, 4, 40, "culture fete gastronomie plage", (38.65, -9.4), [("Alfama et ses belvédères", 0), ("Monastère des Hiéronymites", 18), ("Tour de Belém, vue extérieure", 0), ("Sintra et le palais de Pena, avec le train", 26), ("Château Saint-Georges", 17), ("Plage de Cascais, avec le train", 5)]),
    "VLC": (75, 135, 26, 48, 5, 10, 40, "culture plage gastronomie", (39.45, -0.25), [("Cité des arts et des sciences, extérieur", 0), ("Oceanogràfic", 38), ("Marché central et vieille ville", 0), ("Jardins du Turia", 0), ("Plage de la Malvarrosa", 0), ("Lonja de la Seda", 2)]),
    "PMI": (85, 160, 29, 55, 5, 11, 40, "plage nature fete", (39.45, 2.65), [("Cathédrale de Palma", 10), ("Vieille ville de Palma", 0), ("Cala Major et plages proches", 0), ("Valldemossa en bus", 10), ("Château de Bellver", 4)]),
    "VCE": (100, 190, 32, 60, 12, 20, 45, "culture gastronomie", None, [("Place Saint-Marc et canaux", 0), ("Basilique Saint-Marc", 10), ("Palais des Doges", 30), ("Murano et Burano en vaporetto", 20), ("Pont du Rialto et marché", 0)]),
    "MIL": (95, 170, 32, 58, 8, 22, 45, "culture fete foot gastronomie", None, [("Dôme de Milan et ses terrasses", 22), ("Galerie Victor-Emmanuel II", 0), ("Quartier des Navigli", 0), ("Château des Sforza, cour et parc", 0), ("Stade San Siro, visite", 35)]),
    "ROM": (95, 175, 30, 55, 7, 16, 45, "culture gastronomie foot", None, [("Fontaine de Trevi, Panthéon et places", 5), ("Colisée et Forum romain", 18), ("Musées du Vatican", 25), ("Basilique Saint-Pierre", 0), ("Quartier du Trastevere", 0), ("Villa Borghèse, jardins", 0)]),
    "ALC": (70, 125, 25, 45, 4, 8, 35, "plage fete", (38.33, -0.42), [("Château de Santa Bárbara", 0), ("Plage du Postiguet", 0), ("Vieille ville et quartier Santa Cruz", 0), ("Île de Tabarca en bateau", 22)]),
    "NAP": (75, 140, 26, 48, 5, 10, 40, "culture gastronomie nature", (40.75, 14.2), [("Centre historique et Spaccanapoli", 0), ("Pompéi, avec le train", 26), ("Vésuve, avec la navette", 25), ("Musée archéologique", 20), ("Front de mer et Castel dell'Ovo", 0)]),
    "SVQ": (75, 140, 25, 46, 4, 10, 38, "culture fete gastronomie", None, [("Plaza de España", 0), ("Alcázar royal", 16), ("Cathédrale et Giralda", 13), ("Quartier de Triana", 0), ("Spectacle de flamenco", 25)]),
    "BUD": (60, 115, 25, 45, 6, 12, 35, "culture fete", None, [("Bastion des pêcheurs et quartier du château", 0), ("Bains Széchenyi", 32), ("Parlement, visite", 30), ("Ruin bars", 0), ("Croisière sur le Danube", 15)]),
    "PMO": (65, 120, 25, 45, 4, 13, 38, "culture plage gastronomie", (38.22, 13.35), [("Marchés de Ballarò et de la Vucciria", 0), ("Palais des Normands et chapelle Palatine", 19), ("Cathédrale de Palerme", 0), ("Plage de Mondello", 4), ("Monreale en bus", 14)]),
    "DUB": (120, 210, 38, 65, 8, 16, 50, "fete culture nature", None, [("Temple Bar et centre", 0), ("Guinness Storehouse", 28), ("Trinity College et Livre de Kells", 25), ("Musée national", 0), ("Falaises de Howth, avec le train", 7)]),
    "MLA": (75, 140, 27, 48, 5, 5, 30, "plage culture nature", (35.95, 14.55), [("La Valette et les jardins Barrakka", 0), ("Co-cathédrale Saint-Jean", 15), ("Mdina", 0), ("Gozo en ferry", 12), ("Lagon bleu de Comino en bateau", 20)]),
    "TIA": (45, 85, 18, 32, 2, 8, 30, "culture nature", None, [("Place Skanderbeg", 0), ("Musée Bunk'Art 2", 9), ("Téléphérique du mont Dajti", 15), ("Quartier de Blloku", 0), ("Berat en bus", 12)]),
    "MAD": (90, 165, 29, 52, 6, 10, 40, "culture fete foot gastronomie", None, [("Parc du Retiro", 0), ("Musée du Prado", 15), ("Gran Vía, Plaza Mayor et tapas", 0), ("Palais royal", 14), ("Stade Bernabéu, visite", 35)]),
    "PRG": (70, 130, 25, 45, 5, 6, 35, "culture fete", None, [("Pont Charles et vieille ville", 0), ("Château de Prague", 18), ("Quartier juif", 22), ("Colline de Petřín", 0), ("Croisière sur la Vltava", 16)]),
    "IST": (60, 120, 24, 45, 4, 10, 35, "culture gastronomie foot", None, [("Mosquée bleue", 0), ("Sainte-Sophie, galerie", 25), ("Grand Bazar", 0), ("Croisière sur le Bosphore", 8), ("Citerne basilique", 25)]),
    "AGP": (80, 145, 27, 48, 4, 5, 35, "plage culture fete", (36.68, -4.38), [("Alcazaba", 7), ("Plage de la Malagueta", 0), ("Musée Picasso", 13), ("Centre historique et tapas", 0), ("Caminito del Rey, avec la navette", 25)]),
    "BER": (90, 160, 30, 52, 10, 9, 45, "culture fete", None, [("Porte de Brandebourg", 0), ("East Side Gallery", 0), ("Coupole du Reichstag, sur réservation", 0), ("Île aux Musées, un musée", 14), ("Mémorial de l'Holocauste", 0)]),
    "ATH": (75, 145, 27, 48, 4, 18, 38, "culture plage gastronomie", (37.8, 23.7), [("Acropole", 30), ("Quartier de Plaka", 0), ("Musée de l'Acropole", 20), ("Mont Lycabette", 0), ("Plage de Glyfada en tram", 3)]),
    "RAK": (45, 100, 18, 38, 5, 8, 30, "culture gastronomie nature", None, [("Place Jemaa el-Fna et souks", 0), ("Jardin Majorelle", 16), ("Palais Bahia", 10), ("Médersa Ben Youssef", 5), ("Vallée de l'Ourika, excursion", 20)]),
    "TNG": (45, 90, 17, 32, 5, 12, 28, "culture plage nature", (35.82, -5.8), [("Médina et Kasbah", 0), ("Grottes d'Hercule", 6), ("Cap Spartel", 1), ("Chefchaouen en bus", 12), ("Plage municipale", 0)]),
    "KRK": (55, 105, 22, 40, 4, 8, 32, "culture fete", None, [("Grand-Place et vieille ville", 0), ("Château du Wawel", 15), ("Quartier de Kazimierz", 0), ("Auschwitz-Birkenau, avec le bus", 12), ("Mine de sel de Wieliczka", 34)]),
    "AGA": (50, 100, 18, 35, 4, 12, 28, "plage nature", (30.4, -9.65), [("Plage d'Agadir", 0), ("Kasbah d'Oufella", 4), ("Souk El Had", 0), ("Village de surf de Taghazout", 3), ("Vallée du Paradis, excursion", 20)]),
    "TCI": (75, 140, 26, 46, 6, 14, 32, "plage nature", (28.0, -16.75), [("Plages de Los Cristianos et Las Américas", 0), ("Parc national du Teide", 0), ("Téléphérique du Teide", 42), ("La Laguna", 0), ("Village de Masca", 0)]),
    "IBZ": (110, 210, 34, 65, 5, 8, 50, "plage fete", (38.85, 1.4), [("Dalt Vila", 0), ("Plages de Ses Salines", 0), ("Formentera en ferry", 40), ("Es Vedrà au coucher du soleil", 0)]),
    "NCE": (90, 165, 32, 58, 6, 4, 45, "plage culture", (43.65, 7.27), [("Promenade des Anglais et vieille ville", 0), ("Colline du Château", 0), ("Villefranche-sur-Mer en train", 4), ("Monaco en train", 10), ("Musée Matisse", 10)]),
}


def par_mois(jours, valeurs, calcul):
    mois = defaultdict(list)
    for j, x in zip(jours, valeurs):
        if x is not None:
            mois[int(j[5:7])].append(x)
    return [round(calcul(mois[m])) for m in range(1, 13)] if len(mois) == 12 else None


def lire(url, **params):
    with urlopen(url + "?" + urlencode(params), timeout=60) as r:
        return json.load(r)


def climat(lat, lon, mer):
    """Par mois : température maximale moyenne, % de jours de pluie, température de la mer."""
    j = lire("https://archive-api.open-meteo.com/v1/archive", latitude=lat, longitude=lon, timezone="auto",
             start_date=f"{ANNEES[0]}-01-01", end_date=f"{ANNEES[1]}-12-31",
             daily="temperature_2m_max,precipitation_sum")["daily"]
    c = {"max": par_mois(j["time"], j["temperature_2m_max"], mean),
         "pluie": par_mois(j["time"], j["precipitation_sum"], lambda l: 100 * mean(x >= 1 for x in l))}
    if mer:
        h = lire("https://marine-api.open-meteo.com/v1/marine", latitude=mer[0], longitude=mer[1],
                 start_date=f"{ANNEES[1]}-01-01", end_date=f"{ANNEES[1]}-12-31", hourly="sea_surface_temperature")["hourly"]
        c["mer"] = par_mois(h["time"], h["sea_surface_temperature"], mean)
    return c


def main():
    with urlopen("https://api.travelpayouts.com/data/fr/cities.json", timeout=60) as r:
        lieux = {v["code"]: v["coordinates"] for v in json.load(r)}

    def ville(code):
        he, hc, re, rc, transport, aeroport, voiture, envies, mer, visites = VILLES[code]
        return code, {"hotel": [he, hc], "repas": [re, rc], "transport": transport, "aeroport": aeroport,
                      "voiture": voiture, "envies": envies.split(), "lieux": visites,
                      "climat": climat(lieux[code]["lat"], lieux[code]["lon"], mer)}

    with ThreadPoolExecutor(4) as pool:
        guide = dict(pool.map(ville, VILLES))
    for code, g in guide.items():  # une plage sans température de mer ne pourrait jamais être proposée
        assert ("plage" in g["envies"]) <= bool(g["climat"].get("mer")), code
    Path("docs/guide.json").write_text(json.dumps(guide, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(len(guide), "villes")


if __name__ == "__main__":
    main()
