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

## Prochaines étapes
1. Ajouter « OVX débiaisé » dans `vol_models.py` et au monitor (test 2 → production de recherche).
2. Short vol : modéliser le coût réel des ailes et archiver chaque jour les chaînes USO pour pouvoir tester sur de
   vraies options.
3. Volume de news via les ngrams GDELT, puis AI-GPR comme filtre de régime (fiches 04-f3, f4).
4. Priorité moyenne : carry, pente de courbe et COT sur séries rollées (fiches 01-f1, f2, f7). Le socle est prêt.
