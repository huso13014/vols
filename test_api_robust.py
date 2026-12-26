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

    def test_aller_simple_sans_champs_retour(self):
        brut = {k: v for k, v in VOL.items() if k not in ("return_at", "duration_back", "return_transfers")}
        v = vols.lire_vol(brut, VILLES, JOUR, aller_simple=True)
        self.assertEqual((v["cle"], v["type"], v["retour"], v["nuits"]), ("PAR-BCN-AS", "as", None, 0))
        self.assertEqual((v["escalesRetour"], v["minutesRetour"]), (0, 0))
        self.assertEqual(len(vols.lire_vols([brut], VILLES, JOUR, aller_simple=True)), 1)
        self.assertIsNone(vols.lire_vol(brut, VILLES, JOUR))

    def test_parametre_one_way(self):
        urls = []
        def faux_get_json(url, headers=None, **kwargs):
            urls.append(url)
            return {"success": True, "data": []}
        with patch("vols.get_json", side_effect=faux_get_json), patch("vols.LIMITATEUR.attendre"):
            vols.chercher_page("PAR", "2027-03-01", "true", "jeton", aller_simple=True)
        self.assertIn("one_way=true", urls[0])
        self.assertIn("show_to_affiliates=false", urls[0])
        self.assertIn("market=fr", urls[0])
        self.assertIn("sorting=route", urls[0])

    def test_tri_par_prix_sans_routes_uniques(self):
        urls = []
        def faux_get_json(url, headers=None, **kwargs):
            urls.append(url)
            return {"success": True, "data": []}
        with patch("vols.get_json", side_effect=faux_get_json), patch("vols.LIMITATEUR.attendre"):
            vols.chercher_page("PAR", "2027-03-01", "false", "jeton")
        self.assertIn("sorting=price", urls[0])

    def test_pagination_quand_page_pleine(self):
        urls = []
        reponses = [{"success": True, "data": [{}] * 1000}, {"success": True, "data": [{}]}]
        def faux_get_json(url, headers=None, **kwargs):
            urls.append(url)
            return reponses[len(urls) - 1]
        with patch("vols.get_json", side_effect=faux_get_json), patch("vols.LIMITATEUR.attendre"):
            resultat = vols.chercher_page("PAR", "2027-03-01", "true", "jeton")
        self.assertEqual(len(resultat), 1001)
        self.assertEqual(len(urls), 2)
        self.assertIn("page=1", urls[0])
        self.assertIn("page=2", urls[1])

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
