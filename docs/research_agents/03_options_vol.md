# 03 — Options et volatilité pétrole : fiches résultat

Axe : options sur futures WTI (CL/LO), Brent (BZ), OVX. Écrit le 2026-12-30.

**Comment lire ce document**
- Les sources marquées *lu* ont été ouvertes et lues (texte du PDF ou de la page).
- Les sources marquées *extrait* n'ont été vues qu'en résumé de résultat de recherche : la page CME ne répondait pas, ou le PDF était bloqué. Les chiffres qui en viennent sont signalés.
- **[non vérifié]** : chiffre qu'on n'a pas pu confirmer sur la source primaire.
- **Calcul maison** : chiffres calculés le 2026-12-30 par l'agent sur FRED `OVXCLS` et `DCOILWTICO` (WTI spot Cushing), du 2007-06 au 2026-11. On ignore les prix ≤ 0 (avril 2020). La vol réalisée (RV) est calculée sur 21 jours de bourse : RV forward = celle des 21 jours qui suivent, RV trailing = celle des 21 jours qui précèdent. VRP = OVX − RV forward.
  - Deux biais de proxy : l'OVX porte sur les options **USO**, pas CL, et le WTI spot n'est pas le future.
  - Le script n'est pas dans le repo : il est dans le scratchpad de la session. Il est à refaire dans `energylab`, voir les fiches.

---

## Fiche 1 — La prime de variance du pétrole existe, mais elle est « médiane », pas « moyenne »

**1. Résultat.**
- **Calcul maison 2007-2026 (OVX vs RV forward 21j du WTI) :**
  - OVX moyen 39,4 contre RV forward moyenne 37,9.
  - VRP **moyenne +1,4 pt de vol, médiane +4,7 pts**. Elle est positive 69,7 % des jours.
  - En retirant le 1er semestre 2020, la moyenne monte à +2,9 pts.
  - Sur 230 mois non chevauchants : moyenne +1,2 pt, **t = 0,8 (non significatif)**, médiane +4,6.
  - P&L d'un variance swap, approché par (IV² − RV²)/(2·IV) : médiane +4,4 pts, **moyenne −2,1 pts**.
- **Années perdantes en moyenne :** 2008 (−5,6), 2014 (−3,0), 2015 (−0,5), 2018 (−1,6), 2020 (−22,3), 2026 (−0,3).
- **Années fortes :** 2021-2025, avec une médiane de +4 à +9 pts.
- **Littérature :**
  - Doran & Ronn (2008) : prime de risque de vol **négative et significative** pour le brut, le gaz et le heating oil, sur environ 10 ans, plus forte en hiver et en mois de soutirage.
  - Trolle & Schwartz (2010) : primes moyennes significativement négatives sur le brut et le gaz. Le payoff d'un variance swap brut ressemble à celui d'un **put**. Ces primes sont mal expliquées par les facteurs systématiques.
  - Prokopczuk, Symeonidis & Wese Simen (2017) : payoffs de variance swaps significativement négatifs dans la plupart de 21 marchés de commodities.

**2. Sources.**
- Doran & Ronn, JBF 2008, résumé *extrait* (académique) : https://ideas.repec.org/a/eee/jbfina/v32y2008i12p2541-2552.html
- Trolle & Schwartz, « Variance Risk Premia in Energy Commodities », J. Derivatives 2010, résumé *extrait* (académique) : https://infoscience.epfl.ch/record/148475?ln=fr
- Prokopczuk et al., « Variance risk in commodity markets », JBF 2017 (académique ; PDF bloqué, résumé *extrait*) : https://centaur.reading.ac.uk/70494/1/Variance%20risk%20in%20Commodity%20Markets%20MArch%202017.pdf
- Données : https://fred.stlouisfed.org/series/OVXCLS

**3. Mécanisme.**
- Les acheteurs naturels d'options paient une assurance : producteurs (puts), consommateurs et compagnies aériennes (calls), souverains comme le Mexique (puts).
- Les dealers et les vendeurs de vol encaissent la prime en échange d'un risque de queue asymétrique, qui ressemble à un put.

**4. Robustesse.**
- Le signe est robuste sur 20 ans.
- La taille moyenne est faible et dominée par les crashs (voir fiche 4).
- La prime varie selon le régime : faible en 2014-2019, forte en 2021-2025.

**5. Exploitation.**
- Vendre des straddles ou strangles 1M delta-hedgés, ou des variance swaps OTC.
- Ne jamais les vendre à taille constante : il faut un filtre de régime et un budget de perte de queue (fiche 4).
- Quand on achète de la vol, l'événement doit justifier de payer environ 4-5 pts de prime médiane.

**6. Données.** OVX et WTI spot ou futures sont **gratuits** (FRED, Yahoo). Les vols implicites CL/LO et les variance swaps sont **payants** (CME DataMine, Bloomberg, ICE).

**7. Test dans energylab.**
- Les briques existent : `energylab/data/fred.py::series("OVXCLS")`, `energylab/data/yahoo.py::history("CL=F")`, et `backtest/vol_models.py::RealizedVolModel`, dont le paramètre `iv_rv_ratio` vaut 1,10 par défaut.
- Il manque :
  - un module `vrp.py` qui calcule OVX − RV forward, en version roulante et en version non chevauchante ;
  - un backtest de variance swap synthétique ;
  - la correction du biais USO contre CL. On peut au moins comparer à l'IV ATM USO dans `data/options.py`, mais seulement à partir d'aujourd'hui : il n'y a pas d'historique des chaînes.
