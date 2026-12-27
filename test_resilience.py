import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import vols


class Reponse:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.data).encode("utf-8")


class TestResilience(unittest.TestCase):
    def test_retry_apres_erreur_temporaire(self):
        appels = []

        def faux_urlopen(request, timeout):
            appels.append(request)
            if len(appels) < 3:
                raise URLError("temporaire")
            return Reponse({"ok": True})

        with patch("vols.urlopen", side_effect=faux_urlopen), patch("vols.sleep") as sommeil:
            self.assertEqual(vols.get_json("https://example.test", attempts=3), {"ok": True})
        self.assertEqual(len(appels), 3)
        self.assertEqual(sommeil.call_count, 2)

    def test_pas_de_retry_sur_401(self):
        erreur = HTTPError("https://example.test", 401, "unauthorized", {}, None)
        with patch("vols.urlopen", side_effect=erreur) as appel, patch("vols.sleep") as sommeil:
            with self.assertRaisesRegex(RuntimeError, "401"):
                vols.get_json("https://example.test", attempts=4)
        self.assertEqual(appel.call_count, 1)
        sommeil.assert_not_called()

    def test_erreur_telegram_ne_fuite_pas_du_jeton(self):
        with patch.dict("os.environ", {"TELEGRAM_TOKEN": "jeton-secret"}), \
                patch("vols.get_json", return_value={"ok": False, "description": "refus"}):
            with self.assertRaises(RuntimeError) as contexte:
                vols.telegram("sendMessage", text="test")
        self.assertNotIn("jeton-secret", str(contexte.exception))
        self.assertIn("refus", str(contexte.exception))

    def test_seuls_les_administrateurs_peuvent_commander(self):
        recus = [
            {"update_id": 1, "message": {"chat": {"id": -1}, "from": {"id": 99}, "text": "/rayon 100"}},
            {"update_id": 2, "message": {"chat": {"id": -1}, "from": {"id": 42}, "text": "/rayon 200"}},
        ]
        villes = {"MRS": ["Marseille", "FR", 43.3, 5.4]}

        def faux_telegram(methode, **params):
            if methode == "getUpdates" and "offset" not in params:
                return recus
            return True

        with tempfile.TemporaryDirectory() as dossier, \
                patch.dict(vols.R, {"rayon": 400}), \
                patch.dict("os.environ", {"TELEGRAM_CHAT_ID": "-1", "TELEGRAM_ADMIN_IDS": "42"}), \
                patch("vols.charger_villes", return_value=villes), \
                patch("vols.REGLAGES", Path(dossier) / "reglages.json"), \
                patch("vols.telegram", side_effect=faux_telegram):
            self.assertTrue(vols.lire_commandes())
            self.assertEqual(vols.R["rayon"], 200)

    def test_releve_en_retard(self):
        maj = datetime.fromisoformat("2026-12-27T06:17+00:00")
        with tempfile.TemporaryDirectory() as dossier, patch("vols.DONNEES", Path(dossier) / "donnees.json"):
            self.assertTrue(vols.releve_en_retard(maj))
            vols.DONNEES.write_text(json.dumps({"maj": maj.isoformat()}), "utf-8")
            self.assertFalse(vols.releve_en_retard(maj + timedelta(hours=5)))
            self.assertTrue(vols.releve_en_retard(maj + timedelta(hours=9)))


if __name__ == "__main__":
    unittest.main()
