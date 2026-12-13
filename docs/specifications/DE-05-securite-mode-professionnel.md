# DE-05 — Accès au mode professionnel

Le premier lot définit qui pourra soumettre, suivre, approuver et exécuter un plan. Il livre un premier contrôle sur la lecture de l’audit dans l’espace sélectionné. Le pilote a validé l’authentification de deux comptes Microsoft Entra sur des exemples du dépôt. [Plan d’action](../plan-action-codex.md) · [Résultat du pilote](DE-05-pilote-entra.md#résultat-de-lessai-sur-deux-comptes-entra)

## Points d’entrée actuels

| Surface | Comportement observé dans le code |
| --- | --- |
| Interface et API | FastAPI sert l’interface et les routes de données. Hors démo, la dépendance `get_workspace` fournit un espace local commun. En démo, un cookie de visiteur sélectionne un espace temporaire. [API](../../api.py) · [Espaces](../../src/demo/workspace.py) |
| Dépôt, fichiers et plans | Le lot appartient au dictionnaire de sessions de l’espace. Chaque service garde ses plans en mémoire. Les contrats, données du lac, résultats, exports et journaux ont des emplacements configurables. [Service du workflow](../../src/workflow/workflow_service.py) |
| Revue et exécution | Les routes de revue du workflow transmettent le champ `reviewer` à la logique métier. L’interface mémorise ce nom dans le navigateur. Les deux routes historiques de revue directe de contrats utilisent le répertoire de contrats local par défaut. La démo refuse la revue directe et le dépôt libre de fichiers. [API](../../api.py) · [Interface](../../public/index.html) · [Cycle de vie des contrats](../../src/contract/contract_lifecycle.py) |
| Langage naturel et audit | Le modèle propose une intention. Pour expliquer un run, la route transmet désormais le journal du service sélectionné. Pour planifier, le mode professionnel devra résoudre les références de fichiers et de contrats dans l’espace autorisé, y compris les références proposées par le modèle. [Interpréteur](../../src/workflow/request_interpreter.py) |
| Ressources | L’API vérifie la taille de chaque fichier après lecture. L’extracteur ZIP borne le nombre de membres et les octets décompressés. Les quotas journaliers de la démo portent sur les plans, les exécutions et les appels au modèle. [API](../../api.py) · [Archives](../../src/discovery/archive.py) · [Quotas](../../src/demo/quota.py) |

## Autorisations proposées

L’espace applicatif désigne les données et le journal gérés par l’agent. Les droits Fabric s’appliquent séparément aux appels distants. La proposition part d’un espace privé par utilisateur. Un approbateur peut intervenir dans un autre espace uniquement si une habilitation explicite y couvre le plan concerné.

| Action | Condition à vérifier côté serveur |
| --- | --- |
| Soumettre un fichier ou un plan, demander une suggestion | Identité authentifiée avec droit de contribution dans l’espace. Résoudre chaque référence dans les ressources de cet espace. |
| Suivre un plan ou un run, consulter le résultat et l’audit | Identité habilitée à lire la ressource dans l’espace. Appliquer ce contrôle à la liste, à la consultation individuelle et à l’explication en langage naturel. |
| Valider le contrat, le nommage, une décision sémantique, une transformation ou le tableau de bord | Droit d’approbation sur le plan. Enregistrer l’identité vérifiée de l’approbateur, l’objet et sa version, la décision et l’heure. Une évolution du contrat ou du plan doit invalider les approbations devenues obsolètes. |
| Exécuter un plan | Droit d’exécution dans l’espace et validations métier acquises sur la version demandée. Journaliser l’acteur qui déclenche l’opération. |
| Supprimer un fichier ou examiner directement un contrat | Vérifier le droit sur l’objet et résoudre son emplacement côté serveur. Les routes historiques restent réservées à l’usage local tant qu’elles dépendent du stockage global. |

## Vérification et mise en œuvre

1. **Authentifier à l’entrée.** Introduire un mode professionnel explicite. Pour Microsoft Entra ID, utiliser un jeton d’accès destiné à l’API de l’agent. Vérifier la signature par les clés de l’émetteur autorisé, la validité temporelle, l’émetteur, l’audience, le tenant, le sujet utilisateur et les permissions déléguées requises. Dériver la clé utilisateur d’identifiants stables vérifiés, par exemple `tid` et `oid`. Un démarrage professionnel mal configuré doit échouer. Tester localement les réponses aux jetons valides, expirés, destinés à une autre audience et absents. [Validation des revendications Entra](https://learn.microsoft.com/fr-fr/entra/identity-platform/claims-validation)
2. **Résoudre l’espace et l’objet.** Faire passer toutes les routes métier par la même résolution, y compris la configuration personnalisée, les exemples, les contrats et les appels au modèle. Préserver la propriété des données lors d’une reprise, d’une exécution concurrente ou d’un changement de processus. Les dossiers locaux historiques restent sous leur propriétaire actuel jusqu’à attribution explicite. Les règles de purge de la démo sont propres à ses espaces temporaires.
3. **Vérifier avec deux identités.** A et B déposent chacun un lot synthétique. Chaque liste, résultat et explication correspond au lot du demandeur. Une référence hors espace reçoit la même réponse qu’un objet absent. Un utilisateur authentifié sans le rôle requis reçoit un refus avant mutation. Accorder ensuite à B l’approbation du seul plan de A et vérifier que l’audit nomme B, y compris lorsque le formulaire contient une autre valeur. Tester séparément l’exécution après les validations requises.
4. **Borner la consommation.** Définir les budgets par identité et au niveau global pour les requêtes, les actions coûteuses et leur concurrence. Borner le corps HTTP et la taille cumulée du lot avant mise en mémoire, ainsi que l’expansion ZIP, la rétention des sessions et des plans et la lecture d’audits. Tester la limite exacte et son dépassement, les refus `413` et `429`, l’absence d’artefacts partiels et la restitution des ressources après échec.
5. **Qualifier le mode.** Rejouer les tests de démo sur le cookie, les exemples, les quotas, les refus d’upload et de revue directe. Valider ensuite les accès réels dans un périmètre de test convenu. En cas d’échec, désactiver le point d’entrée professionnel et conserver les données dans leurs espaces pour le diagnostic.

## Première preuve locale

Deux sessions synthétiques de démo ont chacune chargé un exemple. Après réutilisation de leur cookie avec la dépendance de l’API, chaque liste contenait exactement le lot du visiteur. Un test de régression couvre aussi deux journaux contenant le même identifiant de run et des fichiers sources distincts. Chaque appel à la route de questionnement a restitué le fichier de son propre espace. Le modèle a été simulé. Ce test commence après la sélection de l’espace. [Test de la route](../../tests/test_api.py)

**Exercice DP-700.** Un collègue a le droit de consulter le résultat d’un notebook. Quel droit supplémentaire faudrait-il pour lui confier la validation d’un contrat dans l’agent, et quelle trace permettrait ensuite de lui attribuer cette décision ?

## Pilote d’authentification Entra ID

Le pilote active une API distincte pour préparer et consulter des plans à partir des exemples du dépôt. Les opérations ouvertes sont `GET /api/config`, `POST /api/samples/{key}`, `GET /api/files`, `POST /api/workflow/plan` et `GET /api/workflow/{plan_id}`. Les routes métier exigent un jeton Bearer. Un seul processus conserve les plans et les lots en mémoire. Le pilote expose également `GET /health` pour la supervision.

| Variable | Valeur attendue |
| --- | --- |
| `PROFESSIONAL_MODE` | `true` |
| `ENTRA_TENANT_ID` | Identifiant du tenant de test |
| `ENTRA_API_CLIENT_ID` | Identifiant de l’application qui expose l’API pour laquelle Entra émet des jetons d’accès v2 |
| `ENTRA_CALLER_CLIENT_ID` | Identifiant de l’application cliente autorisée à demander le jeton pour l’utilisateur |
| `ENTRA_ALLOWED_USERS` | Identifiants d’objet des utilisateurs admis, séparés par des virgules |
| `ENTRA_APPROVER_USERS` | Identifiants d’objet des approbateurs admis, séparés par des virgules. Valeur vide par défaut |
| `PROFESSIONAL_WORKSPACE_ROOT` | Racine du stockage privé, réservée au pilote |

L’application cliente demande le scope délégué `api://<identifiant-de-l-api>/DataEngineering.Access` lorsque l’URI d’application suit le format par défaut. L’API vérifie la signature avec les clés publiques du tenant configuré. Elle contrôle l’émetteur, l’audience, la version, les dates de validité, le client et le scope, puis associe l’identifiant d’objet admis à un espace. Une configuration manquante ou l’activation simultanée de la démo fait échouer le démarrage du pilote. [Validation des revendications Entra](https://learn.microsoft.com/fr-fr/entra/identity-platform/claims-validation)

Le test HTTP local a soumis deux jetons signés avec une clé synthétique. Chaque compte a chargé un exemple, créé un plan et retrouvé son propre lot. Dans les deux sens, la consultation du plan de l’autre compte a retourné le même `404` qu’un plan absent. La procédure Entra décrit les inscriptions, le consentement et le contrôle sur deux comptes. [Procédure du pilote](DE-05-pilote-entra.md)

## Approbation d’un contrat par une identité Entra

L’opérateur désigne les comptes autorisés à approuver avec `ENTRA_APPROVER_USERS`. Ces comptes doivent figurer dans `ENTRA_ALLOWED_USERS`. Le pilote utilise la même autorisation déléguée que pour la planification. L’habilitation applicative et l’attribution d’un contrat déterminent le droit de revue.

| Route du pilote | Opération |
| --- | --- |
| `POST /api/workflow/{plan_id}/assign-approver` | Le propriétaire transmet `approver_id`, l’ID d’objet d’un autre compte habilité. Le serveur fixe l’approbateur et la révision de la proposition pour ce plan. |
| `GET /api/workflow/{plan_id}/contract-review` | L’approbateur désigné reçoit la proposition et son empreinte `contract_revision`. La réponse omet le chemin local du fichier source. |
| `POST /api/workflow/{plan_id}/approve-contract` | L’approbateur transmet `contract_revision`. L’API refuse une proposition modifiée et inscrit la décision sous l’identité Entra vérifiée. Le propriétaire retrouve ce reçu dans `contract_approval` sur la route de statut de son plan. |

Le journal SQLite privé du propriétaire conserve ensemble le contrat revu et la décision. Le reçu contient le plan, son empreinte, l’identité de l’approbateur sous la forme `entra:<tenant>:<objet>`, le statut et l’heure UTC. Une répétition de la même approbation restitue le premier reçu. L’attribution et les plans sont en mémoire dans le processus du pilote. Le reçu et le contrat revu sont persistés sur disque. La revue a été validée sur deux comptes Entra réels. [Preuve du pilote](DE-05-pilote-entra.md#résultat-de-lapprobation-avec-entra)

## Limites du pilote professionnel

| Variable | Défaut | Contrôle |
| --- | ---: | --- |
| `PRO_LIMIT_BODY_BYTES` | 16 384 octets | `413` lorsque les octets reçus excèdent le plafond. La règle s’applique aux corps fragmentés. |
| `PRO_LIMIT_BODY_TIMEOUT_SECONDS` | 10 s | `408` si la réception du corps dépasse le délai. |
| `PRO_LIMIT_CONCURRENT_REQUESTS` | 8 | `429` à saturation, avant la lecture du corps. Le créneau est libéré à la fin de la requête ou lors d’une déconnexion. |
| `PRO_LIMIT_REQUESTS_PER_MINUTE` | 60 | `429` après épuisement du quota par identité Entra vérifiée. |
| `PRO_LIMIT_GLOBAL_REQUESTS_PER_MINUTE` | 240 | `429` après épuisement du quota partagé par les comptes authentifiés. |
| `PRO_LIMIT_BATCHES_PER_ACCOUNT` | 16 | `429` lorsque l’espace contient déjà le nombre maximal de lots. |
| `PRO_LIMIT_PLANS_PER_ACCOUNT` | 32 | `429` si le nombre de groupes issus du lot excède la capacité de plans restante. |

Le pilote compte chaque appel qui atteint la dépendance d’identité et dont le compte est admis. Le verrou applique les deux quotas de requêtes dans la même fenêtre de 60 secondes. `Retry-After` indique l’attente jusqu’à la fenêtre suivante. Les plafonds de lots et de plans sont des plafonds d’entrées conservées par espace pendant la durée du processus. Les fichiers préparés pour calculer les groupes passent par un dossier temporaire. Si le lot dépasse le plafond, les plans, les contrats et les fichiers préparés ne sont pas publiés. Plusieurs membres d’un ZIP au même schéma peuvent encore produire un seul plan.

Les limites s’appliquent à un seul processus du pilote et redémarrent avec lui. Elles bornent le corps reçu et le nombre d’entrées du workflow. La mesure de mémoire réelle du processus dépend de la taille et du traitement des exemples. Le serveur monte cette configuration uniquement en mode professionnel.

**Exercice DP-700.** Un compteur de requêtes a atteint son plafond pour le compte A. Quelles observations permettraient de distinguer un quota de compte, un quota global et un dépassement de taille du corps ?

## Exécution locale après approbation

Le propriétaire authentifié déclenche l’exécution par `POST /api/workflow/{plan_id}/execute`. L’API vérifie les noms de colonnes, relit la décision et le contrat revu dans le journal SQLite privé et compare leur contenu à la révision courante. Une révision absente ou divergente entraîne HTTP `409`. Un plan hors de l’espace du compte reçoit HTTP `404`.

Le journal réserve l’exécution avant l’appel au moteur. Le moteur utilise une copie du contrat approuvé dans le dossier du plan. Ce dossier contient les sorties Bronze, Silver et Gold et l’audit de chaque run. L’audit lie le run à l’identité de l’exécutant, à celle de l’approbateur et à l’empreinte de la révision. Les transformations qui nécessitent une approbation séparée restent exclues de ce parcours.

Une répétition retourne le résultat déjà enregistré. Si le moteur s’interrompt avant d’enregistrer son résultat, la réservation reste dans le journal et une répétition reçoit HTTP `409`. Les fichiers éventuellement produits restent dans le dossier du plan pour le diagnostic. L’exécution d’un exemple synthétique et la répétition ont été validées sur Linux Mint avec deux comptes Entra réels. [Preuve du pilote](DE-05-pilote-entra.md#résultat-de-lexécution-approuvée)