- Le calibrage `iv_rv_ratio = 1,10` est cohérent avec le ratio médian OVX/RV, qui reste à calculer.

**8. Confiance : 4/5.**

---

## Fiche 2 — Le « smile de la VRP » : les ailes courtes paient plus que l'ATM

**1. Résultat.**
- Bouchouev & Johnson ont étudié des stratégies de vente d'options WTI delta-hedgées chaque jour depuis 2000, en moneyness 0,9-1,1 et en maturité de 1 mois à 1 an.
- La **part de prime conservée est nettement plus élevée sur les options OTM**, surtout à maturité courte : c'est le « smile de la VRP ».
- En contrepartie, la perte max moyenne en cours de vie, rapportée à la prime, est aussi plus forte : « no free lunch ».
- **Pour les OTM, le meilleur ratio d'information est à 1 mois.**
- **Pour les straddles ATM, il est meilleur en portefeuille chevauchant de 60 à 100 jours**, grâce à la diversification des strikes qui lisse le gamma.
- Le CQL Working Paper 2026-02 prolonge la stratégie jusqu'en 2025 (LO, 20 DTM, short 50 straddles + 100 puts 25Δ + 100 calls 25Δ, delta-hedge quotidien Black-76).
- Les chiffres exacts par case de la grille sont dans des figures, non retranscrits : **[non vérifié]**.

**2. Sources.**
- Bouchouev & Johnson, « The Smile of the Volatility Risk Premia », GCARD hiver 2021 (praticien ; *lu*) : https://business.ucdenver.edu/jpmorgancenter/content/gcard-bouchouev
- Article complet, Quantitative Finance 22(8) 2022 : https://ideas.repec.org/a/taf/quantf/v22y2022i8p1561-1578.html
- Bouchouev, CQL WP 2026-02 (praticien ; *lu*) : https://www.cmu.edu/mscf/commodities-quant-lab/research/files/cql-wp-2_introduction-to-commodity-volatility-trading.pdf

**3. Mécanisme.**
- La demande d'assurance se concentre sur les strikes OTM : puts des producteurs, calls des consommateurs.
- Les vendeurs exigent une prime proportionnellement plus forte pour le risque de saut (« pennies in front of a steamroller »).

**4. Robustesse.**
- Le résultat est structurel (forme de la demande).
- Son niveau a baissé après 2014 (fiche 3).
- La méthode de hedge change le résultat : Bouchouev insiste sur le fait que le delta Black quotidien n'est qu'une technique parmi d'autres.

**5. Exploitation.**
- Vendre des strangles 25Δ à 1M plutôt que des straddles 1M.
- Pour l'ATM, échelonner des ventes 2-3M en continu.
- Sizer sur la « perte max / prime » et non sur le vega.

**6. Données.** Une surface CL historique (prix par strike) est **payante**. Gratuit : on peut seulement *simuler* avec des prix modèles (RV × ratio + smile paramétrique), ce qui rend la conclusion circulaire.

**7. Test dans energylab.**
- `backtest/engine.py` + `vol_models.RealizedVolModel` (smile quadratique) peuvent rejouer la grille moneyness × DTM avec des prix modèles.
- Cela teste la *mécanique* de hedge et la sensibilité au smile, **pas** l'existence de la prime : il faut de vrais prix d'options.
- Proxy partiel : construire un historique en archivant chaque jour la chaîne USO via `data/options.py::etf_option_chain`.

**8. Confiance : 4/5** (auteurs praticiens, ex-Koch, données CME).

---

## Fiche 3 — Rupture de régime vers 2014 : la VRP « straddle ATM » s'est érodée (crowding + collars + Mexique)

**1. Résultat.**
- Pour la stratégie short OTM puts, OTM calls et straddles 1M delta-hedgés :
  - avant la crise de 2008 : **Sharpe « bien au-dessus de 1 »** ;
  - après 2008 : rendements toujours supérieurs ;
  - **à partir de début 2014 : l'âge d'or est fini.**
- Les auteurs attribuent la rupture à trois causes :
  - la titrisation de la VRP en indices investissables ;
  - le passage des producteurs de shale à des **costless collars** (neutres en vol) et des **three-way collars** (ils vendent deux options pour financer un put) ;
  - l'affaiblissement du programme de puts du Mexique, depuis 2002 « plus de 1 Md$ de prime par an » à son pic, remplacé certaines années par des put spreads.
- Conclusion des auteurs : la prime « n'a pas disparu mais s'est dispersée » entre strikes et maturités.
- **Calcul maison :** VRP médiane annuelle OVX − RV de 0,1 à 3,4 pts en 2014-2018, contre 4 à 9 pts en 2021-2025. **Le régime est peut-être redevenu favorable après 2020**, mais le proxy OVX/spot est à confirmer sur les vraies options CL.
- CME : CVOL WTI en moyenne **52 % depuis 2020 contre 30 % en 2017-2019** (*extrait*).

**2. Sources.**
- GCARD 2021 (*lu*) : https://business.ucdenver.edu/jpmorgancenter/content/gcard-bouchouev
- CME, « Why Crude Oil Traders are Focusing on the Short Term » (2023, praticien, *extrait*) : https://www.cmegroup.com/news/2023/crude-oil-traders-focus-on-the-short-term.html

