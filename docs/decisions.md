# Décisions d'architecture

## Migration progressive

Le paquet `src/nkap` accueille les nouveaux composants. Les lanceurs MT5, l'interface et les scripts historiques restent disponibles pendant la migration. La recherche n'a aucune route vers un compte de courtage.

Le dossier `config/` contient l'univers, le champion initial et les limites. L'ancien `config.py` continue d'alimenter les lanceurs historiques pendant leur migration. `CODEX.md` porte les consignes et `CLAUDE.md` y renvoie.

## Admission réelle

La recherche n'a pas reçu de série HFM avec coûts historiques ni de preuve d'une semaine en
démo. La variante multi-agents ne peut donc pas être admise en réel. La couverture de code
et les résultats sur données synthétiques vérifient le comportement du moteur, et ne mesurent
pas sa rentabilité.

Le registre Claude fonctionne avec un transport injecté. L'accès aux tarifs officiels a été
refusé depuis le cloud. Le transport Anthropic réel, le cache et le traitement Batch restent
à valider avant de comptabiliser des appels de production dans le nouveau budget.

## 30 novembre 2026 : ratio 1:3, univers élargi, risque 1,5 % et MetaApi

Le propriétaire du compte a demandé par écrit un ratio risque/gain de 1:3, davantage de
marchés (matières premières et cryptomonnaies), un volume plus élevé et un fonctionnement
sans terminal MetaTrader 5 local.

- Le TP par défaut passe de 1R à 3R. Aucune validation hors échantillon n'a été faite avec
  ce réglage : le taux de réussite attendu baisse et la sortie Turtles sur canal de 10 jours
  peut intervenir avant la cible.
- Le risque par trade passe de 1 % à 1,5 %, soit le plafond absolu existant. Le robot
  historique contrôle désormais le risque ouvert total de 4 %, qui n'était pas vérifié.
- L'univers HFM par défaut compte 17 marchés. Sur un compte Cent, un marché n'est traité
  que si le symbole suffixé `c` existe, et la taille minimale de 0,01 lot peut dépasser le
  budget de 1,5 % sur l'or, le pétrole ou les cryptomonnaies avec un petit capital.
- `metaapi_mt5.py` reproduit les fonctions MT5 utilisées par Nkap au-dessus du SDK
  `metaapi-cloud-sdk` 29.1. Il est testé avec une passerelle et un SDK simulés ; aucun appel
  n'a été fait vers un vrai compte MetaApi depuis le cloud, dont le site était inaccessible.
  L'application du magic par ordre, les limites de débit et le format exact des dates
  restent à confirmer en démo avant le réel.

## 30 novembre 2026 : bougies H4, objectif réglable et compagnon du tableau

- Le robot historique analyse désormais des bougies H4 par défaut (`NKAP_PERIODE`), pour des
  trades plus courts qu'en D1. Les paramètres Turtles, ATR et EBSW restent ceux du D1, exprimés
  en nombre de bougies ; ce réglage n'a pas été validé hors échantillon.
- La lecture des bougies est retentée trois fois pendant le téléchargement initial de
  l'historique par MT5. Le tableau affiche alors « Historique en chargement ».
- L'objectif de solde vaut 60 $ par défaut, sans échéance obligatoire, et se modifie depuis
  le tableau local (même protection que le choix du mode : page locale, origine, jeton).
- Le tableau affiche les montants en dollars et un compagnon animé qui résume gain, perte,
  objectif et blocages. Le compte Cent est conservé : avec 20 $, un compte standard rendrait
  la plupart des signaux trop risqués au lot minimal.

## 1er décembre 2026 : stop et risque réglables pour un petit compte standard

Sur un compte Premium de 19,60 USD, le lot minimal risquait 3,40 à 4,81 USD en H4 avec un stop
à 2 ATR, soit 17 à 25 % du capital. Le propriétaire a choisi des stops plus serrés en H1.
`NKAP_STOP_ATR` règle la distance du stop (0,5 à 4 ATR) et `NKAP_RISQUE_PCT` /
`NKAP_RISQUE_TOTAL_PCT` les limites du lanceur historique, plafonnées à 10 % et 20 %. Les
valeurs par défaut restent 2 ATR, 1,5 % et 4 %. Un stop plus court rapproche la sortie du bruit
et du spread ; ce réglage n'a pas été validé hors échantillon.

