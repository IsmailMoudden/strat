# Synthèse : 4 agents de recherche (2026-12-30)

Sources : `01_courbe_futures.md` (13 fiches), `02_cracks.md` (14), `03_options_vol.md` (13), `04_sentiment.md` (13).
Statut : ce sont des fiches de recherche, pas encore des résultats energylab. Il reste 33 chiffres marqués
`[non vérifié]` dans les fichiers. Les calculs « maison » des agents (FRED, spot, in-sample) sont à refaire
dans energylab.

## Fil conducteur
Ce qui tient sur le pétrole, ce sont les **primes de risque** et la **structure** : la prime de variance
(VRP), le carry, la saisonnalité des cracks, et la vol qui dépend du régime. Les signaux directionnels rapides
(surprises EIA, Goldman roll, extrêmes COT, sentiment en polarité) sont soit absorbés en quelques minutes,
soit morts, soit non prouvés.

## Les résultats retenus, triés pour le build

| # | Hypothèse à tester | Fiches | Données | Priorité |
|---|---|---|---|---|
| 0 | **Socle** : séries CL/BZ/HO/RB rollées proprement (par contrat) + module de mesure (IC, R² hors échantillon, event study) | 01-f3, 02-f3, 04 | Yahoo par contrat, settlements EIA 1-4 | prérequis |
| 1 | **Short vol conditionnel** : vendre la VRP seulement en vol haute qui redescend, jamais quand réalisée > implicite, ailes achetées | 03-f1, f3, f4 | OVX (FRED) + CL | haute |
| 2 | **Course de prévision de vol** : OVX débiaisé vs log-HAR vs HAR + volume de news, hors échantillon | 03-f10, 04-f2, f5 | OVX, CL, GDELT | haute |
| 3 | **Rotation RBOB-HO** : l'écart de crack essence − diesel baisse d'août à novembre (17 ans sur 19). Comparer avec la pente déjà pricée par la courbe en août | 02-f1, f2 (piège 02-f3) | RB/HO par contrat | haute |
| 4 | **Juste valeur des cracks** : stocks vs crack (corrélation simultanée ~−0,5) + retour à la normale saisonnière filtré par régime | 02-f4, f5, f8 | EIA, RB/HO/CL | moyenne (avertissement : les MR de spreads n'ont pas survécu au test de Holm en décembre) |
| 5 | **Carry / pente + hedging pressure COT** en série temporelle CL/BZ/HO/RB/NG | 01-f1, f2, f7 | courbe + CFTC | moyenne (univers trop petit pour du cross-section) |
| 6 | **Filtre géopolitique AI-GPR** : faire le fade des pics « menace » sans impact sur l'offre ; régime de vol et de skew | 04-f3, f4 ; 03-f9 | CSV AI-GPR, CL, OVX | moyenne |

## Résultats négatifs (utiles : ne pas les rejouer)
- Surprise EIA : −0,29 % par écart-type, absorbée en 5 à 7 minutes, sans dérive ensuite. Inexploitable en daily.
- Goldman roll : effet mort après 2012. Extrêmes de positions Managed Money : aucune preuve publiée.
- Sentiment en polarité (FinBERT) plus mauvais que le HAR pour la vol. Tankers et satellite : aucune preuve publique.
- Pannes de raffinerie : pas d'effet moyen sur les cracks NYMEX (l'effet est dans les bases régionales, payantes).

## Données manquantes
- Options sur futures CME (payant) → archiver **dès maintenant** la chaîne USO chaque jour (skew 03-f7, f9).
- Historique GDELT timeline (volume et ton), loader GPR/AI-GPR, Kirk + spread mean-reverting dans `pricing.py`.
- Payants, hors périmètre : gasoil ICE, fret, consensus EIA, courbe CL au-delà de M4 avant 2024.

## Règles de test (leçon de décembre)
Séries rollées uniquement, jamais `CL=F` brut dans `backtest_signal`. Coûts inclus, walk-forward, résultats par
moitié d'échantillon, correction de Holm sur l'ensemble des règles testées. Un résultat in-sample n'est pas un
résultat.
