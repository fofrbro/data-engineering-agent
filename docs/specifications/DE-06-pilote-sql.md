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