**3. Mécanisme.** L'offre d'assurance a augmenté (capital systématique) et la demande nette d'achat de vol a baissé (collars autofinancés).

**4. Robustesse.**
- La rupture de 2014 est bien documentée.
- Le retour éventuel de la prime après 2020 coïncide avec la baisse du hedging des producteurs puis leur retour en 2025 (fiche 11).
- Le régime dépend donc des flux.

**5. Exploitation.**
- Ne pas extrapoler un backtest 2000-2013.
- Suivre la VRP glissante sur 1 an comme indicateur de régime : allouer plus au short vol quand la médiane glissante dépasse environ 4 pts et que la RV ne s'emballe pas.

**6. Données.** Gratuit avec OVX et RV. Payant pour les vraies options CL.

**7. Test dans energylab.** Avec `fred.series("OVXCLS")` et `yahoo.history("CL=F")`, ajouter dans le monitor une VRP glissante sur 252 jours (médiane et moyenne) et un test de rupture (Chow ou CUSUM).

**8. Confiance : 4/5.**

---

## Fiche 4 — Le short vol pétrole est un trade de queue : la moyenne est mangée par 2008, 2014, 2020

**1. Résultat (calcul maison).**
- **Les 5 pires jours de VRP** tombent en mars-avril 2020, entre −219 et −241 pts : RV forward extrême, avec des prix négatifs exclus de la RV.
- Effet sur les statistiques : **moyenne +1,4 contre médiane +4,7**, et P&L variance swap moyen **négatif** (−2,1) alors que la médiane est positive.
- **Par quintile d'OVX :**
  - quintiles 1 à 4 : VRP moyenne de +1,5 à +3,9 pts, croissante avec le niveau de vol ;
  - quintile 5 (OVX moyen 63,6) : moyenne **−2,9** mais **médiane +6,3**, la plus haute.
- **Quand l'OVX est très sous la RV trailing** (spread moyen −18) : VRP moyenne −2,0.
- Trolle & Schwartz : le payoff du variance swap brut ressemble à celui d'un put, ce qui confirme que la perte arrive dans les crashs.

**2. Sources.**
- Calcul maison sur https://fred.stlouisfed.org/series/OVXCLS et https://fred.stlouisfed.org/series/DCOILWTICO
- Trolle & Schwartz (*extrait*) : https://infoscience.epfl.ch/record/148475?ln=fr

**3. Mécanisme.**
- Les chocs pétroliers sont des sauts (guerre des prix OPEP+ et Covid en 2020, contre-choc de 2014, faillite Lehman en 2008).
- Le vendeur de vol est payé exactement pour porter ce risque.

**4. Robustesse.** Le résultat est très robuste : c'est la nature même de la prime. La queue de 2020 est amplifiée parce qu'on utilise le spot WTI (contrat physique Cushing).

**5. Exploitation.**
- Vendre de la vol **quand elle est haute et en train de se normaliser** (quintile élevé, médiane la plus forte) mais **jamais quand la RV dépasse l'IV** (momentum de crise).
- Structures à perte bornée : iron condors, strangles + ailes 10Δ achetées, ou variance swaps cappés.
- Sizing : perte de stress 2020 ≤ budget annuel.
- Couverture de queue : garder les puts 10Δ quand le put skew est bon marché.

**6. Données.** Gratuit (OVX, RV).

**7. Test dans energylab.**
- Ajouter un filtre « IV − RV trailing > 0 et IV en baisse sur 5 jours » au backtest short straddle model-priced.
- Mesurer la distribution des P&L, le CVaR 1 % et la pire période de 21 jours.
- `backtest/stats.py` existe. Il manque des métriques de queue : CVaR, ratio perte max / prime.

**8. Confiance : 5/5** (fait empirique directement mesuré).

---

## Fiche 5 — OPEP+ : la vol réalisée culmine le lendemain et se normalise en 9-10 jours ; la vol implicite bouge peu en moyenne

**1. Résultat.**
- **IMF WP/22/183 :** 101 réunions OPEP de juin 1987 à juillet 2019 (71 régulières, 30 extraordinaires), vol réalisée du Brent.
  - La vol **culmine le lendemain de la réunion**.
  - Réunions régulières : vol du lendemain **+2,2 pts au-dessus de la médiane** de contrôle.
  - Réunions extraordinaires : vol pré-réunion **environ 2× la médiane**.
  - La vol repasse **sous la médiane environ 9-10 jours après**, avec un recul plus brutal après les réunions extraordinaires (du 75e au 25e centile).
- **OptionMetrics/Winhall** (57 réunions depuis 2005, IV WTI 30j) :
  - l'IV **baisse légèrement en moyenne pendant les réunions** ;
  - rendements moyens positifs avant, négatifs après ;
  - les plus gros mouvements d'IV (mars-avril 2020) ont eu lieu **hors réunions** ;
  - tableaux non lisibles : chiffres exacts **[non vérifié]**.
- **CME (nov. 2024, *extrait*) :** le calculateur d'event vol prêtait **environ 80 % de vol implicite au jour OPEP+, soit environ 5 % de mouvement**, et l'auteur jugeait que c'était « peut-être trop ».

