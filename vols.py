"""Repère les vols anormalement peu chers, alerte sur Telegram et alimente la page docs/index.html."""
import json
import os
import sys
from collections import Counter
from datetime import date, timedelta
from math import asin, cos, radians, sin, sqrt
from pathlib import Path
from statistics import median
from time import sleep
from unicodedata import combining, normalize
from urllib.parse import urlencode
from urllib.request import Request, urlopen

REGLAGES = Path("reglages.json")
R = json.loads(REGLAGES.read_text("utf-8"))  # modifiable depuis Telegram, voir AIDE
LIMITES = {"rayon": (0, 600), "baisse": (10, 90), "voyageurs": (1, 16), "mois": (1, 12)}
AIDE = """Commandes :
/reglages : voir les réglages
/departs Marseille, Paris : villes de départ (5 max)
/rayon 400 : km autour des villes de départ
/baisse 40 : baisse minimum en % pour une alerte
/voyageurs 2 : pour les liens hôtel
/mois 6 : nombre de mois surveillés"""

JOURS_MIN = 7  # jours d'historique nécessaires avant de juger un prix
# (nuits min, nuits max) ; les mêmes tranches sont dans le menu de docs/index.html
DUREES = [(1, 3), (4, 6), (7, 10), (11, 20), (21, 35)]
HISTORIQUE = Path("historique.json")
DONNEES = Path("docs/donnees.json")


def get_json(url, headers={}):
    with urlopen(Request(url, headers=headers), timeout=60) as r:
        return json.load(r)


def charger_villes():
    """{code: [nom, pays, latitude, longitude]} pour les villes qui ont un aéroport."""
    return {v["code"]: [v["name"] or v["name_translations"].get("en") or v["code"], v["country_code"],
                        v["coordinates"]["lat"], v["coordinates"]["lon"]]
            for v in get_json("https://api.travelpayouts.com/data/fr/cities.json")
            if v["has_flightable_airport"] and v["coordinates"]}


def distance_km(a, b):
    lat1, lon1, lat2, lon2 = map(radians, [*a[2:], *b[2:]])
    return 12742 * asin(sqrt(sin((lat2 - lat1) / 2) ** 2
                             + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2))


def departs_proches(villes):
    return sorted(c for c, v in villes.items()
                  if any(distance_km(v, villes[d]) <= R["rayon"] for d in R["departs"]))


