# Les modèles de la plateforme

Ce fichier explique chaque modèle affiché à l'écran : ce qu'il est, l'information qu'il donne, comment le lire et
ses limites. Les modèles retirés après l'audit walk-forward ne sont plus à l'écran ; ils sont listés dans
`docs/MODEL_AUDIT.md`.

À l'écran, chaque modèle a une phrase qui résume l'information qu'il donne :
- dans la bibliothèque de modèles (écran Monitor), une phrase fixe sous le nom de chaque carte ;
- là où le modèle tourne sur les données du jour, une phrase calculée sur ces données : sous la table de vol
  (Monitor), sous le modèle de courbe et sous chaque carte de l'écran Models, et dans le bloc d'interprétation
  d'un spread.

Ces phrases sont écrites par des règles, pas par une IA : chaque chiffre vient directement du modèle, donc ça ne
coûte rien et ça ne peut pas inventer. Pour une lecture plus large, croisée avec les news, il y a le chat et le
desk d'agents.

Aucun de ces modèles n'est un signal d'achat ou de vente à lui seul. Ils décrivent où en est le marché par
rapport à son histoire. Les seuls qui ont été testés comme règles de trading sont ceux de l'écran Edge (section 4).

---

## 1. Spreads et valeur relative (écran Monitor)

### z-score glissant et z-score saisonnier
- **Ce que c'est :** l'écart du spread à sa moyenne, en nombre d'écarts-types. Sur 1 an (3 mois pour les calendar
  spreads), et par rapport au niveau habituel à la même date les années précédentes.
- **L'info :** à quel point le niveau du jour est inhabituel.
- **Lecture :** au-delà de ±2σ, le niveau est rare. Le z saisonnier compte surtout pour l'essence et le gaz, où un
  crack « haut » en été peut être normal.
- **Limite :** l'audit a montré qu'un spread étiré ne revient pas vers sa moyenne en moyenne sur le mois suivant.
  Un z élevé dit « cherche la cause », pas « fade ».

### Fourchette saisonnière sur 5 ans
- **Ce que c'est :** le min, le max et la moyenne des 5 dernières années à la même date, avec l'année en cours et
  l'année précédente par-dessus.
- **L'info :** si cette année est dans la norme, au-dessus ou en dessous.
- **Lecture :** sortir de la bande est le signal pour chercher une raison fondamentale (arrêt de raffinerie,
  sanctions, météo).

### Half-life
- **Ce que c'est :** le temps qu'il a fallu en moyenne, sur 3 ans, pour qu'un écart du spread se réduise de moitié.
- **L'info :** à quelle vitesse ce spread a bougé autour de sa moyenne dans le passé.
- **Limite :** c'est une description du passé, pas une prévision. La projection OU qui s'appuyait dessus a été
  retirée.

### Ratio de couverture dynamique (Kalman)
- **Ce que c'est :** le ratio entre les deux jambes estimé jour après jour, comparé au ratio fixe coté (1:1,
  3:2:1).
- **L'info :** si le ratio coté couvre encore bien ; sinon, le spread porte du risque de prix outright.
- **Lecture :** un écart de plus de 10 % au ratio fixe est signalé dans l'interprétation du spread.

### Calendar spreads et spreads à même échéance
- **Ce que c'est :** des spreads construits sur des contrats nommés (WTI Dec/Dec, NG Mar/Apr et Oct/Jan, switch de
  grade RBOB, TTF hiver/printemps, Brent-WTI même échéance), pas sur des séries continues.
- **L'info :** où sont aujourd'hui les spreads de temps que les desks traitent réellement, sans bruit de roll.
- **Limite :** l'historique d'une paire de contrats mélange les mouvements de marché et la dérive naturelle d'un
  spread de temps à l'approche de l'échéance.

### Alertes (flags)
- **Ce que c'est :** des règles simples sur chaque spread : z glissant ou saisonnier élevé, percentile extrême, vol des variations
  quotidiennes très au-dessus de sa médiane, mouvement du jour hors norme, et jour de roll (pour ne pas lire un
  saut de roll comme un vrai mouvement).
- **L'info :** ce qui sort de l'ordinaire aujourd'hui, à regarder en premier.

---

## 2. Volatilité (écrans Monitor et Models)

### Prévision de vol par l'OVX débiaisé (WTI)
- **Ce que c'est :** l'OVX (vol implicite du pétrole cotée par le CBOE) corrigé par une régression faite hors
  échantillon, pour prévoir la vol réalisée du WTI sur les 21 prochains jours de bourse.
- **L'info :** la vol à attendre sur le mois, et combien de points de prime les options portent au-dessus.
- **Pourquoi on lui fait confiance :** c'est le résultat le plus solide de la recherche. Hors échantillon sur
  2010-2026, il bat le modèle HAR de 26 % de R² (Diebold-Mariano t = -4,9), sur les deux sous-périodes.
- **Usage :** sizing, VaR, et repère pour dire si la vol cotée est chère.
- **Limite :** WTI seulement, parce que c'est le seul produit avec un indice de vol implicite gratuit.

