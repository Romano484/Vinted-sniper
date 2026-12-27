# Prix de ventes réelles et alertes Vinted

## Source des prix de marché

Le scanner ne compare plus le prix Vinted au prix neuf ni aux annonces encore en vente. Il utilise des ventes conclues sur **eBay France (ebay.fr)** via CompSniper, un fournisseur tiers indépendant d'eBay.

Pour chaque modèle reconnu, il demande jusqu'à 240 ventes récentes, en occasion, auprès de vendeurs particuliers. Il retient les prix en EUR et la médiane des ventes valides des 90 derniers jours. Les ventes avec offre acceptée dont le prix final exact n'est pas communiqué sont écartées.

Cela donne un indicateur de revente basé sur des transactions réelles eBay.fr, pas un historique des ventes Vinted. Les modèles, l'état, la capacité, les accessoires et l'expédition doivent rester comparables. L'écart affiché est brut et n'est pas un bénéfice net.

## Activer la recherche des ventes

1. Créer un compte CompSniper : https://api.compsniper.com/
2. Depuis le tableau de bord CompSniper, créer/copier la clé API (elle commence par `cs_live_`).
3. Dans GitHub, ouvrir https://github.com/Romano484/Vinted-sniper/settings/secrets/actions
4. Cliquer sur **New repository secret** et créer exactement :
   - Name : `COMPSNIPER_API_KEY`
   - Secret : la clé API CompSniper
5. Ne jamais coller cette clé dans un fichier du dépôt, un message Telegram ou une capture d'écran.

Le plan gratuit CompSniper annonce 100 requêtes/mois (sans carte bancaire). Pour conserver une marge, le scanner s'impose un plafond local de 80 requêtes/mois, 3 nouvelles recherches maximum par jour, 1 recherche maximum par exécution et un cache de 14 jours par modèle. Le budget n'est pas dépassé par les scans automatiques. Les consultations des prix sont donc plus lentes que le scan Vinted ; les modèles déjà en cache restent immédiatement comparables.

## Critères d'alerte

Une annonce est envoyée uniquement si :
- le modèle précis est reconnu par le scanner ;
- au moins 5 ventes d'occasion comparables sont trouvées ;
- le modèle doit être reconnu de façon suffisamment précise ; les titres trop génériques sont ignorés ;
- la médiane des ventes eBay.fr est au moins 40 % au-dessus du prix Vinted ;
- l'écart brut médian est d'au moins 100 €.

Les annonces sans assez de ventes comparables sont ignorées plutôt que valorisées à partir d'une estimation fragile.

## Liens Telegram

Chaque alerte comporte un bouton **Ouvrir l'annonce Vinted** et jusqu'à deux boutons vers des ventes eBay comparables. Il n'est plus nécessaire de copier/coller les URL.

## Automatisation

Le workflow GitHub Actions est programmé toutes les 5 minutes (aux minutes 02, 07, 12, etc. en UTC) et peut également être lancé manuellement depuis l'onglet Actions. Ce décalage évite la minute 00, souvent chargée. GitHub précise néanmoins que les tâches planifiées peuvent être retardées ou, en cas de forte charge, ne pas démarrer exactement à l'heure prévue.

Workflow : https://github.com/Romano484/Vinted-sniper/blob/main/.github/workflows/vinted-sniper.yml
Scanner : https://github.com/Romano484/Vinted-sniper/blob/main/scanner.py
