import unittest
from unittest.mock import call, patch

import vols


class TestRateLimiter(unittest.TestCase):
    def test_intervalle_partage_entre_les_appels(self):
        limiteur = vols.RateLimiter(60)  # une requête par seconde
        with patch("vols.monotonic", return_value=0), patch("vols.sleep") as sommeil:
            limiteur.attendre()
            limiteur.attendre()
            limiteur.attendre()
        self.assertEqual(sommeil.call_args_list, [call(1), call(2)])

    def test_chercher_page_utilise_le_limiteur_global(self):
        with patch("vols.LIMITATEUR.attendre") as attendre, \
                patch("vols.get_json", return_value={"success": True, "data": []}):
            self.assertEqual(vols.chercher_page("PAR", "2027-01", True, "token"), [])
        attendre.assert_called_once_with()

    def test_debit_positif(self):
        with self.assertRaises(ValueError):
            vols.RateLimiter(0)


if __name__ == "__main__":
    unittest.main()
