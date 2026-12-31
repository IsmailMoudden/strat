# 04 — Sentiment, texte et données alternatives (WTI, Brent, cracks)

Recherche faite le 30/12/2026. Chaque chiffre vient d'une source dont l'URL a été lue ou vue dans un résultat de recherche. Les chiffres que je n'ai pas pu lire dans la source sont marqués **[non vérifié]**.

## Ce qu'on retient en une minute

1. **Le volume et l'attention comptent plus que la polarité.** Compter les articles (news sur l'OPEP, nombre total de titres) prédit la volatilité mieux qu'un score positif/négatif générique comme FinBERT. Sur le pétrole, la polarité générique est souvent inutile : « hausse des prix » est une bonne nouvelle pour un producteur et une mauvaise pour un raffineur.
2. **Le texte aide sur la direction à moyen horizon (semaines, mois) seulement s'il est spécifique à l'énergie** : listes de mots énergie, thèmes, distinction offre/demande. Il n'aide pas sur la vol, où les variables de risque classiques (vol passée, OVX, HAR) restent meilleures.
3. **Un choc géopolitique arrive vite et repart vite.** Il produit un gros mouvement immédiat, puis peu ou pas de dérive. Pour un trader, c'est un signal de vol et de skew plus qu'un signal directionnel, sauf si l'offre de pétrole est physiquement touchée.
4. Presque toutes les études « sentiment » sont **in-sample, sur des échantillons courts et non répliquées**. Les exceptions crédibles sont Calomiris et al. (hors échantillon, code public) et Gifuni (résultats reproduits par l'éditeur de la revue).

## Ce que collecte déjà energylab (`energylab/data/news.py`)

- **Flux RSS** (oilprice.com, CNBC Energy, Hellenic Shipping, Offshore Technology, EIA Today in Energy) et **GDELT DOC API en mode `artlist`** : une liste d'articles récents filtrés par requête, normalisée en DataFrame.
- **Rien n'est historisé** : pas de série temporelle de ton ou de volume. L'IA (`ai/tools.py::news`) lit ces titres de façon qualitative.
- **Ce qui manque pour tester les fiches** :
  - une série historique quotidienne de volume et de ton (GDELT DOC propose des modes `timelinevol` / `timelinetone` ; profondeur d'historique **[non vérifié]**, GDELT 1.0/2.0 brut ou BigQuery pour remonter plus loin) ;
  - un loader GPR / AI-GPR ;
  - un module d'**IC et d'event study** (`backtest_signal` ne calcule que le P&L d'une position) ;
  - une cible de vol réalisée.
- **Piège à garder en tête** : `backtest_signal` compte les sauts de roll comme du P&L sur une série front-month continue (voir ses `assumptions`). Les signaux à horizon de plusieurs semaines sur CL=F en sont contaminés : il faut une série ajustée du roll.

---

## Fiche 1 — Mesures textuelles énergie : prédiction hors échantillon des rendements futures pétrole à 8 semaines

- **Résultat** :
  - **Données** : un corpus Thomson Reuters d'articles énergie, résumé en 7 thèmes (Louvain sur une liste de mots énergie). Pour chaque thème, une fréquence et un sentiment (dictionnaire Loughran-McDonald), plus une mesure d'« entropie » (le caractère inhabituel des news).
  - **Échantillon** : hebdomadaire, avril 1998 à mars 2020, prévision à 8 semaines.
  - **Hors échantillon** : la meilleure prévision mélange la moyenne glissante et un modèle lasso à 2 variables texte. Elle atteint un **R² OOS de 1,34 % sur les rendements futures** (0,59 % sur le spot).
  - **Gain économique** : environ **8,71 %/an** de gain espéré, en annualisation grossière (×52/8), contre 6,23 %/an pour une allocation passive.
  - **Comparaison avec les variables classiques** : les variables non textuelles (basis, positions, macro, etc.) n'ont **aucun** pouvoir OOS sur les rendements. En revanche, elles battent le texte pour prévoir la **variation de vol** (R² OOS de 8,44 %).
- **Source** : Calomiris, Çakır Melek, Mamaysky, « Big Data Meets the Turbulent Oil Market », KC Fed RWP 20-20 (version nov. 2022), académique. https://www.kansascityfed.org/documents/9269/rwp20-20calomiriscakirmelekmamaysky-v2.pdf ; NBER w29379 https://nber.org/system/files/working_papers/w29379/w29379.pdf. Code et liste de mots : github.com/hmamaysky/Energy (cité dans le papier).
- **Mécanisme** : l'information diffuse lentement, et les primes de risque varient dans le temps. Le texte capte en temps réel des développements (offre, géopolitique, entreprises) que les données macro publiées mensuellement avec retard ne voient pas encore.
- **Robustesse** :
  - **Points forts** : un vrai test OOS, un ensemble de variables qui change dans le temps, et un bootstrap contre le biais de Stambaugh.
  - **Limite 1** : les variables sélectionnées **changent d'une période à l'autre**. Aucun thème n'est un prédicteur stable.
  - **Limite 2** : un R² de 1,3 % à 8 semaines est petit mais typique en finance. Le chiffre de 8,7 %/an est une borne théorique, pas un backtest net de frais.
  - **Pas crowdé à ma connaissance** : la mise en œuvre est lourde.
- **Exploitation trader** : un biais directionnel lent, d'un à deux mois, sur CL/BZ, à combiner avec le carry/momentum. Ce n'est pas un signal de timing de vol.
- **Données** : Reuters est payant. **Proxy gratuit** : le texte GDELT, ou les titres collectés par `news.py` en accumulant l'historique, avec la liste de mots du repo GitHub.
- **Test energylab** :
  1. historiser les titres (store), appliquer la liste de mots, calculer fréquence et sentiment LM par thème chaque semaine ;
  2. régression rolling sur les rendements 8 semaines de CL (série ajustée du roll), puis R² OOS façon Campbell-Thompson.
  - **À ajouter** : un module `research/predictive.py` (IC, R² OOS, Diebold-Mariano).
- **Confiance : 4/5**

## Fiche 2 — Le nombre de news bat le sentiment pour prédire la direction de la vol réalisée Brent à J+1

- **Résultat** :
  - **Données** : 592 858 titres Thomson Reuters Eikon (2014-2023/24), vol réalisée Brent calculée sur des rendements 5 minutes, cible = la vol de demain monte-t-elle ou non.
  - **Précision OOS**, fenêtre rolling :
    - le simple **comptage de news** atteint **70,5 %**, contre **64,9 % pour HAR** (McNemar p = 0,039) ;
    - les embeddings FastText atteignent 71,4 % (p = 0,013) ;
    - LLaMA et Gemini font 68-69 %, sans écart significatif avec HAR ;
    - les **scores de sentiment font pire que HAR** : FinBERT-sentiment 53,7 %, VADER 57,8 %, CrudeBERT 61,1 %.
- **Source** : Hashami & Maldonado (Univ. Essex), arXiv 2508.20707, académique (preprint). https://arxiv.org/html/2508.20707v1
- **Mécanisme** : l'intensité du flux de news mesure l'arrivée d'information. Dans la logique de la *mixture of distributions hypothesis*, plus d'information veut dire plus de volume et plus de vol. Le *signe* de la news compte peu pour la vol.
- **Robustesse** :
  - **Limites** : un seul papier, un preprint, une classification binaire (pas d'ampleur), un léger flou sur la période.
  - **Cohérence** : le résultat va dans le même sens que Plante (Fiche 5) et Elshendy et al. (Fiche 10), pour qui le nombre d'articles GDELT est un des meilleurs prédicteurs.
  - **Mais** le modèle utilise les news seules : on ne sait pas si elles **ajoutent** quelque chose à HAR quand on combine les deux.
- **Exploitation trader** : timing de vol. Un pic de volume de news hors calendrier OPEP/EIA est une raison de ne pas vendre de vol demain, ou d'acheter des straddles courts. C'est aussi un filtre de régime pour réduire la taille des stratégies de portage.
- **Données** : **gratuit** via le volume d'articles GDELT (requête « crude oil OR Brent OR OPEC ») et la vol réalisée journalière de CL/BZ (Yahoo, en close-to-close faute d'intraday).
- **Test energylab** :
  1. ajouter `news.gdelt_timeline(query, mode="timelinevol")` ;
  2. la cible est le signe de ΔRV, avec RV = |r| ou Parkinson à partir de l'OHLC Yahoo ;
  3. régression logistique rolling de HAR + volume news, comparée à HAR seul (précision, McNemar) ;
  4. économie : un short straddle filtré dans `backtest_structure` (la vol est pricée par modèle, donc indicatif).
- **Confiance : 3/5**

## Fiche 3 — News géopolitiques : gros impact immédiat, pas de dérive ensuite. Les news macro de croissance prédisent à un mois

- **Résultat** :
  - **Données** : scores de sentiment RavenPack, 2000 à mars 2013, futures pétrole.
  - **Géopolitique, effet immédiat** : une baisse d'un écart-type du score « war & conflict » va avec **+14,4 pb** de rendement pétrole le jour même, contre une moyenne inconditionnelle de 4 pb.
  - **Géopolitique, pas de dérive** : les news géopolitiques n'ont **aucune prévisibilité**. Elles augmentent le volume et le désaccord entre traders.
  - **Macro** : un écart-type de plus sur les news de croissance du PIB prédit **+2,90 pp** de log-rendement le mois suivant (t = 2,26).
  - **Chocs d'offre et de demande, au jour le jour** : un choc d'offre (positif pour le prix) donne +8,8 pb, un choc de demande +11,65 pb.
- **Sources** :
  - Brandt & Gao, « Macro Fundamentals or Geopolitical Events? A Textual Analysis of News Events for Crude Oil » (2016), académique. https://conference.nber.org/conf_papers/f89483/f89483.pdf
  - Confirmation macro : ECB Economic Bulletin box 2023/8 (BVAR mensuel 2000-2023). Un choc GPR global **fait baisser** le Brent d'environ 1,2 % après un trimestre. Les chocs GPR spécifiques à la Russie, Israël, la Chine ou le Venezuela font monter le Brent de 0,8 à 1,5 % à l'impact (Russie encore à +2 % après un trimestre). La plupart des effets sont non significatifs au-delà d'un trimestre. Épisodes cités : Ukraine 2022, Brent environ +30 % en deux semaines puis retour au niveau d'avant l'invasion en environ huit semaines ; 9/11, +5 % puis -25 % en 14 jours. https://www.ecb.europa.eu/pub/economic-bulletin/focus/2024/html/ecb.ebbox202308_02~ed883ebf56.en.html
  - Banque de France WP1005 (2025) : les chocs géopolitiques *liés à l'énergie* font monter le pétrole, les chocs géopolitiques *macro* le font baisser. https://www.banque-france.fr/system/files/2025-07/WP1005.pdf
- **Mécanisme** : la géopolitique est une information ambiguë. Le marché surréagit avec une prime de peur, puis corrige si l'offre physique n'est pas touchée. L'information macro est mieux comprise mais intégrée lentement.
- **Robustesse** :
  - Brandt-Gao est **in-sample** et l'échantillon s'arrête en 2013.
  - L'ECB est un VAR structurel, pas une prévision.
  - Mais **trois sources indépendantes** concluent au même schéma : pic puis retour, sauf si l'offre est touchée.
- **Exploitation trader** :
  - **Pas de suivi de tendance sur un titre géopolitique.** Il vaut mieux attendre et fader le pic quand le flux physique n'est pas affecté.
  - **Vol** : la vol implicite et le skew call montent au moment du choc. Vendre la vol, ou des call spreads riches, après le pic quand la menace ne se concrétise pas est le trade naturel, à petite taille, car la queue de distribution est réelle.
  - **Macro** : un biais lent dans le sens des news de croissance.
- **Données** : RavenPack est payant. **Proxy gratuit** : GPR et AI-GPR (Fiche 4), et le ton GDELT filtré sur des thèmes conflit.
- **Test energylab** : event study sur les jours où l'Oil GPR ou le GPR dépasse 2σ. Rendement cumulé CL/BZ à J+1, J+5, J+20, et changement d'OVX (FRED `OVXCLS`), séparément pour les cas « offre touchée » et « non touchée » (Oil GPR vs Non-Oil GPR).
- **Confiance : 3/5** pour le schéma pic puis retour, **2/5** pour la prévisibilité macro.

## Fiche 4 — AI-GPR (Iacoviello & Tong, déc. 2026) : un indice quotidien des perturbations géopolitiques de l'offre pétrolière, gratuit, depuis 1960

- **Résultat** :
  - **Construction** : GPT-4o-mini note chaque article (NYT, WaPo, Chicago Tribune) de 0 à 1 selon l'intensité du risque géopolitique. Les articles notés au-dessus de 0,5 et contenant des mots pétrole sont reclassés : y a-t-il une perturbation de l'offre pétrolière causée par la géopolitique, et dans quelle région ?
  - **Couverture** : 12,6 % des articles GPR > 0,5 contiennent des mots pétrole, 9,3 % sont classés perturbation. Par région : Moyen-Orient 63 %, Russie 14 % (en forte hausse après 2014).
  - **Sous-indices disponibles** : Oil GPR, Oil Threats, Oil Acts, Non-Oil GPR, et des indices par type d'événement, par région et bilatéraux.
  - **Application des auteurs** : les jours où l'indice Oil-Threats dépasse son écart-type servent d'instrument (variation du WTI autour de l'événement). Le proxy-SVAR mensuel 1985-2026 a un **F de première étape de 38**, donc un instrument fort.
  - **Aucun test de trading publié.**
- **Sources** :
  - page et données : https://www.matteoiacoviello.com/ai_gpr.html ; slides : https://www.matteoiacoviello.com/research_files/AI_GPR_SLIDES.pdf (académique, Fed Board) ;
  - GPR classique, avec ses sous-indices « menaces » et « actes » (GPRT/GPRA) : https://www.matteoiacoviello.com/gpr.htm
- **Mécanisme** : la distinction menace / acte est cruciale pour un desk. Une menace fait monter l'incertitude et la prime de risque (vol, skew). Un acte qui touche l'offre change le bilan offre-demande (prix, spreads de structure, cracks si des raffineries ou des routes de produits sont touchées).
- **Robustesse** :
  - **Tout neuf**, donc non crowdé, mais sans validation OOS en trading.
  - **Biais d'anticipation (look-ahead)** possible : le LLM peut « savoir » ce qui s'est passé ensuite. Les auteurs fournissent un jeu de « hindsight test », à vérifier.
  - La publication est quotidienne mais **mise à jour avec retard** (fichier daté), à vérifier pour un usage live.
- **Exploitation trader** :
  - filtre de régime : quand l'Oil GPR Threats est élevé, ne pas vendre de skew call et réduire les shorts de vol ;
  - signal de spread : la sous-série Russie face au Brent-WTI ou au crack diesel, la sous-série Moyen-Orient face au Brent-Dubaï (pas dans les données gratuites).
- **Données** : **gratuites** (CSV quotidien `ai_gpr_data_daily.csv`).
- **Test energylab** :
  1. loader `data/gpr.py` ;
  2. régressions des rendements CL/BZ à J+1/J+5/J+20 et de ΔOVX sur ΔOil-Threats et ΔOil-Acts ;
  3. comparer à `Non-Oil GPR`, en rolling, avec rapport d'IC.
  - **Le test le plus rapide et le plus original du lot.**
- **Confiance : 3/5** (données excellentes, exploitation non prouvée)

## Fiche 5 — L'attention médiatique sur l'OPEP annonce une hausse de la vol réalisée et implicite

- **Résultat** :
  - **Indice** : nombre d'articles « OPEP » dans 4 journaux US (dont NYT, WSJ, Houston Chronicle), mensuel 1986-2016, 22 183 articles.
  - **Effet** : dans un VAR bivarié, un choc non anticipé d'un écart-type sur l'indice fait monter **la vol réalisée et la vol implicite WTI de 1 à 2 points de vol** à l'impact, significatif à 95 %.
  - **Corrélation** : l'indice est fortement corrélé au Google SVI « OPEC » (2004-2016).
- **Source** : Plante, « OPEC in the News », Dallas Fed WP 1802, publié dans Energy Economics 80 (2019), académique. https://www.dallasfed.org/-/media/documents/research/papers/2018/wp1802.pdf
- **Mécanisme** : l'attention mesure l'incertitude sur la politique de production. L'auteur note aussi que l'attention est parfois **endogène** (krachs de 2008 et 2014) : c'est la chute de prix qui crée l'attention.
- **Robustesse** :
  - **Limites** : VAR in-sample, données mensuelles, causalité ambiguë.
  - **Force** : un effet très intuitif, cohérent avec la Fiche 2.
- **Exploitation trader** :
  - calendrier de vol autour des réunions OPEP+ : si l'attention monte de façon anormale avant la réunion, le straddle « event » est moins cher qu'il ne devrait ;
  - inversement, vendre la vol post-réunion quand l'attention retombe.
- **Données** : **gratuites**, Google Trends « OPEC » et volume GDELT « OPEC ».
- **Test energylab** : volume GDELT/Trends hebdomadaire, puis régression de ΔRV et ΔOVX à 1-4 semaines, avec un contrôle de la vol passée (sinon le résultat est trivial).
- **Confiance : 3/5**

## Fiche 6 — Annonces OPEP : seules les baisses de production comptent, et elles ont historiquement dérivé ensuite

- **Résultat** :
  - **Demirer & Kutan (Energy Economics 2010), 1983-2008** : seules les annonces de **baisse** de production ont un effet significatif. L'effet diminue avec la maturité du contrat, ce qui veut dire que la structure de la courbe bouge. Les rendements **persistent** après la réunion : un long ouvert le lendemain de la fin de la conférence a dégagé un excès de rendement. Chiffres de l'abstract non lus en détail **[non vérifié pour les montants]**.
  - **Loutia, Mellios, Andriosopoulos (Energy Policy 2016), 1991-2015** : l'effet est plus net pour « cut » et « maintain », il diffère entre WTI et Brent et il est sensible au benchmark choisi.
  - **Känzig (AER 2021)** : la variation des futures WTI dans une fenêtre étroite autour des annonces OPEP sert à mesurer une « surprise d'offre ». Une surprise négative fait monter le prix immédiatement, puis la production baisse progressivement.
- **Sources** :
  - Demirer & Kutan : https://ideas.repec.org/a/eee/eneeco/v32y2010i6p1467-1476.html
  - Loutia et al. : https://econpapers.repec.org/RePEc:eee:enepol:v:90:y:2016:i:c:p:262-272
  - Känzig : https://www.aeaweb.org/doi/10.1257/aer.20190964 ; slides EIA https://www.eia.gov/finance/markets/reports_presentations/2022/Kangiz_EIA22_slides.pdf ; données de réplication https://www.openicpsr.org/openicpsr/project/122886/view
  - Critique : la Dallas Fed WP 2310 juge les 6 premières années de surprises quotidiennes inadaptées : https://www.dallasfed.org/-/media/documents/research/papers/2023/wp2310.pdf
  - Tous académiques.
- **Mécanisme** : la crédibilité d'une baisse est incertaine au départ (respect des quotas). Le marché l'intègre au fur et à mesure qu'il observe la discipline des membres.
- **Robustesse** :
  - **Échantillons anciens**, d'avant l'OPEP+ et d'avant le schiste.
  - Depuis 2016, l'OPEP+ communique en amont (fuites aux agences, réunions JMMC), donc la surprise est en partie pricée avant. L'anomalie est probablement **affaiblie ou crowdée**.
  - À re-tester sur 2017-2026 avant toute utilisation.
- **Exploitation trader** :
  - mesurer la surprise (variation des 12 premiers mois de la courbe autour de l'annonce), puis surveiller la dérive à J+1/J+10 ;
  - les spreads calendaires (M1-M6) réagissent plus que l'outright.
- **Données** : la courbe Yahoo (`yahoo.curve`) est gratuite mais ne donne que les closes quotidiens. Le calendrier des réunions OPEP est à construire à la main (gratuit). Pas d'intraday.
- **Test energylab** : un CSV des dates OPEP/OPEP+ (cut, hike, maintain), puis event study CL et spread M1-M6. Avec `backtest_signal` : long CL de J+1 à J+10 après un « cut », sur 2000-2016 puis 2017-2026 séparément.
- **Confiance : 2/5** (effet ancien, probablement érodé, mais test bon marché)

## Fiche 7 — Indices de sentiment pétrole à partir de 6 millions de news (1982-2021) : gains en prévision mensuelle. Les indices d'incertitude textuelle ne marchent pas

- **Résultat** :
  - **Construction** : indices de sentiment et d'incertitude construits sur plus de 6 millions de news (FT, Thomson Reuters, The Independent), janvier 1982 à juin 2021. Ils sont ajoutés comme 5e variable dans un BVAR à volatilité stochastique sur le prix réel mensuel du pétrole.
  - **Évaluation** : OOS récursive à partir de 2001. Le sentiment de type BERT améliore significativement la prévision à court terme, au seuil de 1 % sur le WTI et de 5 % sur le Brent, contre la marche aléatoire. Le gain va jusqu'à **10 % de MSPE** à moyen terme.
  - **Conditions** : les gains sont plus forts en récession et en période de forte vol.
  - **Échec** : les mesures d'**incertitude** textuelle donnent des prévisions **peu fiables**, avec des faux pics comme +13 % en mai 2000 alors que le marché était calme.
  - **Reproductibilité** : les résultats ont été **reproduits par l'éditeur en chef** de la revue (sept. 2025).
- **Source** : Gifuni, « Whispers in the oil market », International Journal of Forecasting 42 (2026) 587-601, académique, code sur github.com/gifuniluigi/ijof-wom_esui. https://strathprints.strath.ac.uk/94534/7/Gifuni-IJF-2025-Whispers-in-the-oil-market.pdf
- **Mécanisme** : le sentiment réagit tout de suite aux événements économiques et géopolitiques, alors que les fondamentaux (production, stocks, activité) sortent avec un mois de retard ou plus.
- **Robustesse** : bonne (OOS, échantillon long, reproduction). Mais la cible est **le prix réel mensuel** : utile pour la macro et la vue fondamentale, pas pour du trading quotidien.
- **Exploitation trader** :
  - un input de vue fondamentale à 1-3 mois ;
  - le résultat négatif est aussi précieux : **ne pas utiliser d'indice « d'incertitude » textuel naïf** comme signal de vol, il vaut mieux l'OVX ou le volume de news.
- **Données** : le corpus est payant (Factiva/Reuters), mais le code est public. **Proxy gratuit** : sentiment mensuel des titres GDELT.
- **Test energylab** : agrégation mensuelle du ton GDELT, puis ajout à un modèle simple (AR ou VAR avec FRED : production industrielle, dollar) sur le WTI mensuel FRED (`MCOILWTICO`), avec ratio de MSPE. Il manque un petit module VAR/BVAR (statsmodels suffit).
- **Confiance : 3/5**

## Fiche 8 — LLM contre FinBERT : un gain réel mais modeste, et le sentiment générique est inutile sur le pétrole

- **Résultat** :
  - **Dai et al. (arXiv 2603.11408, 2026)** :
    - données : news énergie 2020-2025, cible = direction hebdomadaire des futures WTI, **seulement 313 semaines**, CV avec 5 fenêtres extensibles ;
    - **GPT-4o + FinBERT : AUC 0,65 contre 0,57** pour le baseline AlphaVantage ;
    - meilleur **IC = 0,25 (GPT-4o seul)** ;
    - mais la précision est de 0,56 alors qu'environ 53 % des semaines sont haussières : **à peine mieux qu'une prédiction constante**, aucun test de significativité, écarts-types entre fenêtres qui se chevauchent ;
    - selon le SHAP, les variables d'intensité et d'incertitude dominent.
  - **CrudeBERT (Kaplan et al., 2023)** : FinBERT ne donne « aucune lecture claire » de l'évolution du pétrole sur plus de 10 ans de titres. Une version qui encode la logique offre/demande (perturbation de l'offre = haussier) suit mieux le WTI. Les résultats viennent des auteurs seuls.
  - **Gao, Wang, Wang, Zhang (Journal of Futures Markets 2025)** : un indice de news construit par ChatGPT sur environ 2,5 millions d'articles prédit les rendements d'un **indice de matières premières** in-sample et OOS. Il bat BERT et le sac de mots, avec une valeur économique en allocation. Pas spécifique au pétrole.
- **Sources** (toutes académiques) :
  - https://arxiv.org/html/2603.11408v2
  - https://arxiv.org/abs/2305.06140
  - https://arxiv.org/pdf/2410.12473
  - https://ideas.repec.org/a/wly/jfutmk/v45y2025i3p161-175.html
- **Mécanisme** : un LLM peut faire ce qu'un dictionnaire ne fait pas. Il distingue offre et demande, menace et acte, rétrospective et nouvelle. C'est le « sens » économique de la news pour le baril qui compte, pas sa polarité.
- **Robustesse** :
  - **Faible côté pétrole** : échantillons courts, pas de frais, biais d'anticipation des LLM (GPT-4o a « vu » 2020-2025), pas de réplication.
  - L'IC de 0,25 sur 5 fenêtres est **trop beau pour être généralisé**.
- **Exploitation trader** : le vrai usage n'est pas « LLM → signe du rendement ». C'est **LLM → classification structurée** (choc offre ou demande, région, menace ou acte, produit touché : brut, diesel, essence), qui alimente les filtres des Fiches 3, 4 et 12.
- **Données** : titres gratuits (GDELT, RSS) et un LLM. **energylab a déjà Claude** (`energylab/ai/`).
- **Test energylab** :
  1. un script batch qui passe les titres historisés dans Claude avec un schéma JSON (supply_up, supply_down, demand_up, demand_down, region, product, threat ou act) ;
  2. agrégation quotidienne, puis IC contre les rendements CL/BZ/HO/RB à J+1 et J+5 et contre le crack HO-CL.
  - **Contrôle du biais d'anticipation** : ne garder que les titres postérieurs à la date de coupure du modèle, ou masquer dates et entités.
- **Confiance : 2/5** pour le signal directionnel, **4/5** pour l'intérêt de la classification structurée comme feature

## Fiche 9 — Google Trends : un peu d'information sur la vol, rien de fiable sur la direction

- **Résultat** :
  - **Pour** :
    - Afkhami, Cormack & Ghoddusi (Energy Economics 2017) partent de 90 mots-clés énergie. Certaines combinaisons améliorent les prévisions GARCH de vol du WTI, du Brent, de l'essence NYH/USGC, du fioul NYH et du gaz. Ampleur non lue **[non vérifié]**.
    - Campos, Cortazar & Reyes (2017) : un volume de recherche anormal est lié positivement à l'OVX, avec une « valeur économique élevée » hors échantillon **[non vérifié, abstract seulement]**.
  - **Contre** :
    - Yao & Zhang (2017) : le Google Index n'aide pas à prévoir le prix du WTI.
    - L'étude « role of investors' fear » (recherches « oil price », OVX, volumes de fonds) trouve un pouvoir in-sample mais **aucune amélioration OOS**.
- **Sources** (académiques) :
  - https://econpapers.repec.org/RePEc:eee:eneeco:v:67:y:2017:i:c:p:17-27
  - https://econpapers.repec.org/RePEc:eee:eneeco:v:66:y:2017:i:c:p:194-204 (vu dans les résultats de recherche ; je n'ai pas vérifié qu'il s'agit bien de Campos et al.) **[non vérifié]**
  - https://core.ac.uk/works/171920319
  - https://farmdoc.illinois.edu/publications/forecasting-commodity-price-volatility-with-internet-search-activity
- **Mécanisme** : les recherches mesurent l'attention du public et des petits investisseurs. Elles montent *avec* la vol, mais en retard sur les pros.
- **Robustesse** : faible. Le choix des mots-clés est une source de data-snooping (90 mots testés). Trends est rééchantillonné et normalisé, et les données ne sont pas parfaitement reproductibles d'un téléchargement à l'autre.
- **Exploitation trader** : au mieux un filtre de vol secondaire. Le volume GDELT fait la même chose avec moins de bruit.
- **Données** : gratuites (pytrends, non officiel, fragile).
- **Test energylab** : SVI hebdomadaire de quelques mots-clés fixés **a priori** (« oil price », « gas prices », « OPEC »), ajouté à HAR sur la RV hebdomadaire de CL, avec ratio OOS. Ne pas chercher les mots-clés sur l'échantillon de test.
- **Confiance : 2/5**

## Fiche 10 — Réseaux sociaux et fournisseurs de sentiment (MarketPsych, LSEG) : des preuves surtout payantes, in-sample ou marketing

- **Résultat** :
  - **MarketPsych** : les indices news et réseaux sociaux de Thomson Reuters MarketPsych prédisent les rendements WTI même après contrôle des rendements passés (working paper AUT, « Noise or fundamentals »).
  - **Émotions** : une étude en ondelettes trouve les rendements pétrole liés positivement à l'optimisme et à la confiance, négativement à la peur et à la colère, surtout à moyen et long terme.
  - **Vendor (LSEG)**, Reuters 2020-2024 : des modèles de sentiment rapporteraient environ **6,4 %/an**, et jusqu'à **16,2 %/an pour les modèles centrés sur l'offre**. Ni Sharpe, ni frais, ni méthode : **à traiter comme du marketing**.
  - **Twitter, Wikipedia, GDELT** : Elshendy et al. (JIS, environ 2017), avec des ARIMAX sur 2 ans de WTI quotidien. Les meilleurs prédicteurs sont la *complexité du langage* sur Twitter, le **nombre d'articles GDELT** et les vues Wikipedia. Pas de métriques d'erreur dans le résumé.
- **Sources** :
  - https://acfr.aut.ac.nz/__data/assets/pdf_file/0006/904893/Noise-or-fundamentals-confernece-submission_with-author-info.pdf (académique)
  - https://solutions.lseg.com/News_predicting_commodity (praticien, vendor)
  - https://blog.gdeltproject.org/?p=11661 (résumé, académique)
- **Mécanisme** : les réseaux sociaux reflètent le positionnement et l'humeur des petits porteurs, avec des effets de flux (USO, ETF) plutôt qu'une information sur les fondamentaux.
- **Robustesse** :
  - Faible, et pas d'OOS solide dans ce que j'ai lu.
  - X/Twitter n'a plus d'API gratuite utilisable pour l'historique **[non vérifié pour les conditions actuelles]**.
  - Le résultat intéressant, « supply models > generic », est cohérent avec les Fiches 8 et 12.
- **Exploitation trader** : marginale pour un desk physique. À la rigueur, un indicateur contrarian de positionnement des particuliers (flux USO).
- **Données** : MarketPsych et RavenPack sont payants. Reddit est accessible mais pauvre en contenu pétrole.
- **Test energylab** : pas prioritaire. Proxy gratuit : volume GDELT (Fiche 2).
- **Confiance : 2/5**

## Fiche 11 — Décomposition offre/demande d'un mouvement de prix : un filtre de régime gratuit

- **Résultat** :
  - **Ready (Review of Finance 2018)** :
    - **choc de demande** = rendement d'un indice de producteurs pétroliers, orthogonalisé par rapport aux variations non anticipées du VIX ;
    - **choc d'offre** = le reste du mouvement du pétrole ;
    - les chocs de demande sont fortement corrélés positivement aux actions et à l'activité, les chocs d'offre négativement ;
    - les chocs d'offre expliquent environ 6 % de la variance mensuelle des actions US.
  - **Critique (QUT)** : ainsi construits, les chocs de demande ne sont pas liés significativement à la volatilité.
  - **Datta, Dias, Johannsen (Fed Board 2022)** : des indices textuels « hausse/baisse d'offre » et « hausse/baisse de demande », calculés à partir d'Energy Intelligence Oil Daily, corrélés aux mesures existantes. Kilian répond qu'« il n'existe pas d'indicateur de l'offre ou de la demande », celles-ci n'étant pas observables.
  - **Lien avec la Fiche 3** : les hausses tirées par l'offre géopolitique tendent à se retourner, celles tirées par la demande sont plus persistantes (Brandt-Gao : les news de croissance prédisent à un mois ; ECB).
- **Sources** (académiques) :
  - Ready : https://econpapers.repec.org/RePEc:oup:revfin:v:22:y:2018:i:1:p:155-176.
  - critique QUT : https://eprints.qut.edu.au/128372/1/Which%20oil%20shocks%20really%20matter%20in%20equity%20markets.pdf
  - Datta et al. : https://business.ucdenver.edu/jpmorgancenter/content/deepa-2022
  - discussion de Kilian : https://business.ucdenver.edu/jpmorgancenter/content/killian-discussant-2022
- **Mécanisme** : le même +3 % sur le CL n'a pas le même avenir selon sa cause. Un choc de demande arrive avec des actions et des cracks en hausse et persiste. Un choc d'offre ou de peur arrive avec des actions en baisse et un spread calendaire tendu, puis se résorbe.
- **Robustesse** : la décomposition est descriptive. Elle ne prédit rien seule, et sa valeur comme **conditionneur** d'autres signaux (momentum, mean-reversion) n'est pas publiée **[à tester]**.
- **Exploitation trader** :
  - conditionner le momentum CL : le garder sur les jours « demande », couper ou inverser sur les jours « offre » après un pic de GPR ;
  - pour les cracks, une hausse du brut côté offre comprime souvent le crack (les produits suivent moins vite), une hausse côté demande l'élargit **[hypothèse, non vérifiée]**.
- **Données** : **gratuites**. CL=F, XLE ou XOP et ^VIX sur Yahoo, VIXCLS sur FRED.
- **Test energylab** :
  1. régression rolling de r_XOP sur ΔVIX, le résidu donne le choc de demande ;
  2. régression de r_CL sur le choc de demande, le résidu donne le choc d'offre ;
  3. étudier les rendements CL et HO-CL à J+5/J+20 conditionnels au signe et à la taille de chaque choc, puis `backtest_signal` sur le momentum conditionné.
- **Confiance : 3/5**

## Fiche 12 — GPR et vol pétrole dans les GARCH-MIDAS : un gain OOS, mais le signe est contesté

- **Résultat** :
  - **Liu, Ma, Tang, Zhang (Energy Economics 2019)** : le GARCH-MIDAS augmenté du GPR « sérieux » (GPRS) bat le GARCH-MIDAS de base hors échantillon, avec les plus gros gains économiques.
  - **Salisu, Ogbonna, Gupta (Pretoria WP 2024)** : un GPR **plus élevé va avec une vol plus *basse*** du WTI et du Brent, ce qu'ils attribuent à une baisse de l'activité de trading. L'effet tiendrait aussi en OOS.
  - **Conclusion** : le signe dépend de l'échantillon et de la définition.
- **Sources** (académiques) :
  - https://econpapers.repec.org/RePEc:pre:wpaper:202429
  - Liu et al., via le catalogue COBISS (lien dans les résultats de recherche ; DOI non vérifié) **[référence non lue en texte intégral]**
- **Mécanisme** : le GPR mensuel capte surtout la composante lente de la vol. Le signe ambigu vient probablement du mélange de chocs « offre » (vol en hausse) et « macro/conflit lointain » (vol en baisse, Fiche 3).
- **Robustesse** : faible. Un signe instable veut dire qu'il ne faut pas l'utiliser seul.
- **Exploitation trader** : prendre l'**Oil GPR** (Fiche 4) plutôt que le GPR global comme variable de vol de long terme, pour le pricing d'options à 3-12 mois (vol de long terme dans le smile).
- **Données** : gratuites (GPR mensuel et quotidien).
- **Test energylab** : RV mensuelle de CL régressée sur la RV passée et sur l'Oil GPR ou le GPR global, en rolling, avec ratio de MSPE. Il manque un GARCH-MIDAS (le package `arch` ne l'a pas en natif, une régression MIDAS simple suffit pour commencer).
- **Confiance : 2/5**

## Fiche 13 — Satellite et AIS (tankers) : réel chez les vendors, aucune preuve publique de lien avec les prix

- **Résultat** :
  - **Vendors** : Orbital Insight, Ursa Space, Kayrros et ICEYE vendent des estimations de stocks à partir des ombres des toits flottants. Orbital revendique environ 27 000 réservoirs à toit flottant suivis quotidiennement.
  - **Limites physiques** :
    - seuls les **toits flottants externes** sont visibles ;
    - Kayrros montre que les réservoirs à toit fixe de Cushing divergent parfois fortement des toits flottants, et pèsent sur les stocks de Cushing, donc sur le WTI.
  - **AIS** : le FMI (Cerdeiro, Komaromi, Liu, Saeed, WP/20/57) publie une méthode de bout en bout, des messages AIS bruts aux volumes échangés, avec une section dédiée au commerce de brut. Les estimations sont publiées sur UN Comtrade.
  - **Aucun papier évalué par les pairs liant ces données aux rendements n'a été trouvé.**
- **Sources** :
  - praticien et vendor : https://ursaspace.com/blog/category/oil-storage?page=1 , https://www.kayrros.com/?p=6995 , https://medium.com/from-the-macroscope/expanding-our-energy-product-monitoring-oil-storage-across-the-globe-ab363a398093 ;
  - IEEE JSTARS 2021 (méthode SAR) : https://doaj.org/article/4587f06a480a4024ae0f68c672260546 ;
  - FMI : https://www.imf.org/en/Publications/WP/Issues/2020/05/14/World-Seaborne-Trade-in-Real-Time-A-Proof-of-Concept-for-Building-AIS-based-Nowcasts-from-49393.
- **Mécanisme** : ces données donnent les stocks et les flux avant les publications officielles (EIA le mercredi, données Chine opaques), et des signaux sur la Chine, Fujairah ou ARA que l'EIA ne couvre pas.
- **Robustesse** : l'avantage est réel pour les premiers utilisateurs. C'est aujourd'hui **standard chez les grands desks**, via Kpler et Vortexa (qui croisent AIS et satellite). L'edge vient de l'interprétation, pas de la donnée.
- **Exploitation trader** : prévoir le chiffre EIA de stocks (Cushing) et les arbitrages de flux (exportations russes, Iran, routes Hormuz et mer Rouge). Pour SOCAR : brut de la Caspienne / CPC / BTC.
- **Données** : payantes (Kpler, Vortexa, Kayrros). Gratuit et partiel : AIS côtier limité, UN Comtrade (retardé), commerce mensuel EIA.
- **Test energylab** : non testable sérieusement. Proxy gratuit : l'**écart entre l'estimation de consensus et le chiffre EIA** n'est pas disponible gratuitement non plus. Stocks EIA hebdomadaires (`data/eia.py`) contre rendement CL du mercredi, comme baseline « surprise » naïve (variation de stock comparée à sa moyenne saisonnière).
- **Confiance : 1/5** (preuve publique) ; l'utilité opérationnelle en desk est forte mais payante

---

## Top 3 (solidité × exploitabilité × testabilité avec données gratuites)

1. **Fiche 4 + Fiche 3 — AI-GPR « Oil Threats / Oil Acts » comme filtre vol-skew et fade des pics géopolitiques non physiques.**
   - Données gratuites et quotidiennes depuis 1960, instrument validé (F = 38).
   - Le schéma pic puis retour est confirmé par trois sources (Brandt-Gao, ECB, BdF).
   - Test en une journée : event study CL/BZ/OVX sur les jours où l'indice dépasse 2σ, menaces contre actes.
   - Trade : vendre la vol ou le skew call après le pic quand l'offre n'est pas touchée, ne jamais vendre de vol quand les actes sur l'offre montent.
2. **Fiche 2 + Fiche 5 — Le volume de news (GDELT, attention OPEP) comme prédicteur de la vol réalisée de demain.**
   - Résultat OOS significatif face à HAR (70,5 % contre 64,9 %) ; effet attention OPEP sur la vol réalisée et implicite (+1-2 pts).
   - Mécanisme simple, gratuit via `timelinevol` GDELT.
   - Exploitable en timing de vente ou d'achat de vol et en sizing.
3. **Fiche 1 — Thèmes et sentiment énergie spécifiques (Calomiris et al.) pour un biais directionnel à 4-8 semaines.**
   - Le seul résultat directionnel OOS propre, avec code et liste de mots publics.
   - Proxy gratuit faisable avec les titres GDELT, mais la qualité du corpus compte : à valider avant d'y mettre du risque.
   - À coupler avec la classification offre/demande par Claude (Fiches 8 et 11) pour dépasser la polarité.

**À éviter** : le sentiment FinBERT générique comme signal directionnel (Fiches 2 et 8), les indices d'« incertitude » textuelle naïfs (Fiche 7), Google Trends avec des mots-clés choisis sur l'échantillon (Fiche 9).
