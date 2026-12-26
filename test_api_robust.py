import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import vols


JOUR = date(2027, 1, 20)
VILLES = {"PAR": ["Paris", "FR", 48.86, 2.35], "BCN": ["Barcelone", "ES", 41.39, 2.17]}
VOL = {"origin": "PAR", "destination": "BCN", "origin_airport": "ORY", "destination_airport": "BCN",
       "departure_at": "2027-03-10T22:00:00+01:00", "return_at": "2027-03-13T17:50:00+01:00",
       "price": 50, "transfers": 0, "return_transfers": 0, "duration_to": 100, "duration_back": 100, "airline": "VY"}


class TestAPIRobust(unittest.TestCase):
    def test_nombres_positifs_valides(self):
        for valeur in (0, 1, 1.5):
            self.assertTrue(vols.nombre_positif(valeur))
        for valeur in (-1, True, "50", float("nan"), float("inf")):
            self.assertFalse(vols.nombre_positif(valeur))

    def test_vol_valide_et_vols_invalides_ignores(self):
        self.assertEqual(vols.lire_vol(VOL, VILLES, JOUR)["prix"], 50)
        for champ, valeur in [("price", None), ("transfers", None), ("origin_airport", None),
                              ("departure_at", "date-invalide"), ("duration_to", "trop-long")]:
            with self.subTest(champ=champ):
                self.assertIsNone(vols.lire_vol({**VOL, champ: valeur}, VILLES, JOUR))
        self.assertEqual(len(vols.lire_vols([VOL, {"price": 20}], VILLES, JOUR)), 1)

    def test_villes_invalides_ignorées(self):
        donnees = [{"code": "PAR", "name": "Paris", "country_code": "FR", "has_flightable_airport": True,
                    "coordinates": {"lat": 48.86, "lon": 2.35}},
                   {"code": "BAD", "has_flightable_airport": True, "coordinates": {"lat": "x", "lon": 2}},
                   {"code": "NONE", "has_flightable_airport": False, "coordinates": None}]
        with patch("vols.get_json", return_value=donnees):
            self.assertEqual(list(vols.charger_villes()), ["PAR"])

    def test_noms_api_sans_entrees_cassees(self):
        self.assertEqual(vols.noms_api([{"code": "VY", "name": None, "name_translations": {"en": "Vueling"}}, {"name": "sans code"}]),
                         {"VY": "Vueling"})

    def test_historique_invalide_non_ecrase(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "historique.json"
            with patch("vols.HISTORIQUE", chemin):
                self.assertEqual(vols.charger_etat(), {"prix": {}, "alertes": {}})
                chemin.write_text("{}", "utf-8")
                self.assertEqual(vols.charger_etat(), {"prix": {}, "alertes": {}})
                chemin.write_text("{cassé", "utf-8")
                with self.assertRaises(ValueError):
                    vols.charger_etat()
                self.assertEqual(chemin.read_text("utf-8"), "{cassé")
                chemin.write_text(json.dumps({"prix": []}), "utf-8")
                with self.assertRaises(ValueError):
                    vols.charger_etat()


if __name__ == "__main__":
    unittest.main()
