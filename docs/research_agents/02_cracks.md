# 02 — Cracks et raffinage : fiches résultat (recherche quant pour praticiens)

*Axe : 3-2-1, crack HO/ULSD, crack RBOB, ICE Gasoil-Brent, jet/naphta. Rédigé le 2026-12-30.*

## Conventions et avertissements

- **Calculs maison** (marqués **[calcul energylab]**) : spot quotidien EIA via FRED, `DGASNYH` (essence conventionnelle NYH), `DDFUELNYH` (ULSD NYH), `DCOILBRENTEU`, `DCOILWTICO`, `DGASUSGULF`, du 2007-01-03 au 2026-12-29 (4 873 dates communes), et stocks hebdo EIA `WGTSTUS1`, `WDISTUS1` et utilisation `WPULEUS3`. Crack en $/bbl = 42 × produit ($/gal) − brut ($/bbl). 3-2-1 = (2 × essence + 1 × ULSD − 3 × WTI)/3. Source : https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGASNYH,DDFUELNYH,DCOILWTICO,DCOILBRENTEU,DGASUSGULF,DDFUELUSGULF et https://www.eia.gov/dnav/pet/hist_xls/. Scripts jetables, hors repo. Ce sont des statistiques **in-sample**, sur des fenêtres qui se chevauchent : les corrélations surestiment la significativité. Ce **ne sont pas** des P&L sur futures.
- **Point clé pour tout résultat saisonnier spot** : une saisonnalité spot prévisible est en grande partie **déjà dans la courbe forward**. Être long du crack RBOB de mai en janvier ne rapporte pas automatiquement +5 $/bbl. L'exploitation consiste à comparer le spread saisonnier implicite de la courbe au réalisé historique, ou à trader le spot/prompt contre la courbe. Tester sur contrats datés est indispensable (voir chaque fiche).
- **Déjà fait dans le repo** (à ne pas refaire) : `research/distillates/` (signaux prix trend/z-score sur le crack ULSD-WTI spot, signal stocks PADD1/US « tirage > normale saisonnière », HAR de vol ULSD comme input de risque) ; `research/seasonal_relative_value.py` (renversement saisonnier NYH ULSD − essence NYH et NYH − Gulf, z-score vs 5 ans) ; `energylab/monitor/` (z, seasonal z, ADF, half-life, OU, GMM, Kalman hedge). Chaque fiche précise ce qu'elle ajoute.
- Toute URL citée a été vue dans un résultat de recherche ou lue. « [extrait de recherche] » = chiffre vu dans l'extrait du moteur, page non ouverte. « [non vérifié] » = non confirmé.

---

## Fiche 1 — Saisonnalité du crack essence : hausse de janvier à avril/mai, quasi systématique

**Résultat.** **[calcul energylab]** Crack essence NYH − Brent, moyennes mensuelles :
- Variation janvier → avril : **+4,9 $/bbl en moyenne** (médiane +3,4), **positive 18 années sur 19** (2008-2026, seule exception 2010 à −0,8).
- Février → mai : +7,0 $/bbl en moyenne (médiane +6,0), positive 17/19 (exceptions 2010 et 2020).
- Juillet → octobre : −5,2 $/bbl en moyenne, négative 12/19.
- Profil médian 2011-2025 : environ 11 $/bbl de janvier à mars, ~14,5 d'avril à juillet, 9,2 en décembre. Sur 2011-2019 : 7,9 en janvier, pic 14,4 en avril, 5,1 en décembre.

**Sources.**
- EIA *Today in Energy* (praticien) : le pic de maintenance tombe au T1, entre la fin de la demande de chauffage et l'arrivée de la demande d'essence d'été. Le passage aux grades d'été impose des arrêts. Les cracks essence baissent quand la production repart après la maintenance (mai 2024). https://www.eia.gov/todayinenergy/detail.php?id=1650 , https://www.eia.gov/todayinenergy/detail.php?id=62463 [extraits de recherche]
- EIA, T1 2025 : crack essence NYH à ~35 c/gal en février (+8 c au-dessus de la moyenne 2020-24), 23 c/gal en mars. Utilisation US de 93 % à 86 %, côte Est à 59 % (turnaround de Bayway). https://www.eia.gov/todayinenergy/detail.php?id=65164
- CME : cracks essence forts l'été, ULSD fort l'hiver. https://www.cmegroup.com/articles/2024/trading-crack-spreads.html , https://www.cmegroup.com/news/2026/your-guide-to-crack-spreads.html [extraits de recherche]

**Mécanisme.** Turnarounds de printemps et bascule RVP hiver → été (moins de butane admis, molécules plus chères). Les stocks se construisent pour la saison de conduite (fin mai à début septembre). L'automne inverse le mouvement : retour aux grades d'hiver (on peut remettre du butane bon marché) et fin de la saison de conduite.

**Robustesse.** Le signe tient récemment (2021-2026 tous positifs de janvier à avril), mais l'amplitude dépend du régime (2022 +12,8, 2026 +0,5 de janvier à avril, puis +25,6 de février à mai à cause du choc du Golfe). Effet connu de tous : il est **priced** dans la courbe (le RBOB de mai cote au-dessus de celui de janvier). Une partie du saut spot reflète le changement de spécification (fiche 3) et non un « gain ».

**Exploitation.** (a) Relative value courbe contre réalisé : comparer le crack RBOB K (mai) − RBOB F/G implicite au réalisé historique avril − janvier, et prendre position quand la courbe sous-price la saisonnalité, comme dans l'idée PVM « RBOB juin-août 2026 bon marché vs HO » : https://www.cmegroup.com/newsletters/wti-insights-by-pvm/wti-insights-by-pvm-2025-09-21.html [extrait de recherche]. (b) Options : calls sur le crack RBOB d'été achetés en hiver quand la vol est basse (fiche 8). Taille en $/bbl de risque, avec stop sur la déviation saisonnière.

**Données.** Spot gratuit (FRED/EIA). Courbe RBOB par contrat : Yahoo pour les contrats actifs seulement. Historique des contrats expirés payant (CME DataMine, Barchart, Norgate).

