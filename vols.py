"""Repère les vols anormalement peu chers, alerte sur Telegram et alimente la page docs/index.html."""
import json
import os
import sys
from base64 import urlsafe_b64encode
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from html import escape
from re import findall, sub
from math import asin, cos, isfinite, radians, sin, sqrt
from pathlib import Path
from statistics import median
from threading import Lock
from time import monotonic, sleep
from unicodedata import combining, normalize
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from storage import write_json_atomic, write_text_atomic

REGLAGES = Path("reglages.json")
R = json.loads(REGLAGES.read_text("utf-8"))  # modifiable depuis Telegram, voir AIDE
LIMITES = {"rayon": (0, 600), "mois": (1, 12), "voyageurs": (1, 9), "baisse": (10, 90), "alertes": (0, 10),
           "escales": (0, 3), "prixmax": (20, 5000), "nuitsmin": (1, 35), "nuitsmax": (1, 35), "weekend": (0, 1000)}


def validate_reglages(reglages, villes=None):
    """Vérifie les types, les bornes et la cohérence des réglages avant toute écriture."""
    if not isinstance(reglages, dict):
        raise ValueError("Les réglages doivent être un objet JSON")
    erreurs = []
    for nom, (mini, maxi) in LIMITES.items():
        valeur = reglages.get(nom)
        if isinstance(valeur, bool) or not isinstance(valeur, int) or not mini <= valeur <= maxi:
            erreurs.append(f"{nom} doit être un entier entre {mini} et {maxi}")
    deps = reglages.get("departs")
    deps_valides = isinstance(deps, list) and all(isinstance(c, str) and c for c in deps)
    if not deps_valides or not 1 <= len(deps) <= 5 or len(set(deps)) != len(deps):
        erreurs.append("departs doit contenir de 1 à 5 codes distincts")
    elif villes is not None:
        inconnus = [c for c in deps if c not in villes]
        if inconnus:
            erreurs.append("codes de départ inconnus : " + ", ".join(inconnus))
    suivis = reglages.get("suivis")
    if not isinstance(suivis, dict) or len(suivis) > 10 or any(d is not None and len(d) != 2 for d in suivis.values()):
        erreurs.append("suivis doit contenir 10 destinations au maximum")
    if all(isinstance(reglages.get(n), int) and not isinstance(reglages.get(n), bool) for n in ("nuitsmin", "nuitsmax")) \
            and reglages["nuitsmin"] > reglages["nuitsmax"]:
        erreurs.append("nuitsmin ne peut pas être supérieur à nuitsmax")
    if erreurs:
        raise ValueError("Réglages invalides : " + " ; ".join(erreurs))
    return reglages


AIDE = """Suivre une destination :
/suivre Tokyo, Osaka : prix du moment, dates libres
/suivre Tokyo 10/04/2027 24/04/2027 : à tes dates
/arreter Tokyo : arrêter le suivi

Recherche :
/departs Marseille, Paris : villes de départ (5 max)
/rayon 400 : km autour des villes de départ
/mois 6 : nombre de mois surveillés

Alertes :
/baisse 40 : baisse minimum en %
/escales 1 : nombre d'escales maximum (0 = direct)
/prixmax 800 : prix maximum du vol en €
/nuitsmin 3 : séjour minimum
/nuitsmax 14 : séjour maximum
/alertes 3 : nombre maximum par jour (0 = pause)
/weekend 100 : week-ends sous ce prix, trajet jusqu'à l'aéroport compris (0 = non)

/voyageurs 2 : pour les liens
/reglages : voir les réglages"""

JOURS_MIN = 7  # jours d'historique nécessaires pour connaître le prix habituel d'un trajet
VOLS_MIN = 8  # sinon, nombre de prix nécessaires vers une destination pour calculer sa médiane
COUT_KM = 0.25  # € par km à vol d'oiseau, aller-retour estimé jusqu'à un aéroport éloigné
DUREES = [(1, 3), (4, 6), (7, 10), (11, 20), (21, 35)]  # nuits ; un prix n'est comparé qu'à sa tranche
CONTROLES_JOUR = 4  # vérifications d'alertes par jour ; avec les suivis, 217 recherches par mois sur les 250 gratuites
SUIVIS_JOUR = 3  # destinations suivies contrôlées par jour, à tour de rôle s'il y en a plus
AEROPORTS = Path("docs/aeroports.json")
SERVICE_LIVE = "https://vols-ga7w.netlify.app/.netlify/functions/recherche-vols"
HISTORIQUE = Path("historique.json")
DONNEES = Path("docs/donnees.json")
DONNEES_ALLER_SIMPLE = Path("docs/donnees-aller-simple.json")
MARCHE = os.environ.get("TRAVELPAYOUTS_MARKET", "fr")  # marché du site ; surchargeable sans modifier le code
CHAMPS_VOLS = ("de", "vers", "aeroDe", "aeroVers", "aller", "arrivee", "retour", "nuits",
               "escalesAller", "escalesRetour", "minutesAller", "minutesRetour", "compagnie", "prix", "reference", "source", "type")