## 1er décembre 2026 : annonces économiques et actualités

- Le module Python de MT5 n'expose ni les nouvelles ni le calendrier. L'expert
  `CalendrierNkap.mq5`, sans fonction de trading, exporte le calendrier en UTC dans le dossier
  commun de MT5. Le robot reporte toute nouvelle entrée à moins de `NKAP_ANNONCES_MINUTES` d'une
  annonce à fort impact sur une devise du symbole. Sans fichier, aucun filtre ne s'applique et le
  tableau le signale. L'expert n'a pas été compilé depuis le cloud.
- `actus_claude.py` fait lire à Claude les titres du flux FXStreet, au plus une fois par créneau
  de quatre heures. L'avis est affiché sans effet sur les ordres : son apport n'est pas mesuré.

## 3 décembre 2026 : une exposition par devise et protection de la journée

Le 2 décembre, trois positions ouvertes ensemble (vente EURUSD, vente GBPUSD, achat USDCHF)
pariaient toutes sur la hausse du dollar ; leurs stops ont été touchés ensemble (−7,50 USD)
et la journée a rendu environ 13 USD de gains. Le robot historique applique désormais :

- une position par devise et par sens (`NKAP_EXPOSITION_MAX`, 1 par défaut), comme
  `exposition_max` de la nouvelle architecture ;
- un verrou de la journée après une perte de 3 % du capital de début de journée, ou quand
  le résultat du jour (réalisé et latent) est revenu à la moitié de son meilleur niveau, dès
  que celui-ci atteint 2 %. Un résultat du jour indisponible suspend aussi les entrées.

Huit trades ne suffisent pas à juger la stratégie ; ces règles limitent la concentration du
risque sans modifier les signaux.

## 3 décembre 2026 : interface BlazyBot

Le tableau local est réécrit sous le nom BlazyBot (nom affiché seulement ; le paquet, les
variables `NKAP_*` et les fichiers gardent leur nom). Il reste un fichier HTML autonome, sans
dépendance externe. L'état publié ajoute l'historique des trades fermés sur 30 jours
(`rapport.trades_clotures`), le prix courant et le module de chaque position. Le copy trading
se limite au partage de signaux et de statistiques, et renvoie vers le programme Copy Trading
de HFM pour la copie effective : le robot ne touche à aucun autre compte que celui configuré.

## 4 décembre 2026 : cinq trades avant la protection des gains, gain plafonné à 5 USD

La journée du 4 décembre a été arrêtée après un seul trade (+2,38 puis 0). À la demande du
propriétaire : la protection des gains rendus n'agit qu'après `NKAP_TRADES_MIN_JOUR` (5)
trades fermés dans la journée, la limite de perte du jour restant active dès le premier ; le
gain visé est plafonné à `NKAP_GAIN_MAX_USD` (5 USD) en rapprochant l'objectif, ce qui réduit
le ratio risque/gain quand la position est grande. Le robot n'entre toujours que sur signal :
il ne force pas cinq trades par jour.

## 4 décembre 2026 : M15 et M30, cassure sur 10 bougies, période modifiable à chaud

Le propriétaire trouve le robot trop peu actif en H1 (deux entrées dans la matinée). À sa
demande : périodes M15 et M30 ajoutées (M30 par défaut), cassure sur 10 bougies au lieu de 20
(sortie sur 5), période modifiable depuis le tableau sans redémarrer, et bascule programmée
chaque jour à 17 h 30 vers M15, la période restant ensuite celle-ci jusqu'à un choix manuel.
Ces réglages multiplient les signaux et le poids du spread ; ils n'ont pas été validés hors
échantillon. L'écart minimal du courtier reste garanti par `placer_stop`.
