# DE-07 — Pilote d’acheminement Eventstream

Le pilote utilise le point de terminaison personnalisé de l’Eventstream de
test, le protocole Event Hubs et la table `DE07_Livraisons_Brutes`. Un événement
d’amorçage fournit un exemple JSON à l’inspecteur. Le lot de validation
contient ensuite les huit livraisons du rejeu local et porte un identifiant
distinct. La requête de preuve compare les valeurs et les occurrences des
lignes du lot dans Eventhouse.

L’état SQLite privé enregistre une tentative par phase après la préparation
du lot et juste avant sa transmission. Le lanceur désactive les réessais du
SDK. Après une soumission incertaine, l’état permet de rechercher le lot sans
le renvoyer.
L’accusé du producteur et la lecture dans la table KQL sont deux preuves
distinctes. La chaîne SAS reste dans la saisie masquée du terminal. Le
périmètre du pilote s’arrête à la réception en table. [Connexion Event Hubs depuis un point de terminaison Fabric](https://learn.microsoft.com/fr-fr/fabric/real-time-intelligence/event-streams/add-source-custom-app#event-hubs-protocol-connection-details)

## Amorcer l’inspecteur JSON

1. Garder ouvert **Inspecter les données** avec le format **JSON**. Dans un
   autre onglet Fabric, ouvrir la **Vue en direct** de l’Eventstream de test.
   Sélectionner la source **Point de terminaison personnalisé**, puis
   **Détails → Event Hub → Authentification par clé SAS**. Copier une chaîne
   de connexion complète dont le champ `EntityPath` désigne cette source.
2. Depuis la racine du dépôt sous Linux Mint, préparer un environnement
   Python réservé au pilote et envoyer un seul événement d’amorçage.

```bash
de07_venv="$HOME/.de07-eventstream-venv"
de07_state="$HOME/.de07-eventstream-etat"
python3 -m venv "$de07_venv"
"$de07_venv/bin/python" -m pip install azure-eventhub==5.15.1 websocket-client==1.9.2
"$de07_venv/bin/python" -m scripts.run_eventstream_pilot --state-dir "$de07_state" preview
```

Coller la chaîne uniquement à l’invite masquée. L’état `SUBMITTED` indique
que le producteur a accusé réception d’un événement. Revenir dans Fabric,
puis cliquer sur **Réessayer** et attendre l’aperçu. Vérifier les colonnes
et les types avant **Terminer**. [Inspecter les données et le mappage](https://learn.microsoft.com/fr-fr/fabric/real-time-intelligence/event-streams/add-destination-kql-database)

| Type KQL | Colonnes |
| --- | --- |
| `string` | `batch_id`, `event_id`, `status` |
| `long` | `delivery_index`, `seq`, `amount_cents` |
| `datetime` | `sale_date`, `event_time`, `received_at` |

L’aperçu utilise `event_id = schema-preview`. Les deux horodatages du lot
sont ceux du scénario synthétique. Le point de mesure d’une future latence
réelle reste à définir séparément.

## Diagnostiquer une tentative incertaine

Si `preview` affiche `SUBMISSION_UNKNOWN`, conserver l’état local. Cliquer
sur **Réessayer** dans l’inspecteur JSON et rechercher `schema-preview` pour
le lot affiché. Si la ligne est visible, poursuivre la vérification des
colonnes. Une absence dans l’aperçu ne suffit pas à prouver un échec d’envoi.

Le diagnostic suivant ouvre le lien Event Hubs et négocie une taille de lot.
Il ne transmet aucun événement et ne modifie aucun journal. Il utilise par
défaut WebSocket sur TCP 443, comme le lanceur initial.

```bash
"$de07_venv/bin/python" -m scripts.run_eventstream_pilot probe
```

Après saisie masquée de la chaîne de connexion, transmettre seulement le
verdict `CONNECTION_READY` ou le code d’erreur affiché. Le SDK charge le
paquet `websocket-client` uniquement en mode WebSocket. Avec l’installation
initiale d’`azure-eventhub` seul, un `PREPARATION_ERROR` a pu être reproduit
hors réseau. Le lanceur signale désormais `DEPENDENCY_MISSING` pour ce cas.
Pour compléter un environnement du pilote déjà installé, exécuter
`"$de07_venv/bin/python" -m pip install websocket-client==1.9.2` et relancer
`probe`. Si WebSocket échoue encore,
le diagnostic peut être exécuté avec `--transport amqp` pour vérifier la
connexion AMQP sur le port TCP 5671. Un succès indique que le lien peut être
ouvert. Il ne prouve pas l’acheminement d’un lot précédent dans Eventhouse.
Le résultat du diagnostic ne change pas le statut de la tentative existante.
[Connectivité Event Hubs](https://learn.microsoft.com/fr-fr/azure/event-hubs/troubleshooting-guide#troubleshoot-network-related-problems)

## Reprendre l’amorçage après `CONNECTION_READY`

Le mainteneur a obtenu `CONNECTION_READY · websocket · 0 événement envoyé`
après l’installation de `websocket-client`. Si la ligne d’amorçage précédente
apparaît dans l’inspecteur, passer à la vérification des colonnes. Si l’aperçu
reste vide, garder l’inspecteur ouvert et lancer une fois un nouvel
échantillon avec un dossier d’état distinct.

```bash
de07_venv="$HOME/.de07-eventstream-venv"
de07_state="$HOME/.de07-eventstream-reprise"
"$de07_venv/bin/python" -m scripts.run_eventstream_pilot --state-dir "$de07_state" preview
```

Le pilote génère un nouvel identifiant de lot pour ce seul événement de
schéma. Conserver le dossier du premier essai et son résultat incertain.
Après `SUBMITTED`, cliquer sur **Réessayer** et rapprocher la valeur
`batch_id` de la ligne affichée de celle du terminal. Après validation du
mappage, utiliser le dossier de l’amorçage retenu pour les commandes
`send` et `query`. La requête de preuve sélectionne uniquement l’identifiant
du lot des huit livraisons.

## Localiser un aperçu vide

Relever d’abord le dernier statut renvoyé par `preview` et l’heure de la
tentative. `SUBMITTED` indique l’accusé du producteur. `SUBMISSION_UNKNOWN`
laisse l’acheminement incertain.

Dans la **Vue en direct** de l’Eventstream, sélectionner le nœud du flux
par défaut `DE07_Flux_Test-stream` sur le canevas. Sous le canevas,
ouvrir **Aperçu des données**, choisir **JSON** et cliquer sur **Actualiser**.
Rechercher `schema-preview` avec le `batch_id` de la tentative. Si la ligne
est visible dans le flux et que l’inspecteur Eventhouse reste vide, vérifier
que la destination est reliée à ce même flux, puis rouvrir **Configurer**.
[Aperçu d’un Eventstream](https://learn.microsoft.com/fr-fr/fabric/real-time-intelligence/event-streams/preview-data)

Si l’aperçu du flux reste vide, consulter **Informations sur les données**
sur ce même nœud, si l’onglet est disponible. La métrique `IncomingMessages`
sur la période de l’envoi indique si le flux a reçu des messages. Elle
compte toutes les entrées de la période. Seul `batch_id` identifie cet
échantillon. [Surveillance Eventstream](https://learn.microsoft.com/fr-fr/fabric/real-time-intelligence/event-streams/monitor)

## Envoyer et vérifier les huit livraisons

Une fois la destination configurée, employer le même état local et le même
point de terminaison de test pour le lot de validation.

```bash
"$de07_venv/bin/python" -m scripts.run_eventstream_pilot --state-dir "$de07_state" send
"$de07_venv/bin/python" -m scripts.run_eventstream_pilot --state-dir "$de07_state" query
```

Copier la requête imprimée par `query` dans l’éditeur KQL de l’Eventhouse
et l’exécuter. Le résultat attendu est `VALIDÉ | 8 | 8 | 0`. Relancer la
requête seule si l’ingestion est encore en cours. En cas de
`SUBMISSION_UNKNOWN`, conserver l’état local et rechercher l’événement
d’amorçage dans l’aperçu ou le lot de validation à l’aide de `query`.
Cette preuve compte les occurrences et compare toutes les colonnes du lot.

La requête aligne les types avant `union`. KQL suffixe les colonnes de même
nom lorsque leurs types diffèrent, par exemple `delivery_index_int` et
`delivery_index_long`. La comparaison utilise la représentation textuelle
des nombres pour que des valeurs `int` et `long` égales restent comparables
sans tronquer les décimales. Elle convertit les dates reçues en `datetime`.
Pour examiner séparément les types stockés, exécuter
`DE07_Livraisons_Brutes | getschema`. Après une erreur de types, mettre à
jour le dépôt et relancer seulement `query` avec le même dossier d’état.

## Résultat dans Fabric

Le mainteneur a obtenu le résultat suivant le 13 décembre 2026 après
l’exécution de la requête corrigée.

| Verdict | Lignes observées | Lignes attendues | Écarts |
| --- | ---: | ---: | ---: |
| `VALIDÉ` | 8 | 8 | 0 |

Les huit livraisons du lot ont été retrouvées dans la table KQL avec les
valeurs et les occurrences attendues. La règle Activator et ses notifications
font l’objet d’un essai ultérieur. [Journal DE-07](../journal.md#2026-12-13--de-07-acheminement-eventstream-vers-eventhouse-validé)

## Vérifier le seuil sur le lot reçu

Utiliser le dossier d’état du lot déjà validé. La commande lit son
identifiant et imprime la requête KQL. Le calcul utilise les livraisons
stockées dans Eventhouse et évalue les fenêtres à 10:12 UTC le 3 janvier
2026, à la clôture de la seconde fenêtre du scénario.

```bash
de07_venv="$HOME/.de07-eventstream-venv"
de07_state="$HOME/.de07-eventstream-reprise"
"$de07_venv/bin/python" -m scripts.run_eventstream_pilot --state-dir "$de07_state" alert-query
```

Exécuter le texte complet dans le KQL Queryset de test. Vérifier les deux
lignes, puis répéter la lecture pour contrôler la stabilité des résultats.

| Fenêtre UTC | Ventes payées | Centimes | Annulations | Doublons | Conflits | Retards | `alert` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 10:00 | 2 | 5 000 | 1 | 1 | 1 | 1 | `true` |
| 10:05 | 1 | 4 999 | 0 | 0 | 0 | 0 | `false` |

Le 13 décembre 2026, le mainteneur a obtenu ces deux lignes dans
Eventhouse. Les compteurs et les indicateurs d’alerte concordent avec le
rejeu local. [Journal DE-07](../journal.md#2026-12-13--de-07-seuil-kql-confirmé-sur-le-lot-ingéré)

La requête affiche les deux fenêtres pour vérifier le seuil. Une requête
planifiée doit filtrer les lignes éligibles et son essai doit contrôler les
déclenchements répétés. [Alertes KQL dans Activator](https://learn.microsoft.com/fr-fr/fabric/real-time-intelligence/data-activator/activator-alert-queryset)

**Exercice DP-700.** Expliquer pourquoi l’accusé Event Hubs et les lignes
observées dans Eventhouse sont deux vérifications différentes. Expliquer
pourquoi la table brute contient huit livraisons pour six identifiants
d’événement.
