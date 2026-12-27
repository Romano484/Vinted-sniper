# Vinted Sniper Électronique — version hébergement web

Cette version est prête à être déployée sur Streamlit Community Cloud et consultée depuis Safari sur iPad.

## Déploiement (gratuit, sous réserve des limites du service)
1. Crée un compte GitHub si tu n'en as pas.
2. Crée un dépôt GitHub privé nommé `vinted-sniper`.
3. Dépose `app.py` et `requirements.txt` dans ce dépôt.
4. Ouvre https://share.streamlit.io/ et connecte ton compte GitHub.
5. Choisis **New app**, ton dépôt, la branche `main` et le fichier `app.py`, puis déploie.
6. Une URL web sera fournie. Ouvre-la sur ton iPad dans Safari et ajoute-la à l'écran d'accueil si tu veux un raccourci.

## Configurer Telegram en sécurité
1. Dans Telegram, ouvre `@BotFather`, utilise `/newbot` et copie le token.
2. Démarre ton bot puis récupère ton Chat ID (par exemple via un bot utilitaire fiable ou l'API Telegram).
3. Dans les paramètres de l'app Streamlit hébergée, ouvre **Secrets** et ajoute :
   ```
   TELEGRAM_BOT_TOKEN = "TON_TOKEN"
   TELEGRAM_CHAT_ID = "TON_CHAT_ID"
   ```
4. Redémarre l'app et teste l'alerte depuis la barre latérale.

Ne publie jamais ton token dans un dépôt GitHub ou dans une capture d'écran.

## Fichiers
- `app.py` : interface web et analyse des annonces
- `requirements.txt` : dépendances Python

## Limites de cette version
- Elle n'effectue pas encore la collecte automatique sur Vinted.
- Les annonces sont saisies ou importées en CSV.
- Le stockage local du service gratuit peut être éphémère : exporte le CSV pour sauvegarder les données.
- Une surveillance réelle en continu nécessite une source de données autorisée, un collecteur planifié et un stockage persistant. Le service d'hébergement gratuit peut se mettre en veille et n'est pas garanti pour des alertes 24/7.