**2. Sources.**
- IMF WP 2022/183 (académique/institutionnel ; *lu*, version md) : https://www.imf.org/-/media/files/publications/wp/2022/english/wpiea2022183-print-pdf.pdf.md. Auteurs cités par le moteur de recherche, non vus dans le texte : Pescatori & Nazer.
- OptionMetrics blog (praticien ; *lu*) : https://optionmetrics.com/blog/crude-oil-and-trading-opec/
- CME Excell with Options 2024-11-12 (praticien ; *extrait*) : https://www.cmegroup.com/newsletters/excell-with-options-report-from-rich-excell/excell-with-options-report-from-rich-excell-2024-11-12.html
- CME OPEC Watch Tool : https://www.cmegroup.com/education/cme-opec-watch-tool.html

**3. Mécanisme.** L'incertitude se résout à l'annonce. Avant, les fuites et rumeurs créent de la vol. Le marché options price souvent l'événement correctement, voire trop.

**4. Robustesse.**
- L'échantillon IMF s'arrête en 2019, avant l'ère OPEP+ des réunions virtuelles et des annonces de week-end.
- Les réunions du dimanche créent un gap à l'ouverture : la vol se réalise en un seul tick, ce qui est dur à hedger.

**5. Exploitation.**
- Calculer la variance d'événement implicite : différence de variance totale entre l'expiry qui encadre la réunion et celle d'avant, en utilisant les **weeklies WTI** (lundi à vendredi).
- La comparer à la distribution historique du mouvement |jour J+1|.
- Vendre l'event vol si elle est chère (calendar : short weekly qui couvre la réunion, long expiry suivante).
- Après une réunion extraordinaire : vendre la vol courte au lendemain, en pariant sur la normalisation en environ 10 jours.

**6. Données.**
- Gratuit : calendrier OPEP, vol réalisée des futures, OVX.
- Payant : surface des weeklies CL, indispensable pour l'implicite par expiry.

**7. Test dans energylab.**
- Gratuit tout de suite : event study de |r| et RV CL autour des dates OPEP, et de ΔOVX (J−5 à J+10), via `yahoo.history` + `fred`.
- Il manque une table de dates OPEP+ (à saisir à la main ou à scraper) et un module `event_study.py`.

**8. Confiance : 3/5.**

---

## Fiche 6 — Rapport EIA du mercredi : choc de vol bref (environ 25 min), jour plus volatil, l'OVX baisse plutôt le mercredi

**1. Résultat.**
- **CME (2022, *extrait*) :** sur 22 publications du WPSR depuis mars 2022, mouvement moyen du WTI de **3,55 $ les jours EIA, 1,2× les autres jours** **[non vérifié : page non chargée]**.
- **Étude intraday** (Hong & Luo, AUT/ACFR) : rendement, vol et volume réagissent au choc de stocks très vite, et **l'effet dure environ 25 minutes**. Une autre étude (2014, données 5 min) trouve que le rapport déclenche des **sauts** et note une possible fuite avant publication.
- **Calcul maison 2007-2026 :** |rendement| moyen du WTI spot égal à **2,01 % le mercredi** contre 1,77 % le jeudi, 1,69 % le vendredi et 1,92 % le lundi et le mardi. L'effet est modeste en clôture-clôture. ΔOVX moyen : **+0,46 le lundi** (week-end) contre **−0,20 le mercredi**.

**2. Sources.**
- CME 2022 (praticien, *extrait*) : https://www.cmegroup.com/news/2022/looking-at-crude-market-volatility.html
- Hong & Luo (académique, *extrait*) : https://acfr.aut.ac.nz/__data/assets/pdf_file/0003/29946/Hong-Luo-CLInventoryNews.pdf
- Calendrier EIA : https://www.eia.gov/petroleum/weekly/

**3. Mécanisme.** Information programmée. La vol se concentre sur les minutes qui suivent 10h30 ET, puis l'incertitude résolue fait baisser l'IV courte (event crush).

**4. Robustesse.** Effet connu et très arbitré à l'échelle intraday. En clôture-clôture, il est petit. La saisonnalité OVX lundi/mercredi est un artefact connu de décroissance du temps d'option sur le week-end, donc à ne pas sur-interpréter.

**5. Exploitation.**
- Les weeklies du mercredi expirent le jour même : on peut acheter ou vendre précisément la vol EIA.
- Comparer la vol implicite d'un jour (différence de variance entre les weeklies mardi et mercredi) au |mouvement| EIA historique conditionné par la surprise.
- Le gamma scalping intraday autour de 10h30 suppose une exécution rapide.

**6. Données.** EIA gratuit (`data/eia.py`). L'intraday CL est payant ou limité. Les weeklies CL sont payantes.

**7. Test dans energylab.**
- `eia.weekly(...)` fournit la surprise de stocks : écart à la variation saisonnière.
- Régresser |r_CL| du mercredi sur |surprise| avec `yahoo.history("CL=F")`.
- Il manque le consensus des analystes (payant) : utiliser à la place l'écart à la moyenne sur 5 ans.

**8. Confiance : 3/5.**

---

## Fiche 7 — Skew WTI : les puts sont chers 92,5 % du temps ; un put skew extrême est contrarien (signal de rebond)

