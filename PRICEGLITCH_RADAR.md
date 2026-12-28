# PriceGlitch Radar

Un scanner indépendant du Vinted Sniper, dans le même dépôt GitHub. Son workflow est séparé et ne modifie pas le scanner Vinted.

## Ce qu'il fait
- Exécute une vérification automatique toutes les 5 minutes (et peut être lancé manuellement).
- Surveille les URL produit que tu ajoutes dans `priceglitch_watchlist.json`.
- Lit le prix exposé dans les données structurées e-commerce (JSON-LD) ou les métadonnées prix courantes du HTML.
- Compare le prix au prix de référence que tu renseignes.
- Envoie une alerte Telegram si la baisse atteint par défaut **40 % et 100 € d'économie**.
- Mémorise les prix et évite de répéter la même alerte pour le même prix.

## Configuration
Dans `priceglitch_watchlist.json`, remplace l'exemple par des pages produit réelles :

```json
[
  {
    "name": "DJI modèle précis",
    "url": "https://www.amazon.fr/dp/ASIN",
    "reference_price_eur": 699,
    "min_drop_percent": 40,
    "min_saving_eur": 100
  }
]
```

Le prix de référence doit correspondre au prix habituel / prix public crédible, pas à un prix barré artificiellement gonflé. Tu peux définir des seuils spécifiques à chaque produit.

Les secrets GitHub existants `TELEGRAM_BOT_TOKEN` et `TELEGRAM_CHAT_ID` sont réutilisés. Aucun secret supplémentaire n'est nécessaire.

## Limites importantes
Ce prototype ne recherche pas automatiquement l'ensemble du catalogue Amazon ou de tout le web : il surveille une liste d'URL produit que tu lui fournis. Les sites peuvent bloquer les requêtes GitHub Actions, cacher le prix au HTML ou servir un prix personnalisé / vendeur tiers. Dans ces cas, le scan le signale sans inventer de prix. Une alerte indique un prix inhabituel à vérifier, pas la preuve d'une erreur de prix ni la garantie que la commande sera honorée.

## Lancer un test
GitHub → Actions → **PriceGlitch Radar scan** → Run workflow.
