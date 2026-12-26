import json
import unittest
from unittest.mock import patch

import notify_failure


class Reponse:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.data).encode("utf-8")


class TestNotification(unittest.TestCase):
    def test_pas_de_secrets_pas_d_appel(self):
        with patch.dict("os.environ", {}, clear=True), patch("notify_failure.urlopen") as appel:
            self.assertFalse(notify_failure.notifier("test"))
        appel.assert_not_called()

    def test_notification_succes(self):
        with patch.dict("os.environ", {"TELEGRAM_TOKEN": "secret", "TELEGRAM_CHAT_ID": "-1"}, clear=True), \
                patch("notify_failure.urlopen", return_value=Reponse({"ok": True})) as appel:
            self.assertTrue(notify_failure.notifier("Échec du test"))
        params = json.loads(appel.call_args.args[0].data)
        self.assertEqual(params["chat_id"], "-1")
        self.assertEqual(params["text"], "Échec du test")

    def test_refus_ne_fuite_pas_du_jeton(self):
        with patch.dict("os.environ", {"TELEGRAM_TOKEN": "secret", "TELEGRAM_CHAT_ID": "-1"}, clear=True), \
                patch("notify_failure.urlopen", return_value=Reponse({"ok": False})):
            with self.assertRaises(RuntimeError) as contexte:
                notify_failure.notifier("test")
        self.assertNotIn("secret", str(contexte.exception))

    def test_lien_du_run(self):
        with patch.dict("os.environ", {"GITHUB_SERVER_URL": "https://github.com",
                                       "GITHUB_REPOSITORY": "owner/repo", "GITHUB_RUN_ID": "123"}, clear=True):
            self.assertIn("https://github.com/owner/repo/actions/runs/123", notify_failure.message_echec())


if __name__ == "__main__":
    unittest.main()
