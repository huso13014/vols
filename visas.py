"""Génère docs/visas.json : la règle d'entrée de chaque passeport dans chaque pays.

Deux sources publiques sont croisées. En cas de désaccord on garde la règle la plus stricte et on le signale :
annoncer à tort « pas de visa » ferait refuser quelqu'un à l'embarquement.
"""
import csv
import io
import json
from datetime import date
from pathlib import Path
from urllib.request import urlopen

MATRICE = "https://raw.githubusercontent.com/xpressmike/visa-matrix/HEAD/data/visa-matrix.json"
WIKIPEDIA = "https://riedel-david.github.io/Visa-requirements/passport-index-matrix-iso2.csv"
# F libre, T autorisation en ligne, A visa à l'arrivée, E e-visa, R visa à demander, N entrée refusée : du plus souple au plus strict
RANG = "FTAERN"
CODES = {"visa-free": "F", "freedom-of-movement": "F", "eta": "T", "visa-on-arrival": "A", "e-visa": "E", "visa-required": "R", "refused": "N",
         "visa_free": "F", "visa_on_arrival": "A", "evisa": "E", "visa_required": "R", "permit_required": "R",
         "admission_refused": "N", "travel_ban": "N"}  # « special » est ignoré : la règle vient alors de l'autre source
# Relevé en décembre 2026, à revoir de temps en temps. (pays, règle): (euros ou None, texte du prix, délai, jours à prévoir, site officiel, passeports ou None pour tous)
FRAIS = {
    ("GB", "T"): (23, "20 £", "un jour en général, jusqu'à 3 jours ouvrés", 5, "https://www.gov.uk/eta", None),
    ("US", "T"): (35, "environ 40 $", "jusqu'à 72 h", 3, "https://esta.cbp.dhs.gov", None),
    ("CA", "T"): (4, "7 $ canadiens", "quelques minutes, parfois plusieurs jours", 5, "https://www.canada.ca/ave", None),
    ("EG", "A"): (26, "environ 30 $", "sur place à l'aéroport", 0, "https://www.visa2egypt.gov.eg", None),
    ("RU", "E"): (62, "environ 70 $", "jusqu'à 4 jours", 4, "https://evisa.kdmid.ru", None),
    ("AZ", "E"): (22, "environ 25 $", "jusqu'à 3 jours ouvrés", 5, "https://evisa.gov.az", None),
    ("ID", "A"): (25, "500 000 roupies, hausse annoncée", "sur place à l'aéroport", 0, "https://evisa.imigrasi.go.id", None),
    ("IN", "E"): (22, "10 à 25 $ pour 30 jours", "3 à 5 jours ouvrés", 7, "https://indianvisaonline.gov.in/evisa/", ["FR"]),
    ("KE", "T"): (28, "environ 32,50 $", "à demander au moins 3 jours avant", 3, "https://www.etakenya.go.ke", None),
    ("DZ", "R"): (110, "110 €, à confirmer au consulat", "2 à 10 jours ouvrés, à confirmer", 14, "https://cmarseille.mfa.gov.dz", ["FR"]),
}
SCHENGEN = "AT BE BG HR CZ DK EE FI FR DE GR HU IS IT LV LI LT LU MT NL NO PL PT RO SK SI ES SE CH".split()
LIEN_SCHENGEN = "https://home-affairs.ec.europa.eu/policies/schengen/visa-policy/applying-schengen-visa_en"
FRAIS |= {(p, "R"): (90, "90 € pour un adulte", "15 jours en général, jusqu'à 45", 15, LIEN_SCHENGEN, None) for p in SCHENGEN}


def regle(a, b, pays):
    """Croise deux règles. Minuscule si les sources ne sont pas d'accord."""
    if pays == "US":  # le seul document en ligne des États-Unis est l'ESTA, parfois classé e-visa
        a, b = ("T" if x == "E" else x for x in (a, b))
    connues = [x for x in (a, b) if x]
    if not connues:
        return "?"
    stricte = max(connues, key=RANG.index)
    return stricte if a == b else stricte.lower()


def croiser(matrice, lignes, jour):
    entete, *lignes = lignes
    seconde = {l[0]: dict(zip(entete, l)) for l in lignes}
    pays = sorted(set(entete[1:]) | {d for p in matrice.values() for d in p})
    passeports = {}
    for p in sorted(matrice):
        regles, jours = "", []
        for d in pays:
            x = matrice[p].get(d) or {}
            brut = seconde.get(p, {}).get(d) or ""
            r = regle(CODES.get(x.get("type")), CODES.get(brut), d)
            if (p, d) == ("FR", "KR") and jour <= date(2027, 12, 31):
                r = "F"  # K-ETA suspendue pour les Français jusqu'à cette date
            regles += r
            jours.append(x.get("days") or 0)
        passeports[p] = [regles, jours]
    return {"pays": pays, "passeports": passeports, "schengen": SCHENGEN,
            "frais": {p + r: dict(zip(("prix", "texte", "delai", "jours", "lien", "passeports"), f)) for (p, r), f in FRAIS.items()}}


def main():
    with urlopen(MATRICE, timeout=60) as r:
        matrice = json.load(r)["matrix"]
    with urlopen(WIKIPEDIA, timeout=60) as r:
        lignes = list(csv.reader(io.TextIOWrapper(r, "utf-8")))
    resultat = croiser(matrice, lignes, date.today())
    # une source cassée ne doit pas remplacer un bon fichier
    assert len(resultat["passeports"]) > 190 and all(set(r) <= set(RANG + RANG.lower() + "?") for r, _ in resultat["passeports"].values())
    assert sum(r.count("?") for r, _ in resultat["passeports"].values()) < 0.3 * sum(len(r) for r, _ in resultat["passeports"].values())
    Path("docs/visas.json").write_text(json.dumps(resultat, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(len(resultat["passeports"]), "passeports")


if __name__ == "__main__":
    main()
