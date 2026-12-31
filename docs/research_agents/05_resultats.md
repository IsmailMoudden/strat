# Résultats des tests 0 à 3 (2026-12-31)

Code : `energylab/rolled.py`, `energylab/evaluation.py`, `energylab/data/eia_futures.py`,
`research/vrp_conditional.py`, `research/vol_forecast_race.py`, `research/rb_ho_rotation.py`.
Résultats bruts : `research/results/*.json`. Tests unitaires : `tests/test_rolled.py`.

## 0. Socle : séries rollées propres
- **Source** : settlements EIA des contrats 1 à 4. CL depuis 1983, HO depuis 1994, RB depuis 2005, tous jusqu'au
  2024-04-05. Les rangs sont convertis en contrats avec la règle d'expiration de l'exchange, appliquée aux jours de
  cotation EIA, donc les jours fériés sont pris en compte.
- **Position** : on tient le front et on passe au 2e contrat 5 jours de bourse avant l'expiration. Chaque
  rendement quotidien porte ainsi sur un seul et même contrat.
- **Après avril 2024, et pour BZ** : seule la série continue Yahoo est gratuite, car Yahoo retire les contrats
  expirés. Le jour du roll et le lendemain y sont mis à NaN, soit environ 10 % des jours.
- **Validation** :
  - les niveaux Yahoo et EIA du front coïncident à moins de 0,5 % sur 100 % des jours de 2008 à 2024 ;
  - quand la courbe a une forme nette, la règle d'expiration tombe sur le même jour que le décalage observé de la
    courbe ;
  - test synthétique : une courbe en contango sans mouvement de prix donne un rendement exactement nul.
- **Bug corrigé** : en fin de données, la règle CL pouvait inventer une expiration qui n'avait pas encore eu lieu.

## 1. Short vol conditionnel (VRP), CL, 2007-2026
**Proxy** : on vend un variance swap à 21 jours au strike OVX − 0,5 point. Le P&L est en points de vol par
unité de vega.

| Règle | Jours actifs | P&L moyen | Médiane | t (HAC) | Holm p | Sharpe | Pire mois | 2014-2020 |
|---|---|---|---|---|---|---|---|---|
| Toujours vendre | 100 % | +0,5 | +4,2 | 0,4 | 1,00 | 0,08 | −267 | −4,7 |
| OVX > RV21 | 77 % | +0,5 | +4,3 | 0,4 | 1,00 | 0,09 | −267 | −5,6 |
| Réalisée en baisse | 47 % | +1,3 | +4,3 | 1,2 | 1,00 | 0,31 | −143 | −2,4 |
| OVX haut et en baisse | 19 % | −2,1 | +5,7 | −0,6 | 1,00 | −0,04 | −60 | −7,9 |
| **Réalisée en baisse, avec cap 2,5×** | 47 % | **+1,9** | +4,3 | **2,6** | **0,044** | **0,40** | −143 | −0,6 |

- **L'écart OVX − vol réalisée future** vaut +5,1 points en médiane et +3,2 en moyenne (t = 4,2), positif 73 % du
  temps. **Mais le P&L en variance est nul en moyenne** : la convexité et les queues (2008, 2014, 2020)
  mangent la prime. La fiche de l'agent (médiane ≫ moyenne) est confirmée.
- **Le filtre proposé par l'agent, « OVX haut et en baisse », ne marche pas** : P&L moyen négatif, détruit en
  2014-2020.
- **La seule règle qui survit à Holm** combine une vol réalisée en baisse (RV10 < RV21) et un cap de pertes. Sharpe
  0,40, positive sur les deux moitiés de l'échantillon, mais légèrement négative en 2014-2020. Le cap est optimiste :
  un variance swap cappé se traite à un strike plus bas, et des ailes achetées coûtent de la prime.
- **Verdict : à creuser.** Il faut le refaire avec un coût réel des ailes, sur straddles delta-hedgés via les
  chaînes USO, avant d'en faire une stratégie.

## 2. Course de prévision de vol, hors échantillon (2010-09 à 2026-11)
**Cible** : log de la vol réalisée CL sur les 21 prochains jours. Walk-forward avec fenêtre croissante et refit
mensuel.

| Modèle | RMSE (log) | R² OOS vs HAR | Test DM vs HAR |
|---|---|---|---|
| Random walk (RV22) | 0,373 | −0,16 | pire (p = 0,006) |
| OVX brut | 0,326 | +0,11 | p = 0,14 |
| HAR (RV5, 22, 66) | 0,346 | 0 | — |
| **OVX débiaisé** | **0,297** | **+0,26** | **t = −4,9, p < 0,001** |
| HAR + OVX | 0,295 | +0,27 | t = −4,8 |

