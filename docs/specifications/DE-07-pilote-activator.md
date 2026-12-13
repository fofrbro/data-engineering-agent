# DE-07 — Relais pour l’essai Activator

## Point de reprise

Le lot synthétique est déjà ingéré dans `DE07_Test`, table
`DE07_Livraisons_Brutes`. La relecture a donné `VALIDÉ | 8 | 8 | 0`. La
requête KQL manuelle sur ce lot a renvoyé une fenêtre éligible à 5 000
centimes (`alert = true`) et une fenêtre à 4 999 (`alert = false`). Le test
porte maintenant sur un déclenchement Activator à partir de cette requête.
Le dépôt de travail est `fofrbro/data-engineering-agent`, branche
`codex/plan-action`. [Preuve du seuil](DE-07-pilote-eventstream.md#vérifier-le-seuil-sur-le-lot-reçu)

## Préparer la requête de test

Depuis la racine du clone local sous Linux Mint, utiliser le dossier d’état
du lot validé. La commande imprime la requête, puis ajoute un filtre qui
retient la fenêtre éligible jusqu’à une heure de fin réelle en UTC. Lancer
la commande lorsque l’éditeur Fabric est prêt pour garder le temps de faire
l’essai. Ce contrôle ne renvoie aucune livraison.

```bash
de07_fin_utc=$(date -u -d '+15 minutes' '+%Y-%m-%dT%H:%M:%SZ')
"$HOME/.de07-eventstream-venv/bin/python" -m scripts.run_eventstream_pilot \
  --state-dir "$HOME/.de07-eventstream-reprise" alert-query &&
printf '| where alert and now() < datetime(%s)\n' "$de07_fin_utc"
```

Coller l’ensemble dans l’éditeur KQL de `DE07_Test` et l’exécuter. Avant
l’échéance, le résultat attendu est **une ligne**, fenêtre de 10:00 UTC,
`paid_cents = 5000`, `alert = true`. Les heures de janvier appartiennent au
scénario synthétique. `now()` utilise l’horloge réelle de l’essai. Après
l’échéance, la requête renvoie zéro ligne. La planification doit être
arrêtée dans Activator même si la requête a cessé de renvoyer des lignes.

## Configurer et observer l’essai dans Fabric

1. Après avoir exécuté la requête dans le KQL Queryset, ouvrir **Définir
   l’alerte** (*Set Alert*) et préparer la règle `DE07_Seuil_Test` dans le
   même espace de test. Utiliser le résultat tabulaire. Chaque ligne
   renvoyée par une évaluation peut déclencher une alerte. [Alertes à partir d’un KQL Queryset](https://learn.microsoft.com/fr-fr/fabric/real-time-intelligence/data-activator/activator-alert-queryset)
2. Pour cet essai court, la cadence proposée est de cinq minutes. Si
   l’interface exige une action, l’utilisateur peut autoriser et sélectionner
   **Envoyer un e-mail** vers sa propre boîte de test, avec le sujet
   `DE-07 TEST`. Valider le destinataire et la durée avec l’utilisateur
   avant de cliquer sur **Créer** ou **Démarrer**. La création peut activer
   la règle. Si l’option d’enregistrer sans démarrer est disponible, elle
   permet de préparer la règle avant cet accord. Une action d’essai manuelle
   envoie un message à l’opérateur. Son résultat vérifie le canal de
   notification. L’historique d’un déclenchement planifié est la preuve
   recherchée ici. [Démarrer et arrêter une règle](https://learn.microsoft.com/fr-fr/fabric/real-time-intelligence/data-activator/activator-tutorial#start-the-rule)
3. Depuis **Règles → Afficher dans Activator**, consulter l’historique.
   Relever l’heure du déclenchement, la fenêtre et le montant. Si une
   deuxième évaluation a été volontairement autorisée, noter si elle
   déclenche de nouveau pour la même fenêtre. Cliquer sur **Arrêter** dès
   que la preuve attendue est obtenue ou à l’échéance de l’essai. Vérifier
   que la règle affiche l’état arrêté. [Afficher la règle dans Activator](https://learn.microsoft.com/fr-fr/fabric/real-time-intelligence/data-activator/activator-alert-queryset#view-queryset-associated-with-the-alert)
4. Consigner dans `docs/journal.md` et `docs/reprise.md` seulement le
   résultat, le nombre de déclenchements, la cadence et l’arrêt observé.
   Garder les adresses, les identifiants privés et les captures hors du
   dépôt public. L’essai utilise le lot déjà présent et les ressources de
   test du mainteneur. RAG-01 reste à exécuter dans le RAG professionnel.

**Exercice DP-700.** Expliquer pourquoi la même fenêtre peut être renvoyée
par deux évaluations et comment l’heure de fin et l’arrêt de la règle
agissent sur des aspects différents du test.

## Résultat dans Fabric

Le 13 décembre 2026, la requête générée avec une échéance réelle de 15
minutes a renvoyé une seule ligne : fenêtre de 10:00 UTC, deux ventes
payées, `paid_cents = 5000`, une annulation, un doublon, un conflit, un
retard et `alert = true`. La règle `DE07_Seuil_Test` a été créée à partir de
ce résultat, avec une évaluation toutes les cinq minutes et une action
**Envoyer un e-mail** vers la boîte de test du mainteneur.

| Évaluation (UTC) | Résultat |
|---|---|
| 20:29:46 | condition remplie, e-mail reçu |
| 20:34:41 | condition remplie de nouveau pour la même fenêtre, e-mail reçu |
| après 20:36:57 | aucun déclenchement, échéance de la requête dépassée |

L’historique Activator compte deux déclenchements et le mainteneur a reçu
deux e-mails. La règle a ensuite été arrêtée et affiche l’état arrêté.
L’arrêt était prévu dès le premier déclenchement. La deuxième évaluation a
eu lieu avant cet arrêt, ce qui documente le comportement attendu à
l’exercice DP-700.

**Réponse à l’exercice DP-700.** La règle évalue la requête à chaque
cadence et déclenche pour chaque ligne renvoyée. Elle ne retient pas
qu’une fenêtre a déjà produit une alerte : la fenêtre de 10:00 reste
éligible tant que la requête la renvoie. L’échéance agit sur les données,
car la requête cesse de renvoyer la ligne. L’arrêt agit sur la
planification, car la règle cesse d’évaluer la requête. Une règle de
production devrait dédoublonner par fenêtre, par exemple en ne retenant
que les fenêtres closes depuis la dernière évaluation.
