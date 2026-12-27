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
        reglages = {"departs": ["PAR"], "baisse": 40, "alertes": 3, "escales": 1, "prixmax": 500, "nuitsmin": 1, "nuitsmax": 20,
                    "weekend": 100, "suivis": {}}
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
            return {"prix": prix, "escales": escales, "trajets": [{"de": "ORY", "vers": "BCN", "aller": "2027-02-01T09:30",
                                                                     "arrivee": "2027-02-01T11:00", "compagnie": "Ryanair"}]}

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

    @patch.dict(vols.R, voyageurs=2)
    def test_weekend(self):
        vols_lus = lire(brut(90, aller="2027-03-12T18:00:00+01:00", retour="2027-03-14T20:00:00+01:00"),  # vendredi au dimanche
                        brut(20))  # mercredi au samedi
        p = vols.weekend_a_envoyer(vols_lus, {}, {}, JOUR, VILLES)
        self.assertEqual(p["prix"], 90)
        self.assertIn("🎒", vols.message(p, VILLES, {}, {}))
        deja = {"XXX": {"jour": JOUR.isoformat(), "prix": 50, "weekend": True}}
        self.assertIsNone(vols.weekend_a_envoyer(vols_lus, deja, {}, JOUR, VILLES))  # un par jour
        with patch.dict(vols.R, weekend=80):
            self.assertIsNone(vols.weekend_a_envoyer(vols_lus, {}, {}, JOUR, VILLES))

    @patch.dict(vols.R, voyageurs=2, suivis={"BCN": None})
    def test_suivi(self):
        relevés, suivis, envoyes = lire(brut(50)), {}, []

        def passage(prix, jours):
            leg = {"de": "ORY", "vers": "BCN", "aller": "2027-03-10T09:30", "arrivee": "2027-03-10T11:00", "compagnie": "Vueling"}
            with patch("vols.get_json", return_value={"vols": [{"prix": prix * 2, "escales": 0, "trajets": [leg]}] if prix else []}) as g:
                vols.suivre(relevés, suivis, JOUR + timedelta(days=jours), VILLES, envoyes.append)
            return len(envoyes), g.call_count
        self.assertEqual(passage(100, 0), (1, 1))  # premier message
        self.assertEqual(passage(10, 0), (1, 0))  # une seule recherche par jour
        self.assertEqual(passage(98, 1), (1, 1))  # baisse trop faible
        self.assertEqual(passage(80, 2), (2, 1))
        self.assertIn("20 € de moins", vols.message(envoyes[1], VILLES, {}, {}))
        self.assertEqual(passage(0, 3), (2, 1))  # aucun vol ces jours-là
        self.assertEqual(passage(120, 9), (3, 1))  # point de la semaine, même si le prix a monté
        with patch.dict(vols.R, suivis={}):
            passage(1, 10)
        self.assertEqual(suivis, {})

    def test_dates_a_tester(self):
        self.assertEqual(vols.dates_a_tester("BCN", lire(brut(50)), 0, JOUR, VILLES), ("2027-03-10", "2027-03-13"))
        dates = {vols.dates_a_tester("BCN", [], t, JOUR, VILLES)[0][:7] for t in range(6)}
        self.assertGreaterEqual(len(dates), 5)  # sans prix relevé, on parcourt les mois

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

    def test_suivre_et_arreter(self):
        self.r["suivis"] = {}
        self.assertIn("Ōsaka", vols.appliquer("/suivre osaka, lille", self.r, self.villes))
        self.assertEqual(self.r["suivis"], {"OSA": None, "LIL": None})
        vols.appliquer("/suivre BCN 10/04/2099 24/04/2099", self.r, self.villes)
        self.assertEqual(self.r["suivis"]["BCN"], ["2099-04-10", "2099-04-24"])
        for t in ("/suivre BCN 24/04/2099 10/04/2099", "/suivre BCN 31/02/2099 10/04/2099", "/suivre BCN 10/04/2099", "/suivre"):
            avant = dict(self.r)
            self.assertNotIn("Suivis :", vols.appliquer(t, self.r, self.villes))
            self.assertEqual(self.r, avant)
        vols.appliquer("/arreter BCN", self.r, self.villes)
        self.assertEqual(self.r["suivis"], {"OSA": None, "LIL": None})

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