**Test dans energylab.** `monitor.stats.seasonal_z` et `models.seasonal_range` donnent le niveau. **Il manque** un module « saisonnalité implicite contre réalisée » : pour chaque date t, calculer RB(mai) − RB(contrat de t) − (CL(mai) − CL(contrat de t)), le comparer à la distribution historique de la variation spot équivalente, puis un backtest sur contrats datés via `backtest.engine.backtest_signal` avec rolls explicites (`contracts.future_expiry`).

**Confiance : 4/5** sur le fait (signe et ordre de grandeur), 2/5 sur l'alpha brut en futures.

---

## Fiche 2 — Rotation essence → diesel : le spread crack essence − crack ULSD chute d'août à novembre (17 années sur 19)

**Résultat.** **[calcul energylab]** Spread (crack essence NYH − crack ULSD NYH), base Brent :
- Août → novembre : **−9,4 $/bbl en moyenne** (médiane −6,9), **négatif 17/19** (exceptions 2010 +1,9 et 2016 +0,9). Récemment : 2022 −27,8 ; 2023 −15,3 ; 2025 −16,3 ; 2026 −31,3.
- Janvier → avril : **+4,0 $/bbl en moyenne** (médiane +3,9), positif 14/19. Moins fiable lors des chocs diesel : 2008 −17,8, 2022 −29,0, 2026 −20,6.
- Profil médian 2011-2025 : −10,5 en janvier, −1,1 en mai, −12,9 en décembre.

**Sources.** Calcul sur FRED/EIA (voir conventions). Mécanisme documenté par Suenaga & Smith (UC Davis, académique) : la demande d'essence culmine l'été et celle de fioul l'hiver, d'où un cycle de stockage décalé, car les produits sont des co-produits imparfaitement substituables. https://webarchive.ucr.edu/economics.ucr.edu/wp-content/uploads/2019/10/Smith-paper-for-2-24-10-seminar.pdf . CME, saisonnalité inverse des deux cracks : https://www.cmegroup.com/articles/2024/trading-crack-spreads.html [extrait de recherche].

**Mécanisme.** À l'automne, la saison de conduite finit, l'essence repasse au grade d'hiver (moins cher), et le diesel bénéficie de la récolte, du chauffage et de la reconstitution des stocks de distillats avant l'hiver. Au printemps, c'est l'inverse.

**Robustesse.** L'effet août → novembre est plus stable que l'effet de printemps, et il s'amplifie dans les régimes de diesel tendu (2022-2026). Il est en partie déjà dans la courbe (RB X/Z sous HO X/Z). Le **repo trade déjà un renversement** de la déviation saisonnière de ce spread (`seasonal_relative_value.py`). Cette fiche documente au contraire la **composante directionnelle saisonnière** et propose de la tester sur futures datés.

**Exploitation.** Spread RBOB − HO sur un même mois (par exemple vendre RB X / acheter HO X en juillet-août), ou crack contre crack (court RB-CL, long HO-CL) en ratio 1:1 en barils. 1 contrat RB ou HO = 42 000 gal = 1 000 bbl, même taille que CL. Timing : entrer après le Labor Day si la courbe n'a pas encore « pricé » la pente historique.

**Données.** Gratuites pour le spot. Contrats RB et HO datés expirés payants.

**Test dans energylab.** Ajouter `SpreadDef("rb_ho", ...)` dans `monitor/spreads.py` s'il n'existe pas. Backtest calendaire (entrée à date fixe, sortie à date fixe) sur contrats datés avec `backtest_signal`. Comparer au « static seasonal » du spot. Il manque un **backtest à dates fixes multi-années** avec statistique de hit-rate et intervalle bootstrap par année.

**Confiance : 4/5** (fait), 3/5 (exploitabilité après pricing de la courbe).

---

## Fiche 3 — Saut mécanique RBOB mars → avril (RVP) : environ 20 c/gal, à neutraliser dans toute série continue

**Résultat.** Le contrat RBOB d'avril est le premier au grade d'été. À l'expiration de mars, le front « saute » d'environ **20 c/gal** (≈ 8,4 $/bbl) : **20,77 c/gal en mars 2023** (mars expiré à 2,43 $/gal, avril à 2,64 $/gal). RVP : ~13,5 psi pour le grade d'hiver contre ~9,0 psi pour le grade d'été. Sur la Gulf Coast, passage de 11,5 à 7,4 RVP le 11 mars 2024. Barges NY : de 13,5 à 7,4 RVP le 2 avril. Prime record RBOB-CBOB de 28,55 c/gal le 25 avril 2013.

**Sources.** Fuels Market News (praticien), 2023-03-06 : https://fuelsmarketnews.com/?p=44812 . S&P Global Platts (praticien) : https://www.spglobal.com/commodityinsights/en/market-insights/latest-news/oil/031224-benchmark-usgc-spot-gasoline-prices-near-six-month-highs-on-rvp-changes-rising-demand [extrait de recherche] et https://www.spglobal.com/commodity-insights/en/news-research/latest-news/crude-oil/042021-feature-us-gulf-coast-rbob-premium-over-cbob-starts-summer-grade-season-at-record-low [extrait de recherche]. CME, spécifications : https://www.cmegroup.com/education/articles-and-reports/rbob-gasoline-is-ready-for-summer-with-revised-specifications.html

**Mécanisme.** Spécification réglementaire (EPA, du 1er juin au 15 septembre à la pompe, plus tôt en amont). Ce n'est pas un choc de marché.

**Robustesse.** Structurel, tous les ans. Le *niveau* du spread H/J varie (coût du butane, contango, stocks).

**Exploitation.** Pas une source d'alpha en soi, mais un **piège à backtest** : une série continue non ajustée crée un faux « momentum de mars ». Le spread calendaire RB H/J se trade (portage des composants, blenders). L'arbitrage porte sur la différence entre la valeur RVP implicite et le prix du butane (Mont Belvieu). Symétriquement, il y a un saut inverse en septembre-octobre (U → V).

**Données.** Gratuites (expirations, Yahoo pour les contrats actifs). Butane payant ou EIA (propane/butane spot limité).

**Test dans energylab.** Vérifier que les séries continues RB du repo sont ajustées au roll (backtest `_series.py`). Ajouter un test unitaire qui flag tout saut de roll RB supérieur à 10 c/gal. Calcul du spread H/J avec `monitor/calendar.py` (`CalendarDef`).

**Confiance : 5/5** (mécanique) ; alpha 1/5.

