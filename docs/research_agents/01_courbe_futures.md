# Axe 01 : courbe et futures WTI / Brent, fiches résultat

*Recherche orientée praticien, décembre 2026. Chaque chiffre renvoie à une URL vue pendant la recherche. Les chiffres que je n'ai pas pu vérifier dans la source primaire sont marqués **[non vérifié]**. Les chiffres « lus » viennent du texte intégral (PDF extrait) ; ceux marqués « abstract » ne viennent que du résumé.*

## Données disponibles dans energylab : rappel utile pour toutes les fiches

| Besoin | Ce qui existe (gratuit) | Limite |
|---|---|---|
| Futures continus front | `energylab.data.yahoo.history("CL")`, `"BZ"`, HO, RB, NG (Yahoo `CL=F`) | Le front continu saute à chaque roll ; pas de M2..M12 continus |
| Contrats individuels | `yahoo.contract_history("CLH27")`, `yahoo.curve("CL", n=12)` | Yahoo ne sert que les contrats **vivants** (environ 2 ans d'historique chacun) : pas de courbe historique longue |
| Courbe longue (M1-M4) | EIA publie les settlements NYMEX contrats 1 à 4 (série `RCLC1`..`RCLC4`, page EIA `pet_pri_fut_s1_d`), depuis 1983 | D'après `research/eia_futures_transfer.py`, les séries futures EIA s'arrêtent en avril 2024. Pas de M12/M13 |
| Spot | FRED `DCOILWTICO` (WTI Cushing), `DCOILBRENTEU` (Brent) via `energylab.data.fred.series` | Spot évalué, pas exécutable |
| Stocks | `energylab.data.eia.weekly` : `crude_stocks` (WCESTUS1), `cushing_stocks`, production, utilisation des raffineries | Niveaux publiés, **pas de consensus analystes** (le consensus Bloomberg/Reuters est payant) |
| Positionnement | `energylab.data.cftc.cot("CL")`, BZ, HO, RB, NG (disaggregated, futures only) | Le disaggregated commence en 2006 ; ICE Brent COT absent du repo (publié gratuitement par ICE) |
| Spreads | `energylab.monitor.spreads.SPREADS` : `brent_wti`, `cl_m1m2`, cracks ; `monitor.calendar` pour des spreads calendaires contrat par contrat | `cl_m1m2` construit sur des continus : bruité aux rolls |
| Stats | `monitor.stats` : `rolling_z`, `seasonal_z`, `adf`, `half_life`, `engle_granger` ; `monitor.models` : `ou_fit`, `variance_ratio`, `kalman_hedge`, `scorecard` | |
| Backtest | `backtest.engine.backtest_signal(prices, position, lag, cost, multiplier)` (P&L en différences de prix, donc OK pour des spreads) ; `backtest.stats.summary` | Pas de roll explicite : il faut construire soi-même une série « rollée » (ratio ou différence) |

**Manque transversal n°1 :** une série de rendements de futures *rollés proprement* (excess return au roll, sans saut) pour CL et BZ. Elle se construit avec `RCLC1/RCLC2` (EIA, 1983-2024) puis Yahoo par contrat à partir de 2024. C'est le prérequis de presque toutes les fiches.

---

## Fiche 1 : la pente de la courbe (backwardation / contango) comme prédicteur du rendement du WTI

**1. Résultat**
- WTI, janvier 1985 à juin 2010 : être long futures seulement en backwardation et short en contango rapporte **20 % par an** (t = 3,36), contre **8,1 % par an** (t = 1,34) pour le long passif. La backwardation représente plus de 66 % des mois entre 1985 et 2004, et presque tout l'excess return vient du roll return (Hanstveit, 2012, abstract).
- Toutes matières premières, environ 140 ans (depuis les années 1870) : rendement moyen de **7,7 % par an en backwardation contre 1,8 % en contango** ; un long-short backwardation/contango fait **5,0 % par an** et reste positif dans tous les environnements macro étudiés (Levine, Ooi, Richardson, Sasseville, FAJ 2018, auteurs AQR).
- Goldman Sachs, cité par Till : WTI en backwardation **62 % du temps** de mars 1983 à février 2003 [chiffre de seconde main, non vérifié dans la note GS d'origine].
- Ordre de grandeur sur le contrat CL : 1984-2010, excess return moyen **12,6 % par an**, volatilité 34,1 %, basis moyen +3,1 % par an (GHR, table 1, lu).

**2. Sources**
- Hanstveit (2012), mémoire de master (académique, faible poids) : https://agris.fao.org/search/en/records/647480fe2d3f560f80b194d0
- Levine et al., « Commodities for the Long Run », FAJ 2018 (praticien AQR) : https://rpc.cfainstitute.org/research/financial-analysts-journal/2018/ip-v3-n1-7-reassessing-drivers-of-commodity-futures-returns
- Till, mise à jour CME des relations empiriques (praticien) : https://www.cmegroup.com/trading/agricultural/files/an-update-on-empirical-relationships-in-the-commodity-futures-markets.pdf (page non chargée, chiffres tirés du résumé du moteur de recherche **[non vérifié]**) ; Till, CAIA 2015 : https://caia.org/sites/default/files/AIAR_Q3_2015-02_OPEC_Till.pdf
- Gorton, Hayashi, Rouwenhorst (GHR), « The Fundamentals of Commodity Futures Returns » (académique, lu) : https://www.sba.hub.hit-u.ac.jp/assets/files/research/fs_wp/FS-2012-E-002.pdf

**3. Mécanisme.** La backwardation signale des stocks bas : le convenience yield est élevé et le long touche une prime de risque (producteurs couverts à la vente, théorie de la normal backwardation). En plus, le roll se fait « vers le haut » de la courbe. En contango, le long paie le portage aux stockeurs.

**4. Robustesse.** Hamilton & Wu trouvent un **changement de régime des primes de risque en 2005** sur le WTI (montée des index funds), sur un échantillon 1990-2011 : https://www.nber.org/papers/w19056 (abstract via la recherche). Hanstveit note aussi que le contango domine depuis 2005. Le signal est **lent** (mensuel) et très dépendant du régime : il a raté les krachs en backwardation (2008, 2014). Comme règle sur un seul actif, le résultat repose sur un seul échantillon. Il n'est pas « crowdé » au sens microstructure, mais c'est la base de tous les produits enhanced-roll.

**5. Exploitation.** Biais directionnel (sizing du long ou du short WTI selon la pente M1-M12 ou M1-M3) ; choix du point de courbe (en contango, être long plus loin sur la courbe limite le coût de roll) ; filtre pour des stratégies d'options (vendre des puts en backwardation profonde).

**6. Données.** Courbe M1-M12 historique : **payante** au-delà de M4. Gratuit : EIA `RCLC1..4` (1983-2024) puis Yahoo par contrat.

**7. Test energylab.** Construire une série rollée CL depuis `RCLC1/RCLC2` ; signal = signe de `ln(F1/F2)` annualisé (ou F1/F4) ; `backtest_signal(prix_rollé, signal.shift(0), lag=2, cost=…)`, puis `backtest.stats.summary`. Découper en sous-périodes 1985-2004, 2005-2014, 2015-2024 pour tester la rupture Hamilton-Wu. **À ajouter :** un loader EIA pour `RCLC1..4` (le pattern HTML existe déjà dans `research/eia_futures_transfer.py`).

**8. Confiance : 3/5** (le lien pente → prime est solide sur l'ensemble des matières premières ; la règle WTI seule ne repose que sur un mémoire).

---

## Fiche 2 : carry / basis en cross-section (l'énergie dans un panier de matières premières)

**1. Résultat**
- Long « high basis » contre short « low basis » sur 31 matières premières, 1971-2010 : écart de **10,64 % par an** (t = 3,92). Le portefeuille high basis a une volatilité de 17,8 % contre 15,2 % pour l'indice équipondéré (GHR, lu).
- Carry dans les commodities, 23 marchés, février 1980 à février 2011 : **Sharpe de 0,50 en « current carry » et 0,64 en « carry 1-12 »**, contre 0,18 pour le long passif équipondéré ; skewness de −0,53 et −0,92 (Koijen, Moskowitz, Pedersen, Vrugt, slides, lu). Publié au JFE en 2018.
- Szymanowska et al. (JF 2014) : les tris sur le basis donnent des **primes spot de 5 à 14 % par an** et des **primes de terme de 1 à 3 % par an** (abstract).
- Implémentation Quantpedia (top/bottom 20 % sur le roll return, détention d'un mois) : Sharpe 0,49, max drawdown **−78 %** [chiffre de page de screener, non vérifié en détail].

**2. Sources**
- GHR (académique, lu) : https://www.sba.hub.hit-u.ac.jp/assets/files/research/fs_wp/FS-2012-E-002.pdf
- KMPV, « Carry », slides (académique et praticien AQR) : https://www.fmg.ac.uk/sites/default/files/2020-08/Ralph-Koijen-slides.pdf ; NBER : https://www.nber.org/papers/w19325
- Szymanowska, de Roon, Nijman, van den Goorbergh (académique) : https://ideas.repec.org/a/bla/jfinan/v69y2014i1p453-482.html
- Quantpedia (blog quant) : https://quantpedia.com/strategies/term-structure-effect-in-commodities

**3. Mécanisme.** Comme pour la fiche 1, en relatif : on achète la rareté (stocks bas) et on vend l'abondance. De l'autre côté se trouvent les hedgers et les stockeurs, qui paient pour l'assurance ou le portage.

**4. Robustesse.** C'est l'un des facteurs les plus répliqués en commodities. Il comporte un risque de crash (skew négatif, drawdown de −78 %). Le carry est pro-cyclique : selon les slides KMPV, les rendements du carry commodities tombent à −13,6 % en phase de « carry downturn ». Il est largement exploité par les produits indiciels (style « enhanced roll »).

**5. Exploitation.** Pour un desk pétrole, la version utile est **intra-complexe** : classer CL, BZ, HO, RB, NG (et la pente de chaque courbe) pour choisir quel produit porter et quel spread inter-produit acheter (par exemple long HO contre short RB quand la courbe HO est en backwardation plus marquée). Un seul univers énergie (5 marchés) est trop petit pour un vrai tri cross-sectional : il faut l'utiliser comme biais de sizing.

**6. Données.** Gratuites mais courtes avec Yahoo (contrats vivants) ; EIA donne les contrats 1 à 4 pour CL, HO, RB, NG jusqu'en 2024.

**7. Test energylab.** Pour chaque produit, calculer `carry = ln(F1/F2) * 12` (si l'écart d'échéance est d'un mois) ; tri mensuel ; position long-short normalisée par `monitor.stats.realized_vol` ; `backtest_signal` sur chaque série rollée, puis agrégation. **À ajouter :** les séries EIA par produit (HO : `EER_EPD2F_PE1..4`, déjà utilisées dans `research/eia_futures_transfer.py`).

**8. Confiance : 4/5** (facteur très solide en général ; sur un univers énergie seul, le test sera peu puissant).

---

## Fiche 3 : stocks, Cushing et spreads calendaires (la theory of storage en pratique)

**1. Résultat**
- Pétrole brut : relation basis–stock normalisé fortement négative, avec une pente de **−3,088 (t = −5,78)** (GHR, table 3, 1971-2010). Pour l'énergie, la courbe est raide sur une plage étroite de stocks, ce qui rend la non-linéarité difficile à estimer (GHR, lu).
- Cushing : à l'automne 2016, l'utilisation des cuves était en moyenne de **87 % sur 4 semaines** (contre 81 % un an plus tôt), à cause d'un contango profond qui incitait à stocker (EIA). Fin juillet 2020, après le contango de la crise COVID, les stocks étaient retombés à **51,4 Mbbl, soit 65 % de la capacité utile** (CME).
- Situation inverse en 2026 : quand Cushing est passé sous **20 Mbbl** (juin 2026), le différentiel spot Brent-WTI à Cushing est passé légèrement **sous 0 $/b**. L'EIA y voit un niveau proche du fond de cuve (EIA, Today in Energy, 2026).
- L'EIA montre sur sa page « balance » le spread 12e mois − 1er mois face aux variations de stocks OCDE : plus la courbe est en contango, plus l'incitation à stocker est forte (relation graphique, pas de coefficient publié).

**2. Sources**
- GHR (académique, lu) : lien ci-dessus
- EIA, utilisation de Cushing (2016) : https://www.eia.gov/todayinenergy/detail.php?id=26772 (via résultat de recherche)
- CME, « The peaking of storage » (praticien) : https://www.cmegroup.com/education/articles-and-reports/the-peaking-of-storage
- EIA, Cushing sous 20 Mbbl (2026) : https://www.eia.gov/todayinenergy/detail.php?id=67866
- EIA, page balance brut : https://www.eia.gov/finance/markets/crudeoil/balance.php
- OIES, « Reinforcing Feedbacks, Time Spreads and Oil Prices » (praticien, non lu) : https://www.oxfordenergy.org/publications/reinforcing-feedbacks-time-spreads-and-oil-prices/
- Contre-point d'Energy Aspects (juin 2026) : des stocks bas à Cushing ne resserrent pas forcément les spreads, à cause de l'afflux de barils du Permian et du blending (cité via la recherche, **[non vérifié]**).

**3. Mécanisme.** Le spread M1-M2 est, à l'équilibre, borné par le coût de portage (stockage plus financement) en contango, et non borné en backwardation (convenience yield). Le niveau de stock à **Cushing** (point de livraison du CL) relatif à la capacité utile (environ 78 Mbbl selon Bloomberg, cité via la recherche **[non vérifié]**) fixe la convexité : près des cuves pleines, le contango explose (avril 2020) ; près du fond de cuve, le prompt se tend.

**4. Robustesse.** Le mécanisme est physique, donc persistant. En revanche, le niveau « critique » change avec la capacité (pipelines, nouveaux tanks) et avec la qualité des barils (WTI Midland dans le Brent depuis 2023). Il faut raisonner en **% de capacité utile** et non en Mbbl bruts. Büyükşahin et al. trouvent que la pente de la courbe WTI explique mieux le spread Brent-WTI que le niveau brut des stocks de Cushing, et l'interprètent comme un effet de taux d'utilisation (voir fiche 4).

**5. Exploitation.** Spreads M1-M2, M1-M3 et Dec-Dec (Red/Blue) en relative value contre un modèle « juste valeur = f(stock Cushing / capacité, stock US vs moyenne 5 ans) » ; achat d'options sur spread calendaire quand Cushing est proche des extrêmes (convexité) ; contango profond = trade cash-and-carry pour qui a du stockage. *Pas de résultat chiffré public trouvé spécifiquement sur les déterminants du Dec-Dec Red/Blue : c'est un trou de recherche à combler en interne.*

**6. Données.** Stocks de Cushing et US : EIA gratuit (hebdo, depuis 2004 pour Cushing). Capacité utile de Cushing : EIA, rapport semestriel « Working and Net Available Shell Storage Capacity » (gratuit). Spreads : EIA `RCLC1-RCLC2` (gratuit jusqu'en 2024).

**7. Test energylab.** `eia.weekly("cushing_stocks")` divisé par la capacité → régression de `RCLC1-RCLC2` (en $/b ou en % annualisé) sur le taux d'utilisation et son carré ; vérifier la non-linéarité ; résidu → `monitor.stats.rolling_z`, `half_life`, `adf` ; trade de retour vers la juste valeur avec `backtest_signal` sur le spread. **À ajouter :** un loader de la capacité de Cushing ; le spread `cl_m1m2` en version contrat par contrat (`monitor.calendar`) pour éviter les sauts de roll.

**8. Confiance : 4/5** sur la relation (explicative, contemporaine) ; **2/5** sur sa valeur *prédictive* tant qu'elle n'est pas testée.

---

## Fiche 4 : Brent-WTI, logistique, Cushing, exports et fret

**1. Résultat**
- 2004-2012 : la pente de la courbe WTI (contango à Cushing) est **toujours significative au seuil de 1 %, avec un coefficient négatif**, pour expliquer un WTI décoté. Le niveau brut des stocks de Cushing, lui, ne l'est pas. Les variables d'offre nord-américaine (brut canadien vers le PADD 2, nombre de rigs) et les positions longues des index traders ont aussi un pouvoir prédictif à fréquence journalière (Büyükşahin, Lee, Moser, Robe, EIA 2012, lu).
- Brent et WTI **non cointégrés de janvier 2010 à décembre 2015** (Mizrach, Energy Journal, via résumé de recherche **[non vérifié]**). Après la levée de l'interdiction d'exporter (décembre 2015), le spread s'est resserré et la cointégration serait revenue (échantillon court, jusqu'en 2016 **[non vérifié]**).
- Mécanique d'arbitrage post-2015 (EIA, novembre 2017) : Cushing → Golfe du Mexique coûte environ **3,50 $/b** sans contrainte de pipeline ; envoyer du WTI en Asie coûte environ **0,50 $/b de plus** que du Brent ; le marché marginal est l'Asie. Les stocks de Cushing étaient alors 51 % au-dessus de la moyenne 5 ans, avec un spread de 6 $/b en septembre-octobre 2017.
- En 2025, Argus écrit que le spread est de plus en plus fixé par le **fret transatlantique Aframax** (via la recherche ; page Argus inaccessible, 403). En 2026, le spread est resté à **4 $/b ou plus depuis le 7 juillet** malgré des exports US quasi stables (+45 kb/j, à 3,72 Mb/j), parce que le fret élevé bloquait l'arbitrage (Reuters/LSEG relayé par Rigzone).

**2. Sources**
- Büyükşahin et al. (académique, EIA, lu) : https://www.eia.gov/finance/markets/reports_presentations/2012PaperBrentWTI.pdf
- EIA Today in Energy, 15 novembre 2017 (praticien, lu) : https://www.eia.gov/todayinenergy/detail.php?id=33752
- Mizrach (académique, résumé) : https://www.iaee.org/ej/ejexec/EJ40-SI2_Mizrach_ExecSum.pdf (lien vu en recherche, 404 au chargement)
- Argus (praticien) : https://www.argusmedia.com/en/news-and-insights/latest-market-news/2492554-wti-brent-spread-aligns-with-freight
- Rigzone, 30 septembre 2026 : https://www.rigzone.com/news/wti_discount_to_brent_deepens-30-sep-2026-184736-article/
- Agerton & Upton (2019), Energy Journal, « Domestic Shipping Constraints or the Crude Oil Export Ban? » (non lu)

**3. Mécanisme.** Post-2015, Brent − WTI ≈ coût logistique Cushing → Golfe + fret transatlantique ou vers l'Asie + différence de qualité. Le spread s'écarte quand le pipeline vers le Golfe est saturé ou que le fret flambe, et se resserre quand Cushing se vide ou que le fret baisse. En face se trouvent les exportateurs et traders physiques US (ceux qui « testent l'arb ») et les raffineurs européens et asiatiques.

**4. Robustesse.** Le régime a changé trois fois : avant 2010 (spread faible), 2010-2015 (bottleneck et interdiction d'exporter, spread à deux chiffres [niveau max non vérifié ici]), après 2015 (arb par l'export). En 2026, l'épisode Hormuz et le risque d'interdiction d'exporter (diesel) ont élargi le spread : la relation avec le fret tient, mais une **prime de risque politique** s'ajoute. Je n'ai trouvé aucune half-life publiée pour le spread post-2015 : c'est à estimer.

**5. Exploitation.** Bornes d'arb : vendre le spread quand il dépasse le coût d'export plus le fret (pipeline + Aframax USGC-Rotterdam) et que des capacités d'export sont libres ; l'acheter quand Cushing approche du fond de cuve. Utiliser la version **même échéance** (CL vs BZ du même mois de livraison), pas les fronts, qui roulent à des dates différentes.

**6. Données.** Gratuit : FRED Brent et WTI spot, EIA Cushing, exports US hebdo (EIA). Payant : taux de fret Aframax (Baltic, Argus, Platts) ; prix WTI Houston/MEH.

**7. Test energylab.** `SPREADS["brent_wti"]` existe déjà, en version même échéance dans `monitor.calendar`. Calculer `monitor.stats.half_life` et `adf` par sous-régime (2010-15, 2016-19, 2020-26) ; régresser le spread sur Cushing/capacité et les exports EIA ; z-score du résidu → `backtest_signal`. **À ajouter :** les séries EIA d'exports de brut (identifiant probable `WCREXUS2`, à vérifier) dans `eia.SERIES`, et un proxy de fret (manquant, payant).

**8. Confiance : 3/5** (mécanisme limpide ; l'estimation quantitative post-2015 reste à faire).

---

## Fiche 5 : surprise de stocks EIA (mercredi 10h30 ET), une réaction immédiate sans drift

**1. Résultat**
- Front CL, juillet 2003 à juin 2017 : une surprise de **+1 écart-type** sur le brut (1σ = **3,326 Mbbl** contre le consensus Bloomberg) fait baisser le prix d'environ **−0,29 % sur 10h25-10h40**, soit environ **−0,09 % par Mbbl** (mon calcul). L'ajustement est complet en **5 à 7 minutes**, **sans retournement dans les 180 minutes** ; la volatilité revient à son niveau normal vers +100 minutes. Les surprises sur l'essence et le distillat ajoutent une information indépendante (Linn, Ederington, Fernando, Guernsey, Lee, rapport OU/EIA 2018, lu).
- Futures CL1-CL6, 2003-2011 : **pas de persistance au-delà du jour d'annonce**, pas d'asymétrie hausse/baisse, effet décroissant avec la maturité. Le marché anticipe correctement la surprise à J−1 (Yang et al., atelier EIA 2017, lu).
- Intraday : l'effet dure environ **25 minutes**. Une stratégie qui suit le mouvement de **10h20-10h25** (avant la publication) bat celle qui trade la surprise après 10h30, ce qui suggère une fuite d'information (Geman & Li, Journal of Energy Markets 2018, abstract).
- 2022-2023 (101 publications, blog) : corrélation surprise/mouvement de **−0,645** sur la minute de publication, mouvement absolu moyen de **31,8 pb** ; environ 20 pb d'edge en exécution instantanée, mais **60 % disparaît en 200 ms** et il reste moins de 4 pb après 0,5 s (Marrazzo, Substack, **non revu par des pairs**).
- Une réplication GitHub trouve environ −0,27 % par σ sur l'ensemble de l'échantillon, mais un effet **proche de zéro depuis 2020** (https://github.com/PUGGY377/EIA-Project, **[non vérifié]**, non lu).

**2. Sources**
- Linn et al. 2018 (académique et EIA, lu) : https://www.ou.edu/content/dam/price/energy%20institute/news/PriceReactions-August%202018.pdf
- Yang, Miao, Ramchander, Wang, EIA 2017 (académique, lu) : https://www.eia.gov/finance/markets/reports_presentations/2017/yang.pdf
- Geman & Li 2018 (académique) : https://www.risk.net/journal-of-energy-markets/5728636/an-analysis-of-intraday-market-response-to-crude-oil-inventory-shocks
- Halova, Kurov, Kucher, JFM 2014 (le bruit de mesure biaise les estimations vers le bas) : https://ideas.repec.org/a/wly/jfutmk/v34y2014i10p911-933.html
- Marrazzo (blog) : https://antoniomarrazzo.substack.com/p/the-eia-crude-surprise-is-worth-20

**3. Mécanisme.** Une information publique sur l'équilibre offre-demande est incorporée en quelques secondes par les algos. Ce qui reste exploitable pour un trader discrétionnaire, c'est **l'information de second ordre** : la composition (Cushing, produits, exports, ajustement), la cohérence avec l'API, et la lecture de la courbe (l'effet décroît avec la maturité, donc une surprise déplace **les spreads M1-M2**, pas seulement le niveau du prix).

**4. Robustesse.** L'effet instantané est très robuste. Le drift est nul : **ne pas tenir un trade « surprise » sur plusieurs jours en espérant une continuation**. Depuis 2020, la réplication citée suggère un affaiblissement (exports volatils, ligne d'« ajustement » importante).

**5. Exploitation.** Pas de directionnel au tick sans infrastructure de latence. En revanche : (a) ne pas porter de risque gamma non voulu sur les options à court terme le mercredi ; (b) utiliser la surprise Cushing pour trader M1-M2 ; (c) la vol implicite intraday autour de 10h30 est mesurable et se vend ou s'achète.

**6. Données.** Niveaux EIA : gratuits. **Consensus analystes** : payant (Bloomberg, Reuters), parfois scrappable (calendriers économiques). Données intraday : payantes (CME).

**7. Test energylab.** Sans consensus, proxy de surprise = variation publiée − variation saisonnière moyenne sur 5 ans (même idée que `research/distillates/inventory_signal.py`). Tester en journalier : rendement CL du mercredi (clôture − clôture) contre le proxy de surprise, puis rendements J+1..J+5 pour confirmer l'absence de drift. Tester aussi l'effet sur `cl_m1m2`. **Manque :** consensus historique et timestamps intraday.

**8. Confiance : 5/5** sur l'existence et la vitesse de l'effet ; **2/5** sur son exploitabilité pour un desk sans HFT.

---

## Fiche 6 : API (mardi 16h30 ET) contre EIA, quand les deux sources se confirment

**1. Résultat.** Les surprises API et EIA ont toutes deux un effet inverse **immédiat** sur les rendements intraday du CL. L'effet EIA est **plus fort et plus long**. Il est maximal quand le consensus Reuters **et** l'API se trompent dans le même sens (Ye & Karali, Energy Economics 2016, abstract). Une étude 2012-2013 ne trouve au contraire **pas d'impact significatif de l'API** (résumé de recherche, **[non vérifié]**).

**2. Sources.** Ye & Karali 2016 (académique) : https://ideas.repec.org/a/eee/eneeco/v59y2016icp349-364.html ; thèse de Ye (UGA) : https://openscholar.uga.edu/record/7887/files/ye_shiyu_201612_phd.pdf

**3. Mécanisme.** L'API est un échantillon volontaire et partiel ; l'EIA est quasi exhaustif. L'API sert donc d'indicateur avancé bruité, et la vraie surprise du mercredi, c'est EIA − (ce que l'API a déjà fait bouger).

**4. Robustesse.** Résultats datés (avant 2016) ; à revalider.

**5. Exploitation.** Le mardi soir, sizing réduit si l'API contredit fortement le consensus (cela augmente la probabilité d'un gros mouvement le mercredi) ; le mercredi, la surprise « résiduelle » (EIA vs API) est la bonne variable.

**6. Données.** Chiffres API : historique payant (API, ou scraping de presse) ; EIA gratuit.

**7. Test energylab.** Pas de données API dans le repo. Test minimal : rendement CL du mardi soir et du mercredi par signe de « variation de stocks EIA − variation de la semaine précédente ». **Manque :** l'historique API.

**8. Confiance : 3/5.**

---

## Fiche 7 : pression de hedging et changements de positions COT (deux primes de signes opposés)

**1. Résultat**
- 26 matières premières (dont l'énergie NYMEX), janvier 1994 à novembre 2014 : les commodities **achetées par les hedgers (et vendues par les spéculateurs) la semaine t surperforment la semaine suivante**. Un changement de position typique des hedgers (3,5 % de l'open interest) déplace le rendement de la semaine suivante de **+0,168 %**, soit environ **9,1 % annualisé**. L'écart entre quintiles extrêmes de l'achat par les hedgers est de **0,21 % sur J+1..4 (t = 3,04)**, **0,30 % sur J+5..10 (t = 3,62)**, soit **67 pb sur 20 jours, environ 9 % par an**, à peu près le double de la prime inconditionnelle. Après de grosses pertes des hedgers, l'impact passe de 8,9 pb à **21,2 pb par semaine** (Kang, Rouwenhorst, Tang, JF 2020, version de travail 2016, lue).
- Une fois cet effet de liquidité de court terme contrôlé, la relation classique « hedging pressure → prime de risque » réapparaît (même source).
- GHR, 1971-2010 : les positions **ne prédisent pas** les primes, une fois contrôlé l'état des stocks (abstract). Hamilton & Wu : les positions des index funds prédisaient les rendements du pétrole sur l'ancien échantillon, mais **la relation casse hors échantillon** (https://www.nber.org/papers/w19892).
- Basu & Miffre (JBF 2013) : des portefeuilles long-short construits sur la hedging pressure capturent une prime qui **monte avec la volatilité** (abstract ; chiffres non obtenus).

**2. Sources.** KRT (académique, lu) : https://www7.uc.cl/economia/finance_uc/docs/conferences/11th/Rouwenhorst-Tale%20of%20two%20premiums.pdf ; IDEAS : https://ideas.repec.org/a/bla/jfinan/v75y2020i1p377-417.html ; Basu & Miffre : https://ideas.repec.org/a/eee/jbfina/v37y2013i7p2652-2664.html ; Nikitopoulos, Thomas, Wang (JFM 2024) appliqué au pétrole (hedgers comme fournisseurs de liquidité, surtout en marché haussier) : https://opus.lib.uts.edu.au/bitstream/10453/174126/2/10.1002%20fut.22470.pdf

**3. Mécanisme.** À court terme, les spéculateurs impatients (CTA, macro) consomment de la liquidité et les commercials la fournissent : ils sont contrariants et touchent une prime de liquidité (le prix « rebondit » contre le flux spéculatif). À long terme, les producteurs paient une prime d'assurance aux spéculateurs.

**4. Robustesse.** Publié dans le Journal of Finance, avec une réplication de Maréchal (JFM 2023, « A tale of two premiums revisited »). L'effet est **cross-sectional sur 26 marchés** : dans l'énergie seule, la puissance du test sera faible. Le COT est publié le vendredi pour des positions du mardi, ce qui laisse un décalage de 3 jours. Le papier mesure à partir de la publication, donc l'effet est exploitable en théorie.

**5. Exploitation.** Le vendredi soir : si les Managed Money ont fortement acheté le CL ou le Brent sur la semaine (et que les Producer/Merchant ont vendu), biais contrarian de court terme (1-4 semaines). C'est surtout un **filtre de timing** pour des trades fondamentaux. Pour les producteurs : les vagues de hedging (par exemple après un rally sur le Cal+1) pèsent sur la partie longue de la courbe, d'où des opportunités de pentification.

**6. Données.** CFTC COT : **gratuit** (disaggregated depuis 2006, legacy depuis 1986). ICE Brent COT : gratuit sur le site d'ICE.

**7. Test energylab.** `cftc.cot("CL")`, `cot("BZ")` → Δ(net Producer/Merchant)/OI hebdo ; rendement du futures rollé du vendredi de publication au vendredi suivant (et sur 4 semaines) ; régression en panel sur CL, BZ, HO, RB, NG ; `backtest_signal(lag=1)` à partir de la date de publication. **À ajouter :** les colonnes de date de publication (positions du mardi, publication le vendredi) et le COT d'ICE.

**8. Confiance : 3/5** (solide en panel ; non démontré sur le pétrole seul).

---

## Fiche 8 : extrêmes de positionnement des Managed Money, un résultat surtout négatif

**1. Résultat.** Je n'ai trouvé **aucune étude rigoureuse ni backtest publié** montrant que des extrêmes de net long Managed Money sur le WTI ou le Brent prédisent des retournements. Les sources praticiennes elles-mêmes disent que le COT « contextualise l'extension d'une tendance » plutôt qu'il ne prédit un retournement (Interactive Brokers Traders' Insight), et que c'est un indicateur « descriptif, pas prédictif ». GHR ne trouve aucun pouvoir prédictif des positions en niveau. KRT montre que ce sont les **changements** de positions (fiche 7), et non les **niveaux**, qui portent l'information.

**2. Sources.** Interactive Brokers Traders' Insight : https://www.interactivebrokers.com/campus/traders-insight/securities/technical-analysis/crude-oil-positioning-signals-what-futures-data-and-sentiment-indicators-are-suggesting/ ; GHR (ci-dessus) ; Ho & Lauwers (positionnement MM et prix d'actifs, 2006-2018) : https://aeaweb.org/conference/2019/preliminary/paper/KkfN9BAN

**3. Mécanisme.** Un positionnement extrême signifie que le « carburant » d'un mouvement est épuisé, mais seulement **conditionnellement** à un catalyseur. Le risque de squeeze ou de liquidation est réel mais non datable.

**4. Robustesse.** Le folklore desk est fort ; les preuves sont faibles. Ne pas en faire un signal autonome.

**5. Exploitation.** Gestion du risque (asymétrie des stops, achat d'options dans le sens opposé au consensus positionnel quand la vol implicite est basse), et non entrée directionnelle.

**6. Données.** COT gratuit.

**7. Test energylab.** `cftc.cot` → percentile sur 3 ans du net MM/OI (`monitor.stats.percentile_rank`) ; rendements futurs à 1, 4 et 12 semaines par décile ; s'attendre à un résultat nul. Un test négatif propre est utile pour le desk.

**8. Confiance : 2/5** (sur l'existence d'un effet ; 4/5 sur « il n'y a pas de preuve publiée »).

---

## Fiche 9 : roll des indices (Goldman roll, BCOM/GSCI), un effet fort jusqu'en 2011, quasi disparu ensuite

**1. Résultat**
- Front-running du roll S&P GSCI (5e au 9e jour ouvré, 20 % par jour) en le devançant de 10 ou 5 jours ouvrés, 2000 à mars 2010 : **Sharpe jusqu'à 4,39**, skew positif. Coût pour les investisseurs indiciels : environ **3,6 % de rendement par an** ; aucun effet sur un groupe de contrôle de 18 commodities hors indice (Mou, 2010, abstract SSRN vu dans les résultats de recherche ; le détail des 10 et 5 jours vient d'une copie Scribd **[non vérifié]**).
- Event study sur de nombreux marchés : le spread nearby−deferred **se comprime significativement pendant les rolls entre 1991 et 2011, puis revient après** ; **l'effet disparaît sur 2012-2019**, ce que les auteurs attribuent à la liquidité du trading électronique (Irwin, Sanders, Yan, AEPP 2023, abstract lu).
- Calendrier du roll GSCI : jours ouvrés 5 à 9, 20 % par jour (Goldman Sachs / S&P).

**2. Sources.** Mou (académique) : https://papers.ssrn.com/abstract=1716841 ; Irwin, Sanders, Yan (académique) : https://econpapers.repec.org/RePEc:wly:apecpp:v:45:y:2023:i:2:p:1025-1050 ; règles GSCI (praticien) : https://www.goldmansachs.com/what-we-do/FICC-and-equities/business-groups/sts-folder/gsci/roll-period.html ; Peterson 2013 (explication alternative par le calcul de l'indice) : https://ageconsearch.umn.edu/record/285790/files/Peterson_NCCC-134_2013.pdf

**3. Mécanisme.** Des flux massifs, prévisibles et insensibles au prix (vendre M1, acheter M2) font pression sur le calendar spread ; les teneurs de marché et les desks d'arbitrage se positionnent avant.

**4. Robustesse.** **Fortement érodé** depuis 2012 (liquidité électronique, indices qui étalent leurs rolls, AUM indiciels plus faibles). Il peut réapparaître sur des contrats moins liquides ou lors de chocs de flux (forte souscription d'ETF : USO en avril 2020).

**5. Exploitation.** Pour un trader physique ou de spreads : connaître le calendrier (GSCI jours 5-9, BCOM jours 6-10, USO selon le prospectus) et **éviter de traverser le spread contre le flux** pendant ces fenêtres ; plutôt fournir de la liquidité. Ce n'est plus une stratégie autonome.

**6. Données.** Calendriers des rolls : publics et gratuits. Spreads : EIA `RCLC1-RCLC2` (1983-2024), Yahoo par contrat ensuite.

**7. Test energylab.** Calculer les jours ouvrés du mois (`contracts` gère déjà les expiries) ; rendement moyen de `RCLC1-RCLC2` sur les jours −10..−1, 5..9 et +1..+5 autour de la fenêtre GSCI, par sous-période (2000-2011 contre 2012-2024) ; t-stat. Le test est entièrement faisable avec des données gratuites.

**8. Confiance : 4/5** sur l'historique ; **2/5** sur l'exploitabilité aujourd'hui.

---

## Fiche 10 : effets autour de l'expiry CL et du roll USO

**1. Résultat**
- Roll USO (CFTC, mars 2008 à février 2009, 12 rolls) : les jours de roll, **les bid-ask se resserrent, la profondeur et la résilience augmentent**, et davantage de comptes fournissent de la liquidité ; aucune preuve de stratégies prédatrices systématiques (Bessembinder, Carrion, Tuttle, Venkataraman, JFE 2016).
- ETF autour de l'expiration du WTI, 1998/2006 à mai 2026 : rendements moyens **négatifs** autour de l'expiry ; USO baisse le jour J et surtout à J+1 ; short USO sur J et J+1 ≈ **2,37 % cumulés au total, plat ces dernières années** ; BNO−USO ≈ +0,20 % à J+1 (Quantpedia, coûts non inclus).
- 20 avril 2020 : le contrat CL mai 2020 passe de 17,73 $ à **−37,63 $**. Le rapport intérimaire du staff de la CFTC note une capacité de Cushing quasi saturée et **une baisse de liquidité sur le contrat de mai commencée bien avant le 20 avril**, sans identifier de cause racine.

**2. Sources.** Bessembinder et al. (académique) : https://www.cftc.gov/idc/groups/public/@economicanalysis/documents/file/oce_predatorysunshine0314.pdf ; Quantpedia (blog quant) : https://quantpedia.com/crude-oil-futures-expiration/ ; CFTC (régulateur) : https://cftc.gov/media/5296/InterimStaffReportNYMEX_WTICrudeOil/download

**3. Mécanisme.** Le contrat CL est à **livraison physique à Cushing** : à l'approche du dernier jour de trading, seuls ceux qui ont accès au stockage peuvent rester longs. Les longs financiers doivent sortir, d'où un risque de squeeze à la baisse quand le stockage est rare (contango extrême), ou à la hausse quand les stocks sont au fond de cuve.

**4. Robustesse.** L'effet ETF moyen est **faible et en déclin**. Le vrai risque est conditionnel : **taux d'utilisation de Cushing élevé, contango profond et open interest encore important à J−3** sont les ingrédients d'avril 2020.

**5. Exploitation.** Surveiller l'open interest restant sur le front et l'utilisation de Cushing avant l'expiry ; options sur le spread M1-M2 ou short M1/long M2 dans le scénario de cuves pleines ; ne pas être le long non physique à J−2.

**6. Données.** Expiries : gratuit (`energylab.contracts.future_expiry`). Open interest par contrat : CME (gratuit en quotidien, historique payant). Cushing : EIA gratuit.

**7. Test energylab.** Étude d'événement autour de `future_expiry("CL", …)` sur `RCLC1` et `RCLC1-RCLC2`, conditionnée au quantile de `cushing_stocks`/capacité. Le flag « expiry + Cushing > 80 % » est à ajouter dans `monitor.flags`.

**8. Confiance : 2/5** (effet moyen) ; **4/5** sur le mécanisme de risque conditionnel.

---

## Fiche 11 : momentum time-series et cross-sectional dans l'énergie

**1. Résultat**
- Commodities, janvier 1979 à septembre 2004, 31 marchés : 13 stratégies de momentum cross-sectional rentables (horizons de 1 à 12 mois), **9,38 % par an en moyenne** contre −2,64 % pour le long-only équipondéré. Les gagnantes **achètent la backwardation et vendent le contango** (Miffre & Rallis, JBF 2007, via résumé de recherche).
- GHR, 1971-2010 : le tri sur le momentum (rendement de futures sur 12 mois) donne un écart de **11,94 % par an (t = 4,40)**, et le momentum spot **11,88 %** ; les deux sont liés aux stocks bas (lu).
- Time-series momentum, 58 instruments dont l'énergie : significatif sur chaque instrument (Moskowitz, Ooi, Pedersen, JFE 2012). **Performance en baisse après 2009, en particulier dans les commodities** (Georgopoulou & Wang 2016, cités dans une réplication).
- WTI : rester hors du marché un mois après un mois de rendement négatif aurait rapporté 22 % par an sur 1985-2010 (Hanstveit, mémoire, **faible poids**).

**2. Sources.** Miffre & Rallis : https://climateinstitute.edhec.edu/publications/momentum-strategies-commodity-futures ; MOP : https://papers.ssrn.com/abstract=2089463 ; NBIM, note de discussion (praticien) : https://www.nbim.no/globalassets/documents/news/2014/discussionnote_time_series_momentum_latest.pdf ; réplication : https://run.unl.pt/bitstreams/3a74d44e-542e-440d-83b5-b5f44247f18f/download ; Fuertes, Miffre, Rallis 2010 (momentum combiné à la term structure) : https://openaccess.city.ac.uk/id/eprint/6416/1/Fuertes_Miffre_Rallis_JBF2010(CRO).pdf ; CME, « Improving time-series momentum strategies » (praticien) : https://www.cmegroup.com/content/dam/cmegroup/education/files/improving-time-series-momentum-strategies.pdf

**3. Mécanisme.** Sous-réaction aux chocs physiques lents (les stocks s'ajustent sur des mois), flux des CTA, et corrélation avec le carry (le momentum passe en partie par le carry).

**4. Robustesse.** C'est le style le plus **crowdé** (CTA). Les décrochages de 2009-2019 sont documentés. Le momentum sert surtout de **diversifiant en crise**. Sur le pétrole seul, le time-series momentum mono-actif est très bruité.

**5. Exploitation.** Filtre de tendance pour ne pas s'opposer aux CTA lors d'une cassure ; anticiper les flux CTA (niveaux de déclenchement des moyennes mobiles), ce qui recoupe la fiche 7.

**6. Données.** Gratuites (prix rollés).

**7. Test energylab.** Signe du rendement sur 12 mois (ou 1, 3, 6 mois) de la série rollée CL, BZ, HO, RB → `backtest_signal(lag=2)`, sizing par `realized_vol` ; sous-périodes avant et après 2009 ; combinaison avec la fiche 1 (carry) pour tester leur redondance.

**8. Confiance : 3/5.**

---

## Fiche 12 : réactions aux décisions OPEP / OPEP+

**1. Résultat**
- Spot et futures, 1983-2008 : **seules les annonces de baisse de production** ont un effet significatif, et cet effet **décroît avec la maturité**. Les rendements persistent après une baisse : un long pris **le lendemain de la fin de la conférence** génère des excess returns (Demirer & Kutan, Energy Economics 2010, abstract lu).
- La volatilité culmine **le jour suivant la réunion finale** : les décisions ne sont pas totalement anticipées (FMI, WP 2022, futures Brent à 3 mois, fenêtre de 11 jours).
- Les effets varient selon la période et le type d'annonce (baisse, hausse, maintien) : Bae & Heo 2017 ; Hyndman 2005 trouve des rendements anormaux positifs pour les baisses, négatifs pour le statu quo, nuls pour les hausses (sur des actions pétrolières).

**2. Sources.** Demirer & Kutan (académique) : https://ideas.repec.org/a/eee/eneeco/v32y2010i6p1467-1476.html ; FMI WP/22/183 (institutionnel) : https://www.imf.org/-/media/files/publications/wp/2022/english/wpiea2022183-print-pdf.pdf.md ; Hyndman : https://econwpa.ub.uni-muenchen.de/econ-wp/io/papers/0511/0511016.pdf ; Till, CAIA 2015, sur l'OPEP et la courbe (praticien) : https://caia.org/sites/default/files/AIAR_Q3_2015-02_OPEC_Till.pdf

**3. Mécanisme.** Une baisse de production réduit l'offre attendue et resserre le prompt plus que le différé (effet sur la pente). L'asymétrie vient de la crédibilité : les baisses sont coûteuses, donc informatives ; les hausses sont souvent déjà la réalité.

**4. Robustesse.** L'échantillon s'arrête en 2008. Depuis OPEP+ (2016), les décisions sont largement télégraphiées par la presse (sources « delegates »), si bien que l'effet se déplace **avant** la réunion. À revalider sur 2016-2026.

**5. Exploitation.** Trades de pente (une baisse crédible achète M1-M6 ou Dec-Dec) plutôt que du flat price ; achat de vol implicite avant les réunions à forte incertitude ; drift post-réunion après les baisses surprises.

**6. Données.** Dates et décisions OPEP : gratuites (communiqués OPEC.org, à compiler à la main). Prix : gratuits.

**7. Test energylab.** Construire un CSV des réunions OPEP+ 2016-2026 avec leur type ; étude d'événement des rendements CL/BZ rollés et de `RCLC1-RCLC4` sur J−5..J+10. **Manque :** le calendrier OPEP (à créer).

**8. Confiance : 2/5** (vieux échantillon, régime changé).

---

## Fiche 13 : saisonnalité du WTI

**1. Résultat**
- WTI, 1986-2020 : **force de mars à mai et faiblesse en novembre-décembre**, mais un écart-type mensuel de **6,7 % à 14,2 %** qui rend le pattern difficile à exploiter (CXO Advisory, résumé, étude payante).
- Saisonnalité de « trading time » sur les futures WTI : à maturité donnée, les prix les plus hauts correspondent aux transactions faites **en juillet** et les plus bas à celles faites **en décembre** (Ewald et al., Energy Economics 2022).
- Le spot WTI gagne en moyenne de 14 % (sur 10 ans) à 20 % (sur 5 ans) entre la première semaine de janvier et la première semaine de juillet (Barchart/Nasdaq, **praticien, non testé formellement**).

**2. Sources.** CXO : https://www.cxoadvisory.com/calendar-effects/any-seasonality-for-oil-prices/ ; Ewald et al. (académique) : https://eprints.gla.ac.uk/281581/1/281581.pdf ; Nasdaq/Barchart : https://www.nasdaq.com/articles/energy-sector:-what-are-the-seasonal-patterns

**3. Mécanisme.** Demande des raffineries (remontée des runs après la maintenance de printemps, saison de conduite aux États-Unis) et cycle de stocks. Pour le brut, la saisonnalité porte davantage sur **les spreads et les cracks** que sur le prix plat.

**4. Robustesse.** Le prix plat est faible et bruité. La saisonnalité des **spreads calendaires** et des cracks est plus robuste (voir les axes produits).

**5. Exploitation.** Plutôt sur des spreads : Q2/Q4, ou spreads de mois qui encadrent la maintenance des raffineries, ou en combinaison avec la fiche 3 (stocks contre moyenne saisonnière sur 5 ans).

**6. Données.** Gratuites.

**7. Test energylab.** `monitor.stats.seasonal_z` et `monitor.models.seasonal_range` existent déjà ; rendement mensuel moyen de la série rollée CL et t-stat par mois (correction de Bonferroni sur 12 tests) ; idem sur `RCLC1-RCLC2`.

**8. Confiance : 2/5.**

---

## Top 3 (solidité × exploitabilité × testabilité avec des données gratuites)

1. **Fiche 3, stocks de Cushing / taux d'utilisation → spreads calendaires WTI.** Mécanisme physique incontestable (theory of storage, pente brute de −3,1 avec t = −5,8 chez GHR ; épisodes de 2016, 2020 et 2026 documentés par l'EIA et le CME). Exploitable directement en spreads M1-M2/M1-M3 et options sur spreads, cœur de métier d'un desk physique. Testable entièrement gratuitement : EIA Cushing + `RCLC1..4` (1983-2024) + `monitor.stats`/`models`. Une prédiction résiduelle reste à démontrer.
2. **Fiches 1 et 2, carry / pente de courbe comme prime de risque.** Le facteur le plus répliqué (Sharpe de 0,50 à 0,64 en carry commodities chez KMPV ; 7,7 % contre 1,8 % chez Levine et al./AQR ; high minus low basis de 10,6 % par an chez GHR). Il sert de biais de sizing directionnel et de choix du point de courbe. Testable avec EIA `RCLC1..4`. Limites : rupture de 2005 (Hamilton-Wu), crash risk.
3. **Fiche 7, changements de positions COT (hedgers fournisseurs de liquidité).** Résultat publié au Journal of Finance avec des magnitudes nettes (≈ 67 pb sur 20 jours entre quintiles extrêmes, ≈ 9 % par an) ; données CFTC gratuites déjà dans `energylab.data.cftc` ; exploitable comme filtre de timing hebdomadaire. Puissance incertaine sur l'énergie seule.

*Mention :* la fiche 5 (surprise EIA) est la plus solide statistiquement (confiance 5/5), mais l'effet est absorbé en quelques minutes et le consensus n'est pas gratuit. La fiche 9 (roll des indices) est un très bon test « historique » gratuit, mais l'effet a disparu depuis 2012.
