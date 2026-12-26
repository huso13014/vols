import unittest
from datetime import date, timedelta
from unittest.mock import patch

import vols

JOUR = date(2027, 1, 20)
VILLES = {"PAR": ["Paris", "FR", 48.86, 2.35], "LIL": ["Lille", "FR", 50.63, 3.06],
          "BCN": ["Barcelone", "ES", 41.39, 2.17]}


def brut(prix, aller="2027-03-10", retour="2027-03-13", vers="BCN"):
    return {"origin": "PAR", "destination": vers, "depart_date": aller,
            "return_date": retour, "value": prix, "number_of_changes": 0}


def vol(prix):
    return vols.moins_chers([brut(prix)], VILLES, JOUR)


class TestVols(unittest.TestCase):
    def test_moins_cher_par_duree(self):
        r = vols.moins_chers([brut(50), brut(30), brut(80, retour="2027-03-17"), brut(5, aller="2027-01-01"),
                              brut(4, retour=""), brut(3, vers="???"), brut(2, retour="2027-06-01")], VILLES, JOUR)
        self.assertEqual({c: v["prix"] for c, v in r.items()}, {"PAR-BCN-1": 30, "PAR-BCN-7": 80})

    @patch.dict(vols.R, baisse=40)
    def test_detection(self):
        for prix, jours, attendu in [(60, 7, 1), (61, 7, 0), (10, 6, 0)]:
            h = {"PAR-BCN-1": {(JOUR - timedelta(days=i)).isoformat(): 100 for i in range(1, jours + 1)},
                 "VIEUX": {"2026-01-01": 1}}
            self.assertEqual(len(vols.analyser(vol(prix), h, JOUR)), attendu)
            self.assertEqual(h["PAR-BCN-1"][JOUR.isoformat()], prix)
            self.assertNotIn("VIEUX", h)

    def test_pas_de_doublon_sauf_nouvelle_baisse(self):
        alertes = {"PAR-BCN-1": {"jour": "2027-01-18", "prix": 40}}
        self.assertEqual(vols.a_envoyer(vol(40).values(), alertes, JOUR), [])
        self.assertEqual(len(vols.a_envoyer(vol(35).values(), alertes, JOUR)), 1)
        self.assertEqual(len(vols.a_envoyer(vol(40).values(), alertes, JOUR + timedelta(days=10))), 1)

    def test_aeroports_proches(self):
        self.assertAlmostEqual(vols.distance_km(VILLES["PAR"], VILLES["LIL"]), 203, delta=3)
        with patch.dict(vols.R, departs=["PAR"], rayon=300):
            self.assertEqual(vols.departs_proches(VILLES), ["LIL", "PAR"])

    def test_lit_toutes_les_pages(self):
        lots = {1: [brut(30)] * 1000, 2: [brut(750, vers="OSA")]}
        with patch("vols.sleep"), patch("vols.get_json", side_effect=lambda url, h: {
                "success": True, "data": lots[int(url.split("page=")[1])]}):
            self.assertEqual(vols.chercher_vols("BCN", "2027-03-01", "x")[-1]["value"], 750)

    @patch.dict(vols.R, mois=6)
    def test_mois_passe_l_annee(self):
        self.assertEqual(vols.premiers_du_mois(date(2026, 12, 26))[:2], ["2026-12-01", "2027-01-01"])


class TestCommandes(unittest.TestCase):
    def setUp(self):
        self.villes = {**VILLES, "BLA": ["Barcelone", "VE", 10.1, -64.7], "OSA": ["Ōsaka", "JP", 34.7, 135.5]}
        self.r = {"departs": ["PAR"], "rayon": 300, "baisse": 40, "voyageurs": 2, "mois": 6}

    def test_changements(self):
        for t in ["/departs osaka, bcn, Paris", "/rayon@MonBot 250", "/baisse 30"]:
            vols.appliquer(t, self.r, self.villes)
        self.assertEqual(self.r, {"departs": ["OSA", "BCN", "PAR"], "rayon": 250, "baisse": 30,
                                  "voyageurs": 2, "mois": 6})

    def test_erreurs_ne_changent_rien(self):
        avant = dict(self.r)
        for t in ["/departs Paris, Barcelone", "/departs Nulle", "/departs", "/rayon 9999", "/rayon -1",
                  "/mois abc", "/truc 3", "/reglages"]:
            self.assertTrue(vols.appliquer(t, self.r, self.villes))
        self.assertEqual(self.r, avant)

    def test_ignore_les_autres_conversations(self):
        appels = []

        def faux(methode, **p):
            appels.append((methode, p))
            return [{"update_id": 5, "message": {"chat": {"id": 99}, "text": "/rayon 10"}}]
        with patch("vols.telegram", faux), patch.dict("os.environ", TELEGRAM_CHAT_ID="-1"):
            self.assertFalse(vols.lire_commandes())
        self.assertEqual(appels[1:], [("getUpdates", {"offset": 6, "limit": 1})])


if __name__ == "__main__":
    unittest.main()
