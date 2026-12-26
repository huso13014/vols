"""Envoie une alerte Telegram discrète quand un workflow GitHub Actions échoue."""
import json
import os
from urllib.request import Request, urlopen


def notifier(texte):
    token, chat_id = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return False
    params = {"chat_id": chat_id, "text": texte, "link_preview_options": {"is_disabled": True}}
    request = Request(f"https://api.telegram.org/bot{token}/sendMessage",
                      json.dumps(params).encode(), {"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=30) as reponse:
            resultat = json.load(reponse)
    except Exception:
        # Ne jamais inclure l'URL contenant le jeton dans les logs.
        raise RuntimeError("Notification Telegram impossible") from None
    if not isinstance(resultat, dict) or not resultat.get("ok"):
        raise RuntimeError("Telegram a refusé la notification")
    return True


def message_echec():
    base = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    depot, run = os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GITHUB_RUN_ID", "")
    lien = f"{base}/{depot}/actions/runs/{run}" if depot and run else ""
    return "⚠️ Échec du workflow Vols pas chers" + (f"\n{lien}" if lien else "")


if __name__ == "__main__":
    notifier(message_echec())