**1. Résultat.**
- **CME (2019, *extrait*) :** sur la décennie précédente, les **puts OTM WTI étaient plus chers que les calls OTM 92,5 % du temps**, contre environ 89 % pour le ULSD et l'essence.
- Les lectures de **skew négatif extrême** (fin 2011, début 2015, fin 2018) ont **chacune précédé un rally substantiel sur 3 mois**. Échantillon : 3 épisodes, et un skew modérément négatif a parfois précédé des baisses.
- **CME (2023, *extrait*) :** pour le WTI et l'énergie, **forte association négative entre le skew CVOL et la variation de prix sur les 3 mois suivants**, donc un signal contrarien.
- **CME/QDT (2026, *extrait*) :** CVOL aide à prévoir l'**amplitude**, pas la **direction**.
- **CME 2022 (Norland, *extrait*) :** courbes brut, essence et ULSD en backwardation, avec un skew tourné vers les calls. Les traders pricent plus de risque de hausse extrême.

**2. Sources (praticien).**
- « Energy options skews beyond supply shocks » : https://www.cmegroup.com/education/featured-reports/energy-options-skews-beyond-supply-shocks.html
- « Oil: three signs of prices hitting bottom » : https://www.cmegroup.com/education/featured-reports/oil-three-signs-of-prices-hitting-bottom.html
- « Is CVOL skew a leading indicator… » (2023) : https://www.cmegroup.com/insights/economic-research/2023/is-cvol-skew-a-leading-indicator-of-price-trends-in-commodities-bonds-and-currency-markets.html
- « CVOL skew ratio… » (2025) : https://www.cmegroup.com/insights/economic-research/2025/cvol-skew-ratio-can-options-offer-useful-insights-on-market-direction.html
- « A Volatile Year for Oil Markets » (2022) : https://www.cmegroup.com/openmarkets/economics/2022/A-Volatile-Year-for-Oil-Markets.html

**3. Mécanisme.**
- Le put skew extrême traduit une demande de couverture capitulaire (producteurs, longs spéculatifs), et donc un positionnement saturé.
- Le call skew en backwardation traduit la peur de rupture d'offre et des stocks bas.

**4. Robustesse.**
- Peu d'épisodes : c'est une recherche « marketing » de l'exchange.
- Rien n'est disponible hors CME.
- Le signal semble contrarien sur 3 mois, mais les lectures directionnelles de court terme (skew ratio 2025) racontent l'inverse.

**5. Exploitation.**
- Quand le RR 25Δ CL est à un extrême put (z-score < −2 sur 2-3 ans) : vendre des put spreads et acheter des calls financés (risk reversal), avec horizon 1-3 mois.
- Quand le skew passe côté calls en backwardation forte : vendre le call skew, mais seulement si la courbe commence à s'aplatir.

**6. Données.**
- Le RR CL historique et CVOL sont **payants** (CVOL : abonnement CME DataMine ; les valeurs du jour sont visibles sur le site CME).
- Proxy gratuit : skew des options USO (archivage quotidien, sans historique) et SKEW implicite absent de FRED.

**7. Test dans energylab.**
- `volsurface.skew_metrics` calcule déjà RR 25Δ/10Δ et butterflies sur `proxy_surface_from_chain(USO)`.
- Il manque un **archiveur quotidien** de la chaîne USO (le store le permet) pour construire une série de RR.
- Il faudra 1 à 2 ans d'archives avant de pouvoir tester.

**8. Confiance : 3/5.**

---

## Fiche 8 — « Indice de peur » pétrole (prime de queue haute − prime de queue basse) : il prédit négativement les rendements à 3-6 mois

**1. Résultat.**
- Ellwanger (Banque du Canada, 2017) : environ 25 ans d'options sur le brut depuis la fin des années 1980.
- Des **primes de risque de queue économiquement grandes et très variables** prévoient significativement les rendements des futures et du spot.
- Quand la **peur de hausse** domine, le prix monte aujourd'hui puis offre des rendements plus faibles ensuite, et inversement.
- **Pouvoir prédictif :**
  - R² ajusté **environ 6 % à 3 mois et 12 % à 6 mois** pour les primes de queue, avec contrôles ;
  - l'« indice de peur » seul (asymétrie haut − bas) donne un **R² d'environ 9 % à 6 mois**, contre environ 1 % pour la composante totale.
- **Dynamique stable dans le temps**, contrairement aux autres primes qui cassent avec la financiarisation.
- L'indice n'est pas résumé par les mesures classiques d'incertitude macro ou pétrole.

**2. Source.** Ellwanger, « On the Tail Risk Premium in the Oil Market », BoC SWP 2017-46 (académique ; *lu*) : https://www.bankofcanada.ca/wp-content/uploads/2017/11/swp2017-46.pdf

**3. Mécanisme.**
- C'est l'aversion au risque effective des participants, pas le risque attendu.
- L'effet est amplifié au spot par la valeur de détention des stocks physiques (convenience yield).

**4. Robustesse.** Stable selon l'auteur. Échantillon arrêté vers 2016 : à revalider après 2020.

**5. Exploitation.**
- C'est la version « propre » de la fiche 7.
- Quand le marché paie très cher la queue haute (calls OTM chers par rapport au put), se positionner pour un rendement futur plus faible : short futures en overlay, vente de call spreads, roll de backwardation moins attractif.
- Et inversement.

**6. Données.** **Payant** : surface CL complète pour les primes de queue risque-neutre. Pas de proxy gratuit fiable. L'OVX seul ne donne pas l'asymétrie.

**7. Test dans energylab.**
- Pas testable gratuitement aujourd'hui.
- Avec un archivage USO, on peut approcher l'asymétrie par la différence de prix de queue OTM call/put en `fit_svi`.
- À noter comme cible prioritaire si un accès CME DataMine est obtenu.

**8. Confiance : 4/5** (académique solide), mais testabilité gratuite de 1/5.

