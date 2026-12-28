# LEGO Technic Deal Radar

Scanner indépendant de PriceGlitch Radar et Vinted Sniper. Il utilise les pages publiques de recherche Vinted comme source prioritaire, avec Bing RSS en secours. Aucun service de recherche payant ni nouvelle clé API n'est requis.

## Fréquence et charge réseau

- GitHub Actions lance le scanner toutes les 5 minutes.
- Les recherches Vinted sont réparties en 3 lots : 3 références sont consultées par exécution, puis le lot suivant au prochain passage. Les 9 références sont donc revisitées environ toutes les 15 minutes.
- Les recherches Vinted sont triées par nouveautés (order=newest_first) et limitées à 40 annonces examinées par page.
- Bing RSS est une source secondaire interrogée au maximum toutes les 30 minutes. Les flux Google News ont été retirés car ils retournaient des erreurs HTTP 429 (Too Many Requests).
- Les annonces sans prix lisible ne sont pas marquées définitivement comme vues : elles peuvent être réévaluées au passage suivant.
- L'historique de déduplication est conservé pendant 21 jours pour éviter une croissance illimitée du fichier.

## Sets ciblés et alertes

Whitelist de grosses références Technic :
- 42115 Lamborghini Sián FKP 37 — 3 696 pièces
- 42083 Bugatti Chiron — 3 599 pièces
- 42143 Ferrari Daytona SP3 — 3 778 pièces
- 42172 McLaren P1 — 3 893 pièces
- 42056 Porsche 911 GT3 RS — 2 704 pièces
- 42100 Liebherr R 9800 — 4 108 pièces
- 42131 Cat D11 Bulldozer — 3 854 pièces
- 42146 Liebherr LR 11000 — 2 883 pièces
- 42110 Land Rover Defender — 2 573 pièces
- 42177 Mercedes-Benz G 500 — 2 891 pièces

Filtres par défaut :
- 2 500 pièces minimum.
- Prix annonce de 120 € maximum.
- Écart brut théorique minimum de 150 € par rapport au prix neuf historique indicatif du set.
- Maximum 2 alertes par exécution et 5 alertes par jour.
- Exclusion, autant que possible, des annonces de compatibles, clones, pièces seules, boîtes vides ou notices seules.

Les correspondances sont faites à partir du numéro de set ou de son nom de modèle. Le prix est extrait des éléments de prix de la carte Vinted, puis du texte de la carte en secours. Les logs distinguent les références reconnues, les prix lus, les annonces éligibles, les doublons et les erreurs réseau.

## Tests

Le workflow exécute py_compile et unittest sur test_lego_technic_radar.py avant le scan. Les tests vérifient les formats de prix en français, les références et alias de modèles, l'absence de correspondance sur les annonces génériques et la rotation des recherches.

## Limites à garder en tête

La page publique Vinted peut évoluer, nécessiter du JavaScript, ou limiter certaines requêtes. Le scanner ne contourne ni connexion, CAPTCHA, ni mesure anti-bot. Un run vert signifie que le programme s'est exécuté et que les tests passent, pas que toutes les annonces Vinted ont été parcourues.

Le « prix neuf historique » est une référence indicative, pas la valeur actuelle du marché de l'occasion. L'écart affiché n'est pas un bénéfice garanti. Avant achat, vérifie l'authenticité, la complétude, l'état, les ventes réellement conclues, les frais et la livraison.