- **L'OVX débiaisé bat le HAR de 26 % de R² hors échantillon.** Il est significatif en 2014-2020 (+0,31) et en
  2021-2026 (+0,25), positif mais non significatif en 2010-2014 (+0,13).
- **L'historique n'ajoute presque rien une fois l'OVX connu.** L'OVX brut est biaisé à la hausse (prime de
  variance) : il faut le régresser.
- **Usage desk** : sizing, VaR, et prix de référence de la vol (si la vol implicite cotée s'écarte beaucoup de
  la prévision débiaisée, la vol est chère ou bon marché).
- **Pas fait : le volume de news.** L'API GDELT a bloqué les requêtes avec un rate limit. À refaire avec le dataset
  ngrams de GDELT.
- **Verdict : à garder.** Intégrer un modèle « OVX débiaisé » dans `backtest/vol_models.py` et dans le monitor.

## 3. Rotation essence → diesel sur contrats fixes (2006-2023, 18 ans)
**Spread** : 42 × (RB − HO) en $/bbl sur un même contrat, tenu de l'entrée jusqu'à son expiration. Coût de
0,10 $/bbl.

| Variante | Moyenne | Médiane | Gagnants | Holm p | Mouvement sur le front | Part déjà pricée |
|---|---|---|---|---|---|---|
| **Automne : short sur novembre, du 1er août à l'expiration** | +3,2 | +0,7 | 10/18 | 0,53 | +11,7 | **72 %** |
| Automne : décembre | +0,5 | −0,2 | 9/18 | 1,00 | +10,5 | 94 % |
| **Printemps : long sur mai, du 1er janvier à l'expiration** | +1,0 | +3,5 | 13/18 | 1,00 | +9,5 | **88 %** |
| Printemps : juin, à partir du 1er février | +4,0 | +3,0 | 12/18 | 0,26 | +11,8 | 65 % |

- **La saisonnalité spot est réelle** : le front bouge de +10 à +12 $/bbl dans le sens attendu. **Mais la courbe
  en price 65 à 95 % dès l'entrée.** Aucune variante ne survit à Holm.
- **Le résidu n'est pas de l'alpha saisonnier, c'est une exposition aux chocs diesel.**
  - L'automne (long diesel contre essence) gagne gros en 2018, 2022 (+28) et 2023 (+14), et à peu près 0 les autres
    années.
  - Le printemps (short diesel contre essence) perd −57 en 2022.
- **Verdict : à jeter comme stratégie saisonnière.** À garder comme lecture de marché : la courbe RB-HO price
  correctement la saison, et la vraie question est le risque de choc sur le diesel.

## 1b. Short vol avec ailes payantes (`research/short_vol_wings.py`)
**Setup** : straddle ATM à 21 jours vendu à OVX − 0,5 point, delta-hedgé chaque jour (Black-76, coût de hedge de
2 pb). Variante iron fly : on achète en plus des ailes 25 delta, payées OVX + w + 0,5 point, avec w = 2, 4 ou 6.
P&L en % du prix du future.

| Structure | Règle | Moyenne/trade | Gagnants | t (HAC) | Sharpe | Pire trade |
|---|---|---|---|---|---|---|
| Straddle delta-hedgé | toujours | +0,71 % | 69 % | 5,9 | 0,97 | −22,9 % (avril 2020) |
| Straddle delta-hedgé | réalisée en baisse | +0,84 % | 72 % | 5,9 | 0,86 | −15,0 % |
| Iron fly, w = 2 | toujours | −0,38 % | 31 % | −6,4 | −0,86 | — |
| Iron fly, w = 4 / 6 | toujours | −0,72 / −1,04 % | 25 / 20 % | — | −1,6 / −2,2 | — |

- **Les ailes 25 delta tuent la stratégie, même à +2 points.** La protection coûte plus qu'elle ne rapporte. C'est
  cohérent avec la fiche 03-f2 (Bouchouev-Johnson) : ce sont les ailes qui portent la plus grosse prime, donc les
  acheter revient à payer cette prime. Le risque de queue se gère par le sizing (prévision OVX du test 2) plutôt
  qu'avec des ailes.
- **Le straddle delta-hedgé semble fort, mais le point clé est l'écart entre l'OVX et la vraie vol ATM des
  options CL.**

  | Vol vendue sous l'OVX | 0,5 pt | 1,5 pt | 2,5 pts | 3,5 pts |
  |---|---|---|---|---|
  | Moyenne par trade | +0,71 % | +0,48 % | +0,25 % | +0,02 % |
  | Sharpe | 0,97 | 0,65 | 0,34 | 0,03 |

  L'OVX suit la méthodologie VIX (variance « model-free », skew inclus), donc il est **structurellement au-dessus de
  la vol ATM**, d'environ 1 à 3 points [à vérifier]. L'edge du straddle peut tenir entièrement dans cet écart.
