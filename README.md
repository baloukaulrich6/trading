# Robot de trading Turtles + Ehlers avec revue Claude

Robot Python pour MetaTrader 5 (Exness et HFM), sur graphique journalier.

- **Module Turtles** : suit les tendances (cassure du plus haut ou plus bas de 20 jours).
- **Module contrarien** : achète la panique quand le marché tourne en cycles (RSI sur 2 jours).
- **Détecteur de régime** : l'Even Better Sinewave de John Ehlers choisit le module actif.
- **Risque** : 1,5 % du capital par trade, 4 % au plus pour toutes les positions ouvertes, 4 positions au maximum, arrêt si le capital perd 20 %.
- **Claude** : revue consultative des opérations passées. L'exécution ne dépend pas de l'API.

## Installation (PC Windows)

1. Installe Python 3.11 depuis python.org et coche « Add Python to PATH ».
2. Installe MetaTrader 5 deux fois, dans `C:\MT5_Exness` et `C:\MT5_HFM`.
3. Dans le dossier du robot : `pip install -r requirements.txt`
4. Copie `.env.example` en `.env`, puis remplis les mots de passe et la clé API.
5. Utilise d'abord un **compte démo**.

Si la connexion échoue avec `-10005 (IPC timeout)` et réussit avec un délai plus long, ajoute `MT5_TIMEOUT_MS=1200000` à ton `.env` pour autoriser jusqu'à 20 minutes. Sans ce réglage, le délai est d'une minute.

## Commandes, dans l'ordre

Sur Windows, laisse MetaTrader 5 ouvert et double-clique sur `Ouvrir_Trading.vbs` pour afficher le tableau sans console. L'interface lit les bougies D1 clôturées à l'ouverture, puis chaque minute. Tu peux saisir jusqu'à six capitaux fictifs séparés par des espaces et cliquer sur **Actualiser**. **Tester MT5 et Claude** lance le diagnostic à la demande, avec la clé API de ton `.env`. L'interface fonctionne en lecture seule.

| Commande | Ce qu'elle fait |
| --- | --- |
| `python tests_robot.py` | Teste toute la logique sans MetaTrader (prix inventés) |
| `python verifier_connexion.py` | Vérifie la connexion, les symboles et la taille possible des positions |
| `python tester_api.py` | Vérifie la lecture d'une bougie MT5 et la réponse du modèle Claude sur un exemple fictif à volume nul |
| `python backtest.py` | Teste les stratégies sur l'historique réel du courtier |
| `python tableau_analyse.py --capital 25 50 100 200` | Génère le tableau HTML des signaux D1 et des tailles de position pour quatre capitaux fictifs |
| `python robot.py` | Lance le robot : une fois par jour, vers 7 h (heure de Douala) |

Ouvre `tableau_analyse.html` dans ton navigateur après l'exécution. Le compte peut rester vide. Les capitaux sont exprimés en USD, même sur un compte Cent en USC. Chaque nouvelle exécution actualise le rapport à partir des dernières bougies journalières clôturées. Aucun ordre n'est envoyé.

### Exécution automatique sur Windows

Depuis PowerShell, lance `powershell -NoProfile -ExecutionPolicy Bypass -File .\Installer_Automatique.ps1`. La tâche démarre immédiatement et à chaque ouverture de ta session Windows. Laisse le PC éveillé et le lecteur du projet accessible dans ta session. La tâche relit MT5 environ toutes les 15 secondes. Le robot utilise la dernière clôture D1 confirmée par HFM et ne tente qu'une entrée par symbole et par clôture. Il réévalue les signaux si le solde change, et bloque les nouvelles entrées sans fonds ou sans signal admissible.

