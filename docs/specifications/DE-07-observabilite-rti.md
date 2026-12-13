# DE-07 — Observabilité en temps réel

## Objectif

Rejouer les ventes synthétiques de DE-06 en flux et vérifier, sur une courte
séquence, que les doublons, les conflits et le retard ne faussent ni le total
payé ni la condition d’alerte. Le premier lot est une simulation locale. Les
tableaux de bord Power BI restent à étudier après la validation du scénario.

## Contrat et règles

L’enveloppe contient `event_id`, `seq`, `sale_date`, `status`, `amount_cents`,
`event_time` et `received_at`. L’identifiant d’événement est stable lors d’un
réenvoi. `sale_date` est la date métier du pilote DE-06. Les deux horodatages
du scénario sont en UTC. `event_time` situe l’événement dans la fenêtre et
`received_at` représente l’heure de réception de chaque livraison, fixée par
le simulateur. Avant un essai Fabric, préciser à quel point du flux cette
heure est mesurée et vérifier sa cohérence avec la latence observée.

- Regrouper par fenêtres de cinq minutes sur `event_time`. Chaque fenêtre
  inclut son début et exclut sa fin. Elle se clôt deux minutes après sa fin.
  Une livraison reçue à la clôture ou après est comptée comme tardive et ne
  modifie pas le résultat clos.
- À chaque évaluation, considérer les livraisons déjà reçues. Classer le
  retard avant de dédupliquer les livraisons éligibles par `event_id`. Le contenu
  comparé inclut la séquence, la date de vente, le statut, le montant et
  l’heure d’événement. L’heure de réception peut changer avec un réenvoi.
  Si plusieurs contenus éligibles portent le même identifiant dans ce
  scénario, écarter cet identifiant et compter un conflit.
- Compter les ventes `PAID` et sommer leurs montants entiers en centimes.
  Compter séparément les annulations, les réenvois, les conflits et les
  livraisons tardives. Les doublons exacts des identifiants en conflit ne
  sont pas comptés séparément dans ce scénario. Retourner une ligne d’alerte
  par fenêtre close qui atteint **5 000 centimes** ou plus.

Le scénario est limité à un seul producteur synthétique dont chaque séquence
correspond à un événement. Les réenvois des événements retenus restent dans
la même fenêtre. Un changement d’heure d’événement lors du réenvoi qui
déplacerait un identifiant entre deux fenêtres demande une règle de traitement
supplémentaire avant un usage plus large.

## Jeu de référence

Les heures sont données en UTC pour une même journée. Les données sont livrées
dans l’ordre de la colonne Réception. `e01` à `e06` correspondent aux séquences
1 à 6. Les huit livraisons ont la même date de vente, le 3 janvier 2026.

| ID | Heure de l’événement | Réception | Statut | Centimes |
| --- | --- | --- | --- | ---: |
| e01 | 10:00:10 | 10:00:20 | PAID | 2 000 |
| e01 | 10:00:10 | 10:00:30 | PAID | 2 000 |
| e05 | 10:03:00 | 10:03:10 | PAID | 8 000 |
| e05 | 10:03:00 | 10:03:15 | PAID | 8 001 |
| e03 | 10:04:59 | 10:05:00 | CANCELLED | 9 000 |
| e06 | 10:05:00 | 10:05:05 | PAID | 4 999 |
| e02 | 10:01:00 | 10:05:40 | PAID | 3 000 |
| e04 | 10:02:00 | 10:07:01 | PAID | 10 000 |

