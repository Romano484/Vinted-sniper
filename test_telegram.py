import os
import requests

token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

if not token or not chat_id:
    raise SystemExit("Secrets manquants : TELEGRAM_BOT_TOKEN et/ou TELEGRAM_CHAT_ID")

url = f"https://api.telegram.org/bot{token}/sendMessage"
response = requests.post(
    url,
    data={"chat_id": chat_id, "text": "✅ Test Vinted Sniper : Telegram fonctionne !"},
    timeout=20,
)
try:
    result = response.json()
except ValueError:
    result = {}

if response.status_code != 200 or not result.get("ok"):
    # Never print the token or request URL.
    raise SystemExit(f"Échec Telegram (HTTP {response.status_code}) : {result.get('description', 'réponse API invalide')}")

print("Message de test envoyé avec succès.")
