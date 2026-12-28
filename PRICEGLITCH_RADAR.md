# PriceGlitch Radar — recherche gratuite

Scanner distinct du Vinted Sniper, lancé toutes les 5 minutes via GitHub Actions.

## Recherche découverte
Il lit des flux RSS publics configurés dans `priceglitch_sources.json` (Dealabs et communautés Reddit de bons plans par défaut), repère les publications mentionnant deals, promotions ou erreurs de prix, puis envoie une alerte Telegram avec le titre, le prix cité si présent et le lien vers la source.

Il continue aussi de vérifier les URL produits facultatives dans `priceglitch_watchlist.json`, en lisant les données structurées du HTML et en comparant au prix de référence.

## Réglages
Seuils par défaut pour les URL suivies : 40 % et 100 € d'écart. Les flux communautaires alertent sur les posts pertinents sans prétendre prouver une erreur de prix. Ajoute ou retire les flux dans le JSON.

Secrets GitHub utilisés : `TELEGRAM_BOT_TOKEN` et `TELEGRAM_CHAT_ID`, les mêmes que Vinted Sniper.

## Limites / transparence
Cette version gratuite ne scrute pas littéralement tous les sites Internet ni tout le catalogue Amazon. Elle découvre des deals via des flux publics/communautaires, puis vérifie les pages produit ajoutées. Les flux peuvent avoir un retard, certains sites bloquent les requêtes GitHub, et une erreur de prix peut être corrigée rapidement. Les alertes RSS sont des pistes à vérifier, pas une garantie d'erreur ni d'achat honoré.