| Fenêtre UTC | Ventes payées | Total payé en centimes | Annulations | Doublons | Conflits | Retards | Lignes d’alerte |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [10:00, 10:05[ | 2 | 5 000 | 1 | 1 | 1 | 1 | 1 |
| [10:05, 10:10[ | 1 | 4 999 | 0 | 0 | 0 | 0 | 0 |

### Critères d’acceptation locaux

- La première fenêtre ne produit aucune ligne d’alerte à 10:06:59 et produit
  une seule ligne à 10:07:00 avec zéro retard observé à cet instant. Après
  réception de `e04`, son diagnostic de retard augmente et son total payé
  reste identique.
- La seconde fenêtre rattache `e06` à 10:05 et reste sous le seuil après
  sa clôture à 10:12:00. Une fenêtre sans vente payée ne déclenche rien.
- Un nouveau rejeu du même jeu restitue les mêmes résultats. Ajouter des
  tests aux bornes, dont la réception exactement à l’heure de clôture.
- Les sorties locales contiennent les compteurs, les fenêtres et la décision
  d’alerte simulée. La source contient exclusivement les champs du contrat.

## Rejouer le scénario

Depuis la racine du dépôt sous Linux Mint, exécuter le rejeu hors réseau.

```bash
python3 -m scripts.check_rti_replay
```

La sortie affiche les compteurs aux instants `10:06:59`, `10:07:00`,
`10:07:01` et `10:12:00` UTC. Elle se termine par `VALIDÉ` si les deux
fenêtres correspondent aux valeurs de référence. Les tests ajoutent le
cas où une livraison contradictoire arrive exactement à la clôture et celui
d’une fenêtre connue uniquement par une livraison tardive.

## Vérifier le résultat dans Fabric

La requête compare les résultats KQL des quatre instants aux huit lignes
du rejeu Python. Elle contrôle chaque champ et le nombre d’occurrences de
chaque ligne. Les données synthétiques sont définies dans la requête.

1. Dans l’espace Fabric de test rattaché à une capacité Fabric active,
   choisir **Nouvel élément** et rechercher **Eventhouse**. Créer par
   exemple `DE07_Test`. Fabric crée une base KQL du même nom.
   [Créer un Eventhouse](https://learn.microsoft.com/fr-fr/fabric/real-time-intelligence/create-eventhouse)
2. Ouvrir cette base puis l’élément de requête intégré dans son arborescence,
   généralement nommé `DE07_Test_queryset`.
   [Ouvrir le KQL Queryset intégré](https://learn.microsoft.com/fr-fr/fabric/real-time-intelligence/create-database#explore-your-kql-database-with-the-embedded-kql-queryset)
3. Coller le [fichier KQL complet](../../fabric/kql/de07-replay.kql) dans
   l’éditeur, sélectionner tout le texte et cliquer sur **Exécuter**.
   [Exécuter une requête](https://learn.microsoft.com/fr-fr/fabric/real-time-intelligence/kusto-query-set#write-a-query)
4. Transmettre la ligne de résultat ci-dessous pour consigner la preuve. En
   cas d’écart, transmettre le verdict obtenu. Si Fabric affiche une erreur,
   transmettre son message sans les identifiants de ressources.

| `verdict` | `observed_rows` | `expected_rows` | `differences` | `alert_rows` |
| --- | ---: | ---: | ---: | ---: |
| `VALIDÉ` | 8 | 8 | 0 | 3 |

Les trois lignes avec `alert = true` correspondent à trois lectures de la
même fenêtre. Elles permettent de contrôler le seuil à plusieurs instants.
L’essai utilise le moteur KQL sur des valeurs en mémoire. L’ingestion et
la réception de notifications feront l’objet de leurs propres contrôles.

Les huit lignes de référence concordent avec le rejeu Python. L’analyseur
Microsoft Kusto.Language 12.4.1 a vérifié la syntaxe et la sémantique du
fichier sans diagnostic.

Le 13 décembre 2026, le mainteneur a obtenu `VALIDÉ` dans Fabric avec
les cinq valeurs du tableau. La capture du résultat confirme la concordance
des huit lignes KQL avec la référence Python aux quatre instants du jeu
synthétique. La prochaine étape est d’acheminer les huit livraisons dans une
table KQL dédiée via Eventstream et de comparer les données reçues à la
référence avant l’essai Activator. [Journal DE-07](../journal.md#2026-12-13--de-07-validation-kql-dans-fabric)

## Correspondance Fabric et arrêt du futur pilote

1. **Eventstream** reçoit le flux synthétique via un point de terminaison
   personnalisé. Le workspace doit disposer d’une capacité Fabric ou d’un
   essai actif. L’identité de configuration doit pouvoir modifier les
   éléments concernés. Vérifier le protocole et le périmètre des droits avant
   toute connexion. [Source personnalisée Microsoft](https://learn.microsoft.com/en-us/fabric/real-time-intelligence/event-streams/add-source-custom-app)
2. **Eventhouse** stocke les livraisons brutes dans une table KQL dédiée.
   Un KQL Queryset calculera les fenêtres et les compteurs par rapprochement
   avec le rejeu local. [Destination Eventhouse Microsoft](https://learn.microsoft.com/en-us/fabric/real-time-intelligence/event-streams/add-destination-kql-database)
3. **Activator** peut surveiller les résultats planifiés d’un KQL Queryset sur
   Eventhouse. Une ligne renvoyée à plusieurs exécutions peut entraîner
   plusieurs alertes. La simulation vérifie la décision par fenêtre. Lors
   d’un essai approuvé, vérifier séparément la fréquence, les répétitions
   et la désactivation de la règle. Microsoft signale qu’une cadence d’une
   ou cinq minutes peut garder Eventhouse actif. [Alertes KQL et coûts](https://learn.microsoft.com/en-us/fabric/real-time-intelligence/data-activator/activator-alert-queryset)

Le premier rejeu utilise une horloge et des livraisons synthétiques, sans
connexion Fabric. Les paramètres d’une éventuelle expérimentation Fabric
devront préciser le workspace, les ressources, la durée et les destinataires
autorisés avant l’activation d’une action. Pour arrêter cet essai, couper
l’émetteur synthétique et désactiver la règle, puis vérifier l’arrêt des
exécutions planifiées.

**Exercice DP-700.** Rattacher `e02`, `e04` et `e06` à leur fenêtre. Expliquer
pourquoi `e02` compte malgré son arrivée après 10:05 et pourquoi plusieurs
lectures de la même fenêtre risquent de produire plusieurs notifications.
