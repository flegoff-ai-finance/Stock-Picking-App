# Méthodologie de sélection en trois couches

## Paramètres validés

- Univers de découverte : actions européennes candidates, sans filtre PEA préalable.
- Contrôle PEA : appliqué en couche 2, après le premier classement ; seuls les ISIN présents dans le registre vérifié et dont la vérification date de moins de 90 jours sont admis.
- Couche 1 : 150 candidats maximum par stratégie.
- Couche 2 : 25 titres maximum par stratégie.
- Couche 3 : score global sur 100 et signal indicatif.
- Seuils initiaux : achat à partir de 75 ; vente / éviter sous 40 ; conserver / surveiller entre 40 et 75.
- Les seuils sont provisoires : ils doivent être backtestés avant toute utilisation réelle.
- Aucune donnée manquante n'est imputée.

## Couche 1 — screening large

Le premier écran est appliqué à l'univers de découverte complet, avant la vérification PEA. Un titre qui ne respecte pas le socle minimal de données de sa stratégie est exclu immédiatement. Les données manquantes ne sont ni imputées ni remplacées par zéro. Les candidats classables sont rangés par percentiles et le moteur conserve au maximum 150 candidats par stratégie.

| Stratégie | Indicateurs du filtre | Règle minimale de passage |
|---|---|---|
| Growth | CAGR du CA 3 ans ; croissance BPA annualisée estimée à 5 ans ; Forward P/E | Les 3 disponibles ; Forward P/E et croissance BPA strictement positifs pour calculer le PEG |
| Growth Quality | CAGR du CA 3 ans ; marge opérationnelle ; ROIC ; marge FCF ; dette nette / EBITDA | Au moins 4 sur 5, avec croissance du CA obligatoire et ROIC ou marge FCF obligatoire |
| Growth Momentum | Performance 12-1 mois ; performance 6 mois ; cours vs MM200 ; volatilité 1 an ; drawdown 1 an | Au moins 4 sur 5, avec les performances 12-1 mois et 6 mois obligatoires |

Les candidats écartés sont comptabilisés par stratégie avec un motif d'exclusion. Les raisons incluent notamment l'absence de données financières, un historique de cours trop court ou l'absence d'un indicateur indispensable.

## Couche 2 — vérification PEA et sélection stratégique approfondie

Le moteur classe d'abord l'univers de découverte complet. Il prend ensuite les candidats dans l'ordre de classement et les rapproche du registre PEA vérifié par ISIN. Les candidats sans preuve PEA récente sont écartés ; le moteur poursuit dans la liste classée pour les remplacer, jusqu'à 150 titres vérifiés maximum par stratégie. La vérification exige un statut `eligible`, un ISIN valide, un ticker confirmé et une date de contrôle de moins de 90 jours. Les informations légales du registre priment sur les métadonnées de découverte.

Le moteur stratégique est appliqué uniquement aux candidats retenus après ce contrôle PEA.

- Growth : PEG classique = Forward P/E / croissance annuelle anticipée du BPA à 5 ans en pourcentage. Les quatre données (Forward P/E, croissance BPA 5 ans, PEG calculable et CAGR du CA 3 ans) sont indispensables ; la croissance BPA doit être positive. Classement par PEG croissant.
- Growth Quality : au moins 4 indicateurs sur 5 doivent être présents : CAGR du CA, marge opérationnelle, ROIC, marge FCF et dette nette / EBITDA. La croissance du CA est obligatoire, ainsi que le ROIC ou la marge FCF.
- Growth Momentum : au moins 4 indicateurs sur 5 doivent être présents : performance 12-1 mois, performance 6 mois, cours vs MM200, volatilité 1 an et drawdown 1 an. Les performances 12-1 mois et 6 mois sont obligatoires.

Seuls les 25 premiers titres classables sont transmis à la couche 3. Les titres qui échouent aux règles minimales sont exclus du classement de la stratégie concernée, même si d'autres indicateurs sont disponibles. Les motifs d'exclusion sont comptabilisés. Les scores ne reposent que sur des données observées ; aucune donnée manquante n'est imputée.

## Couche 3 — score global et décision

