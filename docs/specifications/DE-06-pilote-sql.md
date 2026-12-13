# DE-06 — Pilote d’ingestion SQL incrémentale

## Objectif et périmètre

Lire un journal de ventes synthétiques par lots SQL, vérifier les montants
retenus et reprendre après fermeture du processus. Le pilote crée sa propre
base SQLite privée sous Linux. Il utilise trois tables dédiées pour la source,
la cible et les reçus de chargement. Les commandes manipulent un seul scénario
synthétique. Elles n’acceptent aucune base externe, donnée personnelle ou
connexion réseau.

## Contrat et critères d’acceptation

- La source ajoute des événements immuables avec une séquence entière unique
  et croissante à l’arrivée. Les trous sont permis. La date de vente peut
  être antérieure à celle des ventes déjà chargées.
- Le premier lot d’une fenêtre fixe la séquence maximale visible. Chaque lecture
  sélectionne un lot ordonné de 1 à 1 000 lignes entre le dernier curseur
  exclu et cette borne incluse. Une nouvelle arrivée au-delà de la borne est
  traitée dans la fenêtre suivante.
- La cible conserve toutes les lignes. Le total publié dans le reçu ne retient
  que les ventes `PAID`. Une annulation reste comptée dans les lignes lues.
  Les montants entiers sont exprimés en centimes et bornés à un milliard de
  centimes par ligne. Le lot est relu et comparé à la source ligne à ligne,
  ainsi que par nombre de lignes et somme des ventes payées.
- Les écritures et le reçu qui porte le curseur sont validés dans la même
  transaction. Un écart ou une interruption avant le commit annule le lot.
  Après le commit, une relance reprend au-delà du dernier lot validé. Une
  source épuisée ne crée aucun reçu. Le verrou SQLite privé sérialise les
  accès au pilote.

## Exécution sous Linux Mint

Depuis la racine du dépôt, avec Python et SQLite 3.37 ou plus récent.

```bash
de06_state_dir=$(mktemp -d)
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_state_dir" prepare
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_state_dir" load
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_state_dir" append
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_state_dir" load
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_state_dir" load
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_state_dir" load
```

| Chargement | Curseur | Borne | Lignes | Ventes payées en centimes |
| --- | --- | ---: | ---: | ---: |
| Premier lot | 0 → 3 | 6 | 2 | 1 000 |
| Reprise de la même fenêtre | 3 → 6 | 6 | 2 | 7 000 |
| Fenêtre de la vente tardive | 6 → 9 | 9 | 1 | 5 000 |
| Relance à jour | 9 → 9 | 9 | 0 | 0 |

Le scénario charge cinq lignes, dont une vente annulée. Le total des ventes
payées atteint 13 000 centimes. La vente ajoutée est datée du 1er janvier,
alors que le premier lot contient déjà des ventes du 3 janvier.

**Exercice DP-700.** Un pipeline reprend à partir du maximum de `sale_date`
qu’il a chargé. Quelle vente de ce scénario va-t-il manquer ? Expliquer
comment la séquence d’arrivée la détecte et à quel moment le pipeline doit
enregistrer son nouveau curseur.

## Limites et retour arrière

Le scénario est à ajout seul. Les modifications et suppressions rétroactives
d’une vraie source nécessiteront un journal des changements ou une stratégie
de réconciliation. SQLite permet ici de contrôler la cible et d’enregistrer le
curseur dans la même transaction. Une cible distante demandera une garantie de
reprise adaptée à son mode de publication. Les volumes, l’API et
l’anonymisation sur un autre schéma restent à vérifier.

Pour recommencer, lancer le pilote avec un nouveau répertoire privé. Aucune
donnée de l’ancien essai ne sera écrasée.

## Extension API simulée

Le simulateur expose la même source synthétique sous forme de réponses JSON.
Le chargeur lit une borne puis demande une page par séquence, avec un plafond
de lignes. Il contrôle l’ordre, les identifiants, les types, les montants et
la cohérence des compteurs annoncés. Il compare ensuite les lignes persistées
et les agrégats au contenu accepté. Le JSON et le nombre de requêtes par
invocation sont bornés.

Une réponse `503` arrête l’invocation. Une relance à partir du reçu durable
redemande la même plage avec la même taille de lot. Les arrivées au-delà de
la borne d’une fenêtre entamée attendent la fenêtre suivante. Avant le premier
reçu d’une fenêtre, la borne est recalculée à la relance. La simulation suppose
que l’API retourne un préfixe complet et immuable dans l’intervalle demandé.
Une omission cohérente dans la réponse suppose une réconciliation indépendante
pour pouvoir être détectée. Aucun serveur ni accès réseau n’est nécessaire.

Depuis la racine du dépôt, utiliser un nouveau répertoire pour rejouer l’essai.

```bash
de06_api_state=$(mktemp -d)
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_api_state" prepare
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_api_state" load --api
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_api_state" load --api --simulate-503
```

La troisième commande s’arrête avec `HTTP 503` et un code de sortie `1`.
Le curseur validé reste à `3`.

```bash
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_api_state" append
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_api_state" load --api
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_api_state" load --api
python3 -m scripts.run_sql_ingestion_pilot --state-dir "$de06_api_state" load --api
```

La reprise charge les deux lignes de la fenêtre bornée à `6`. La fenêtre
suivante charge la vente de séquence `9`. La dernière relance charge zéro ligne.

**Exercice DP-700.** Un pipeline reçoit `503` après avoir validé le premier lot.
Expliquer quels paramètres il faut conserver pour redemander la page et quand
il est possible de libérer la borne haute de la fenêtre.

## Essai de volume et minimisation

Une source SQLite synthétique distincte contient des références client, des
noms, des courriels fictifs et une note libre. La projection SQL expose une
liste fixe de quatre champs (`seq`, `sale_date`, `status`, `amount_cents`).
L’API simulée sérialise la même projection. Les deux cibles SQLite sont
indépendantes. Le scénario vérifie le schéma et les lignes cibles, le nombre
de lignes par lot, la relance sans nouveau lot, ainsi que le total des ventes
payées calculé séparément pour chaque lot à partir de la règle de génération.

Le trafic API local est mesuré par nombre de requêtes et taille maximale
du JSON. Des valeurs sentinelles ajoutées aux champs fictifs servent à
vérifier leur absence des réponses simulées. Les bases temporaires sont
créées pour une invocation et retirées à sa fin.

L’essai démontre la suppression des identifiants directs sur ce schéma.
Sur des données réelles, les dates, montants et séquences peuvent se recouper
avec d’autres informations. Une évaluation de ce risque est nécessaire pour
établir l’anonymat. Les résultats caractérisent le pilote local avec une
source fixe. Ils ne mesurent pas les performances sur un service distant.

Depuis la racine du dépôt sous Linux Mint, lancer le scénario de 100 003 lignes
avec `python3 -m scripts.check_ingestion_volume`. L’option `--rows 2003`
permet de vérifier rapidement deux pages pleines et une page partielle.

Le scénario complet a chargé **100 003 lignes en 101 lots par cible**. Chaque
cible a réconcilié **4 008 300 306 centimes** de ventes payées. L’API simulée
a reçu 103 requêtes, dont deux lectures de borne, et sa plus grande réponse
occupait 40 154 octets.

**Exercice DP-700.** Un lot contient 1 000 lignes dont 200 annulations.
Expliquer pourquoi le reçu compte 1 000 lignes alors que le total des ventes
payées porte sur 800 lignes. Décrire le rôle de la projection SQL dans la
protection des identifiants en amont d’un pipeline.