class RateLimiter:
    """Espace les départs de requêtes entre tous les threads du processus."""
    def __init__(self, max_par_minute):
        if max_par_minute <= 0:
            raise ValueError("max_par_minute doit être positif")
        self.intervalle = 60 / max_par_minute
        self.lock = Lock()
        self.prochain = 0.0

    def attendre(self):
        with self.lock:
            maintenant = monotonic()
            delai = max(0, self.prochain - maintenant)
            self.prochain = max(maintenant, self.prochain) + self.intervalle
        if delai:
            sleep(delai)


LIMITATEUR = RateLimiter(540)  # marge sous la limite annoncée de 600 requêtes/minute


def get_json(url, headers=None, data=None, attempts=4, label=None):
    """Appelle une API JSON avec retries limités aux erreurs transitoires."""
    if attempts < 1:
        raise ValueError("attempts doit être supérieur ou égal à 1")
    label = label or url
    for tentative in range(attempts):
        try:
            with urlopen(Request(url, data=data, headers=headers or {}), timeout=60) as reponse:
                return json.load(reponse)
        except HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or tentative == attempts - 1:
                raise RuntimeError(f"Erreur HTTP {e.code} : {label}") from e
        except (URLError, TimeoutError, json.JSONDecodeError) as e:
            if tentative == attempts - 1:
                raise RuntimeError(f"Service indisponible : {label}") from e
        sleep(min(2 ** tentative, 10))