Le score final est relatif au panel des finalistes de chaque stratégie. Chaque facteur disponible est transformé en rang percentile. Les poids disponibles sont renormalisés, sans inventer de valeur. Le score n'est calculé que si au moins quatre facteurs sont disponibles et si leur poids cumulé atteint au moins 75 %. La même règle minimale s'applique aux scores stratégiques de couche 2.

| Stratégie | Facteurs finaux | Poids |
|---|---|---:|
| Growth | PEG (plus faible = mieux) | 35 % |
|  | CAGR CA 3 ans | 20 % |
|  | Marge opérationnelle | 15 % |
|  | Momentum 12-1 mois | 15 % |
|  | Drawdown 3 ans (moins négatif = mieux) | 15 % |
| Growth Quality | Score Quality de couche 2 | 35 % |
|  | Forward P/E (plus faible = mieux) | 10 % |
|  | Marge FCF | 15 % |
|  | ROIC | 15 % |
|  | Dette nette / EBITDA (plus faible = mieux) | 10 % |
|  | Drawdown 3 ans (moins négatif = mieux) | 15 % |
| Growth Momentum | Score Momentum de couche 2 | 35 % |
|  | Forward P/E (plus faible = mieux) | 10 % |
|  | Croissance BPA estimée à 1 an | 10 % |
|  | Sharpe 3 ans | 15 % |
|  | Drawdown 1 an (moins négatif = mieux) | 15 % |
|  | Volatilité 1 an (plus faible = mieux) | 15 % |

### Interprétation

- Score >= 75 : signal d'achat à étudier.
- Score entre 40 et 75 : conserver / surveiller.
- Score < 40 : signal de vente pour une position détenue, ou éviter pour un titre non détenu.
- Score N/D : données insuffisantes ; aucune décision.

Les seuils sont des paramètres initiaux, pas des niveaux optimisés. Ils ne déclenchent aucun ordre. Toute décision doit tenir compte de la liquidité, des frais, de la taille de position, de la diversification, des événements récents et de la thèse d'investissement.

## État actuel et limites

Le panel de recherche d'identité est désormais élargi à 150 titres dans `data/financial_panel_sample_150.csv` : les 60 titres précédents sont conservés et 90 nouveaux titres stratifiés sont ajoutés. Il contient 150 ISIN et tickers distincts, avec une diversification des 90 ajouts sur 24 pays et 12 secteurs. Les six Mega Cap déjà présents sont conservés ; l'univers source ne fournit pas assez de Mega Cap domestiques supplémentaires, d'où une part plus importante de Large Cap. Ce CSV contient uniquement des métadonnées d'identification, pas de données financières.

Le registre technique contient encore sept titres pilotes et ne constitue pas un univers PEA exhaustif. Le code de sélection accepte désormais séparément un univers de découverte et le registre PEA : le premier screening est réalisé sans filtre PEA, puis la vérification PEA intervient en couche 2 avec remplacement par les candidats suivants. L'application est prête à charger `data/discovery_financials.json`, mais ce fichier n'est pas encore produit ; tant qu'il est absent, l'interface reste explicitement en mode pilote et utilise les sept titres existants. Aucun screening élargi ni classement sur 3 691 sociétés ne doit être considéré comme exécuté à ce stade. L'étape suivante est d'alimenter ce fichier avec des données financières et de marché documentées, sans scraper les sites dont les conditions interdisent l'extraction.

Le score final affiché est une mesure de classement relative, pas une probabilité de hausse ni une garantie de performance. Les données de fournisseurs gratuits peuvent être retardées, incomplètes ou soumises à des restrictions d'usage et de redistribution.

## Moteur financier — benchmark historique Yahoo de 30 titres

Ce benchmark historique de 30 titres reste distinct du nouveau panel d'identité de 150 titres. Il utilise les cinq titres obligatoires, plus 25 titres stratifiés depuis `data/discovery_universe.csv`. La vérification PEA est jointe par ISIN et reste obligatoire avant tout usage portefeuille ; le classement financier ne transforme jamais `unverified_pea` en titre éligible.

### Formules et statuts