- **Verdict : non conclusif.** On ne peut pas trancher sans vraie vol ATM CL (CME CVOL, payant). L'archive
  quotidienne des chaînes USO, ou un accès CVOL, est indispensable pour aller plus loin.
- La comparaison avec le test 1 (variance swap à l'OVX, P&L moyen nul) est, elle, cohérente : l'OVX est un strike
  de variance, et à ce prix la prime ne paie pas en moyenne.

## 4. Pics de risque géopolitique pétrole (AI-GPR) (`research/gpr_oil.py`)
**Événements** : la moyenne 5 jours de GPR_OIL, décalée d'un jour, passe au-dessus de son 95e centile sur 1 an.
Au plus un événement tous les 21 jours. On compte 127 événements entre 1983 et 2026 : 60 « menaces » et
67 « actes ».

- **Aucun effet de prix**, ni avant ni après l'événement :
  - Menaces : rendement excédentaire après 1, 5, 10 et 21 jours entre −0,4 et 0 %, avec |t| < 0,3.
  - Actes : entre −0,8 et +0,6 %, avec |t| < 0,8.
  - Run-up sur les 5 jours précédents : environ 0.

  Holm = 1 partout. **Le « fade des menaces » n'existe pas dans ces données.**
- **Vol** : la vol réalisée monte d'environ +1 point après les événements, surtout après les actes (+1,5). Mais le
  GPR n'améliore pas la prévision de vol hors échantillon : R² OOS de −0,02 face à l'OVX seul, et de −0,03 face au
  HAR seul. L'OVX contient déjà l'information.
- Le short vol pratiqué sur les jours d'événement ne fait pas mieux que les autres jours.
- **Verdict : à jeter comme signal de trading pétrole.** L'indice reste utile pour la narration de marché, pas
  pour la prévision.

## Prochaines étapes
1. Ajouter « OVX débiaisé » dans `vol_models.py` et au monitor (test 2 → production de recherche).
2. Short vol : c'est fait (1b), et le blocage est la donnée. Il faut archiver chaque jour les chaînes USO, ou
   obtenir la CVOL CME, pour mesurer l'écart entre l'OVX et la vol ATM.
3. Volume de news via les ngrams GDELT. Le test AI-GPR est fait (4) et son résultat est nul.
4. Priorité moyenne : carry, pente de courbe et COT sur séries rollées (fiches 01-f1, f2, f7). Le socle est prêt.

## Audit des modèles de la plateforme (`research/model_audit.py`, 2026-12-31)
**Méthode** : walk-forward, chaque modèle étant ajusté comme la plateforme l'ajuste. Seuls les modèles qui
annoncent quelque chose sur le futur sont testés. Les lectures descriptives sont gardées sans test : z-scores,
fourchette saisonnière, ajustements de distribution, Monte Carlo, Kalman, courbe Schwartz.

| Modèle | Ce qu'il annonçait | Résultat hors échantillon | Décision |
|---|---|---|---|
| Projection OU à 20 jours (spreads) | où va le spread | R² −9 % contre une prévision nulle, bon signe 50 % du temps, négatif sur les 9 spreads | **retiré** |
| Label « mean-reverting » (ADF, VR) | les spreads étirés vont revenir | ceux étiquetés « mean-reverting » : −0,05 écart-type (t −0,3) ; ceux étiquetés « persistent » continuent (−0,25, t −2) | **retiré**, avec le flag associé |
| Variance ratio, Hurst | faut-il fader ou suivre | continuation d'environ +0,08 écart-type quelle que soit la valeur | **retirés** |
| Régimes de vol GMM | état de stress, utile pour la vol | R² de −1 à −3 % face à la RV20 seule, sur les 5 produits | **retiré** |
| Isolation Forest | journées anormales | R² de −1 à −9 % face à la RV20 seule | **retiré** |
| AR(1) sur log prix (Schwartz historique) | retour du prix vers un niveau | R² de −4 à −7 % face à une marche aléatoire, sur les 5 produits | **retiré**, ainsi que le modèle Monte Carlo « mean-reverting » |
| Markov switching | probabilité de régime | 33 points seulement sur CL, R² +0,33 mais non significatif (DM t −0,6) | gardé comme description, signalé « non validé » |

- **Ajouté** : prévision OVX débiaisée (Monitor, colonne « OVX → RV 21d ») et OVX comme vol implicite dans les
  backtests CL/BZ, avec un ajustement en points pour l'écart entre l'OVX et la vol ATM.
- **Piste pour les agents analystes** : sur ces spreads, un mouvement de 10 jours tend à se prolonger les 10 jours
  suivants (+0,08 écart-type, t d'environ 2,5 à 3). C'est un momentum de court terme, à tester proprement avec coûts.