---

## Fiche 4 — Mean reversion des cracks : half-life de 2 à 3 semaines en régime normal, 3 mois et plus en régime de choc ; la composante saisonnière revient plus vite que le niveau

**Résultat.**
- **[calcul energylab]** Half-life AR(1) sur niveaux quotidiens (jours de bourse) :

| Période | Crack essence-Brent | Crack ULSD-Brent | 3-2-1 WTI |
|---|---|---|---|
| 2011-14 | 8,8 | 9,2 | 33 |
| 2015-19 | 16,1 | 11,9 | 19 |
| 2020-21 | 35 | 38 | 4 (artefact Covid) |
| 2022-23 | 18 | 22 | 23 |
| 2024-26 | 26 | **73** | 67 |

- **[calcul energylab]** Déviation du crack à sa moyenne saisonnière sur 5 ans (même semaine ±1), régression de dev(t+h) − dev(t) sur dev(t), hebdo 2011-2026 :
  - Essence : β = −0,33 (4 sem.), −0,47 (8 sem.), −0,62 (13 sem.), soit une half-life implicite d'environ **9 semaines**.
  - ULSD : β = −0,27 à 8 sem., half-life d'environ **18 semaines**. β à 8 sem. de −0,52 sur 2011-19 contre −0,33 sur 2022-26.
  - 3-2-1 : half-life d'environ 19 semaines.
- **Dempster, Medova & Tang (2006, Cambridge, académique)** : crack HO-WTI, half-life de décroissance d'environ **6 mois** dans le modèle à un facteur (spread spot latent). Écart-type asymptotique du spread de 2,03 $ (un facteur) et 2,65 $ (deux facteurs). Corrélation moyenne HO-CL sur 20 ans de 0,89. https://www.jbs.cam.ac.uk/wp-content/uploads/2020/08/wp0625.pdf
- **Población & Serna (2016, IREF, académique)** : « serious doubts » sur la stationnarité de la marge de raffinage (futures NYMEX WTI/HO/RBOB). Un modèle non stationnaire fait parfois mieux. https://ideas.repec.org/a/eee/reveco/v44y2016icp169-186.html
- García Mirantes, Población & Serna (2012, *Quantitative Finance*) : brut, HO et essence cointégrés avec des dynamiques long terme communes. https://ideas.repec.org/a/taf/quantf/v12y2012i12p1839-1855.html [extrait de recherche]

**Mécanisme.** L'arbitrage physique (les raffineurs augmentent les runs et les rendements quand la marge est haute) ramène le crack, mais avec une capacité contrainte (fermetures de capacité, chocs géopolitiques). La force de rappel s'affaiblit précisément quand la marge s'écarte le plus.

**Robustesse.** Le résultat le plus solide est **conditionnel** : la half-life est courte en régime calme et explose en régime de choc (2020-21, 2024-26). Un fade mécanique du z-score perd en régime de choc. C'est cohérent avec le résultat négatif du repo (`research/distillates`, z-reversion 60j : Sharpe 0,03). Le monitor GMM fournit déjà les régimes. **Apport de cette fiche** : (i) faire reverter la *déviation saisonnière* plutôt que le niveau, (ii) conditionner au régime de vol ou de half-life roulante.