---

## Fiche 9 — Corrélation spot-vol du pétrole : négative en régime normal, elle passe à zéro ou positive en choc d'offre

**1. Résultat (calcul maison, ΔOVX contre rendement WTI quotidien).**
- Corrélation **négative chaque année de 2007 à 2021**, entre −0,19 et −0,57, et −0,75 en 2020 : effet de levier « actions-like ».
- **2022 : −0,02 ; 2024 : +0,04 ; 2025 : −0,01 ; 2026 : +0,52.**
- Sensibilité de l'OVX aux hausses de prix :
  - 2007-2019 : environ 0,01 pt par +1 % de hausse, contre −0,56 pt par −1 % de baisse ;
  - **2022-2026 : +0,67 pt par +1 % de hausse** et environ 0 pour les baisses.
- **Littérature mixte :**
  - Aboura & Chevallier (2012, WTI/OVX) : l'**effet de levier inverse** (la vol monte quand le prix monte) domine, et ils l'interprètent comme la peur des consommateurs.
  - Chen & Mu (2021, J. Commodity Markets) : le levier inverse existe dans plus de la moitié des commodities, mais **le brut est l'exception avec un levier standard**.

**2. Sources.**
- Calcul maison (FRED).
- Aboura & Chevallier (académique, *extrait*) : https://halshs.archives-ouvertes.fr/halshs-00720156/file/WTI_OVX_23_07_12.pdf
- Synthèse Chen & Mu et autres (académique, *extrait*) : https://eprints.whiterose.ac.uk/135688/

**3. Mécanisme.**
- En régime de demande (récession, guerre des prix), les baisses de prix sont violentes et la vol monte quand le prix baisse.
- En régime de rareté d'offre (stocks bas, backwardation, géopolitique : Ukraine 2022, Iran 2026), les hausses sont convexes et les consommateurs achètent des calls, donc la vol monte quand le prix monte.

**4. Robustesse.**
- Le changement de régime est net dans les données.
- Le signe dépend de la composition de la demande d'options et de la courbe.
- Le proxy OVX/USO est imparfait.

**5. Exploitation.**
- C'est le levier clé du **trading de risk reversal et de dynamique du smile**. En régime « choc d'offre » :
  - le call skew est justifié ;
  - un long call se réapprécie par le vega en plus du delta ;
  - un short call delta-hedgé perd doublement ;
  - les modèles en sticky-strike sous-hedgent.
- Règle opérationnelle : corrélation glissante 60 jours de ΔOVX contre r > 0 et backwardation M1-M6 forte signifient régime haussier de la vol, donc pas de vente de calls nus, et préférer acheter des call spreads ou vendre le put skew.

**6. Données.** **Gratuit** (OVX, CL, courbe via `yahoo.curve`).

**7. Test dans energylab.**
- Corrélation glissante plus pente de courbe (`yahoo.curve("CL")`) : testable tout de suite.
- Il manque une série historique de la pente M1-M6. `yahoo.curve` ne donne que l'instant ; reconstruire la pente avec `contract_history` par contrat.
- Tester ensuite : un régime « corr > 0 » prédit-il un RR USO côté calls (archive) et une sous-performance du short call delta-hedgé (backtest model-priced avec une vol dépendant du prix) ?

**8. Confiance : 4/5.**

---

## Fiche 10 — Prévision de vol : l'OVX bat un HAR sur la RV, et le HAR n'ajoute presque rien

**1. Résultat.**
- **Calcul maison 2007-2026**, régressions en log de la RV forward 21j du WTI, toutes in-sample :
  - **OVX seul : R² 0,58**, coefficient 1,05 ;
  - RV 21j seule : 0,47 ;
  - HAR (RV 5j/21j/63j) : 0,49 ;
  - HAR + OVX : 0,60, avec un coefficient OVX de 1,03 et des coefficients HAR proches de 0 ou négatifs.
- **Littérature :**
  - Gilder & Tsiaras (J. Futures Markets 2020) : parmi les mesures implicites, **l'OVX donne les prévisions les moins précises**, une IV « corridor » sur options CL fait mieux, et un **simple ajustement de la prime de risque de vol améliore toutes les mesures implicites**.
  - Autres travaux : les sauts ajoutent de l'information au-delà de l'OVX dans un HAR.

**2. Sources.**
- Gilder & Tsiaras (académique, *extrait*) : https://orca.cardiff.ac.uk/id/eprint/130055/1/OilVolatilityForecasting_JFM.pdf et https://publications.aston.ac.uk/id/eprint/40933/6/fut.22114.pdf
- Calcul maison.

**3. Mécanisme.** L'IV contient de l'information prospective (événements, positionnement) mais elle est biaisée vers le haut d'environ la VRP. Il faut donc la débiaiser.

**4. Robustesse.**
- Les résultats sont in-sample. Il reste à faire de l'out-of-sample glissant, avec perte QLIKE.
- Le désaccord avec Gilder & Tsiaras vient probablement du fait que leur concurrent est une IV CL, pas un HAR.

**5. Exploitation.**
- Prévision de RV = a + b·log(OVX) (débiaisée) comme « fair vol » pour sizer le gamma.
- Signal VRP = IV marché − RV prévue (et non RV trailing) pour décider de vendre ou d'acheter de la vol.
- Utile aussi pour les VaR et marges du desk.

**6. Données.** **Gratuit.**