### HAR-RV
- **Ce que c'est :** une prévision de la vol réalisée sur 5 jours à partir de la vol passée sur 1 jour, 1 semaine
  et 1 mois.
- **L'info :** la vol à attendre la semaine prochaine.
- **Usage :** le repère pour les produits sans vol implicite (BZ, HO, RB, NG). Sur le WTI, l'OVX débiaisé est meilleur.

### Percentile de vol sur 3 ans
- **L'info :** si la vol actuelle est haute ou basse par rapport aux 3 dernières années. Au-dessus du 80e
  percentile, la phrase sous la table de vol conseille de réduire la taille.

### GARCH(1,1)
- **Ce que c'est :** un modèle où la vol réagit aux chocs puis revient vers un niveau de long terme.
- **L'info :** la vol actuelle face à son niveau de long terme, et le nombre de jours pour que la moitié d'un choc
  s'efface.
- **Lecture :** il donne aussi une structure par terme de la vol prévue, utile pour comparer des échéances d'options.

---

## 3. Modèles de prix (écran Models)

### Normal, Student-t et classement AIC
- **Ce que c'est :** plusieurs lois des rendements quotidiens (normale comme dans Black-76, Student-t à queues
  épaisses, Merton, GARCH), classées par AIC (plus bas, c'est mieux).
- **L'info :** quel modèle colle le mieux aux données, et à quel point une vol plate unique rate les queues.
- **Lecture :** un ΔAIC de plus de 10 veut dire que les données préfèrent nettement le meilleur modèle. La loi
  normale finit toujours dernière : c'est pour ça que les desks cotent un smile.

### Merton jump-diffusion
- **Ce que c'est :** une diffusion normale plus des sauts de prix.
- **L'info :** combien de sauts par an, de quelle taille, et quelle part du risque total ils portent.
- **Usage :** une part de sauts élevée veut dire que les options courtes en dehors de la monnaie doivent valoir plus
  qu'un smile de diffusion ne le dit (jours OPEP+, arrêts, météo pour le gaz).

### Monte Carlo et simulation historique filtrée
- **Ce que c'est :** 4 000 trajectoires simulées sous quatre modèles (normal, Merton, GARCH avec chocs historiques,
  bootstrap), à l'horizon et aux niveaux que tu choisis.
- **L'info :** la probabilité de finir au-delà d'un niveau ou de le toucher, modèle par modèle.
- **Lecture :** l'écart entre les modèles, c'est le risque de modèle. Par défaut il n'y a pas de dérive, comme pour
  un prix futures ; ce n'est pas une prévision de direction.

### Modèle de courbe (Schwartz un facteur)
- **Ce que c'est :** un modèle de prix qui revient vers un niveau de long terme, ajusté sur la courbe futures du
  jour (avec un terme saisonnier pour le gaz et les produits).
- **L'info :** le prix de long terme et la vitesse de retour que la courbe implique aujourd'hui.
- **Lecture :** long terme sous le spot, c'est du backwardation ; au-dessus, du contango. Une erreur d'ajustement
  au-dessus de 3 % veut dire que la courbe a des cassures que le modèle ne capte pas.
- **Limite :** c'est une description de la forme de la courbe (prix risque-neutre), pas une prévision du spot.

---

## 4. Sources de rendement testées (écran Edge)

Ce sont les seuls modèles testés comme règles de trading, sur séries rollées proprement, avec coûts, sur deux
moitiés d'échantillon et avec correction pour tests multiples. L'écran donne le Sharpe net, sa significativité et
la position actuelle.

### Momentum (trend 12-1 mois et 3 mois)
- **L'info :** si le prix est en tendance haussière ou baissière, et si suivre la tendance a payé sur ce produit.

### Carry / roll yield
- **L'info :** ce que la courbe paie (ou coûte) pour porter le contrat front, et si ça a payé d'être long en
  backwardation.
- **Note :** sur le CL depuis 1990, le carry ressort « weak » ou juste significatif selon le nombre de tests faits
  dans le même run.

### Saisonnalité des rendements
- **L'info :** quels mois montent ou baissent en moyenne, en n'utilisant que les années précédentes.

### Règle de retour à la moyenne sur spreads, et trend sur spreads
- **L'info :** si fader les niveaux étirés de ce spread a vraiment payé dans le passé, ou si suivre sa tendance
  à 3 mois a mieux marché.
- **Usage :** donne un historique à chaque z-score du Monitor, pour ne pas fader un spread qui n'est jamais revenu.

---

## 5. Pas encore construits (bibliothèque, badge ROADMAP)

Théorie du stockage (stocks contre courbe), courbe à deux facteurs, bande d'arbitrage GNL TTF-HH, modèle météo
pour le gaz, z-score du positionnement CFTC, et la vente de vol comme trade (bloquée tant qu'on n'a pas de
vraies données d'options CL). Les news sont dans le code et lues par le chat et les agents, mais pas encore
transformées en série chiffrée.
