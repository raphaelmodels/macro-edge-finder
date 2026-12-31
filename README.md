# Macro Edge Finder

Application locale qui classe les 28 paires G8, le S&P 500 et le Dow Jones à partir de données macro, de taux, de positionnement et de sentiment
récupérées en direct. Python seul, rien d'autre à installer.

## Installer sur Mac

1. Double-clique sur le zip téléchargé pour obtenir le dossier `edge-finder-v3` (dans Téléchargements).
2. Ouvre Terminal (Cmd + Espace, tape « Terminal », Entrée), colle cette ligne puis Entrée :

       python3 ~/Downloads/edge-finder-v3/app.py --installer

3. Une icône **Macro Edge Finder** apparaît sur le Bureau. Double-clique dessus.

Si Mac demande l'accès au dossier Téléchargements ou l'installation des « outils de ligne de commande », accepte.

Sans installation : `python3 ~/Downloads/edge-finder-v3/app.py` (Windows et Linux : `python3 app.py`).

L'app se ferme 15 min après la fermeture de la fenêtre, ou avec le bouton Quitter.

## Mises à jour

L'app installée vérifie ce dépôt à chaque ouverture et installe seule la dernière version. Pendant qu'elle tourne, elle
vérifie toutes les 30 minutes et affiche « Mettre à jour ». Une version qui ne démarre pas est refusée et l'ancienne
est gardée. Tes fiches, tes poids et ta clé ne sont jamais touchés.

Pour publier une version : modifier le code, augmenter `version` dans `release.json`, y décrire le changement dans
`notes`, puis pousser sur `main`.

## Le carnet

- **Ma semaine** : les grosses annonces jour par jour, ce qu'il te reste à faire, tes thèses en cours.
- **Annonces** : une fiche par annonce en trois temps. La veille (consensus, écart qui compte, ce qui est pricé, trois
  scénarios, plan), le jour J (réel, scénario déclenché, réactions), le bilan.
- **Thèses** : méthode BPCVE (biais, pricing, catalyseur, véhicule, exécution), avec biais bullish, neutre ou bearish,
  horizon, et comparaison avec les données.
- **Journal** : trades mesurés en R, statistiques par horizon, plan suivi ou non, avec ou sans thèse. Export CSV.
- **Weekly report** : rubriques à compléter, faits préremplis à la demande.

Tout est enregistré au fil de la frappe, sur ce Mac seulement
(`~/Library/Application Support/MacroEdgeFinder/edge.db`), avec une copie par jour dans `sauvegardes`, 14 jours gardés.
Export et restauration : « Réglages ».

## Les horizons

| Horizon | Critères des paires | Critères des indices |
|---|---|---|
| Court terme, jusqu'à 2 semaines | surprises, retail, régime de risque | surprises de croissance et d'inflation, VIX |
| Moyen terme, 2 semaines à 3 mois | écart taux / change, COT, saisonnalité | taux 2 ans, taux réel, crédit, COT, saisonnalité |
| Long terme, 3 mois et plus | politique monétaire, inflation, croissance, valeur | inflation, croissance, Fed (règles simples, hors score) |

Bullish à partir de +2,5, bearish à partir de −2,5. Ce découpage est un choix de conception, il n'est pas validé.

## Le score

Chaque donnée devient un z-score entre les 8 devises, puis score de la paire = devise de base − devise de cotation,
ajusté de la volatilité, de −10 (bearish) à +10 (bullish). Signaux concordants : les deux blocs vont dans le même sens.

| Bloc | Pilier | Poids | Calcul |
|---|---|---|---|
| Stratégique | Politique monétaire | 30 | 60 % niveau du taux directeur, 40 % dernier geste |
| | Inflation | 15 | inflation annuelle moins cible (au-dessus = banque centrale plus dure) |
| | Croissance et emploi | 15 | PIB annuel et variation du chômage |
| | Valeur | 15 | écart à la moyenne 5 ans, à contre-courant |
| Tactique | Surprises éco | 25 | réel moins consensus, demi-vie 30 jours |
| | Écart taux / change | 20 | variation 3 mois du 10 ans moins celle du change |
| | Positionnement COT | 20 | flux sur 4 semaines, pénalisé aux extrêmes |
| | Sentiment retail | 15 | à contre-courant |
| | Régime de risque | 15 | VIX, S&P 500, high yield × sensibilité de la devise aux actions |
| | Saisonnalité | 5 | rendement moyen du mois en cours |

Ces poids sont des choix de départ, pas des poids optimisés. Ils se règlent dans « Réglages ».
La tendance est affichée mais ne compte pas dans le score.

### S&P 500 et Dow Jones

Même échelle, mais des piliers à part, comparés à l'année écoulée (3 ans pour le COT) et non à d'autres devises.
Une hausse des taux, une inflation au-dessus du consensus ou un VIX élevé pèsent contre l'indice.

| Bloc | Piliers (poids) |
|---|---|
| Stratégique | taux US 2 ans (30), taux réel 10 ans (20), spread high yield (20) |
| Tactique | surprises de croissance (20), surprises d'inflation (15), COT (20), VIX (15), saisonnalité (5) |

Seuls le COT et la saisonnalité distinguent les deux indices : leurs scores sont souvent proches.

## Sources

Yahoo Finance, CFTC, OCDE, FRED, Myfxbook, Forex Factory (calendrier de la semaine), Wall Street Journal, MarketWatch, FXStreet, OilPrice, investingLive, Fed, BCE, Banque d'Angleterre et Banque du Japon (fils RSS). Yahoo, Myfxbook et ForexFactory ne
sont pas des API officielles : si un site change, la source passe en erreur dans « Réglages » et le
pilier est retiré du score. Usage personnel ; vérifie leurs conditions avant toute publication des données.

La clé FRED se met dans `config.json`, à côté de `app.py` : `{"fred_api_key": "..."}`. Ce fichier reste sur le Mac et
n'est pas dans ce dépôt. Sans clé, les rendements et le crédit sont absents, le reste fonctionne.

## Crédits

Police Figtree, licence SIL Open Font 1.1 (https://github.com/erikdkennedy/figtree).

Architecture inspirée de [fx-macro-edge-finder](https://github.com/OptiWealthSolutions/fx-macro-edge-finder)
(OptiWealthSolutions) : blocs stratégique et tactique, z-scores entre devises, Ridge walk-forward avec embargo, placebo
par décalage circulaire, simulation en R. Aucun code n'en est repris ; ses formules y sont masquées, celles d'ici sont
donc différentes et ses performances publiées ne s'appliquent pas à cette app.

Outil d'analyse, pas un conseil en investissement.