**7. Test dans energylab.**
- Le log-HAR existe déjà dans le monitor (`energylab/monitor/ml.py`).
- Ajouter l'OVX comme régresseur et un backtest out-of-sample glissant (Diebold-Mariano, QLIKE).
- Ajouter un `VolModel` « OVX-debiased » dans `backtest/vol_models.py` pour pricer les replays.

**8. Confiance : 4/5.**

---

## Fiche 11 — Flux de hedging (shale, Mexique) : ils façonnent le put skew et la prime ; leur cycle se suit

**1. Résultat.**
- Producteurs de shale : passage aux **collars et three-ways**, financés par la vente de calls et de puts très OTM. Cela réduit la demande nette de vol et a contribué à la rupture de 2014 (GCARD 2021, *lu*).
- **Société Générale (via Bloomberg, mai 2017, *extrait*) :** le coût relatif des puts WTI était **au plus bas depuis août** grâce à une forte baisse du hedging des producteurs.
- **Brokers (Risk.net) :** le **Mexique alimente le put skew du Brent**.
  - Le programme utilise des puts asiatiques sur moyenne annuelle (IMF blog), environ 2/3 indexés au Brent selon Reuters 2020.
  - Les banques couvrent en vendant des futures, ce qui crée une pression baissière pendant l'exécution, en général à l'été et à l'automne.
- **World Oil (2022) :** les volumes de calls ont dépassé ceux de puts **13 mois de suite**, signe de producteurs moins hedgés.
- **CME (2025) :** **volume d'options WTI +40 % sur un an au S1 2025**, les producteurs « re-engaging in earnest ».

**2. Sources.**
- GCARD (*lu*) : https://business.ucdenver.edu/jpmorgancenter/content/gcard-bouchouev
- Bloomberg 2017 (*extrait*) : https://www.bloomberg.com/news/articles/2017-05-12/u-s-shale-s-favorite-financial-trick-is-getting-less-attractive
- Risk.net (*extrait*) : https://www.risk.net/commodities/energy/2099840/mexico-driving-put-skew-brent-say-brokers
- Reuters/Investing (*extrait*) : https://m.investing.com/news/commodities-news/market-braces-for-mexicos-annual-oil-hedge-trading-surges-sources-1929824?ampMode=1
- IMF blog : https://www.imf.org/external/np/blog/dialogo/032618.pdf
- World Oil 2022 : https://worldoil.com/news/2022/3/14/oil-companies-hedging-less-future-production-as-crude-prices-rise/
- CME 2025 (*extrait*) : https://www.cmegroup.com/openmarkets/energy/2025/Shale-Producers-Flock-Back-to-Hedging.html

**3. Mécanisme.**
- Les acheteurs structurels de puts (producteurs, souverains) bident les puts 10-25Δ.
- Les vendeurs de calls (financement des collars) écrasent le call skew.
- Les dealers short puts couvrent en vendant des futures (gamma négatif) : les baisses s'amplifient pendant l'exécution.

**4. Robustesse.** Le mécanisme est bien établi qualitativement. **Pas d'étude chiffrée rigoureuse trouvée** sur l'élasticité du skew aux flux. Le programme mexicain est moins visible depuis 2020.

**5. Exploitation.**
- Suivre le niveau des prix contre les « strikes de hedge » des E&P (10-Q, présentations) : quand le prix s'approche des planchers des three-ways, le gamma des dealers et la demande de puts s'activent.
- Fenêtre Mexique (été-automne) : put skew Brent riche, donc vendre des put spreads lointains après le pic d'exécution.
- Producteurs peu hedgés après un rally : demande de puts à venir, donc acheter le put skew bon marché.

**6. Données.**
- Gratuit : 10-Q des E&P (EDGAR), CFTC COT producteurs/marchands (`data/cftc.py`), presse (`data/news.py`, GDELT).
- Payant : volumes d'options par strike (CME), positionnement des dealers.

**7. Test dans energylab.**
- `cftc.cot("CL")` donne le positionnement des « producer/merchant » sur les futures : le relier à la pente de skew USO archivée et à la VRP.
- Pipeline de sentiment `data/news.py` : compter les articles « Mexico hedge », « producers hedging », en marqueur de calendrier.
- Il manque un parseur des tableaux de hedge des 10-Q.

**8. Confiance : 3/5.**

---

## Fiche 12 — Effet Samuelson : la vol d'un contrat monte vers l'échéance ; la structure par terme de la vol décroît avec la maturité

**1. Résultat.**
- Daal, Farhat & Wei (2006) : l'évidence de l'effet de maturité est **plus forte pour l'agricole et l'énergie** que pour les actifs financiers, mais elle est en partie due à l'agrégation. Contrat par contrat, l'effet est moins net.
- Ripple & Moosa (2009, brut, vol par range intraday) : **volume et open interest dominent l'effet de maturité**.
- Schneider & Tavin (JBF 2018) : en plus de l'effet de vol, un **« effet Samuelson de corrélation »** (corrélation intercontrats dépendant de l'échéance), crucial pour pricer les options de calendar spread brut.
- Chiarella et al. (2013) : « bosses » dans la structure de vol du brut.

**2. Sources (académique, *extrait*).**
- https://ideas.repec.org/a/wly/revfec/v15y2006i2p113-128.html
- https://econpapers.repec.org/RePEc:eee:glofin:v:20:y:2009:i:3:p:209-219
- https://arxiv.org/pdf/1401.7913

