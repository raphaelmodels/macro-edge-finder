# Weekly du dimanche : cahier des charges

Un rapport par semaine écoulée, en français, pour un étudiant en finance de marché qui trade le forex en macro. Fichier `reports/<semaine>.json`
(semaine ISO écoulée, par exemple `2026-S53` pour le 28 décembre 2026), puis `python3 reports/check.py <semaine>`.

## Ton
- Français simple et précis, phrases courtes, « je » quand c'est un avis. Un terme technique est expliqué en quelques mots la première fois.
- Noms précis (Brent, WTI, taux américain à 2 ans), pas « le métal » ou « l'or noir ».
- Chaque chiffre est suivi de ce qu'il veut dire. Toujours dire pourquoi le marché a bougé, et distinguer un fait d'une interprétation.
- Pas de remplissage. 2 500 à 4 500 mots au total.
- Textes originaux : ne jamais recopier une phrase d'un article ou d'un autre rapport. Aucune citation de plus de 14 mots, une seule par source.

## Sources
- Au moins 10 sources datées de la semaine, et au moins 6 médias ou institutions différents. À chercher en priorité : ING Think, Reuters, Bloomberg, Financial Times,
  Horacle Capital, Investing.com, Forex Factory, Trading Economics, WSJ, banques centrales, BLS, Eurostat, AIE, CFTC.
- Un site qui refuse la lecture n'est pas contourné : utiliser ce que la recherche montre, ou une autre source. Ne citer que des pages réellement trouvées.
- Ordre de confiance : 1) source d'origine (banque centrale, institut statistique, CFTC, AIE, entreprise) ; 2) agences et grands journaux (Reuters, Bloomberg, FT, WSJ), recherche de banque (ING) ; 3) agrégateurs (Trading Economics, Investing.com, Forex Factory) pour le calendrier et le consensus.
- Jamais de forum, de réseau social, de blog anonyme, de site de signaux ni de texte manifestement généré.
- Chaque chiffre clé (taux, inflation, emploi, variation d'un marché) est vérifié sur deux sources indépendantes, dont la source d'origine quand elle existe. Vérifier aussi la date : un vieux chiffre est une erreur.
- Un chiffre qui n'a qu'une source porte la mention « non recoupé ». Si deux sources se contredisent, le dire. S'il reste un doute, enlever le chiffre.
- Avant de publier, relire chaque chiffre du rapport face à sa source.
- Dans les textes, renvoyer aux sources par `[1]`, `[2]`... (place dans la liste `sources`, à partir de 1).

## Les quatre parties
1. **Récap** : les 3 à 5 sujets qui ont fait la semaine (banques centrales, géopolitique et pétrole, actions et tech, stress financier...), jour par jour si utile.
2. **Contexte** : Fed et chiffres américains (publié contre attendu), puis les autres banques centrales concernées, ce que le marché a dans les prix.
3. **Actifs** : les 8 devises (USD, EUR, GBP, JPY, CHF, CAD, AUD, NZD), puis SPX, XAU, WTI. Pour chacun : ce qui l'a fait bouger, le biais, son évolution depuis la semaine d'avant.
4. **Watchlist** : 2 à 4 idées. **Uniquement des raisons macro** : écart de taux, trajectoire des banques centrales, croissance, inflation, flux, énergie, politique.
   Aucune analyse technique (pas de figure, de support, de moyenne mobile ni de zone graphique). Dire ce qui est déjà dans les prix, le catalyseur daté et le fait macro qui invaliderait l'idée.
   Ouvrir par le **bilan honnête** de l'idée si elle figurait dans le rapport précédent : gagnante ou perdante, de combien, et pourquoi.

Garder les biais cohérents d'une semaine à l'autre : lire le rapport précédent, et expliquer chaque changement.
Ce sont des lectures de marché, pas un conseil personnalisé ni un ordre de trader.

## Format
```json
{
 "semaine": "2026-S53", "ecrit": "2027-01-03T08:30:00+01:00",
 "titre": "une phrase qui résume la semaine",
 "chapo": ["paragraphe", "paragraphe"],
 "chiffres": [{"v": "+6,2 %", "t": "ce que c'est, en une ligne [3]"}],
 "retenir": [{"t": "titre court", "x": "deux phrases [1]"}],
 "recap": [{"t": "titre", "p": ["paragraphe [2]"], "jours": [{"j": "Mardi", "x": "fait [4]"}]}],
 "contexte": [{"t": "titre", "p": ["paragraphe"], "table": {"cols": ["Indicateur", "Publié", "Attendu"], "rows": [["PCE", "2,9 %", "2,8 %"]]}}],
 "actifs": [{"k": "EUR", "biais": "bear", "evo": "=", "p": ["paragraphe [5]"], "suivre": "ce qui compte la semaine prochaine"}],
 "watch": [{"k": "USDCHF", "biais": "bull", "bilan": "résultat de la semaine si l'idée existait déjà", "p": ["raisons macro"], "price": "ce qui est déjà dans les prix", "cata": "catalyseur daté", "inval": "fait macro qui invalide"}],
 "agenda": [{"d": "2027-01-08", "h": "14 h 30", "c": "USD", "x": "Emploi américain de décembre, attendu à ...", "imp": 3}],
 "loin": [{"d": "2027-01-27", "x": "Décision de la Fed"}],
 "pourquoi": {"USD": "pourquoi il a bougé cette semaine, une ou deux phrases", "EURUSD": "", "XAU": "", "WTI": "", "SPX": "", "US10Y": ""},
 "limites": "ce que le rapport n'a pas pu vérifier",
 "sources": [{"n": "Reuters", "t": "titre de la page", "url": "https://..."}]
}
```
- `biais` : `bull`, `bear` ou `neutre`. `evo` : `=` inchangé, `+` plus acheteur, `-` plus vendeur, `new` premier rapport.
- Clés d'actifs : les 8 devises, les paires sans barre (`EURUSD`), et `SPX NDX DJI DAX US10Y US2Y DXY XAU XAG HG WTI BRENT NG BTC VIX`.
- `chiffres` : 6 à 8. `retenir` : 3. `agenda` : 8 à 14 lignes, heures de Paris, `imp` de 1 à 3. `pourquoi` : les 8 devises et les grands actifs.

## Taux directeurs
Mettre à jour `reports/taux.json` si une banque centrale a décidé (source : son propre site) : `rate`, `prev` (taux d'avant le dernier changement), `last` (date du dernier changement), `next` (prochaine décision), et `vu` (date du jour).
Ne modifier rien d'autre dans le dépôt que `reports/<semaine>.json`, `reports/index.json` et `reports/taux.json`.
