# LEGO Technic Deal Radar

Scanner indépendant de PriceGlitch Radar et Vinted Sniper. Il utilise uniquement des flux RSS publics (Google News/Bing), sans Search API payante ni nouvelle clé. GitHub Actions le lance toutes les 15 minutes et réutilise les secrets Telegram déjà configurés.

## Cible
- LEGO Technic, principalement voitures et sets de références 420xx/421xx/422xx.
- Résultats publiés dans les dernières 24 heures.
- Prix mentionné jusqu'à 120 € (réglable dans le workflow).
- Maximum 2 alertes par scan et 5 par jour, avec image si la page en fournit une.
- Les annonces compatibles, copies, pièces seules ou boîtes/notice seules sont filtrées autant que possible.

## Important
Ce scanner découvre des pistes via les résultats indexés, pas toutes les annonces Vinted/Leboncoin en direct. Les flux RSS peuvent ne pas exposer toutes les annonces ou leurs prix/dates. Les alertes ne certifient ni authenticité, ni complétude, ni marge. Avant achat, compare la référence exacte et les ventes conclues, puis compte frais, livraison et temps de revente. Respecte les règles des plateformes et n'automatise pas l'achat.
