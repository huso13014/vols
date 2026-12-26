import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import vols
from storage import write_json_atomic, write_text_atomic


class TestStorage(unittest.TestCase):
    def test_json_atomique(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "donnees.json"
            write_json_atomic(chemin, {"ville": "São Paulo"}, separators=(",", ":"))
            self.assertEqual(json.loads(chemin.read_text("utf-8")), {"ville": "São Paulo"})
            self.assertEqual(list(Path(dossier).iterdir()), [chemin])

    def test_ancien_fichier_conserve_si_echec(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "reglages.json"
            chemin.write_text("ancien", "utf-8")
            with patch("storage.os.replace", side_effect=OSError("crash")):
                with self.assertRaises(OSError):
                    write_text_atomic(chemin, "nouveau")
            self.assertEqual(chemin.read_text("utf-8"), "ancien")
            self.assertEqual(list(Path(dossier).iterdir()), [chemin])


class TestReglages(unittest.TestCase):
    def setUp(self):
        self.reglages = dict(vols.R)
        self.villes = {"MRS": ["Marseille", "FR", 43.3, 5.4]}

    def test_coherence_du_sejour(self):
        self.reglages.update(nuitsmin=35, nuitsmax=1)
        with self.assertRaisesRegex(ValueError, "nuitsmin"):
            vols.validate_reglages(self.reglages)

    def test_commande_invalide_annule_tout(self):
        self.reglages["nuitsmin"] = 35
        avant = dict(self.reglages)
        reponse = vols.appliquer("/nuitsmax 1", self.reglages, self.villes)
        self.assertIn("nuitsmin", reponse)
        self.assertEqual(self.reglages, avant)

    def test_types_et_departs(self):
        self.reglages["voyageurs"] = True
        self.reglages["departs"] = ["MRS", "MRS"]
        with self.assertRaises(ValueError):
            vols.validate_reglages(self.reglages, self.villes)


if __name__ == "__main__":
    unittest.main()