- Croissance annualisée sur trois exercices : `((valeur_t / valeur_t-3)^(1/3) - 1) × 100`. Les deux valeurs doivent être disponibles et strictement positives ; sinon le résultat est « indisponible » ou « calcul impossible ».
- Marge opérationnelle : `EBIT / chiffre d'affaires × 100`, seulement si le chiffre d'affaires est non nul.
- Free Cash Flow : `flux de trésorerie opérationnels - |CapEx|`. Sa marge est `FCF / chiffre d'affaires × 100`.
- ROIC : `EBIT × (1 - taux d'impôt effectif) / capital investi × 100`, où le capital investi est défini uniformément comme `dette financière totale + capitaux propres - trésorerie et placements court terme`. Le taux d'impôt utilise `Tax Provision / Pretax Income` si le résultat avant impôt est positif, sinon `Tax Rate For Calcs`. Un dénominateur nul/négatif rend le calcul impossible.
- Dette nette / EBITDA : `(dette financière totale - trésorerie) / EBITDA`. EBITDA doit être strictement positif.
- PEG classique : `Forward P/E / croissance annualisée du BPA estimée à 5 ans (en %)`. PER et croissance doivent être strictement positifs ; la croissance historique ne remplace jamais le consensus.
- Sharpe : rendements quotidiens sur trois ans, excédentaires du taux EUR €STR journalier (ACT/360), annualisés par `sqrt(252)`. Il faut au moins 200 rendements alignés et une devise de cotation EUR ; sans série de taux ou historique suffisant, le statut reste « indisponible ».
- Chaque indicateur porte une valeur, un statut (`calculated`, `unavailable`, `not_applicable`, `impossible`), une raison, une date de période et une source. Zéro reste une valeur disponible, jamais un substitut à l'absence.

Banques et assurances utilisent un profil séparé : FCF opérationnel, marge FCF, ROIC industriel et dette nette / EBITDA sont `not_applicable`. Growth Quality financier utilise CA CAGR 30 %, résultat net CAGR 30 %, ROE 25 % et croissance BPA 1 an 15 %. Fort potentiel financier utilise CA CAGR 25 %, résultat net CAGR 30 %, ROE 25 % et croissance BPA 1 an 20 %.

### Stratégies du panel et pondérations

Les poids sont centralisés dans `scripts/financial_engine.py` (`STRATEGY_CONFIG`) ; le premier filtre est paramétré à 150, l'analyse stratégique à 25 et le portefeuille virtuel final à 5–10 lignes (`PIPELINE_CONFIG`). Le benchmark financier Yahoo de 30 titres est historique ; le nouveau panel d'identité de 150 titres n'a pas encore été enrichi en données financières.

| Stratégie | Pondérations | Éligibilité financière |
|---|---|---|
| Growth Quality | CA CAGR 3 ans 25 %, marge opérationnelle 20 %, ROIC 20 %, marge FCF 20 %, dette nette / EBITDA 15 % | 4 facteurs minimum et 75 % du poids ; CA CAGR obligatoire ; ROIC ou marge FCF obligatoire |
| Growth Quality financier | CA CAGR 30 %, résultat net CAGR 30 %, ROE 25 %, croissance BPA 1 an 15 % | 3 facteurs minimum, 75 % du poids, CA CAGR et ROE obligatoires |
| Fort potentiel | CA CAGR 30 %, EBIT CAGR 25 %, croissance BPA 5 ans 25 %, marge FCF 20 % | 3 facteurs minimum, 75 % du poids et au moins un indicateur de croissance positif |
| Fort potentiel financier | CA CAGR 25 %, résultat net CAGR 30 %, ROE 25 %, croissance BPA 1 an 20 % | 3 facteurs minimum, 75 % du poids et au moins un indicateur de croissance positif |

Pour chaque cohorte, chaque facteur devient un percentile entre 0 et 100 ; un score final est la moyenne pondérée des facteurs disponibles, après renormalisation des poids, si le seuil de couverture est respecté. Une dette nette / EBITDA plus faible est préférable. Le score est relatif au panel et ne constitue ni une probabilité ni un ordre.

### Cache et exécution

