# DE-03 — Premier essai d’écriture OneLake

Le pilote vérifie une seule propriété du stockage distant. Deux créations concurrentes au même chemin, avec deux contenus différents, doivent produire une seule création et préserver exactement le contenu gagnant. Le moteur local et ses tests sont déjà disponibles. [Transfert simulé](https://github.com/fofrbro/data-engineering-agent/pull/6)

## Périmètre à autoriser

| Élément | Proposition |
| --- | --- |
| Environnement | Lakehouse de test du mainteneur sur une capacité Fabric active. Confirmer le Lakehouse et la capacité dans Fabric avant toute modification. |
| Dossier | `Files/de03-pilote`, dédié au test. Un seul nom inédit `preuve-<UUID>.json` sous ce dossier. |
| Identité | Compte Entra de test distinct du compte administrateur et du lecteur DE-02. Droit d’élément `Read` puis rôle OneLake `ReadWrite` limité à `Files/de03-pilote`. |
| Opérations | Une lecture de contrôle, deux créations conditionnelles concurrentes et une relecture. Au plus deux requêtes d’écriture, aucun réessai automatique, aucun écrasement demandé. |
| Limites | Deux corps JSON de moins de 128 octets, réponse lue au plus jusqu’à 4 Kio, 10 secondes au plus par requête et 2 minutes pour l’essai. |
| Après l’essai | Conserver le fichier synthétique comme preuve. Toute suppression et tout essai de refus d’écriture dans un second dossier feront l’objet d’un périmètre séparé. |

Le droit `ReadWrite` inclut la suppression dans le dossier. Avant le pilote, vérifier que le compte ne reçoit pas de rôle de workspace administrateur, membre ou contributeur, ni de droit plus large via un groupe. Si le rôle sur le dossier ne peut pas être configuré comme prévu, suspendre l’essai. [Permissions OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/security/data-access-control-model)

## Préparation dans Fabric et Linux Mint

1. Après autorisation, ouvrir le Lakehouse de test avec le compte administrateur et créer le dossier `de03-pilote` sous **Files**.
2. Partager l’élément avec le compte d’écriture en lui accordant **Lecture**. Dans **Sécurité de OneLake → Rôles → Nouveau**, créer `DE03Writer`, sélectionner le dossier `Files/de03-pilote` et attribuer **ReadWrite** uniquement à ce compte. Vérifier ce dossier dans **Données accordées**. [Gérer les rôles OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/security/create-manage-roles)
3. Sur Linux Mint, sélectionner ce compte avec `az login --allow-no-subscriptions` et vérifier localement l’identité active. Le client obtient un jeton Entra pour `https://storage.azure.com/`. Il garde le jeton en mémoire et l’envoie uniquement au point de terminaison OneLake prévu par HTTPS, sans journaliser sa valeur. Désactiver les redirections et les réessais automatiques. Utiliser une version OAuth prise en charge, proposée ici comme `x-ms-version: 2021-12-02`, pour les quatre requêtes.
4. Employer les identifiants du workspace et du Lakehouse uniquement dans la session de test. Construire le chemin suivant avec un UUID d’essai neuf. [Adresses et authentification OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-access-api)

```text
https://onelake.blob.fabric.microsoft.com/<workspace-id>/<lakehouse-id>/Files/de03-pilote/preuve-<UUID>.json
```

## Outil de vérification

Le [script du pilote](../../scripts/check_onelake_conditional_create.py) utilise Python 3, Azure CLI et curl 8.4.0 ou ultérieur. Il vérifie que le compte actif correspond à l’adresse saisie localement et exige le tenant confirmé pour le pilote. Sans `--execute`, il valide les arguments sans accéder au réseau ni demander de jeton.

Depuis le répertoire où vous avez le script, remplacez les trois identifiants par ceux du périmètre de test. Ajoutez `--execute` uniquement après avoir vérifié dans Fabric les droits du compte d’écriture et le dossier accordé.

```bash
python3 check_onelake_conditional_create.py --tenant-id "<ID_TENANT>" --workspace-id "<ID_WORKSPACE>" --lakehouse-id "<ID_LAKEHOUSE>"
```

Le script affiche les statuts, les codes de service, la durée et le nom du fichier de preuve. Ce nom sert à retrouver le fichier synthétique créé. Le résultat peut être transmis sans URL ni identifiants de tenant, workspace ou Lakehouse.

## Opérations et critères de décision

1. **Vérifier que le fichier est absent.** Envoyer un `GET` au chemin exact. Poursuivre uniquement si OneLake renvoie HTTP `404` avec le code de service `BlobNotFound`. Un refus d’accès, une erreur de capacité ou une réponse ambiguë arrête l’essai.
2. **Lancer deux `PUT` en parallèle vers le même chemin.** Utiliser les corps `{"essai":"A"}` et `{"essai":"B"}`, avec `x-ms-blob-type: BlockBlob`, `If-None-Match: *` et `Content-Type: application/json`. Le client envoie chaque corps complet dans sa requête et suit le statut séparément pour A et B. [Put Blob](https://learn.microsoft.com/en-us/rest/api/storageservices/put-blob) · [Préconditions Azure Blob](https://learn.microsoft.com/en-us/rest/api/storageservices/specifying-conditional-headers-for-blob-service-operations)
3. **Vérifier les deux réponses.** Une seule doit indiquer la création (`201`). L’autre doit indiquer que la condition de création a échoué, avec un code de service explicite, par exemple `ConditionNotMet` ou `BlobAlreadyExists`. Contrôler `x-ms-rejected-headers` sur les deux réponses et arrêter si OneLake y signale le rejet de `If-None-Match`. Un conflit non expliqué, deux succès, un délai dépassé ou une rupture de connexion ne valident pas la preuve. [Parité des API OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-api-parity)
4. **Relire le résultat.** Envoyer un `GET` borné. Les octets relus doivent correspondre exactement au corps associé à la réponse `201`. Si l’état d’un `PUT` est incertain, relire si le délai le permet et conserver un statut d’essai indéterminé. Ne pas relancer un `PUT` sur ce chemin.

Le rapport conservera les deux statuts HTTP, les codes d’erreur de service, l’ordre des réponses, le résultat de comparaison et la durée. Les identifiants réels, le jeton et les URL complètes restent hors du dépôt. Cet essai ne porte pas sur le transfert d’un export complet, qui fera l’objet d’un contrôle distinct.