**Exploitation.** Fade de la déviation saisonnière du crack essence (half-life d'environ 2 mois) seulement quand la half-life roulante est inférieure à environ 20 jours et que le régime GMM est « calme ». Horizon de détention de 4 à 13 semaines. En régime de choc, préférer des spreads d'options (vendre de la vol des ailes, fiche 8) plutôt qu'un fade linéaire. Taille ∝ 1/σ du crack.

**Données.** Gratuites (spot). Futures datés payants pour la validation.

**Test dans energylab.** `monitor.stats.half_life`, `models.ou_fit`, `stats.seasonal_z`, `ml.regimes` existent. **Il manque** un backtest walk-forward « seasonal-z reversion filtrée par régime » sur le crack RBOB futures (les tests du repo portent sur ULSD-WTI spot et sur le niveau), et une estimation de la half-life de la **déviation saisonnière** (pas du niveau).

**Confiance : 4/5** (dépendance au régime), 3/5 (exploitabilité).

---

## Fiche 5 — Stocks vs cracks : lien contemporain fort (corr. ≈ −0,5), quasi nul en prédictif

**Résultat.**
- **EIA (2007, praticien/officiel)** : sur données désaisonnalisées, corrélation du crack essence USGC avec les stocks d'essence de **−0,48**, avec les imports nets de −0,19, avec les pertes de FCC de −0,02. « Les stocks sont la seule variable de marché significative ». https://www.eia.gov/analysis/requests/2007/SROOG200701.pdf (tableau 3)
- **[calcul energylab]** Déviations saisonnières sur 5 ans, hebdo 2011-2026 :
  - **Essence** : corr. contemporaine −0,50, pente **−0,41 $/bbl par million de barils** d'écart. 2011-19 : corr. −0,15, pente −0,11. 2020-26 : corr. −0,66, pente −0,73. 2022-26 : pente −1,02 $/bbl/mb.
  - **Distillats** : corr. −0,44, pente −0,39. 2011-19 : corr. −0,67. 2022-26 : pente −1,28 $/bbl/mb.
  - **Prédictif** : stocks publiés (t−1) contre variation du crack de t à t+4 semaines, corr. +0,14 (essence) et ~0,00 (distillats). Le signe positif pour l'essence n'est que la mean reversion (stocks hauts → crack bas → remonte).
  - La partie du crack **non expliquée par les stocks** reverte : corr. avec la variation à 8 semaines de −0,39 (essence) et −0,35 (distillats), contre −0,45 et −0,31 pour la déviation brute. Gain marginal pour les distillats seulement.
- EIA, octobre 2022 : 25 jours de couverture en distillats, plus bas depuis 2008. Stocks sous le plus bas des 5 ans depuis début 2022. https://www.eia.gov/todayinenergy/detail.php?id=54619 [extrait de recherche]

**Mécanisme.** Courbe d'offre de stockage (theory of storage) : à stocks bas, la marge prompt doit rationner la demande et attirer des imports.

**Robustesse.** Lien contemporain robuste et **plus pentu depuis 2020** (marché plus serré, moins de capacité de raffinage : 1 mb d'écart vaut environ 1 $/bbl de crack contre 0,1-0,3 avant). Prédictif directionnel non robuste. Le repo l'a déjà constaté sur PADD1 (signe qui change avec un décalage d'une semaine).

**Exploitation.** Pas de signal directionnel : c'est un **modèle de juste valeur**. Crack « fair » = f(déviation des stocks, saison). On trade l'écart (« crack trop haut pour des stocks confortables ») en relative value, ou on l'utilise comme filtre : ne pas fader un crack haut si les stocks sont sous le minimum des 5 ans. Utile en options : le skew des calls sur crack devrait être plus cher quand les stocks sont bas.

**Données.** Gratuites (EIA WPSR, FRED).

**Test dans energylab.** `research/distillates/inventory_signal.py` teste les *variations* de stocks en directionnel. **Ce qui manque** : un modèle de niveau `crack_dev ~ inv_dev` en walk-forward avec pente roulante (Kalman, `monitor.models.kalman_hedge` réutilisable), puis un signal sur le résidu, pour l'essence (pas encore testé) et le 3-2-1.

**Confiance : 4/5** (contemporain), 2/5 (prédictif).

---

## Fiche 6 — Pannes de raffinerie : effet moyen nul sur le crack NYMEX, mais explosion de la base régionale quand les stocks locaux sont bas

**Résultat.**
- **EIA (2007)** : « generally there is not a significant price impact ». Pas de relation statistique entre les pannes et le crack essence en mensuel ou hebdo. Les pannes planifiées tombent surtout au T1 et à l'automne, quand les marges sont basses. Une panne majeure fait perdre 8,2 % à 33,0 % de la production d'essence d'une raffinerie selon l'année. https://www.eia.gov/analysis/requests/2007/SROOG200701.pdf
- **GAO-09-700 (officiel)** : pannes associées à de **petites** hausses de prix, effets forts seulement pour certaines pannes non planifiées (accidents, météo). https://gao.gov/assets/a293192.html [extrait de recherche]
- **Kendix & Walls (2010, *Energy Economics* 32(6), académique)** : effet positif significatif sur les prix de gros (hebdo 2002-2008, panel de villes), plus fort pour les blends spéciaux (CARB, RFG). Coefficients en c/gal **[non vérifiés]**. https://econpapers.repec.org/RePEc:eee:eneeco:v:32:y:2010:i:6:p:1291-1298
- **Cas Whiting, août 2015 (EIA)** : panne de la plus grosse CDU (raffinerie de 413,5 kb/j, environ 50 % de la capacité de distillation), 120-140 kb/j d'essence perdus. Le Chicago spot passe d'une **décote de 3 c/gal à une prime de 78 c/gal sur le RBOB en 4 jours**. Stocks Midwest 1,5 mb sous la moyenne des 5 ans. https://www.eia.gov/TodayinEnergy/detail.php?id=22552

**Mécanisme.** Le crack NYMEX (livraison NY Harbor, marché approvisionné par la Gulf Coast, Colonial et les imports) est bien arbitré. La perte de barils locaux se loge dans les **bases régionales** (Chicago, Group 3, LA CARBOB) qui ont peu d'alternatives à court terme. L'effet est non linéaire en fonction des stocks et de l'utilisation.

**Robustesse.** Le schéma « effet moyen nul, queue épaisse conditionnelle » est stable (2007, 2009, 2015, 2025 Californie : Martinez/Torrance, https://www.eia.gov/todayinenergy/detail.php?id=65164). Le marché est très suivi par les desks physiques.

**Exploitation.** Ne pas acheter le crack NYMEX sur une news de panne. Acheter la **base régionale** (swap Chicago/Group 3 contre RB, LA contre RB), seulement si les stocks régionaux PADD2/PADD5 sont sous la moyenne des 5 ans. Horizon de quelques jours à 1 mois (durée de réparation). Options : calls sur la base ou sur le crack de mois proches.

**Données.** Pannes : flux d'actualité (GDELT/RSS déjà dans `energylab/data/news.py`, gratuit), IIR/Genscape payants. Bases régionales : payantes (OPIS/Platts/Argus), mais l'EIA publie des spots Gulf/NYH/LA (FRED `DGASUSGULF`, etc.) gratuitement.

**Test dans energylab.** Event study : extraire les dates « refinery fire/outage/shutdown + nom de raffinerie » via `data/news.py` (GDELT), mesurer la réaction de (spot LA ou Gulf) − NYH et du crack NYMEX sur J+1 à J+10, conditionnée à la déviation des stocks PADD (EIA). Lien direct avec l'axe sentiment (04_sentiment.md). **Manque** : un dictionnaire des raffineries avec leur capacité et leur PADD.

**Confiance : 4/5.**

---

## Fiche 7 — Surprises de stocks EIA (WPSR) : réaction immédiate, non reversée, par produit et croisée

**Résultat.** Linn, Ederington, Fernando & Guernsey (Univ. of Oklahoma, conférence EIA 2017, académique) : fenêtre de −5 min à +10 min autour du WPSR, 2003-07 à 2017-06, surprise = (réel − médiane Bloomberg)/σ.
- Réponse au propre stock : **brut −0,392, essence −0,484, distillats −0,333** par surprise de 1σ (variation de log-prix ; unité non précisée sur la slide, vraisemblablement en % **[non vérifié]**). Effets croisés tous négatifs et significatifs : un tirage d'essence fait aussi monter le brut et le diesel.
- **Pas de relation sur les deux jours suivants** (pas de drift, pas de reversal). Pas d'asymétrie hausse/baisse. Réponse **atténuée depuis le trading électronique 24h** (juin 2006) : essence −0,746 → −0,470.

Halova, Kurov & Kucher (2014, *J. Futures Markets* 34(10)) : l'OLS sous-estime la réponse d'un facteur ~2 pour le pétrole (erreur de mesure des surprises). https://econpapers.repec.org/RePEc:wly:jfutmk:v:34:y:2014:i:10:p:911-933

Sources : https://www.eia.gov/finance/markets/reports_presentations/2017/linn.pdf (lu, slides 5-11).

**Mécanisme.** Information sur l'équilibre de marché (fiche 5), incorporée en quelques minutes.

**Robustesse.** Effet très robuste, mais **exploité par l'algorithmique** : aucune dérive post-annonce. La valeur pour un trader discrétionnaire tient (i) au signe *relatif* sur le crack (une surprise essence moins une surprise brut fait bouger le crack RBOB), (ii) au sizing autour du mercredi 10h30 ET (pics de vol).

**Exploitation.** Pas de pari directionnel post-annonce. On réduit ou on couvre le gamma des options sur crack avant le WPSR, et on vend de la vol intraday juste après si la vol implicite a été bid la veille. Construire un « surprise crack index » (surprise produit − β × surprise brut) pour expliquer les mouvements du jour.

**Données.** Réel : gratuit (EIA). Consensus : payant (Bloomberg/Reuters). Proxy gratuit : rapport API du mardi soir ou consensus publié par la presse, partiel. Intraday payant.

**Test dans energylab.** Proxy quotidien : variation du crack le jour du WPSR contre (Δstock − moyenne saisonnière de Δstock) en sd. Il faut `data/eia.py` avec horodatage de publication (le repo utilise des délais conservateurs de 14 à 21 jours, à remplacer par le calendrier réel : https://www.eia.gov/petroleum/supply/weekly/schedule.php). **Manque** : consensus et données intraday.

**Confiance : 4/5** (fait), 2/5 (alpha accessible).

---

## Fiche 8 — Saisonnalité de la volatilité des cracks : la variance proche double en fin de saison de pointe ; la vol des cracks essence culmine en mars-avril et en septembre

**Résultat.**
- **Suenaga & Smith (UC Davis/Curtin, académique)**, modèle POTS sur tous les contrats NYMEX CL/HU-RB/HO jusqu'à 1 an : « la variance de prix à court horizon du crack est **deux fois plus grande en fin de saison de pointe** qu'en basse saison ». Variance des chocs de crack à long horizon d'environ 0,5 %/jour, contre environ 3 % pour le brut à long horizon et environ 8 % pour le crack à court horizon. Le modèle explique 95-98 % de la variation quotidienne. https://webarchive.ucr.edu/economics.ucr.edu/wp-content/uploads/2019/10/Smith-paper-for-2-24-10-seminar.pdf (lu)
- **[calcul energylab]** Écart-type des variations quotidiennes en $/bbl, médiane des années 2011-2025 :
  - Crack essence-Brent : **1,92 en mars, 1,83 en avril, 2,10 en septembre**, contre 1,18 en juin et en octobre (environ ×1,7).
  - Crack ULSD-Brent : plus plat, de 1,0 à 1,43, avec un maximum en janvier.
  - 3-2-1 : maxima en février (1,51) et septembre (1,41), minima en octobre et décembre (~0,8).
- **[calcul energylab]** Corrélation des rendements log quotidiens spot essence NYH/Brent de 0,30 à 0,82 selon l'année, ULSD/Brent de 0,48 à 0,91. Le spot est plus bruité que les futures (Dempster et al. donnent 0,89 en moyenne pour HO/CL futures). Les régimes de faible corrélation sont ceux où la vol du crack explose.

**Mécanisme.** En fin de saison de pointe, le lien d'arbitrage temporel (stockage) est rompu : les chocs ne peuvent pas être absorbés par les stocks (Suenaga & Smith). Pour l'essence, il s'y ajoute la bascule RVP et la maintenance (mars-avril) puis les ouragans (septembre, raffinage Gulf Coast).

**Robustesse.** Résultat de structure, cohérent dans la littérature et dans nos chiffres. La vol implicite sur crack (CSO) le reflète probablement en partie : vérifier le prix de marché **[non vérifié]**.

**Exploitation.** Vendre de la vol du crack RBOB en juin et en octobre-novembre (régimes calmes), l'acheter avant mars et août (ouragans). Calendar de vol : long options sur crack de septembre contre court options sur crack de novembre. Sizing des positions de spread ∝ 1/σ saisonnière (remplace une vol roulante qui réagit en retard). Les couvreurs ne doivent pas négliger le risque long terme (environ 0,5 %/j).

**Données.** Gratuites pour la vol réalisée. Vol implicite des CSO payante (CME). Les ETF (UGA) ont des options listées mais peu liquides, via `data/options.py`.

**Test dans energylab.** `research/distillates/volatility.py` (HAR) et `monitor.ml.har_forecast` : **ajouter des dummies de mois** au HAR (HAR-S) sur le crack et pas seulement sur l'ULSD outright, puis comparer en QLIKE. `backtest/vol_models.py` : ajouter un `SeasonalRealizedVolModel` pour `backtest_structure`.

**Confiance : 4/5.**

---

## Fiche 9 — Options sur crack : Kirk est le standard mais misprice loin de K=0 ; la mean reversion rend les modèles à 2 GBM trop chers au-delà d'environ 6 mois

**Résultat.**
- Kirk (1995) est l'approximation la plus utilisée pour les crack spread options. Bonne près de K=0. Une source la décrit comme sous-évaluant près de zéro et surévaluant loin de zéro (MathWorks). Carmona & Durrleman notent un **skew de corrélation implicite** qui invalide la corrélation constante. https://carmona.princeton.edu/sites/g/files/toruqf5466/files/documents/CS.pdf , https://uk.mathworks.com/help/fininst/pricing-european-and-american-spread-options.html , https://help.cqg.com/cqgic/25/Documents/kirksapproximation.htm [extraits de recherche]
- Un papier testé sur les CSO NYMEX montre qu'une alternative à Kirk colle « very much closer » aux prix, et que la corrélation implicite dépend fortement de la convention de strike. https://www.proquest.com/docview/890161870/CCCFFB98105840FAPQ/3 [extrait de recherche ; auteurs non vérifiés]
- **Dempster, Medova & Tang (2006)** : pour une maturité supérieure à la half-life (environ 6 mois sur le crack HO), le modèle classique à deux actifs corrélés **surévalue** l'option (« variance blow-up »). Mbanefo (1997) : les spread options de plus de 90 jours sont surévaluées si on ignore la mean reversion. Avec un modèle à deux facteurs, la variance asymptotique se répartit environ 1:1 entre le court terme (trading) et le long terme (fondamentaux). https://www.jbs.cam.ac.uk/wp-content/uploads/2020/08/wp0625.pdf

**Mécanisme.** La variance du spread cointégré est bornée, alors que la variance de deux GBM croît en ∝T.

**Robustesse.** Théorique et empirique (2006). Le marché actuel price-t-il déjà la mean reversion sur les CSO longues ? **[non vérifié]**. Corrélation et half-life instables en régime de choc (fiche 4) : en 2024-26, la half-life d'environ 70 jours **affaiblit** l'argument.

**Exploitation.** (a) Vendre des calls de crack longs (6-18 mois) achetés par les raffineurs ou les compagnies aériennes en couverture, si le prix implique une vol du spread supérieure à la vol bornée par l'OU. (b) Calls sur crack court terme plutôt que calls sur jambes séparées quand la corrélation est haute (moins cher). (c) Coller la corrélation implicite au régime (basse en choc).

**Données.** Prix CSO payants (CME DataMine/QuikStrike). Paramètres OU calibrables gratuitement.

**Test dans energylab.** `pricing.py` a Black-76 et Bachelier, **pas Kirk ni de modèle OU spread**. Ajouter `kirk(F1, F2, K, T, s1, s2, rho)` et `ou_spread_call` (Bachelier avec variance OU (σ²/2k)(1−e^{−2kT})). Comparer les deux prix sur une grille T ∈ {1, 3, 6, 12, 18} mois avec `models.ou_fit`. Bachelier avec vol normale du spread suffit pour le 1-3 mois.

**Confiance : 3/5.**

---

## Fiche 10 — Chocs diesel (2022, mer Rouge 2024, Golfe 2026) : les cracks distillats montent vite et redescendent lentement ; le reroutage (et non la disparition des barils) dicte la normalisation

**Résultat.**
- **2022** : crack 3-2-1 Gulf Coast à **33 $/bbl** en moyenne sur 4 semaines (avril 2022), plus haut depuis septembre 2008 (Dallas Fed, https://www.dallasfed.org/research/energy/indicators/2022/en2203.aspx [extrait de recherche]). Crack HO NYH contre Brent au-dessus de 23 $/bbl fin janvier 2022 (S&P, https://www.spglobal.com/platts/en/market-insights/latest-news/oil/020222-us-distillate-stocks-touch-five-week-low-as-winter-weather-supports-demand [extrait de recherche]). Crack ULSD européen d'environ 8 $/bbl en moyenne en 2021, puis 40 $/bbl dans le mois suivant l'invasion, puis **63 $/bbl** à l'annonce de l'embargo, puis ~30 un an plus tard (OPIS, https://www.opisnet.com/blog/category/crude-oil/ [extrait de recherche]).
- **Embargo UE (février 2023)** : la Russie fournissait 50 % des imports de diesel européens en 2022, moins de 1 % des imports maritimes extra-régionaux en 2024. Le Moyen-Orient en fournissait 43 % au S1 2025. Crack ICE gasoil-Brent +29 % en juillet 2025, pic à 84 c/gal le 10 juillet, retour à la moyenne 2020-24 mi-août. https://www.eia.gov/todayinenergy/detail.php?id=66125 (lu)
- **Mer Rouge 2024** : fret LR2 vers l'ouest +0,85-1 M$ par voyage. EFS Singapour-ICE gasoil de −16 à environ −50 $/t en janvier 2024. Cracks diesel européens **au-dessus de 90 $/bbl le 29 juillet 2024** (Argus, https://www.argusmedia.com/ja/news-and-insights/latest-market-news/2531780-red-sea-crisis-diverts-diesel-to-asia-pacific et https://www.argusmedia.com/ja/news-and-insights/latest-market-news/2859570-european-diesel-cracks-at-record-as-med-supply-tightens [extraits de recherche ; la date de la seconde page n'est pas confirmée]).
- **2026 (guerre au Moyen-Orient)** : cracks diesel au-dessus de 40 $/bbl dès la première semaine (S&P, mars 2026, https://spglobal.com/energy/en/news-research/latest-news/shipping/031226-european-refined-product-markets-surge-to-record-highs-amid-middle-east-war [extrait de recherche ; 403 à la lecture]). **[calcul energylab]** Crack ULSD NYH-Brent mensuel : 28 $ (janvier 2026), 63 (mars), **93,5 (septembre)**, 80 (novembre), 48,6 (décembre). 3-2-1 WTI de 29 à 68 puis 27. Half-life AR(1) de l'ULSD sur 2024-26 d'environ 73 jours, contre environ 12 sur 2015-19 (fiche 4).

**Mécanisme.** Le diesel est le produit le plus « mondial » : le choc vient de la perte de raffineries à fort rendement distillats (Russie, Moyen-Orient). La normalisation passe par le **reroutage** des flux (Inde/Moyen-Orient vers l'Europe, exports US), plus lent que la perte, et par l'ajustement des rendements (fiche 12).

**Robustesse.** Le schéma « hausse rapide, décrue en 6-12 mois » se retrouve en 2022-23 et 2025. Chaque épisode a sa propre cause, donc l'échantillon est petit (3-4 épisodes).

**Exploitation.** Ne pas fader au premier mois. Signaux de bascule à surveiller : retour des stocks distillats vers la moyenne, flux reroutés visibles (Kpler/Vortexa), backwardation du crack prompt/6 mois qui se réduit. Structure : vendre le crack prompt / acheter le crack 6 mois (pari sur l'aplatissement) plutôt qu'un short outright. Options : put spreads sur le crack de mois éloignés (moins chers, la vol est concentrée sur le prompt).

**Données.** Cracks US gratuits. ICE gasoil payant (ou via Barchart/Investing, données retardées). Flux payants. Stocks ARA (Insights Global) publiés gratuitement par la presse chaque semaine.

**Test dans energylab.** `monitor.ml.regimes` (GMM) pour dater les épisodes. Étude d'épisodes : aligner sur J0 (choc) et mesurer le trajet du crack ULSD et de la pente prompt-M6 par épisode. **Manque** : série du crack gasoil ICE (contrat ICE non dispo sur Yahoo, à vérifier) et une série de pente du crack (2 contrats datés).

**Confiance : 3/5.**

---

## Fiche 11 — Arbitrage transatlantique HO-gasoil (HOGO) : borné par le fret ; un pic de fret ferme l'arb même si HOGO monte

**Résultat.**
- HOGO = ULSD NYMEX − ICE Low Sulphur Gasoil, instrument dédié chez ICE (https://www.ice.com/middle-distillates/low-sulphur-gasoil-benchmark [extrait de recherche]).
- Février 2021 : un pic de fret MR a **fermé l'arb ULSD US → Europe malgré un HOGO en hausse** (S&P, https://www.spglobal.com/platts/en/market-insights/latest-news/oil/021821-freight-spike-closes-trans-atlantic-ulsd-arb-amid-freezing-us-weather-traders [extrait de recherche]).
- Août 2023 : l'arb diesel US-UKC tombe de 38,57 $/t en moyenne en juin à 27,89 $/t début août avec le fret au plus haut sur 4 mois (Argus [extrait de recherche] ; le lien précis n'a pas été retrouvé, à vérifier sur https://argusmedia.com/en/news-and-insights/latest-market-news/2479601-us-diesel-supply-to-europe-recedes).
- 1er avril 2026 : arb USGC → Europe ouvert de 5,57 $/b, au-dessus du seuil de 1 $/b depuis le 17 mars (S&P, https://spglobal.com/energy/en/news-research/latest-news/refined-products/040226-usgc-ulsd-export-prices-rise-to-all-time-high-jet-export-prices-track-higher [extrait de recherche]).
- Mai-juin 2025 : exports US de distillats (moyenne sur 4 semaines) au-dessus du plus haut des 5 ans pendant 7 semaines consécutives, pendant que le crack gasoil européen montait (EIA, https://www.eia.gov/todayinenergy/detail.php?id=66125).
- Décembre 2026 : exports US de diesel et gasoil à 1,7 Mb/j contre 1,2 un an plus tôt (S&P, https://www.spglobal.com/energy/en/news-research/latest-news/refined-products/121626-us-gulf-coast-ulsd-export-differentials-hit-lowest-since-2010 [extrait de recherche]).

**Mécanisme.** Loi du prix unique moins le coût de transport (fret MR/LR TC2 Europe → US, TC14 US → Europe), les assurances et la différence de spécifications (10 ppm des deux côtés, mais densité et cétane). HOGO − fret(TC14) ≈ marge d'arbitrage. Le flux physique ramène HOGO dans une bande définie par le fret.

**Robustesse.** Mécanisme structurel. Paramètres (bande, seuil d'environ 1 $/b) variables. Exploité par les traders physiques (SOCAR, Vitol, etc.) : l'alpha est dans la logistique, mais la **bande** sert de juste valeur pour le trading papier.

**Exploitation.** Trader HOGO contre fret : quand HOGO − coût TC14 sort de la bande historique (ouverture qui dure), parier sur la normalisation (flux en route sous 2-4 semaines). Couvrir le fret avec les futures TC2/TC14 d'ICE/Baltic. Côté HO-gasoil en options : spread options sur deux bourses.

**Données.** ICE gasoil et fret payants (des proxys de fret existent dans la presse). Exports US hebdo gratuits (EIA WPSR, `W_EPD0_EEX_NUS-Z00_MBBLD`).

**Test dans energylab.** Aucun module actuel. Commencer par un test **gratuit** : la variation des exports US de distillats (EIA hebdo) est-elle expliquée par le HOGO décalé ? Il manque une source gasoil ICE (vérifier Yahoo, ticker « G=F »/« QS » **[non vérifié]**) et une conversion $/t → $/bbl (÷7,45).

**Confiance : 3/5.**

---

## Fiche 12 — Réponse des rendements raffinerie : quand le diesel paie, l'essence s'effondre (crack essence 2-5 $ vs ULSD 80 $ fin 2026)

**Résultat.**
- EIA (5 novembre 2026) : rendement essence US **sous 45 % sur janvier-août 2026** (norme 45-50 %), sous le plus bas des 5 ans chaque mois. Rendement jet **au-dessus de 12 % pour la première fois en mars 2026** et maintenu jusqu'en août. Distillats au-dessus de la moyenne des 5 ans chaque mois. https://www.eia.gov/TODAYINENERGY/detail.php?id=68424 (lu)
- EIA (4 septembre 2026) : crack distillats NYH supérieur de 74 c/gal en moyenne à celui de l'essence depuis mars 2026. Crack essence NYH environ 1 $/gal au-dessus de 2025 depuis mai. https://www.eia.gov/TODAYinEnergy/detail.php?id=68104 (lu)
- Historique : rendement distillats record de 29,7 % en octobre 2011 (égal à décembre 2008), https://www.eia.gov/todayinenergy/detail.php?id=4590 [extrait de recherche]. RBN : 3-2-1 record à 65,38 $/bbl et production de distillats record saisonnier de 5,3 Mb/j (date non confirmée), https://rbnenergy.com/daily-posts/analyst-insight/refinery-utilization-holds-above-96-strong-diesel-margins-drive [extrait de recherche].
- **[calcul energylab]** Crack essence NYH-Brent : 50,9 $/bbl en juillet 2026, puis **3,5 en octobre et 2,4 en décembre**, pendant que l'ULSD restait entre 80 et 94 $/bbl de septembre à novembre. Spread essence − ULSD à −31,9 $/bbl le 2026-12-29.

**Mécanisme.** Les raffineurs ont une flexibilité de rendement de quelques points (coupe kéro/diesel, mode du FCC, hydrocraqueur). Un écart diesel/essence extrême pousse à maximiser les distillats, ce qui **sur-produit de l'essence par rapport à la demande** et comprime encore son crack jusqu'à ce que les runs baissent. C'est un frein endogène au crack diesel à moyen terme et un plancher bas pour l'essence.

**Robustesse.** Mécanisme physique certain. La vitesse d'ajustement n'est pas chiffrée dans les sources.

**Exploitation.** Quand le spread essence − diesel est extrême, (i) le crack essence d'été suivant est souvent bon marché sur la courbe (rejoint la fiche 1 et l'idée PVM 2025), (ii) long crack RBOB d'été / court crack HO d'hiver sur la courbe forward. Surveiller les rendements mensuels (PSM) et la production hebdo (WPSR) comme confirmation.

**Données.** Gratuites (EIA PSM rendements mensuels, WPSR production hebdo).

**Test dans energylab.** Ajouter la série EIA des rendements (`MGRRIUS3`-type, code à vérifier **[non vérifié]**) dans `data/eia.py`. Régresser la variation à 3-6 mois du spread essence − ULSD sur son niveau et sur le rendement. Vérifier si le rendement prédit la normalisation mieux que le niveau seul.

**Confiance : 3/5.**

---

## Fiche 13 — Crack naphta : mean reversion non linéaire après grands mouvements quotidiens (Genève : Axpo/ETH/UniGE)

**Résultat.** Turquet (ETH), Bajgrowicz (Axpo Solutions) & Scaillet (SFI/UniGE), SFI RP 24-101 (2024), publié dans *Energy Economics* vol. 148 (2025) : sur le crack naphta (naphta contre Brent), données quotidiennes 2014-2024, la force de reversion **augmente de façon non linéaire au-delà d'un seuil de mouvement quotidien**. Les stratégies calibrées par grille avec contrôle du multiple testing sont positives en moyenne après coûts, avec un sous-ensemble robuste. Explication : différences de liquidité, de vitesse d'exécution et de type d'acteurs entre la jambe naphta et la jambe Brent. Chiffres de rendement et de Sharpe **[non vérifiés]** (non affichés sur la page). https://ideas.repec.org/p/chf/rpseri/rp24101.html , https://sfi.ch/en/publications/n-24-101-mean-reversion-trading-on-the-naphtha-crack

**Mécanisme.** Overshoot de la jambe la moins liquide (naphta swaps) après un choc sur la jambe liquide (Brent) : les market makers corrigent avec retard.

**Robustesse.** Récent et contrôlé pour le multiple testing (bon signe). À tester sur d'autres cracks moins liquides (jet, fuel oil 3,5 %, Eurobob).

**Exploitation.** Après un grand mouvement du Brent sans mouvement proportionnel du produit illiquide, fader l'écart du crack sur 1 à quelques jours. Applicable aux cracks européens tradés en swaps.

**Données.** Naphta, jet et fuel oil payants (Platts/Argus, swaps ICE). **Proxy gratuit** : appliquer la méthode au crack essence ou ULSD NYH spot (EIA) et au crack Gulf, qui sont des jambes moins liquides que le CL.

**Test dans energylab.** Nouveau test : conditionner la reversion du crack à |ΔBrent| > seuil (quantile 90 %), régression non paramétrique (binning) de Δcrack(t+1..t+5) sur Δcrack(t). **Manque** : un module de « conditional reversion » et le contrôle du multiple testing (White reality check ou Hansen SPA).

**Confiance : 3/5.**

---

## Fiche 14 — Actions des raffineurs vs cracks : lien fort en tendance mais aucune mesure académique robuste trouvée

**Résultat.** Je n'ai pas trouvé d'étude académique qui mesure proprement le bêta des actions de raffineurs au crack. Faits trouvés :
- En 2026, MPC, VLO et DINO ont pris plus de 80 % avec un 3-2-1 WTI vers 59 $/bbl, contre une moyenne 2016-2026 d'environ 21,68 $ (IBTimes, https://www.ibtimes.com/refiner-stocks-have-soared-more-80-2026-last-5-times-this-happened-they-fell-later-3806533 [extrait de recherche]).
- Bêta marché de MPC à 1,72 et de PSX à 1,08 (Market Realist 2013, daté, https://marketrealist.com/2013/07/crack-spread-101-part-2-factors-that-affect-crack-spreads-2 [extrait de recherche]).
- Les pure players (PBF) suivent le crack plus étroitement que les intégrés (commentaire, https://www.nasdaq.com/articles/3-refiners-benefiting-oil-volatility-and-tight-fuel-supply [extrait de recherche]).

**Mécanisme.** Le flux de trésorerie des raffineurs est d'environ crack × runs − coûts. Le marché actions price le crack **forward** (12-24 mois), pas le spot.

**Robustesse.** Faible, documentation non académique. À établir par nous-mêmes.

**Exploitation.** (a) Indicateur de sentiment : si les actions de raffineurs décrochent alors que le crack prompt reste haut, le marché actions anticipe une normalisation (et inversement). (b) Couverture croisée : un desk papier peut exprimer une vue de crack long terme via les actions (CRAK ETF, VLO, MPC) quand la courbe des cracks n'est pas liquide au-delà de 12 mois.

**Données.** Gratuites (Yahoo : VLO, MPC, PSX, PBF, DINO, CRAK).

**Test dans energylab.** Régression roulante `ret(VLO) ~ ret(SPY) + ret(XLE) + Δcrack_321` (`monitor.stats.rolling_corr`, `kalman_hedge`), puis un test de lead-lag : le résidu des actions prédit-il Δcrack(t+1..t+20) ? Facile, entièrement gratuit.

**Confiance : 2/5** (pas de source solide ; à produire).

---

## Top 3 (solidité × exploitabilité × testabilité avec données gratuites)

1. **Fiche 2, rotation essence → diesel d'août à novembre (et retour de janvier à avril).** −9,4 $/bbl en moyenne, négatif 17/19, renforcé depuis 2022. Mécanisme clair, se trade en RB-HO même mois ou crack contre crack. Testable gratuitement en spot tout de suite. La validation futures demande des contrats datés. *Étape suivante* : comparer la pente implicite RB-HO de la courbe en août au réalisé historique.
2. **Fiches 4 + 5, reversion de la déviation saisonnière du crack conditionnée au régime et aux stocks.** Half-life d'environ 9 semaines pour l'essence et 18 pour l'ULSD en régime normal, qui explose en choc. Lien stocks-crack d'environ −0,5, avec une pente quadruplée depuis 2020. C'est une extension directe de ce qui existe (seasonal_z, GMM, half-life, inventory_signal), avec des données 100 % gratuites. Cible : le crack essence, jamais testé dans le repo.
3. **Fiche 8, saisonnalité de la vol des cracks** (variance doublée en fin de saison de pointe ; vol du crack essence ×1,7 en mars-avril et septembre contre juin et octobre). Résultat de structure robuste, directement utile pour le sizing et le timing d'achat/vente d'options. Test gratuit via un HAR à dummies mensuelles dans le module de vol existant.

*Mentions* : fiche 6 (pannes → base régionale, event study GDELT gratuite, lien avec l'axe sentiment) et fiche 1 (saisonnalité RBOB, solide mais très pricée).
