import unittest
from datetime import date

from visas import croiser, regle


class Visas(unittest.TestCase):
    def test_regle_la_plus_stricte(self):
        self.assertEqual(regle("F", "F", "MA"), "F")
        self.assertEqual(regle("T", "F", "CA"), "t")
        self.assertEqual(regle("F", "R", "XX"), "r")
        self.assertEqual(regle("E", "F", "US"), "t")
        self.assertEqual(regle(None, None, "XX"), "?")

    def test_croiser(self):
        m = {"FR": {"GB": {"type": "eta", "days": 180}, "KR": {"type": "eta", "days": 90}}}
        l = [["Passport", "GB", "KR", "ES"], ["FR", "eta", "eta", "visa_free"]]
        r = croiser(m, l, date(2026, 12, 26))
        self.assertEqual(r["pays"], ["ES", "GB", "KR"])
        self.assertEqual(r["passeports"]["FR"], ["fTF", [0, 180, 90]])
        self.assertEqual(croiser(m, l, date(2028, 1, 1))["passeports"]["FR"][0], "fTT")


if __name__ == "__main__":
    unittest.main()