`scripts/refresh_selection_panel.py` lit le cache local 24 heures avant de requêter Yahoo, limite la collecte à l'ancien échantillon de 60 configuré dans ce script et effectue les appels séquentiellement. Le cache brut réside dans `%LOCALAPPDATA%/StockPickingApp/yahoo_financial_panel_cache.json`, hors du dépôt. `--offline` reconstruit le snapshot sans réseau. Le JSON `data/financial_selection_panel.json` contient uniquement les données dérivées, les statuts et la provenance nécessaires à l'application.

Le taux ECB a répondu HTTP 503 pendant ce premier panel : le Sharpe reste donc indisponible pour les 30 titres. Aucun appel ROIC.ai n'a été effectué ; seuls les cinq ROIC de son snapshot antérieur sont comparés quand Yahoo permet un calcul de même période.


## Mise à jour du moteur — règles validées (décembre 2026)

Cette section fait foi pour les deux stratégies fondamentales prioritaires et remplace les anciennes pondérations décrites plus haut. Momentum et Value restent hors périmètre de cette mise à jour.

### Growth Quality — entreprises de qualité en croissance

| Facteur industriel | Poids |
|---|---:|
| CAGR du chiffre d'affaires sur 3 ans | 20 % |
| CAGR du BPA historique sur 3 ans | 15 % |
| ROIC | 20 % |
| Marge opérationnelle | 15 % |
| Marge de FCF | 15 % |
| Dette nette / EBITDA | 10 % |
| Stabilité de la marge opérationnelle | 5 % |

Pour les banques et assurances, un profil financier distinct est utilisé : croissance du CA 20 %, croissance du résultat net 25 %, ROE 25 %, croissance BPA estimée à 1 an 15 % et à 5 ans 15 %. Les ratios industriels (ROIC, FCF, dette nette/EBITDA et marge opérationnelle) ne leur sont pas appliqués.

Conditions d'éligibilité : couverture d'au moins 80 % des poids, au moins cinq facteurs industriels ou quatre facteurs financiers, croissance du CA obligatoire et positive, ROIC ou marge FCF obligatoire pour les industriels, ROE obligatoire pour les sociétés financières. Une société industrielle dont le FCF est négatif sur au moins deux des trois derniers exercices est exclue lorsque cette information est calculable.

### Fort potentiel — croissance et accélération

| Facteur industriel | Poids |
|---|---:|
| CAGR du chiffre d'affaires sur 3 ans | 20 % |
| Accélération de la croissance du CA | 15 % |
| Croissance BPA estimée à 5 ans | 20 % |
| CAGR du résultat opérationnel sur 3 ans | 15 % |
| Marge opérationnelle | 10 % |
| PEG classique | 10 % |
| ROIC | 10 % |

Le profil financier distinct utilise : CAGR du CA 20 %, CAGR du résultat net 20 %, croissance BPA estimée à 5 ans 20 %, ROE 20 %, PEG 10 % et croissance BPA estimée à 1 an 10 %. Les conditions d'éligibilité sont une couverture d'au moins 80 %, cinq facteurs disponibles, un CAGR du CA disponible et au moins un indicateur de croissance positif.

### Qualité des données et calcul des scores

- Les facteurs essentiels indisponibles entraînent l'exclusion ; la couverture minimale est de 80 %.
- Les facteurs secondaires manquants ne sont pas remplacés par zéro et leurs poids ne sont pas redistribués : le score est calculé sur une base fixe de 100, ce qui pénalise la couverture incomplète.
- Les contrôles explicitement non conformes sur la devise, l'identité ticker/nom ou l'équilibre du bilan entraînent l'exclusion.
- Les percentiles sont calculés au sein d'un groupe de pairs sectoriel ; les banques et les assurances disposent de groupes distincts.
- Les ratios de valorisation et d'endettement restent des facteurs de classement ; aucun seuil absolu arbitraire de dette ou de PEG n'est ajouté sans validation et backtest.
- Les métriques dérivées (accélération du CA, stabilité de marge et CAGR historique du BPA) ne sont calculées que si les exercices nécessaires sont présents et cohérents.
- Les critères prudentiels spécifiques aux banques (CET1, qualité des actifs) et aux assureurs (Solvabilité II, couverture SCR) ne sont pas encore intégrés : ils nécessitent des données réglementaires fiables. Le profil financier actuel reste donc une première approximation fondée sur les états financiers disponibles.
