# PEA LAB — Stock Picking App

Application de recherche et de simulation de trois portefeuilles PEA indépendants : **Growth**, **Growth Quality** et **Growth Momentum**.

## Architecture de sélection

- Découverte : trois listes exploratoires indépendantes (Growth, Growth Quality, Growth Momentum), sans filtre PEA. Elles identifient des sociétés à analyser ; leur présence ne vaut pas validation d'investissement.
- Couche 1 d'investissement : screening interne sur les seuls titres dont l'éligibilité PEA est vérifiée, jusqu'à 150 candidats par stratégie. Les noms et les rangs de cette couche ne sont pas affichés dans l'application.
- Couche 2 : analyse stratégique, jusqu'à 25 valeurs par stratégie, avec indicateurs détaillés et couverture des données.
- Couche 3 : score global /100 et signal indicatif. Seuils provisoires : achat à étudier ≥75, conserver/surveiller entre 40 et 75, vente/éviter <40.
- Données manquantes : jamais imputées. Les scores partiels exigent au moins quatre facteurs et 75 % du poids documenté.

## Données

- Yahoo Finance via `yfinance` : cours ajustés, indicateurs techniques, états financiers disponibles et estimations de croissance BPA.
- Panel financier temporaire de 30 sociétés : `data/financial_selection_panel.json`, calculé à partir du benchmark yfinance et affiché dans la section « Moteurs & classements ».
- ROIC.ai : comparaison secondaire uniquement, à partir du snapshot déjà récupéré ; le moteur du panel n’effectue aucun appel ROIC.ai.
- Banque centrale européenne : €STR quotidien pour le Sharpe excédentaire.
- CAC 40 : proxy de marché pour la performance relative des titres pilotes cotés à Paris.
- Les sources de listes PEA ne sont pas aspirées automatiquement lorsqu'elles interdisent l'extraction. Le référentiel élargi doit provenir d'un export du courtier ou d'un fournisseur dûment licencié.

## Univers PEA — état du pilote

- 7 titres pilotes actuellement admis dans l'univers de scoring.
- Un vivier de découverte de 3 691 candidats européens est maintenant généré depuis FinanceDatabase (référentiel MIT), sur 19 places de cotation. Ce vivier exploratoire est distinct de l'univers PEA vérifié et des portefeuilles virtuels. Les listes de candidats par stratégie sont destinées à `data/discovery_candidates.json` ; elles ne sont pas encore alimentées par un screening validé.
- Le panel financier Yahoo de 30 titres est une preuve de fonctionnement, pas le screening des 3 691 titres. Au premier calcul, 23/30 sont classables en Growth Quality et 17/30 en Fort potentiel, mais aucun n’a de vérification PEA récente dans le registre ; ils restent exclus des portefeuilles.
- Rafraîchissement borné : depuis la racine du dépôt, exécuter `..\.venv\Scripts\python.exe scripts\refresh_selection_panel.py`. Le cache brut est local à l’utilisateur et conservé 24 h ; `--offline` reconstruit le snapshot sans appel réseau.
- Le vivier exploratoire est dans `data/discovery_universe.csv` (rafraîchi chaque semaine). Sa méthode et ses limites sont documentées dans `DISCOVERY_UNIVERSE.md`. Il reste distinct du modèle d'import et de contrôle PEA dans `data/pea_verification.csv`. Le contrôle documentaire est automatisé par `scripts/build_pea_registry.py`, puis `scripts/sync_pea_registry.py` ajoute uniquement les titres validés ; Yahoo les enrichit par lots de 50.
- Chaque nouvelle ligne doit documenter l'ISIN, le ticker, le siège UE/EEE, l'assujettissement fiscal, la nature d'action ordinaire, une source d'éligibilité PEA et une source émetteur. La vérification expire après 90 jours.

## Limites actuelles

- Growth reste N/D tant que les estimations de croissance BPA à cinq ans nécessaires au PEG ne sont pas disponibles.
- Les classements Quality et Momentum reposent encore sur les sept titres pilotes ; ils ne sont pas représentatifs de tout le PEA.
- Le panel Yahoo renvoie généralement 3 à 4 exercices annuels sur les trois états ; les données et ratios manquants restent explicitement indisponibles. L’ECB €STR a répondu HTTP 503 au premier essai, donc le Sharpe est N/D jusqu’à disponibilité du taux sans risque.
- Le connecteur ROIC.ai s’exécute localement avec `ROIC_API_KEY` : `python scripts/ingest_roic.py`. La clé reste dans l’environnement et n’est jamais intégrée au site. Le plan gratuit est limité à 5 requêtes/minute et à 2 ans d’historique ; l’actualisation ne publie pas les données automatiquement.
- Avant de publier ou committer les données ROIC.ai dans l’application publique, vérifier que la licence du compte autorise leur redistribution. Les plans personnels ne la garantissent pas ; la page tarifaire indique les droits de redistribution dans le plan Business.
- Un diagnostic historique du signal Momentum est disponible sur les sept pilotes (snapshots mensuels, horizons 1/3/6 mois, frais aller-retour simulés sur le Top 2). Il reste exploratoire et ne valide pas les seuils de décision ni la construction des portefeuilles.
- Growth et Growth Quality ne sont pas backtestés faute de fondamentaux historiques point-in-time.
- Les portefeuilles sont virtuels : aucun ordre réel n'est transmis.
- Yahoo Finance via yfinance est une interface non officielle ; les droits d'usage et de redistribution doivent être confirmés avant tout usage public élargi.

## Workflows GitHub Actions

- `Refresh Yahoo Finance market data` : actualisation en semaine.
- `Backtest Growth Momentum signal` : diagnostic historique mensuel du classement Momentum.
- `Validate PEA registry import` : audit manuel des fichiers d'import.
- `Validate data pipeline` et `Validate selection JavaScript` : tests automatisés.
