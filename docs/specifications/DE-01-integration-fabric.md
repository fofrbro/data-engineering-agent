# DE-01 — Intégration progressive de OneLake et Microsoft Fabric

**Décision soumise à validation le 10 décembre 2026.** Le workflow conserve PLAN → VALIDATE → EXECUTE → VERIFY → AUDIT et ses décisions d’ingestion. L’intégration distante intervient après validation humaine et vérification locale. La simulation est le premier lot. Les opérations réelles requièrent un environnement de test désigné et une autorisation par lot.

## 1. Inventaire

| Élément | Comportement actuel |
| --- | --- |
| [Service de workflow](../../src/workflow/workflow_service.py#L354) | Exporte les runs et étapes en Parquet structuré sous `audit/`. L’erreur d’export audit est rapportée sans changer le résultat du run. L’export Gold suit un run réussi. |
| [Vérifications du pipeline](../../src/workflow/plan_executor.py#L147) | Contrôles de présence des fichiers, lignes et valeurs non nulles, réconciliation Bronze/Silver et des sommes Gold/Silver avec tolérance. |
| [Export Gold](../../src/fabric/gold_export.py#L35) | Dossier mutable `gold/<dataset>`, manifeste avec dataset, run, tables et nombres de lignes. Le simulateur vérifie les lignes et journalise le chargement après écriture des tables. |
| [Chargement Gold](../../fabric/notebooks/load_gold_tables.py#L31) | Lit le manifeste, vérifie les lignes et remplace les tables successivement. Un arrêt après la première écriture peut exposer des tables de versions différentes. |
| [Chargement des audits](../../fabric/notebooks/incremental_load_audit_tables.py#L89) | Anti-jointures par run et étape, filtrage des étapes orphelines. L’[équivalent local](../../src/fabric/incremental_load.py#L164) couvre la reprise avec étapes manquantes. |
| [Notebooks et SQL](../../fabric/README.md#contenu) | Chargement initial des audits, chargement incrémental Delta, Gold et vues d’observabilité par run et par étape. |
| [Tests de référence](../../tests/test_fabric_gold_export.py#L88) | Contrôle d’un compte incorrect et de deux datasets. Les tests de [reprise](../../tests/test_fabric_incremental_load.py#L114) et de [parité des KPI](../../tests/test_fabric_observability_view.py#L57) s’exécutent localement. |

## 2. Services, identité et prérequis

| Opération | Interface retenue | Autorisation |
| --- | --- | --- |
| Lire, lister ou transférer des Parquet | SDK Azure Data Lake Storage Gen2 vers le point DFS OneLake. Adresser le workspace et le Lakehouse par identifiants stables, sous `Files/`. | Jeton Microsoft Entra pour l’audience Storage, portée `https://storage.azure.com/.default`. Commencer par une identité Entra de test en lecture sur le périmètre prévu et vérifier le refus sur un item voisin. Pour le transfert, utiliser une identité dédiée avec écriture sur le périmètre de test. |
| Déclencher, suivre ou annuler un notebook | API REST Fabric Job Scheduler sur `api.fabric.microsoft.com`, avec workspace, item et type de job autorisés. | Jeton distinct, portée `https://api.fabric.microsoft.com/.default`. Vérifier le support de l’identité et les droits de chaque endpoint sur le notebook cible. |

Pour la lecture de test, viser le droit d’item `Read` avec un rôle OneLake `Read` limité au dossier synthétique. Vérifier l’absence de `ReadAll` hérité et de rôle d’écriture au niveau du workspace, puis tester le refus sur un dossier voisin du même item. Le rôle `ReadWrite` peut aussi permettre la suppression dans le dossier dédié. Si l’identité de lancement exige le rôle `Contributor`, limiter ce rôle au workspace de test dédié. [API des notebooks](https://github.com/MicrosoftDocs/fabric-docs/blob/main/docs/data-engineering/notebook-public-api.md)

Avant tout essai distant, confirmer le tenant, la capacité compatible et active, les licences applicables, le workspace et ses items de test, les réglages OneLake et les droits effectifs. Si un principal de service est retenu pour les API Fabric, vérifier le réglage tenant correspondant et limiter son activation à un groupe dédié. Si la granularité disponible accorde des droits trop larges, isoler le test dans un workspace dédié avant autorisation. Préférer des identités sans secret statique, avec fédération ou identité managée selon l’hôte et le support vérifié.

Références Microsoft consultées le 10 décembre 2026 via les sources officielles disponibles et complétées par les pages de référence pour validation avant DE-02 à DE-04. [Accès OneLake, édition du 18 mai 2026](https://github.com/MicrosoftDocs/fabric-docs/blob/main/docs/onelake/onelake-access-api.md) · [Sécurité OneLake](https://github.com/MicrosoftDocs/fabric-docs/blob/main/docs/onelake/security/get-started-security.md) · [Paramètres du tenant](https://github.com/MicrosoftDocs/fabric-docs/blob/main/docs/admin/service-admin-portal-developer.md) · [Licences Fabric](https://learn.microsoft.com/en-us/fabric/get-started/licenses) · [Identités Fabric](https://learn.microsoft.com/en-us/rest/api/fabric/articles/identity-support) · [Lancement](https://learn.microsoft.com/en-us/rest/api/fabric/core/job-scheduler/run-on-demand-item-job) · [Suivi](https://learn.microsoft.com/en-us/rest/api/fabric/core/job-scheduler/get-item-job-instance)

## 3. Contrats et reprise

- `ArtifactStore` liste, lit et identifie des fichiers. Les opérations d’écriture du lot DE-03 transfèrent sous un préfixe isolé et publient le manifeste avec une précondition atomique à valider sur OneLake. `JobRunner` soumet, observe et demande l’annulation d’un job. `RunLedger` persiste les transitions et la corrélation avec le job. Chaque interface reçoit un double local injecté en simulation. Une horloge injectée rend les délais testables.
- La clé d’exécution est `(workspace_id, lakehouse_id, dataset, run_id)`. Le manifeste versionné contient cette clé, la version de contrat, les noms relatifs des tables et fichiers, tailles, empreintes SHA-256, schémas, comptes et agrégats attendus avec règles de filtre et tolérances. Le registre conserve également l’approbation, l’empreinte du manifeste, les transitions, les tentatives et les mesures de volume et délai.
- Figer les exports locaux avant transfert. Vérifier fichiers, tailles et empreintes avant de publier le manifeste en dernier. Les lecteurs ne traitent que des manifestes publiés. Une clé existante avec la même empreinte est réconciliée sans effet supplémentaire. Une empreinte différente bloque l’exécution. Le registre et la précondition de stockage arbitrent les reprises concurrentes.
- Au chargement, recalculer les lignes et agrégats. Préparer les tables sous une version de run et faire basculer une référence de version consommable après vérification complète. Si le basculement cohérent ne peut pas être démontré, garder le chargement dans le périmètre de test. Sérialiser la publication par dataset et conserver la dernière version validée pour le retour arrière.
- Sur réponse Fabric `202`, conserver la référence de job et valider la destination HTTPS exacte et le chemin attendu de toute URL de suivi, dont les identifiants du workspace et de l’item, avant émission d’un jeton. Désactiver les redirections automatiques pour ces requêtes authentifiées. Si le POST expire après un envoi possible, marquer la soumission incertaine et réconcilier avant toute resoumission. Une annulation exige une autorisation et un contrôle de l’état terminal. Elle ne vaut pas restauration des tables.
- Proposer pour le premier essai 50 Mio, 20 fichiers, un job simultané par dataset, trois tentatives pour une lecture ou un transfert réessayable et une échéance de 15 minutes. Ces seuils sont des valeurs de départ à valider avec le budget de capacité. Respecter `Retry-After` dans le temps restant, sinon suspendre et journaliser. Mesurer octets, temps et appels et arrêter les nouvelles soumissions au seuil autorisé.

## 4. Critères d’acceptation

| Scénario simulé | Résultat observable |
| --- | --- |
| Simulation, plan refusé ou autorisation absente | Aucun appel de jeton ou de transport externe. La suite tourne réseau bloqué et sans clé. |
| Authentification et refus | Audience conforme au service, renouvellement borné une fois sur expiration. Un `403` arrête la tentative sans nouvelle action distante. |
| Panne et saturation | Une panne transitoire et un `429` respectent délais et nombre de tentatives. Une erreur permanente ou l’échéance produit un état audité. |
| Interruption de transfert | Aucun manifeste exploitable avant validation. La reprise vérifie taille, empreinte, schéma, lignes et agrégats. Un seul fichier altéré bloque la publication. |
| Doublon et concurrence | Deux tentatives identiques produisent au plus une publication. Même clé avec contenu différent signale le conflit. Une perte de réponse après publication est réconciliée. |
| Isolation et limites | Traversée de chemin, dataset voisin, URL de suivi inattendue et dépassement des bornes sont refusés avant toute action hors périmètre. |
| Job ambigu et échec partiel | Aucun deuxième POST automatique. Le registre corrèle l’exécution ou réclame une décision humaine. La dernière version validée reste consommable. |

## 5. Sécurité et gouvernance

Autoriser explicitement tenants, destinations, datasets et opérations. Construire les chemins depuis des segments validés. Journaliser les identifiants de corrélation et erreurs avec masquage des jetons, secrets et données. Utiliser uniquement des fixtures synthétiques pour la simulation. Une intervention distante est subordonnée à l’approbation humaine et à une identité dédiée.

Pour `main`, soumettre séparément au mainteneur une règle exigeant PR, une revue indépendante, résolution des conversations, invalidation des avis périmés et contrôle `pytest` obligatoire après confirmation de son nom dans GitHub. Bloquer les suppressions, les pushes forcés et les contournements ordinaires. [Workflow CI](../../.github/workflows/tests.yml)

## 6. Lots, retour arrière et DP-700

| Lot | Livraison et retour arrière | Compétence |
| --- | --- | --- |
| DE-02 | Interfaces, doubles locaux, tests de permissions et de panne. Lecture de test si autorisée. Désactiver l’adaptateur pour revenir au workflow local. | Sécurité, ingestion |
| DE-03 | Petits transferts synthétiques, manifeste et reprise. Suspendre la publication et conserver la dernière version validée. Nettoyer le staging après réconciliation et autorisation. | Ingestion, optimisation |
| DE-04 | Soumission autorisée, suivi, vérification et audit. Bloquer les nouvelles soumissions, réconcilier celles en cours et restaurer la référence de version précédente si nécessaire. | Orchestration, monitoring |

Exercice à faire avec le mainteneur dans ChatGPT. Dessiner le parcours d’un lot synthétique dont le transfert s’interrompt avant la publication, puis d’un notebook dont la réponse de soumission est perdue. Identifier les droits par service, l’état visible au lecteur, la preuve de reprise et les mesures de capacité à surveiller. Le manifeste rend la validation indépendante d’une réponse HTTP perdue et le registre permet d’arrêter le traitement sans perdre la corrélation.

## 7. Preuves de DE-01

Quatre sous-agents Cloud ont été mobilisés sur les missions d’architecture data, sécurité, DevOps et tests. L’outil de session lance des sous-agents génériques avec une mission explicite. Le chargement natif des quatre profils TOML correspondants dans cette session reste non établi.

La revue indépendante de sécurité a confirmé le périmètre et précisé les contrôles de droits et d’URL de suivi.

La suite existante exécutée avec `.venv/bin/python -m pytest -q` a réussi sur Python 3.14.10 avec 486 tests. Les essais distants Fabric et Power BI restent à effectuer dans les lots autorisés. Les tests de la section 4 constituent les critères des lots d’implémentation.