La tâche lit le fichier `.env`. Pour le réel, active `HFM_ACTIF=oui`, `EXNESS_ACTIF=non`, `MODE=ORDRES` et `COMPTE_REEL_CONFIRME=oui`, puis redémarre la tâche après un changement. Avec `NKAP_CHOIX_MODE=oui`, ces réglages sélectionnent Réel dès le démarrage. Le mode par défaut sans confirmation reste Observation. Désactive `NKAP_FANTOME` pour l’exécution. Sans `HFM_MARCHES`, le robot surveille onze paires de devises, l’or, l’argent, les pétroles WTI et Brent, le bitcoin, l’ether et le bitcoin cash. Les noms HFM préfixés par `#` (`#BTCUSD`) sont reconnus. Si tu personnalises cette liste, inclus les symboles de base voulus, par exemple `XAUUSD,XAGUSD,USOIL,BTCUSD`. Le terminal doit proposer les symboles correspondants pour le compte actif. Quand la tâche tourne, utilise l'interface pour l'observer et évite de lancer `robot.py` en parallèle.

Le tableau de trading **BlazyBot** est accessible à `http://127.0.0.1:8765` depuis le navigateur de la machine où tourne la tâche. Il affiche les cotations bid/ask, les bougies D1, les positions, le journal filtrable et les résultats du jour et de la semaine des opérations identifiées comme celles du robot par MT5. `Ouvrir_Trading.vbs` conserve le tableau Windows. Les nouvelles entrées automatiques sont possibles du lundi au vendredi, de 09 h à minuit par défaut, heure de Douala. Ajuste `HEURE_EXECUTION` et `HEURE_LIMITE` dans `.env` si nécessaire. Utilise `00:00` comme heure de fin pour minuit. Les règles de clôture continuent d'être évaluées hors de cette fenêtre.

Les rapports locaux sont conservés dans `rapports_automatiques`. Pour les recevoir sur Telegram, crée un bot avec @BotFather, mets son jeton dans `TELEGRAM_TOKEN` dans `.env`, envoie un message au bot et lance `python notifications.py` pour retrouver ton `TELEGRAM_CHAT_ID`. Relance la tâche après configuration. Les alertes couvrent les exécutions MT5 identifiées, avec un bilan le soir en semaine et le samedi à partir de 10 h, heure de Douala. Le rapport est calculé dans la devise du compte.

Relance l'installateur avec `-Statut` pour lire le dernier rapport et l'état de la tâche, avec `-Pause` pour désactiver et arrêter la tâche, ou avec `-Desinstaller` pour la retirer. Le lancement de l'installateur sans argument la réactive. Les positions déjà ouvertes restent chez HFM et demeurent visibles dans MT5.

### Trader sans MetaTrader 5 local (MetaApi)

HFM WebTrader n'offre pas d'API publique. Pour faire tourner Nkap sur une machine sans terminal MT5 (Linux, Mac ou Windows), le robot peut passer par MetaApi, un service cloud tiers et payant qui maintient la connexion au compte HFM MT5 sur ses serveurs. La stratégie, les tailles, les stops, les confirmations du compte réel et les limites de risque restent identiques.

1. Crée un compte sur metaapi.cloud, ajoute ton compte HFM MT5 (login, mot de passe principal, serveur, par exemple `HFMarketsSV-Live Server 2`) et déploie-le.
2. Dans les réglages du compte MetaApi, mets le **magic** à `20261121`. Sans cela, Nkap ne reconnaît pas ses positions : elles échappent aux limites de positions, au risque total et aux sorties de stratégie. Le journal `robot.log` signale tout écart.
3. Copie le jeton API et l'identifiant du compte MetaApi dans `METAAPI_JETON` et `METAAPI_COMPTE_ID` dans `.env`, avec `HFM_ACTIF=oui`, `EXNESS_ACTIF=non`, `HFM_LOGIN` et `HFM_SERVEUR` identiques au compte MetaApi.
4. Installe `python -m pip install -e ".[metaapi]"`, puis lance `python nkap_cloud.py --une-fois` en `MODE=TEST` pour vérifier la connexion.
5. Lance `python nkap_cloud.py` pour la surveillance continue. Le tableau reste à `http://127.0.0.1:8765` sur la machine qui exécute le robot.

