import unittest
from datetime import date, timedelta
from unittest.mock import patch

import vols

JOUR = date(2027, 1, 20)
VILLES = {"PAR": ["Paris", "FR", 48.86, 2.35], "LIL": ["Lille", "FR", 50.63, 3.06],
          "BCN": ["Barcelone", "ES", 41.39, 2.17]}


def brut(prix, aller="2027-03-10T22:00:00+01:00", retour="2027-03-13T17:50:00+01:00", vers="BCN", **autres):
    return {"origin": "PAR", "destination": vers, "origin_airport": "ORY", "destination_airport": vers,
            "departure_at": aller, "return_at": retour, "price": prix, "transfers": 0, "return_transfers": 0,
            "duration_to": 100, "duration_back": 100, "airline": "VY", **autres}


def lire(*bruts):
    return vols.lire_vols(bruts, VILLES, JOUR)


class TestVols(unittest.TestCase):
    def setUp(self):
        reglages = {"departs": ["PAR"], "baisse": 40, "alertes": 3, "escales": 1, "prixmax": 500, "nuitsmin": 1, "nuitsmax": 20}
        p = patch.dict(vols.R, reglages)
        p.start()
        self.addCleanup(p.stop)

    def test_lecture_et_doublons(self):
        r = lire(brut(50), brut(30), brut(80, retour="2027-03-17T10:00:00+01:00"),
                 brut(5, aller="2027-01-01T10:00:00+01:00"), brut(4, retour=None), brut(3, vers="???"))
        self.assertEqual([(v["cle"], v["prix"], v["nuits"]) for v in r], [("PAR-BCN-1", 30, 3), ("PAR-BCN-7", 80, 7)])

    def test_nuits_comptees_depuis_l_arrivee_locale(self):
        v = lire(brut(700, aller="2027-02-03T10:00:00+01:00", retour="2027-02-17T02:00:00+09:00", duration_to=900))[0]
        self.assertEqual((v["arrivee"], v["nuits"]), ("2027-02-04", 13))

    def test_prix_habituel_du_trajet(self):
        for prix, jours, attendu in [(60, 7, 1), (61, 7, 0), (10, 6, 0)]:
            h = {"PAR-BCN-1": {(JOUR - timedelta(days=i)).isoformat(): 100 for i in range(1, jours + 1)},
                 "VIEUX": {"2026-01-01": 1}}
            self.assertEqual(len(vols.analyser(lire(brut(prix)), h, JOUR)), attendu)
            self.assertEqual(h["PAR-BCN-1"][JOUR.isoformat()], prix)
            self.assertNotIn("VIEUX", h)

    def test_mediane_de_la_destination_sans_historique(self):
        def vol(cle, prix):
            return {**lire(brut(prix))[0], "cle": cle}
        lot = [vol(f"X{i}-BCN-1", 100) for i in range(7)] + [vol("PAR-BCN-1", 60)]
        plans = vols.analyser(lot, {}, JOUR)
        self.assertEqual([(p["prix"], p["reference"], p["source"]) for p in plans], [(60, 100, "destination")])
        self.assertEqual(vols.analyser(lot[1:], {}, JOUR), [])

    def test_alertes_filtrees_et_sans_doublon(self):
        def plan(prix, vers="BCN", **autres):
            return {**lire(brut(prix))[0], "vers": vers, "reference": 1000, **autres}
        hier = {"BCN": {"jour": "2027-01-18", "prix": 40}}
        self.assertEqual(vols.a_envoyer([plan(40)], hier, JOUR, VILLES), [])
        self.assertEqual(len(vols.a_envoyer([plan(35), plan(30)], hier, JOUR, VILLES)), 1)
        self.assertEqual(len(vols.a_envoyer([plan(40)], hier, JOUR + timedelta(days=10), VILLES)), 1)
        for refuse in [plan(501), plan(40, escalesRetour=2), plan(40, nuits=21),
                       plan(40, de="LIL", reference=100)]:  # 40 € + 51 € pour aller à Lille : plus une promo
            self.assertEqual(vols.a_envoyer([refuse], {}, JOUR, VILLES), [])
        self.assertEqual(vols.a_envoyer([plan(40)], {}, JOUR, VILLES, hier), [])  # déjà écarté après contrôle
        self.assertEqual(vols.a_envoyer([plan(40)], {"BCN": {**hier["BCN"], "prix": 45}}, JOUR, VILLES, hier), [])
        deja = {"A": {"jour": JOUR.isoformat(), "prix": 1}}
        self.assertEqual(len(vols.a_envoyer([plan(40, v) for v in "BCDE"], deja, JOUR, VILLES)), 2)

    @patch.dict(vols.R, voyageurs=2)
    def test_lien_google(self):  # code vérifié à la main sur Google Flights
        v = {"aller": "2027-01-18T22:15", "retour": "2027-01-24T10:25", "aeroDe": "MRS", "aeroVers": "MLA"}
        self.assertIn("GhoSCjIwMjctMDEtMThqBRIDTVJTcgUSA01MQRoaEgoyMDI3LTAxLTI0agUSA01MQXIFEgNNUlNCAgEBSAGYAQE", vols.lien_google(v))

    @patch.dict(vols.R, voyageurs=2, escales=1, baisse=40, prixmax=500)
    def test_verifier(self):
        p = {**lire(brut(35))[0], "reference": 100, "source": "trajet", "acces": 0}

        def direct(prix, escales=0):
            return {"prix": prix, "escales": escales, "trajets": [{"aller": "2027-02-01T09:30", "compagnie": "Ryanair"}]}

        def avec(*lot):
            with patch("vols.get_json", return_value={"vols": list(lot)}):
                return vols.verifier(p)
        self.assertIsNone(avec(direct(130)))  # 65 € par personne au lieu de 35 : plus une bonne affaire
        self.assertIsNone(avec())
        self.assertIsNone(avec(direct(60, 2)))  # trop d'escales
        ok = avec(direct(130), direct(90))
        self.assertEqual(ok["prix"], 45)
        texte = vols.message(ok, VILLES, {}, {})
        self.assertIn("Prix vérifié", texte)
        self.assertIn("Ryanair", texte)
        with patch("vols.get_json", side_effect=RuntimeError("panne")):
            self.assertIn("non vérifié", vols.message(vols.verifier(p), VILLES, {}, {}))

    def test_message_echappe(self):
        p = {**lire(brut(60))[0], "reference": 100, "source": "trajet", "acces": 0}
        m = vols.message(p, {**VILLES, "BCN": ["<b>&", "ES", 0, 0]}, {}, {})
        self.assertIn("&lt;b&gt;&amp;", m)
        self.assertIn("-40%", m)
        with patch.dict(vols.R, voyageurs=2):
            self.assertIn("Soit 120 € pour 2", vols.message(p, VILLES, {}, {}))
        with patch.dict(vols.R, voyageurs=1):
            self.assertNotIn("Soit", vols.message(p, VILLES, {}, {}))

    def test_aeroports_proches(self):
        self.assertAlmostEqual(vols.distance_km(VILLES["PAR"], VILLES["LIL"]), 203, delta=3)
        with patch.dict(vols.R, departs=["PAR"], rayon=300):
            self.assertEqual(vols.departs_proches(VILLES), ["LIL", "PAR"])

    @patch.dict(vols.R, mois=6)
    def test_mois_passe_l_annee(self):
        self.assertEqual(vols.premiers_du_mois(date(2026, 12, 26))[:2], ["2026-12-01", "2027-01-01"])


class TestCommandes(unittest.TestCase):
    def setUp(self):
        self.villes = {**VILLES, "BLA": ["Barcelone", "VE", 10.1, -64.7], "OSA": ["Ōsaka", "JP", 34.7, 135.5]}
        self.r = {**vols.R, "departs": ["PAR"], "rayon": 300, "baisse": 40}

    def test_changements(self):
        for t in ["/departs osaka, bcn, Paris", "/rayon@MonBot 250", "/baisse 30", "/escales 0"]:
            vols.appliquer(t, self.r, self.villes)
        self.assertEqual(self.r, {**vols.R, "departs": ["OSA", "BCN", "PAR"], "rayon": 250, "baisse": 30, "escales": 0})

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