def charger_villes():
    """{code: [nom, pays, latitude, longitude]} pour les villes exploitables et valides."""
    villes = {}
    for v in get_json("https://api.travelpayouts.com/data/fr/cities.json"):
        if not isinstance(v, dict) or not v.get("has_flightable_airport"):
            continue
        code, coordonnees = v.get("code"), v.get("coordinates") or {}
        nom = v.get("name") or (v.get("name_translations") or {}).get("en") or code
        try:
            lat, lon = float(coordonnees["lat"]), float(coordonnees["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if code and nom and -90 <= lat <= 90 and -180 <= lon <= 180:
            villes[code] = [nom, v.get("country_code") or "", lat, lon]
    return villes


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


def chercher_page(depart, mois, unique, token, aller_simple=False):
    """Lit les pages nécessaires : une page pleine de 1000 résultats peut en cacher d'autres."""
    resultats = []
    for page in range(1, 6):  # cinq pages maximum pour éviter une boucle infinie
        LIMITATEUR.attendre()  # limite globale des départs de requêtes entre les threads
        # sans show_to_affiliates=false, l'API ne renvoie que les prix avec marqueur affiliate par défaut
        # avec origin seul, sorting=route + unique=true couvre mieux les destinations que le tri par prix
        params = {"origin": depart, "departure_at": mois[:7], "currency": "eur", "market": MARCHE,
                  "one_way": "true" if aller_simple else "false", "show_to_affiliates": "false",
                  "sorting": "route" if str(unique).lower() == "true" else "price", "limit": 1000,
                  "unique": unique, "page": page}
        rep = get_json("https://api.travelpayouts.com/aviasales/v3/prices_for_dates?" + urlencode(params),
                       {"X-Access-Token": token}, label=f"Travelpayouts — {depart}, {mois}, page {page}")
        if not isinstance(rep, dict) or not rep.get("success") or not isinstance(rep.get("data"), list):
            raise RuntimeError(f"Réponse inattendue de l'API pour {depart} ({mois}, page {page})")
        lot = rep["data"]
        resultats.extend(lot)
        if len(lot) < 1000:
            break
    return resultats


def chercher_vols(departs, mois, token, aller_simple=False):
    """unique=true couvre plus de destinations, unique=false donne plus de dates : on prend les deux."""
    demandes = [(d, m, u, token, aller_simple) for d in departs for m in mois for u in ("true", "false")]
    with ThreadPoolExecutor(5) as pool:
        return [v for lot in pool.map(lambda a: chercher_page(*a), demandes) for v in lot]


def nombre_positif(valeur):
    return isinstance(valeur, (int, float)) and not isinstance(valeur, bool) and isfinite(valeur) and valeur >= 0


def lire_vol(v, villes, jour, aller_simple=False):
    """Convertit un vol aller-retour ou aller simple, en ignorant les réponses incomplètes."""
    try:
        if not isinstance(v, dict) or v.get("origin") not in villes or v.get("destination") not in villes \
                or not v.get("departure_at"):
            return None
        aller = datetime.fromisoformat(v["departure_at"])
        duree_aller = v.get("duration_to") or 0
        if not nombre_positif(duree_aller) or aller.date() < jour or not nombre_positif(v["price"]):
            return None
        escales_aller = v["transfers"]
        if isinstance(escales_aller, bool) or not isinstance(escales_aller, int) or escales_aller < 0:
            return None
        if not all(isinstance(v[c], str) and v[c] for c in ("origin_airport", "destination_airport", "airline")):
            return None
        arrivee = (aller + timedelta(minutes=duree_aller)).date()
        if aller_simple:
            # L'API aller simple ne fournit ni return_at ni duration_back.
            return {"cle": f'{v["origin"]}-{v["destination"]}-AS', "de": v["origin"], "vers": v["destination"],
                    "aeroDe": v["origin_airport"], "aeroVers": v["destination_airport"],
                    "aller": f"{aller:%Y-%m-%dT%H:%M}", "arrivee": arrivee.isoformat(), "retour": None,
                    "nuits": 0, "escalesAller": escales_aller, "escalesRetour": 0,
                    "minutesAller": duree_aller, "minutesRetour": 0,
                    "compagnie": v["airline"], "prix": v["price"], "reference": None, "source": None, "type": "as"}
        if not v.get("return_at"):
            return None
        retour = datetime.fromisoformat(v["return_at"])
        duree_retour = v.get("duration_back") or 0
        if not nombre_positif(duree_retour):
            return None
        # le retour part de la destination : son fuseau donne la date d'arrivée locale, donc le début de l'hôtel
        arrivee = (aller + timedelta(minutes=duree_aller)).astimezone(retour.tzinfo).date()
        nuits = (retour.date() - arrivee).days
        tranche = next((mini for mini, maxi in DUREES if mini <= nuits <= maxi), None)
        if tranche is None:
            return None
        escales_retour = v["return_transfers"]
        if isinstance(escales_retour, bool) or not isinstance(escales_retour, int) or escales_retour < 0:
            return None
        return {"cle": f'{v["origin"]}-{v["destination"]}-{tranche}', "de": v["origin"], "vers": v["destination"],
                "aeroDe": v["origin_airport"], "aeroVers": v["destination_airport"],
                "aller": f"{aller:%Y-%m-%dT%H:%M}", "arrivee": arrivee.isoformat(), "retour": f"{retour:%Y-%m-%dT%H:%M}",
                "nuits": nuits, "escalesAller": escales_aller, "escalesRetour": escales_retour,
                "minutesAller": duree_aller, "minutesRetour": duree_retour,
                "compagnie": v["airline"], "prix": v["price"], "reference": None, "source": None, "type": "ar"}
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def lire_vols(bruts, villes, jour, aller_simple=False):
    uniques = {}
    for v in filter(None, (lire_vol(b, villes, jour, aller_simple) for b in bruts)):
        cle = (v["aeroDe"], v["aeroVers"], v["aller"], v["retour"], v["compagnie"], v["type"])
        if cle not in uniques or v["prix"] < uniques[cle]["prix"]:
            uniques[cle] = v
    return sorted(uniques.values(), key=lambda v: v["prix"])


def analyser(vols, prix, jour):
    """Ajoute les prix du jour à l'historique et renvoie les bons plans, plus forte baisse d'abord."""
    # shortcut: 30 jours d'historique sans tenir compte de la saison, à revoir si trop de fausses promos
    limite = (jour - timedelta(days=30)).isoformat()
    aujourdhui = jour.isoformat()
    for cle in list(prix):
        prix[cle] = {j: p for j, p in prix[cle].items() if j >= limite}
        if not prix[cle]:
            del prix[cle]

    minis, par_destination, types_vol = {}, defaultdict(list), {}
    for v in vols:
        minis[v["cle"]] = min(v["prix"], minis.get(v["cle"], v["prix"]))
        types_vol[v["cle"]] = v.get("type", "ar")
    for cle, p in minis.items():
        # Les aller simple et aller-retour ont des références de prix séparées.
        par_destination[(types_vol[cle], cle.split("-")[1])].append(p)

    references = {}
    for cle, p in minis.items():
        releves = prix.setdefault(cle, {})
        avant = [x for j, x in releves.items() if j != aujourdhui]
        voisins = par_destination[(types_vol[cle], cle.split("-")[1])]
        if len(avant) >= JOURS_MIN:
            references[cle] = (median(avant), "trajet")
        elif len(voisins) >= VOLS_MIN:
            references[cle] = (median(voisins), "destination")
        releves[aujourdhui] = min(p, releves.get(aujourdhui, p))

    plans = []
    for v in vols:
        reference, source = references.get(v["cle"], (0, None))
        if v["prix"] <= reference * (1 - R["baisse"] / 100):
            v["reference"], v["source"] = round(reference), source
            plans.append(v)
    return sorted(plans, key=lambda p: p["prix"] / p["reference"])


def cout_acces(ville, villes):
    return round(COUT_KM * min(distance_km(villes[ville], villes[d]) for d in R["departs"]))


def a_envoyer(plans, alertes, jour, villes, refus={}):
    """Une alerte (ou un refus après contrôle) par destination et par semaine, sauf si le prix a encore baissé.

    La baisse doit rester suffisante une fois ajouté le trajet jusqu'à l'aéroport de départ.
    """
    acces = {de: cout_acces(de, villes) for de in {p["de"] for p in plans}}
    plans = sorted(({**p, "acces": acces[p["de"]]} for p in plans),
                   key=lambda p: (p["prix"] + p["acces"]) / p["reference"])
    limite = (jour - timedelta(days=7)).isoformat()
    reste = R["alertes"] - sum(a["jour"] == jour.isoformat() for a in alertes.values())
    choisis = {}
    for p in plans:
        derniere = max((d[p["vers"]] for d in (alertes, refus) if p["vers"] in d), key=lambda a: (a["jour"], -a["prix"]), default=None)
        if (len(choisis) < reste and p["vers"] not in choisis
                and max(p["escalesAller"], p["escalesRetour"]) <= R["escales"]
                and p["prix"] + p["acces"] <= p["reference"] * (1 - R["baisse"] / 100)
                and p["prix"] <= R["prixmax"] and R["nuitsmin"] <= p["nuits"] <= R["nuitsmax"]
                and (not derniere or derniere["jour"] < limite or p["prix"] < derniere["prix"])):
            choisis[p["vers"]] = p
    return list(choisis.values())


def est_weekend(v):
    """Départ du jeudi soir au samedi, retour dimanche ou lundi."""
    aller, retour = (datetime.fromisoformat(v[c]) for c in ("aller", "retour"))
    return 1 <= v["nuits"] <= 3 and retour.weekday() in (6, 0) \
        and (aller.weekday() in (4, 5) or aller.weekday() == 3 and aller.hour >= 17)


def weekend_a_envoyer(vols, alertes, refus, jour, villes):
    """Le week-end le moins cher, trajet jusqu'à l'aéroport compris ; un par jour, deux contrôles au plus."""
    du_jour = [a for d in (alertes, refus) for a in d.values() if a["jour"] == jour.isoformat()]
    if sum(bool(a.get("weekend")) for a in du_jour) >= 2 \
            or any(a.get("weekend") and a["jour"] == jour.isoformat() for a in alertes.values()) \
            or sum(a["jour"] == jour.isoformat() for a in alertes.values()) >= R["alertes"]:
        return None
    limite = (jour - timedelta(days=7)).isoformat()
    recents = {c for d in (alertes, refus) for c, a in d.items() if a["jour"] >= limite}
    acces = {de: cout_acces(de, villes) for de in {v["de"] for v in vols}}
    bons = [{**v, "acces": acces[v["de"]], "weekend": True} for v in vols
            if v["prix"] + acces[v["de"]] <= R["weekend"] and v["vers"] not in recents
            and max(v["escalesAller"], v["escalesRetour"]) <= R["escales"] and est_weekend(v)]
    return min(bons, key=lambda v: v["prix"] + v["acces"], default=None)


def chercher_direct(de, vers, aller, retour):
    """Vols Google Flights du moment, prix par personne ; de et vers acceptent plusieurs aéroports séparés par des virgules."""
    n, escales = R["voyageurs"], R["escales"]
    vols = get_json(SERVICE_LIVE + "?" + urlencode({
        "type": "ar", "de": de, "vers": vers, "aller": aller, "retour": retour,
        "voyageurs": n, "escales": escales if escales < 3 else 9}), attempts=2, label="prix en direct")["vols"]
    return [{"aeroDe": v["trajets"][0]["de"], "aeroVers": v["trajets"][-1]["vers"], "aller": v["trajets"][0]["aller"],
             "arrivee": v["trajets"][-1]["arrivee"][:10], "compagnie": v["trajets"][0]["compagnie"],
             "escalesAller": v["escales"], "prix": round(v["prix"] / n), "verifie": True}
            for v in vols if v["escales"] <= escales]


def verifier(p):
    """Remplace le prix relevé, parfois périmé, par celui de Google Flights ; None si le vol n'est plus une bonne affaire."""
    try:
        directs = chercher_direct(p["aeroDe"], p["aeroVers"], p["aller"][:10], p["retour"][:10])
    except (RuntimeError, KeyError, TypeError, IndexError) as e:
        print(f"Prix non vérifié vers {p['vers']} : {e!r}")
        return p  # l'alerte part quand même, avec un avertissement
    if not directs:
        return None
    v = {**p, **min(directs, key=lambda d: d["prix"])}
    maxi = R["weekend"] if p.get("weekend") else p["reference"] * (1 - R["baisse"] / 100)
    return v if v["prix"] <= R["prixmax"] and v["prix"] + p["acces"] <= maxi else None


def dates_a_tester(code, vols, tour, jour, villes):
    """Dates du vol relevé le moins cher une fois sur deux, sinon un mois différent à chaque passage."""
    connus = [v for v in vols if v["vers"] == code and 3 <= v["nuits"] <= 21]  # ni escapade ni séjour d'un mois
    if connus and tour % 2 == 0:
        v = min(connus, key=lambda v: v["prix"] + cout_acces(v["de"], villes))
        return v["aller"][:10], v["retour"][:10]
    aller = jour + timedelta(days=30 * (1 + (tour // 2 if connus else tour) % 6))
    aller += timedelta(days=(1 - aller.weekday()) % 7)  # mardi, souvent moins cher
    nuits = 14 if distance_km(villes[code], villes[R["departs"][0]]) > 5000 else 7
    return aller.isoformat(), (aller + timedelta(days=nuits)).isoformat()


def suivre(vols, suivis, jour, villes, envoyer):
    """Un prix en direct par jour et par destination suivie ; message au début, si ça baisse de 5 %, puis chaque semaine."""
    for code in set(suivis) - set(R["suivis"]):
        del suivis[code]
    aujourdhui, semaine = jour.isoformat(), (jour - timedelta(days=7)).isoformat()
    actifs = [c for c, d in R["suivis"].items() if not d or d[0] > aujourdhui]
    a_faire = sorted((c for c in actifs if suivis.get(c, {}).get("jour") != aujourdhui),
                     key=lambda c: suivis.get(c, {}).get("jour", ""))
    faits = sum(s["jour"] == aujourdhui for s in suivis.values())
    # les aéroports de départ qui desservent le plus de villes, Marseille en tête
    ville_de, dessertes = {}, defaultdict(set)
    for v in vols:
        ville_de[v["aeroDe"]] = v["de"]
        dessertes[v["aeroDe"]].add(v["vers"])
    departs = sorted(dessertes, key=lambda a: (ville_de[a] not in R["departs"], -len(dessertes[a])))[:7]
    aeroports = json.loads(AEROPORTS.read_text("utf-8"))
    for code in a_faire[:max(0, SUIVIS_JOUR - faits)]:
        s = suivis.get(code, {})
        aller, retour = R["suivis"][code] or dates_a_tester(code, vols, s.get("tour", 0), jour, villes)
        try:
            directs = chercher_direct(",".join(departs), ",".join(aeroports.get(code, [code])), aller, retour)
        except (RuntimeError, KeyError, TypeError, IndexError) as e:
            print(f"Suivi de {code} impossible : {e!r}")
            continue
        s = suivis[code] = {**s, "jour": aujourdhui, "tour": s.get("tour", 0) + 1}
        lot = [{**d, "de": ville_de[d["aeroDe"]], "vers": code, "retour": retour, "acces": cout_acces(ville_de[d["aeroDe"]], villes),
                "nuits": (date.fromisoformat(retour) - date.fromisoformat(d["arrivee"])).days}
               for d in directs if d["aeroDe"] in ville_de]
        if not lot:
            print(f"Suivi de {code} : aucun vol du {aller} au {retour}")
            continue
        p = min(lot, key=lambda v: v["prix"] + v["acces"])
        cout = p["prix"] + p["acces"]
        if "prix" not in s or cout <= s["prix"] * 0.95 or s["message"] <= semaine:
            p["suivi"] = s.get("prix", cout)
            p["principal"] = min((v["prix"] for v in lot if v["de"] == R["departs"][0]), default=None)
            envoyer(p)
            s.update(prix=cout, message=aujourdhui)


def lien_google(v):
    """Google Flights n'ouvre une recherche précise que via tfs, un message protobuf : dates, aéroports, adultes."""
    def etape(jour, de, vers):
        return b"\x1a\x1a\x12\x0a" + jour[:10].encode() + b"\x6a\x05\x12\x03" + de.encode() + b"\x72\x05\x12\x03" + vers.encode()
    n = R["voyageurs"]
    trajets = etape(v["aller"], v["aeroDe"], v["aeroVers"])
    if v.get("retour"):
        trajets += etape(v["retour"], v["aeroVers"], v["aeroDe"])
    tfs = trajets + b"\x42" + bytes([n]) + b"\x01" * n + b"\x48\x01\x98\x01\x01"
    return "https://www.google.com/travel/flights?" + urlencode(
        {"tfs": urlsafe_b64encode(tfs).decode().rstrip("="), "curr": "EUR", "hl": "fr"})


def lien_hotel(v, villes, pays):
    nom, code = villes[v["vers"]][:2]
    return "https://www.booking.com/searchresults.fr.html?" + urlencode({
        "ss": f"{nom}, {pays.get(code, code)}", "checkin": v["arrivee"], "checkout": v["retour"][:10],
        "group_adults": R["voyageurs"], "no_rooms": 1, "order": "price"})


def texte_escales(n):
    return "direct" if n == 0 else f'{n} escale{"s" if n > 1 else ""}'


def message(p, villes, compagnies, pays):
    """Une alerte au format HTML de Telegram."""
    de, vers = escape(villes[p["de"]][0]), escape(villes[p["vers"]][0])
    if "suivi" in p:
        titre, cout = "👀 Suivi", p["prix"] + p["acces"]
        ecart = cout - p["suivi"]
        ligne_prix = ("Meilleur prix trouvé pour ces dates\n" if not ecart else
                      f"{abs(ecart)} € de {'moins' if ecart < 0 else 'plus'} qu'à mon dernier message, trajet jusqu'à l'aéroport compris\n")
        principal = villes[R["departs"][0]][0]
        if p["principal"] and p["de"] != R["departs"][0]:
            ligne_prix += f'Depuis {escape(principal)} : {p["principal"]} €\n'
    elif p.get("weekend"):
        titre, ligne_prix = "🎒 Week-end", ""
    else:
        compare = "prix habituel" if p["source"] == "trajet" else f"prix médian vers {vers}"
        titre, ligne_prix = "✈️", f'-{1 - p["prix"] / p["reference"]:.0%} ({compare} : {p["reference"]} €)\n'
    aller, retour = (datetime.fromisoformat(p[c]) for c in ("aller", "retour"))
    acces = f'Compte environ {p["acces"]} € pour aller à {de} et revenir\n' if p["acces"] else ""
    n = R["voyageurs"]
    total = f'Soit {p["prix"] * n} € pour {n}, le total affiché par Google Flights\n' if n > 1 else ""
    if p.get("verifie"):  # l'heure du retour se choisit sur Google Flights
        prix_sur, ligne_retour = "✅ Prix vérifié sur Google Flights", f"Retour {retour:%d/%m/%Y}, horaire au choix"
    else:
        prix_sur = "⚠️ Prix non vérifié, il a pu changer"
        ligne_retour = f'Retour {retour:%d/%m/%Y à %H:%M}, {texte_escales(p["escalesRetour"])}'
    return (f'{titre} <b>{de} → {vers} : {p["prix"]} € A/R par personne</b>\n{prix_sur}\n{total}'
            f'{ligne_prix}'
            f'{acces}'
            f'Aller {aller:%d/%m/%Y à %H:%M}, {texte_escales(p["escalesAller"])}\n'
            f'{ligne_retour}\n'
            f'{p["nuits"]} nuit{"s" if p["nuits"] > 1 else ""}, {escape(compagnies.get(p["compagnie"], p["compagnie"]))}\n'
            f'<a href="{escape(lien_google(p))}">Réserver le vol</a> · <a href="{escape(lien_hotel(p, villes, pays))}">Voir les hôtels</a>')


def telegram(methode, **params):
    reponse = get_json(f'https://api.telegram.org/bot{os.environ["TELEGRAM_TOKEN"]}/{methode}',
                       {"Content-Type": "application/json"}, json.dumps(params).encode(), label="API Telegram")
    if not reponse.get("ok"):
        raise RuntimeError(f"Telegram a refusé {methode} : {reponse.get('description', 'réponse inconnue')}")
    return reponse["result"]


def ecrire(texte, **options):
    telegram("sendMessage", chat_id=os.environ["TELEGRAM_CHAT_ID"], text=texte,
             link_preview_options={"is_disabled": True}, **options)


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
    avant = dict(reglages)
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
        elif nom == "suivre":
            dates = [datetime.strptime(d, "%d/%m/%Y").date().isoformat() for d in findall(r"\d+/\d+/\d+", valeur)]
            codes = [trouver_ville(v, villes) for v in sub(r"\d+/\d+/\d+", "", valeur).split(",") if v.strip()]
            if not codes or len(dates) not in (0, 2) or dates and not date.today().isoformat() < dates[0] < dates[1]:
                raise ValueError("Écris par exemple /suivre Tokyo, ou /suivre Tokyo 10/04/2027 24/04/2027 avec des dates à venir.")
            reglages["suivis"] = {**reglages["suivis"], **{c: dates or None for c in codes}}
        elif nom == "arreter":
            code = trouver_ville(valeur, villes)
            reglages["suivis"] = {c: d for c, d in reglages["suivis"].items() if c != code}
        elif nom != "reglages":
            return AIDE
        validate_reglages(reglages, villes)
    except ValueError as e:
        if "does not match format" in str(e) or "day " in str(e):
            e = "Cette date n'existe pas. Écris-la comme 24/04/2027."
        reglages.clear()
        reglages.update(avant)
        return str(e)
    departs = ", ".join(villes[c][0] for c in reglages["departs"])
    suivis = ", ".join(villes.get(c, [c])[0] + (f" (du {date.fromisoformat(d[0]):%d/%m/%Y} au {date.fromisoformat(d[1]):%d/%m/%Y})" if d else "")
                       for c, d in reglages["suivis"].items()) or "aucun"
    return (f'Suivis : {suivis}\n\nDéparts : {departs}\nRayon : {reglages["rayon"]} km\nMois surveillés : {reglages["mois"]}\n'
            f'Voyageurs : {reglages["voyageurs"]}\n\nAlertes : {reglages["alertes"]} par jour maximum\n'
            f'Baisse minimum : {reglages["baisse"]} %\nEscales maximum : {reglages["escales"]}\n'
            f'Prix maximum : {reglages["prixmax"]} €\nSéjour : {reglages["nuitsmin"]} à {reglages["nuitsmax"]} nuits\n'
            f'Week-ends : {str(reglages["weekend"]) + " € maximum" if reglages["weekend"] else "non"}')


def lire_commandes():
    """Traite les messages du groupe ; renvoie True si un réglage a changé."""
    validate_reglages(R)
    recus = telegram("getUpdates", allowed_updates=["message"])
    if not recus:
        return False
    # seul le groupe configuré peut commander le bot ; TELEGRAM_ADMIN_IDS restreint encore les auteurs
    admins = {x.strip() for x in os.environ.get("TELEGRAM_ADMIN_IDS", "").split(",") if x.strip()}
    textes = [m["text"] for u in recus if (m := u.get("message")) and m.get("text", "").startswith("/")
              and str(m["chat"]["id"]) == os.environ["TELEGRAM_CHAT_ID"]
              and (not admins or str((m.get("from") or {}).get("id")) in admins)]
    avant = json.dumps(R)
    villes = charger_villes() if textes else {}
    reponses = [appliquer(t, R, villes) for t in textes]
    change = json.dumps(R) != avant
    if change:
        write_text_atomic(REGLAGES, json.dumps(R, indent=2) + "\n")
        reponses.append("C'est enregistré. Je relance une recherche, résultat dans quelques minutes.")
    telegram("getUpdates", offset=recus[-1]["update_id"] + 1, limit=1)  # marque les messages comme lus
    if reponses:
        ecrire("\n\n".join(dict.fromkeys(reponses))[:4096])
    return change


def noms_api(donnees):
    """Extrait les noms exploitables d'une liste API, en ignorant les entrées incomplètes."""
    resultat = {}
    for item in donnees:
        if not isinstance(item, dict) or not item.get("code"):
            continue
        code = item["code"]
        resultat[code] = item.get("name") or (item.get("name_translations") or {}).get("en") or code
    return resultat


def charger_etat():
    """Charge l'historique sans écraser un fichier invalide."""
    if not HISTORIQUE.exists():
        return {"prix": {}, "alertes": {}}
    try:
        etat = json.loads(HISTORIQUE.read_text("utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"Historique illisible : {e}") from e
    if not isinstance(etat, dict):
        raise ValueError("Historique invalide : objet JSON attendu")
    etat.setdefault("prix", {})
    etat.setdefault("alertes", {})
    if not isinstance(etat["prix"], dict) or not isinstance(etat["alertes"], dict):
        raise ValueError("Historique invalide : prix et alertes doivent être des objets")
    return etat


def main():
    validate_reglages(R)
    jour = date.today()
    etat = charger_etat()
    villes = charger_villes()
    validate_reglages(R, villes)
    compagnies = noms_api(get_json("https://api.travelpayouts.com/data/en/airlines.json"))
    pays = noms_api(get_json("https://api.travelpayouts.com/data/fr/countries.json"))
    departs = departs_proches(villes)
    mois = premiers_du_mois(jour)
    token = os.environ["TRAVELPAYOUTS_TOKEN"]
    bruts = chercher_vols(departs, mois, token)
    vols = lire_vols(bruts, villes, jour)
    plans = analyser(vols, etat["prix"], jour)
    print(f"{len(bruts)} prix aller-retour reçus, {len(vols)} vols gardés, {len(plans)} bons plans")

    maj = datetime.now().astimezone().isoformat(timespec="minutes")

    def ecrire_site(lot, chemin):
        # shortcut: chaque relevé reste dans l'historique Git, à purger si le dépôt approche 1 Go
        champs = [c for c in lot[0] if c != "cle"] if lot else [c for c in CHAMPS_VOLS if c != "cle"]
        write_json_atomic(chemin, {
            "maj": maj, "voyageurs": R["voyageurs"], "rayon": R["rayon"], "depart": R["departs"][0],
            "departs": departs, "villes": villes,
            "compagnies": {c: compagnies.get(c, c) for c in sorted({v["compagnie"] for v in lot})},
            "champs": champs, "vols": [[v[c] for c in champs] for v in lot]},
            ensure_ascii=False, separators=(",", ":"))

    ecrire_site(vols, DONNEES)
    try:
        # Une panne de l'Aller simple ne doit pas bloquer les aller-retour déjà récupérés.
        bruts_as = chercher_vols(departs, mois, token, aller_simple=True)
        vols_as = lire_vols(bruts_as, villes, jour, aller_simple=True)
        plans_as = analyser(vols_as, etat["prix"], jour)
        ecrire_site(vols_as, DONNEES_ALLER_SIMPLE)
        print(f"{len(bruts_as)} prix aller simple reçus, {len(vols_as)} vols gardés, {len(plans_as)} bons plans")
    except Exception as e:
        print(f"Aller simple indisponible, les aller-retour sont conservés : {e}")

    limite = (jour - timedelta(days=7)).isoformat()
    refus = etat["refus"] = {c: r for c, r in etat.get("refus", {}).items() if r["jour"] >= limite}
    faits = sum(a["jour"] == jour.isoformat() for d in (refus, etat["alertes"]) for a in d.values())
    envoyees = 0

    def envoyer(p):
        ecrire(message(p, villes, compagnies, pays), parse_mode="HTML")
    try:
        suivre(vols, etat.setdefault("suivis", {}), jour, villes, envoyer)
        for _ in range(CONTROLES_JOUR - faits):
            p = weekend_a_envoyer(vols, etat["alertes"], refus, jour, villes) \
                or next(iter(a_envoyer(plans, etat["alertes"], jour, villes, refus)), None)
            if not p:
                break
            verifie = verifier(p)
            if verifie:
                envoyer(verifie)
                envoyees += 1
            # on garde le prix relevé : c'est lui qu'on comparera au prochain relevé
            (etat["alertes"] if verifie else refus)[p["vers"]] = {
                "jour": jour.isoformat(), "prix": p["prix"], **({"weekend": True} if p.get("weekend") else {})}
    finally:  # l'historique est gardé même si Telegram échoue ; l'alerte sera retentée
        write_json_atomic(HISTORIQUE, etat, indent=0)
    print(f"{envoyees} alertes envoyées, {sum(r['jour'] == jour.isoformat() for r in refus.values())} écartées aujourd'hui")


def releve_en_retard(maintenant):
    """GitHub saute parfois les lancements prévus : le passage des commandes rattrape alors le relevé."""
    try:
        maj = datetime.fromisoformat(json.loads(DONNEES.read_text("utf-8"))["maj"])
    except (OSError, ValueError, KeyError):
        return True
    return maintenant - maj > timedelta(hours=8)


if __name__ == "__main__":
    if sys.argv[1:] != ["commandes"] or lire_commandes() or releve_en_retard(datetime.now().astimezone()):
        main()