def premiers_du_mois(jour):
    return [date(jour.year + (jour.month - 1 + i) // 12, (jour.month - 1 + i) % 12 + 1, 1).isoformat()
            for i in range(R["mois"])]


def chercher_vols(depart, mois, token):
    """Lit toutes les pages : triés par prix, les vols lointains arrivent après les courts."""
    vols = []
    for page in range(1, 11):  # shortcut: 10 000 billets par ville et par mois, à relever si c'est atteint
        lot = chercher_page(depart, mois, page, token)
        vols += lot
        if len(lot) < 1000:
            break
    return vols


def chercher_page(depart, mois, page, token):
    sleep(0.25)  # reste sous la limite de requêtes par minute de l'API
    params = {"origin": depart, "currency": "eur", "period_type": "month", "beginning_of_period": mois,
              "one_way": "false", "sorting": "price", "limit": 1000, "page": page}
    rep = get_json("https://api.travelpayouts.com/v2/prices/latest?" + urlencode(params),
                   {"X-Access-Token": token})
    if not rep.get("success"):
        raise RuntimeError(f"Réponse inattendue de l'API pour {depart} : {rep}")
    return rep["data"]


def moins_chers(vols, villes, jour):
    """Le vol le moins cher par trajet et par tranche de durée."""
    meilleurs = {}
    for v in vols:
        if (not v["return_date"] or v["depart_date"] < jour.isoformat()
                or v["origin"] not in villes or v["destination"] not in villes):
            continue
        nuits = (date.fromisoformat(v["return_date"]) - date.fromisoformat(v["depart_date"])).days
        tranche = next((mini for mini, maxi in DUREES if mini <= nuits <= maxi), None)
        if tranche is None:
            continue
        cle = f'{v["origin"]}-{v["destination"]}-{tranche}'
        if cle not in meilleurs or v["value"] < meilleurs[cle]["prix"]:
            meilleurs[cle] = {"cle": cle, "de": v["origin"], "vers": v["destination"],
                              "aller": v["depart_date"], "retour": v["return_date"], "nuits": nuits,
                              "escales": v["number_of_changes"], "prix": v["value"]}
    return meilleurs


def analyser(vols, prix, jour):
    """Ajoute les prix du jour à l'historique et renvoie les bons plans, plus forte baisse d'abord."""
    # shortcut: 30 jours d'historique sans tenir compte de la saison, à revoir si trop de fausses promos
    limite = (jour - timedelta(days=30)).isoformat()
    aujourdhui = jour.isoformat()
    for cle in list(prix):
        prix[cle] = {j: p for j, p in prix[cle].items() if j >= limite}
        if not prix[cle]:
            del prix[cle]
    plans = []
    for cle, v in vols.items():
        releves = prix.setdefault(cle, {})
        avant = [p for j, p in releves.items() if j != aujourdhui]
        if len(avant) >= JOURS_MIN:
            habituel = median(avant)
            if v["prix"] <= habituel * (1 - R["baisse"] / 100):
                v["habituel"] = habituel
                plans.append(v)
        releves[aujourdhui] = min(v["prix"], releves.get(aujourdhui, v["prix"]))
    return sorted(plans, key=lambda p: p["prix"] / p["habituel"])


def a_envoyer(plans, alertes, jour):
    """Pas deux fois le même trajet en 7 jours, sauf si le prix a encore baissé."""
    limite = (jour - timedelta(days=7)).isoformat()
    nouveaux = []
    for p in plans:
        derniere = alertes.get(p["cle"])
        if not derniere or derniere["jour"] < limite or p["prix"] < derniere["prix"]:
            nouveaux.append(p)
    return nouveaux[:8]  # limite de taille d'un message Telegram ; le reste part au passage suivant


def lien_vol(v):
    q = f'Flights from {v["de"]} to {v["vers"]} on {v["aller"]} through {v["retour"]}'
    return "https://www.google.com/travel/flights?" + urlencode({"q": q, "curr": "EUR", "hl": "fr"})


def lien_hotel(v, villes):
    nom, pays = villes[v["vers"]][:2]
    return "https://www.booking.com/searchresults.fr.html?" + urlencode({
        "ss": f"{nom}, {pays}", "checkin": v["aller"], "checkout": v["retour"],
        "group_adults": R["voyageurs"], "no_rooms": 1, "order": "price"})


def date_fr(iso):
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def envoyer_telegram(plans, villes):
    blocs = []
    for p in plans:
        escales = "direct" if p["escales"] == 0 else f'{p["escales"]} escale(s)'
        blocs.append(f'✈️ {villes[p["de"]][0]} → {villes[p["vers"]][0]}, {p["nuits"]} nuit(s)\n'
                     f'{p["prix"]:.0f} € A/R au lieu de {p["habituel"]:.0f} € (-{1 - p["prix"] / p["habituel"]:.0%})\n'
                     f'{date_fr(p["aller"])} au {date_fr(p["retour"])}, {escales}\n'
                     f'Vol : {lien_vol(p)}\nHôtel : {lien_hotel(p, villes)}')
    ecrire("\n\n".join(blocs))


def telegram(methode, **params):
    with urlopen(Request(f'https://api.telegram.org/bot{os.environ["TELEGRAM_TOKEN"]}/{methode}',
                         json.dumps(params).encode(), {"Content-Type": "application/json"}), timeout=60) as r:
        return json.load(r)["result"]


def ecrire(texte):
    telegram("sendMessage", chat_id=os.environ["TELEGRAM_CHAT_ID"], text=texte,
             link_preview_options={"is_disabled": True})


def simple(texte):
    return "".join(c for c in normalize("NFD", texte) if not combining(c)).strip().lower()


def trouver_ville(saisie, villes):
    """Code d'une ville à partir de son nom ou de son code ; ValueError si inconnue ou ambiguë."""
    codes = [c for c, v in villes.items() if simple(v[0]) == simple(saisie)]
    if len(codes) > 1:
        choix = ", ".join(f"{c} ({villes[c][1]})" for c in codes)
        raise ValueError(f"Plusieurs villes s'appellent {saisie}. Utilise le code : {choix}")
    if codes:
        return codes[0]
    if saisie.strip().upper() in villes:
        return saisie.strip().upper()
    raise ValueError(f"Ville inconnue ou sans aéroport : {saisie}")


def appliquer(texte, reglages, villes):
    """Applique une commande à reglages et renvoie la réponse à envoyer."""
    commande, _, valeur = texte.partition(" ")
    nom = commande[1:].split("@")[0].lower()  # en groupe, Telegram peut envoyer /rayon@NomDuBot
    try:
        if nom == "departs":
            codes = list(dict.fromkeys(trouver_ville(v, villes) for v in valeur.split(",") if v.strip()))
            if not 1 <= len(codes) <= 5:
                raise ValueError("Indique de 1 à 5 villes, séparées par des virgules.")
            reglages["departs"] = codes
        elif nom in LIMITES:
            mini, maxi = LIMITES[nom]
            if not valeur.strip().isdecimal() or not mini <= int(valeur) <= maxi:
                raise ValueError(f"Indique un nombre entre {mini} et {maxi}, par exemple /{nom} {R[nom]}")
            reglages[nom] = int(valeur)
        elif nom != "reglages":
            return AIDE
    except ValueError as e:
        return str(e)
    departs = ", ".join(villes[c][0] for c in reglages["departs"])
    return (f'Départs : {departs}\nRayon : {reglages["rayon"]} km\nBaisse minimum : {reglages["baisse"]} %\n'
            f'Voyageurs : {reglages["voyageurs"]}\nMois surveillés : {reglages["mois"]}')


def lire_commandes():
    """Traite les messages du groupe ; renvoie True si un réglage a changé."""
    recus = telegram("getUpdates", allowed_updates=["message"])
    if not recus:
        return False
    # seul le groupe configuré peut commander le bot
    textes = [m["text"] for u in recus if (m := u.get("message")) and m.get("text", "").startswith("/")
              and str(m["chat"]["id"]) == os.environ["TELEGRAM_CHAT_ID"]]
    avant = json.dumps(R)
    villes = charger_villes() if textes else {}
    reponses = [appliquer(t, R, villes) for t in textes]
    change = json.dumps(R) != avant
    if change:
        REGLAGES.write_text(json.dumps(R, indent=2) + "\n", "utf-8")
        reponses.append("C'est enregistré. Je relance une recherche, la page sera à jour dans quelques minutes.")
    telegram("getUpdates", offset=recus[-1]["update_id"] + 1, limit=1)  # marque les messages comme lus
    if reponses:
        ecrire("\n\n".join(dict.fromkeys(reponses))[:4096])
    return change


def main():
    jour = date.today()
    etat = (json.loads(HISTORIQUE.read_text("utf-8")) if HISTORIQUE.exists()
            else {"prix": {}, "alertes": {}})
    villes = charger_villes()
    departs = departs_proches(villes)
    bruts = [v for d in departs for m in premiers_du_mois(jour)
             for v in chercher_vols(d, m, os.environ["TRAVELPAYOUTS_TOKEN"])]
    vols = moins_chers(bruts, villes, jour)
    print(f"{len(bruts)} prix reçus, {len(vols)} gardés")
    print("Par durée (nuits min) :", dict(Counter(c.split("-")[2] for c in vols)))

    plans = analyser(vols, etat["prix"], jour)
    DONNEES.write_text(json.dumps({"jour": jour.isoformat(), "voyageurs": R["voyageurs"], "rayon": R["rayon"], "depart": R["departs"][0],
                                   "departs": departs, "villes": villes, "vols": list(vols.values())},
                                  ensure_ascii=False, separators=(",", ":")), "utf-8")

    nouveaux = a_envoyer(plans, etat["alertes"], jour)
    try:
        if nouveaux:
            envoyer_telegram(nouveaux, villes)
            for p in nouveaux:
                etat["alertes"][p["cle"]] = {"jour": jour.isoformat(), "prix": p["prix"]}
    finally:  # l'historique est gardé même si Telegram échoue ; l'alerte sera retentée
        HISTORIQUE.write_text(json.dumps(etat, indent=0), "utf-8")
    print(f"{len(nouveaux)} alertes envoyées")


if __name__ == "__main__":
    if sys.argv[1:] != ["commandes"] or lire_commandes():
        main()