La machine doit rester allumée et connectée. Le suivi graphique `SuiviRobot` dans MT5 n'est pas alimenté dans ce mode. MetaApi ne propose pas d'équivalent à `order_check` : Nkap vérifie localement le stop, le volume et la marge avant l'envoi. Un délai ou une coupure pendant l'envoi est traité comme un échec sans nouvel essai ; au passage suivant, une position déjà ouverte sur le symbole bloque tout doublon.

### Déplacer le robot vers OVHcloud

Choisis une offre x64 permettant d'installer **Windows** et d'accéder en Bureau à distance. Vérifie auprès d'OVHcloud que l'offre choisie inclut ou permet une licence Windows compatible. Installe le terminal HFM MT5, Git, Python 3.11 et les dépendances sur le VPS. Clone dans un dossier local, par exemple `C:\Trading`, recrée `.venv`, configure ton `.env` localement et mets à jour `HFM_CHEMIN` avec le chemin du terminal sur le VPS.

Avant de basculer le même compte, mets l'ancienne tâche en pause. Copie `automatique.sqlite3`, `etat.json` s'il existe et tes rapports locaux pendant l'arrêt pour conserver les passages déjà effectués, les alertes déjà envoyées et l'état de risque. Exécute d'abord `tester_api.py` puis la tâche en `MODE=TEST`. Déconnecte la fenêtre RDP sans fermer la session Windows, reconnecte-toi un peu plus tard et vérifie avec `Installer_Automatique.ps1 -Statut` que le rapport a avancé. Après un redémarrage du VPS, ouvre la session Windows pour relancer la tâche. Deux ou trois jours permettent de vérifier la continuité du service, les reconnexions et les alertes, même si aucun signal ne débouche sur un ordre.

### Interface BlazyBot

Le tableau compte six vues, accessibles par le menu (ou les onglets en bas sur téléphone) :

- **Cockpit** : le robot BlazyBot réagit en direct (gain, perte, objectif atteint, MT5 muet) et donne ses conseils ; capital animé avec sa courbe du jour, trades en cours avec la position du prix entre le stop et l'objectif, anneau de l'objectif, graphique avec les niveaux d'entrée, de stop et d'objectif, liste de suivi avec mini-courbes.
- **Trades** : statistiques des 30 derniers jours (réussite, facteur de profit, gains et pertes moyens, série en cours), courbe du résultat cumulé, historique filtrable et journal des décisions.
- **Marchés** : grand graphique et tuiles de tous les marchés suivis.
- **Copy trading** : profil public de la stratégie, carte de performance à télécharger, résumé à copier, export CSV, fil des signaux à partager (WhatsApp, Telegram…) et marche à suivre pour proposer la copie via le programme Copy Trading de HFM. BlazyBot n'exécute jamais d'ordre sur le compte d'une autre personne.
- **Actualités** : annonces à fort impact, avis de Claude, revue des résultats.
- **Réglages** : objectif de capital, sons, notifications du navigateur, thème clair, paramètres du robot.

Les nouvelles entrées, sorties et blocages déclenchent une notification à l'écran et, si activés, un son et une notification du navigateur. Le nom affiché se change avec `NOM_MASCOTTE` dans `.env`.

### Protections contre les pertes en série

Le robot n'ouvre qu'une position par devise et par sens (`NKAP_EXPOSITION_MAX=1`). Vendre EURUSD revient à parier sur « euro en baisse » et « dollar en hausse » : tant que cette position est ouverte, une vente de GBPUSD ou un achat de USDCHF, qui répètent « dollar en hausse », sont refusés et notés « Refusé : même pari » dans le journal.