**3. Mécanisme.** Les chocs d'offre et de stocks frappent surtout le prompt ; les maturités longues sont ancrées par le coût marginal. Plus l'échéance approche, plus le prix reflète la tension physique.

**4. Robustesse.** Qualitativement robuste dans l'énergie. La taille varie selon le régime : énorme en 2020 et 2022 sur le M1, quand le spread M1-M2 explose.

**5. Exploitation.**
- Calendars de vol : la vol M1 surréagit aux chocs prompt, donc vendre la vol M1 contre l'achat de M3-M6 après un choc, en pariant sur la normalisation.
- Prendre une paramétrisation de surface σ(T) qui décroît avec la maturité (Samuelson), pas une vol plate.
- Les options de calendar spread (CSO) se pricent avec une corrélation dépendant de l'échéance.

**6. Données.**
- Gratuit : vol réalisée par contrat (Yahoo par contrat, historique parfois limité).
- Payant : IV par maturité.

**7. Test dans energylab.**
- `yahoo.contract_history` pour chaque contrat CL : RV en fonction des jours avant expiration, puis régression RV ~ exp(−λ·τ) avec contrôles volume et OI.
- `volsurface.ParametricSurface` : vérifier qu'il a un terme de maturité, et en ajouter un sinon.
- Faisable gratuitement.

**8. Confiance : 3/5.**

---

## Fiche 13 — Le skew « Black » du pétrole est en partie un artefact lognormal : coter en vol normale (Bachelier)

**1. Résultat.**
- Bouchouev (CQL 2026) : les smiles moyens en vol Black (IBV) du WTI montrent des puts OTM plus chers et un smile **plus pentu depuis 2015**, date de la rupture comportementale de Bouchouev (2023).
- **En vol normale (Bachelier, INV), le smile devient quasi symétrique et parabolique** dans le régime actuel. Le « put skew » Black ne veut donc pas dire que les puts sont structurellement chers.
- La queue gauche reste plus épaisse que le lognormal, et la vol normale doit monter sur les deux ailes (queues épaisses).
- Le modèle QNM (vol locale quadratique, 3 paramètres calibrés sur straddle, collar et strangle) et le SABR ajustent les prix de façon comparable mais **donnent des deltas de couverture très différents**.

**2. Sources.**
- CQL WP 2026-02 (praticien ; *lu*) : https://www.cmu.edu/mscf/commodities-quant-lab/research/files/cql-wp-2_introduction-to-commodity-volatility-trading.pdf
- Bouchouev, Johnson & Sun (2026), J. Commodity Markets 41, cité dans le WP, non lu.

**3. Mécanisme.**
- Les prix des commodities oscillent en cycles boom/bust à peu près symétriques en dollars, et peuvent même devenir négatifs (2020).
- La vol est basse dans la « zone normale » de prix et monte des deux côtés.

**4. Robustesse.** C'est une convention de desk répandue (coter en vol normale). Le résultat descriptif est robuste. Le choix du modèle change le P&L de hedge, sans bon choix universel.

**5. Exploitation.**
- Juger la richesse du skew en vol normale avant de « vendre le put skew cher ».
- Coter les risk reversals en $/bbl de vol normale.
- Hedger avec des deltas tenant compte du smile : la différence QNM/Black atteint plusieurs points de delta selon le strike.

**6. Données.** Gratuit pour la mécanique. Payant pour un historique de smile CL.

**7. Test dans energylab.**
- `pricing.py` a déjà Black-76 et Bachelier.
- Ajouter dans `volsurface.py` une conversion IBV → INV et un `skew_metrics` en vol normale, puis l'appliquer à la chaîne USO via `proxy_surface_from_chain`.
- Un `QNMSurface` reste à écrire.

**8. Confiance : 4/5.**

---

## Top 3 (solidité × exploitabilité × testabilité avec données gratuites)

1. **VRP conditionnelle et gestion de queue (fiches 1 + 4, avec 3).**
   - Prime médiane d'environ 4,7 pts de vol sur 20 ans, mais moyenne détruite par 2008, 2014 et 2020.
   - La valeur vient du **filtre** : vendre quand l'IV est haute et se normalise, jamais quand la RV dépasse l'IV, avec des ailes achetées.
   - Testable tout de suite avec OVX + CL dans `backtest/`.
   - Solidité 5, exploitabilité 4, testabilité 5.
2. **OVX débiaisé comme prévision de vol (fiche 10).**
   - R² 0,58 contre 0,49 pour un HAR. Le HAR devient redondant.
   - Sert de « fair vol » pour tout le book et de signal VRP prospectif.
   - Gratuit, et le log-HAR existe déjà dans le monitor.
   - Solidité 4, exploitabilité 4, testabilité 5.
3. **Régime de corrélation spot-vol (fiche 9).**
   - Négative en temps normal, nulle ou positive en choc d'offre : +0,67 pt d'OVX par +1 % de prix en 2022-2026, contre environ 0 avant.
   - Pilote le risk reversal, le choix sticky-strike/sticky-delta et la vente de calls.
   - Gratuit.
   - Solidité 4, exploitabilité 4, testabilité 4.

**Meilleure piste exigeant des données payantes :** l'indice de peur d'Ellwanger (fiche 8, prime de queue haute − basse, R² d'environ 9 % à 6 mois et stable). Le skew contrarien de la CME (fiche 7) en est la version praticien, mais avec un petit échantillon.
