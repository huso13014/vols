# Nos vols pas chers

Trois fois par jour, relève les aller-retours et aller simple les moins chers, envoie les grosses baisses d’aller-retour sur Telegram et met à jour une page de recherche (type de voyage, durée, dates, budget, aéroports proches ou choix manuel, hôtel).

## Installation

1. **Réglages de départ** : Marseille et 400 km autour. Tu pourras tout changer depuis Telegram.
2. **GitHub** : crée un dépôt **public** (nécessaire pour la page gratuite) et mets-y tous les fichiers, y compris le dossier `.github`.
3. **Page web** : Settings → Pages → Deploy from a branch → `main`, dossier `/docs`. L'adresse sera `https://TON-PSEUDO.github.io/NOM-DU-DEPOT/`. Elle affiche « Pas encore de données » jusqu'au premier relevé.
4. **Clé des vols** : crée un compte sur travelpayouts.com, donne l'adresse de ta page web quand il demande ton site, rejoins le programme Aviasales, puis copie le jeton dans Profile → API token.
5. **Bot Telegram** : écris à `@BotFather`, envoie `/newbot` et copie le jeton reçu.
6. **Groupe Telegram** : crée un groupe avec tes amis, ajoute le bot et envoie `/start` dans le groupe. Ouvre ensuite `https://api.telegram.org/bot<TON_JETON>/getUpdates` dans ton navigateur et copie le nombre après `"chat":{"id":` (avec le signe moins).
7. **Clés secrètes** : dans Settings → Secrets and variables → Actions, ajoute `TRAVELPAYOUTS_TOKEN`, `TELEGRAM_TOKEN` et `TELEGRAM_CHAT_ID`. Ne les écris jamais dans un fichier. Pour limiter les commandes aux administrateurs, ajoute aussi `TELEGRAM_ADMIN_IDS` avec leurs IDs Telegram séparés par des virgules ; sans cette variable, le bot conserve le comportement « groupe uniquement ».
8. **Premier lancement** : onglet Actions → Vols pas chers → Run workflow.

La page et les alertes marchent dès le premier lancement. Un prix est comparé à la médiane des prix vers la même destination, puis au prix habituel du trajet après 7 jours de relevés. Pour un aéroport éloigné, l'alerte ajoute le trajet estimé (`COUT_KM` dans `vols.py`).

Le prix de l'hôtel est une estimation faite avec le budget par nuit que tu indiques. Le lien ouvre Booking aux mêmes dates pour voir les vrais prix.

## Prix vérifiés

Avant chaque alerte, le bot contrôle le prix sur Google Flights avec la fonction Netlify (4 contrôles d'alertes et 3 suivis par jour au maximum, soit 217 recherches par mois sur les 250 gratuites). Si le vol n'est plus une bonne affaire, rien n'est envoyé. Si le service est en panne, l'alerte part avec « Prix non vérifié ».

## Changer les réglages depuis Telegram

Envoie ces commandes dans le groupe. Le bot répond en général en 10 à 30 minutes, puis relance une recherche si un réglage a changé.

| Commande | Effet |
|---|---|
| `/reglages` | Voir les réglages |
| `/departs Marseille, Paris` | Villes de départ (5 max, remplace la liste) |
| `/rayon 400` | Distance des aéroports proches, en km (0 à 600) |
| `/baisse 40` | Baisse minimum pour une alerte, en % |
| `/escales 1` | Escales maximum dans les alertes (0 = direct, 3 max) |
| `/prixmax 800` | Prix maximum du vol dans les alertes, en € |
| `/nuitsmin 3` et `/nuitsmax 14` | Durée du séjour dans les alertes |
| `/suivre Tokyo, Osaka` | Suivre des destinations, dates libres : un prix en direct par jour, message si ça baisse de 5 %, et un point par semaine |
| `/suivre Tokyo 10/04/2027 24/04/2027` | Suivre une destination à des dates précises |
| `/arreter Tokyo` | Arrêter un suivi |
| `/weekend 100` | Une alerte week-end par jour sous ce prix, trajet jusqu'à l'aéroport compris (0 = non) |
| `/alertes 3` | Nombre maximum d'alertes par jour (0 = pause) |
| `/voyageurs 2` | Nombre de personnes pour les liens |
| `/mois 6` | Nombre de mois surveillés |

Tous les membres du groupe peuvent changer les réglages. Les messages venant d'ailleurs sont ignorés.

## Créer mon voyage

`voyage.html` part d'un budget et propose des voyages complets (vol, hôtel, déplacements, repas, visites, visa).

- `guide.py` : prix estimés et lieux des 30 villes proposées. Après une modification, lancer `python guide.py`.
- `visas.py` : règles d'entrée par passeport, mises à jour à chaque relevé. Les prix et délais des visas (`FRAIS`) sont écrits à la main : à revoir de temps en temps.

## Pages du site

- `docs/index.html` : atlas interactif avec globe, zoom et carnet de bord.
- `docs/recherche.html` : recherche classique de vols avec les choix aller simple/aller-retour, les aéroports exacts ou autour de la ville, et tous les filtres ; les filtres, dates et aéroports sont partageables via l’URL. Les aller simple sont lus dans `docs/donnees-aller-simple.json`, séparément de l’atlas et de l’assistant qui restent centrés sur les aller-retour. La page précise que les prix Travelpayouts sont un échantillon et propose une recherche exhaustive via Google Flights ou Skyscanner avec les filtres choisis.
- `docs/globe.html` : redirection vers l'atlas pour conserver les anciens liens.

## Recherche en direct avec SerpApi et Netlify

Travelpayouts ne connaît que les prix cherchés récemment par d'autres personnes : certains trajets, comme Marseille → Gaziantep, n'y sont pas. La recherche en direct comble ce manque. Le site reste sur GitHub Pages ; Netlify héberge seulement la fonction `netlify/functions/recherche-vols.js`, qui garde la clé secrète.

1. Crée un compte SerpApi (250 recherches gratuites par mois fin 2026) et copie la clé.
2. Crée un site Netlify à partir de ce dépôt GitHub. `netlify.toml` évite une mise en ligne à chaque relevé, sinon le quota gratuit serait vidé.
3. Dans Netlify → **Environment variables**, ajoute `SERPAPI_API_KEY`. Ne l'écris jamais dans un fichier.
4. Mets l'adresse de la fonction dans `SERVICE_LIVE` (`docs/commun.js`). Tant qu'elle est vide, le panneau « Vols en direct » reste caché.

`docs/aeroports.json` donne les aéroports des villes qui ont un code à part (Osaka : KIX, ITM, UKB), car Google refuse les codes de ville.

Tests avec des réponses simulées : `node test_recherche_live.js`.