La journée est aussi protégée, en heure de Douala. Après une perte de 3 % du capital de début de journée (`NKAP_PERTE_JOUR_PCT`), ou quand la journée a rendu la moitié de son meilleur gain (`NKAP_GAINS_RENDUS_PCT`, dès que ce gain atteint 2 % : `NKAP_GAIN_PROTEGE_PCT`), plus aucune nouvelle entrée n'est ouverte jusqu'au lendemain. La protection des gains rendus n'agit qu'après 5 trades fermés dans la journée (`NKAP_TRADES_MIN_JOUR`) ; la limite de perte agit dès le premier. Chaque objectif est aussi plafonné à 5 $ de gain (`NKAP_GAIN_MAX_USD`) : au-delà, le TP est rapproché du prix d'entrée. Les stops, objectifs et sorties des positions ouvertes continuent de s'appliquer. Le compagnon du tableau affiche le motif.

### Éviter les annonces économiques et lire l'actualité

Le module Python de MT5 n'accède ni à l'onglet Nouvelles ni au calendrier. Copie `CalendrierNkap.mq5` dans `MQL5\Experts` (Fichier → Ouvrir le dossier des données), compile-le avec **F7** dans MetaEditor, puis glisse **CalendrierNkap** sur n'importe quel graphique. Cet expert n'envoie aucun ordre : il exporte toutes les 5 minutes les annonces de la semaine dans le dossier commun de MT5. Le robot n'ouvre alors pas de nouvelle position `NKAP_ANNONCES_MINUTES` minutes (30 par défaut) avant et après une annonce à fort impact sur une devise du symbole. Les positions ouvertes gardent leur stop et leur objectif. Le tableau liste les annonces des 24 prochaines heures.

Avec `CLAUDE_ACTIF=oui` et `ANTHROPIC_API_KEY` dans `.env`, Claude lit toutes les 4 heures les titres du flux FXStreet et affiche dans le tableau un biais par marché et les points de prudence. Cet avis est consultatif : il n'envoie, ne bloque et ne modifie aucun ordre. Chaque lecture coûte quelques centimes d'API.

### Afficher les décisions dans MetaTrader 5

Dans MT5, ouvre **Fichier → Ouvrir le dossier des données**, copie `SuiviRobot.mq5` dans `MQL5\Indicators`, puis ouvre ce fichier dans MetaEditor et compile-le avec **F7**. Depuis **Navigateur → Indicateurs** dans MT5, ajoute **SuiviRobot** au graphique du symbole. Lance `robot.py` pour publier le dernier état. Le graphique affiche les décisions et les résultats d'envoi, et l'onglet **Trade** affiche les positions exécutées par MT5.

Sur un compte HFM en USC, ouvre les graphiques des symboles Cent, par exemple `XAUUSDc` pour l'or. L'indicateur affiche les tickets ouverts du robot, leur résultat latent et le résultat net des transactions marquées par le robot sur ce symbole depuis 30 jours. L'onglet **Historique** de MT5 reste la référence pour le détail complet du compte.

Le robot effectue un passage par lancement sur les dernières bougies D1 clôturées. En `MODE=ORDRES`, vérifie dans **Outils → Options → Expert Advisors** que le trading algorithmique est autorisé, y compris via l'API Python. Le passage sur un compte non-démo exige également `COMPTE_REEL_CONFIRME=oui`. Le solde, le volume minimal, la marge et les règles du courtier peuvent empêcher l'exécution d'un ordre.

Sur un petit compte standard en USD, le lot minimal de 0,01 peut risquer bien plus que 1,5 % du capital. `python verifier_connexion.py` affiche ce pourcentage pour chaque marché. Pour réduire la distance du stop, passe par exemple en `NKAP_PERIODE=H1` avec `NKAP_STOP_ATR=1`. `NKAP_RISQUE_PCT` (10 % au plus) et `NKAP_RISQUE_TOTAL_PCT` (20 % au plus) relèvent alors les limites : un risque de 5 % par trade fait perdre environ un quart du capital en cinq pertes de suite.

