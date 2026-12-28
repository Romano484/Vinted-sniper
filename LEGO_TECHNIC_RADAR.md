# LEGO Technic Deal Radar — gros sets à forte décote

Scanner indépendant de PriceGlitch Radar et Vinted Sniper. Utilise uniquement les flux RSS publics Google News/Bing, sans Search API payante ni nouvelle clé. GitHub Actions le lance toutes les 15 minutes et réutilise les secrets Telegram existants.

## Filtrage strict
- Whitelist de grosses références Technic : Lamborghini Sián 42115, Bugatti Chiron 42083, Ferrari Daytona SP3 42143, McLaren P1 42172, Porsche GT3 RS 42056, Liebherr R 9800 42100, Cat D11 42131, Liebherr LR 11000 42146, Land Rover Defender 42110 et Mercedes G 500 42177.
- 2 500 pièces minimum (configurable).
- Annonce avec prix explicite maximum 120 €.
- Écart brut minimum de 150 € par rapport à une référence historique du prix neuf du set (configurable).
- Dernières 24 h, maximum 2 alertes par scan et 5 par jour.
- Exclut autant que possible clones, compatibles, pièces seules et boîte/notice seules.
- Message Telegram indique référence, nom, pièces, prix trouvé, prix neuf de référence, écart brut et lien.

## Limites importantes
L'écart affiché est une différence par rapport à un prix neuf historique, pas une marge de revente garantie. Pour calculer une vraie marge, vérifier les ventes réellement conclues du set complet/authentique et déduire frais de plateforme, livraison et éventuels manques. Le radar repère les résultats indexés dans les RSS, il ne parcourt pas toutes les annonces Vinted/Leboncoin en direct : il peut donc rater des annonces.