Le robot analyse par défaut des bougies **M30** clôturées (`NKAP_PERIODE` : `M15`, `M30`, `H1`, `H4` ou `D1`) et entre sur la cassure des **10** dernières bougies (`NKAP_CASSURE_BOUGIES`). La période se change à tout moment depuis le tableau, sans redémarrer. Chaque jour à 17 h 30 (heure de Douala), une bascule programmée passe en M15 (`NKAP_BASCULE=17:30=M15`, ou `non`) ; la période reste ensuite celle-ci jusqu'à ce que tu la changes. Le choix est conservé dans `automatique.sqlite3` et prime sur `.env`. Le tableau affiche tous les montants en dollars, même sur un compte Cent (100 USC = 1 $). Un compagnon robot y indique si les positions sont en gain ou en perte et donne les prochaines actions utiles. L'objectif de capital (60 $ par défaut) se règle depuis le tableau : les nouvelles entrées s'arrêtent quand il est atteint, et il suffit de le relever pour continuer. Les gains sont réinvestis d'eux-mêmes, car la taille des positions suit le capital.

Chaque nouvelle position est envoyée avec un stop et un take profit côté MT5. Par défaut, le TP est à 3R, soit trois fois la distance du stop (ratio risque/gain 1:3). Le réglage `NKAP_TP_MULTIPLE_R` dans `.env` fixe ce multiple. En mode ordres, Nkap équipe aussi ses propres positions ouvertes sans TP quand leur stop permet de calculer la cible. Si la cotation de sortie a déjà franchi la cible au moment du relevé, il demande la clôture au marché. Les signaux d'entrée et les sorties de stratégie restent basés sur D1.

Le passage réel suit les signaux, les contrôles de risque et les règles MT5. La revue Claude démarre en arrière-plan au premier relevé disponible de la journée si `CLAUDE_ACTIF=oui` et si une clé API est présente. Elle analyse le journal et les exécutions passées et affiche des propositions à tester. La revue ne modifie pas le code, les positions ni les paramètres d'exécution.

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `config.py` | Tous les réglages |
| `indicateurs.py` | ATR, canaux de Donchian, RSI, Even Better Sinewave |
| `strategie.py` | Règles d'entrée et de sortie |
| `risque.py` | Taille des positions et arrêt d'urgence |
| `courtier.py` | Connexion MT5, données et ordres |
| `revue_claude.py` | Revue quotidienne indépendante de l’envoi d’ordres |
| `veto_claude.py` | Diagnostics historiques de l’API Claude |
| `robot.py` | Programme principal |
| `nkap_cloud.py` | Lancement sans MT5 local, via MetaApi |
| `metaapi_mt5.py` | Accès MetaApi au format du module MetaTrader5 |
| `backtest.py` | Test sur l'historique |
| `verifier_connexion.py` | Diagnostic avant de lancer le robot |
| `tests_robot.py` | Tests automatiques |
| `PROMPT_INTEGRATION.md` | Prompt complet pour continuer le développement avec Claude |

## Sécurité

- `MODE=TEST` par défaut : aucun ordre n'est envoyé.
- Sur un serveur réel (nom contenant « Real » ou « Live »), aucun ordre ne part sans `COMPTE_REEL_CONFIRME=oui`.
- Ne partage jamais le fichier `.env`.
- Résultats passés ≠ résultats futurs. La majorité des comptes CFD de particuliers perdent de l'argent.

## Recherche Nkap multi-agents

Installe le paquet avec `python -m pip install -e ".[dev]"`, puis consulte
[la procédure d'export et de validation](docs/exploitation.md). Le rapport de recherche
ne modifie pas les paramètres des lanceurs MT5 existants. L'avancement et les écarts
sont consignés dans [les décisions](docs/decisions.md).
