# Plan d'action — reprise par Codex (10 décembre 2026)

## Mandat et périmètre
Ce document synthétise les décisions de pilotage et l'audit statique effectués avant la reprise. Le dépôt Data Engineering est public ; aucun renseignement client ou personnel ne doit y être ajouté. L'équipe Codex prend en charge le Data Engineering et, dans un périmètre distinct, le RAG professionnel. L'école Xaraclass reste sous la responsabilité de l'équipe Claude ; ne pas intervenir sur ce produit. L'assistant des textes officiels est en R&D, hors de la priorité immédiate. La préparation DP-700 reste une activité pédagogique menée avec le mainteneur dans ChatGPT.

## État de départ vérifié
- La PR #1 d'initialisation a été fusionnée dans main (dfc632a). Les sept profils sont présents. Lire docs/rapport-initialisation.md : 486 tests réussis sous Python 3.14.10, découverte des sept profils via CLI et sondes simulées, deux sous-agents Cloud mobilisés ; exécution effective de chacun des profils nommés sur service distant non démontrée.
- Le dépôt dispose de GitHub Actions et de tests. main apparaît non protégée dans la lecture GitHub du 10/12/2026. La protection obligatoire reste à faire valider par le mainteneur.
- Pipeline existant : découverte, profilage, sémantique, contrats versionnés, décisions INGEST/QUARANTINE/REJECT, Bronze/Silver/Gold, vérification, analyse et audit. Le LLM propose et le code décide ; conserver l'approbation humaine.
- Fabric : exports Parquet générés automatiquement ; transfert et lancement des notebooks restent des étapes externes dans la documentation. Les résultats Delta et Power BI historiques sont documentés dans fabric/README.md et powerbi/README.md ; ne pas les présenter comme des tests actuels.

## Première mission — DE-01 : spécification Fabric/OneLake
Lire AGENTS.md, README.md, docs/reprise.md, docs/roadmap.md, docs/rapport-initialisation.md et fabric/README.md. L'orchestrateur mobilise architecte-data, securite, devops et testeur pour des analyses indépendantes compatibles avec les permissions de la session ; vérifier et consigner les rôles réellement chargés, sans refaire toute l'initialisation. Si la délégation personnalisée est indisponible, le signaler et continuer l'analyse.

Livrable : docs/specifications/DE-01-integration-fabric.md, plus mise à jour des documents de reprise et journal. Sur une branche dédiée, documenter :
1. Inventaire des exports, notebooks et mécanismes de vérification actuels, avec références fichier/ligne.
2. Choix d'API et d'authentification Microsoft, droits minimaux, distinction entre OneLake et API Fabric, prérequis de capacité/tenant et documentation officielle datée. Ne pas supposer que le compte dispose d'une capacité Fabric active.
3. Interfaces Python et mode simulation sans clé, manifestes, traçabilité, idempotence, contrôle des nombres de lignes et agrégats, reprise après échec partiel, limites de volume, coûts, temporisation et arrêt.
4. Plan de tests : authentification simulée, refus d'accès, échec réseau, réessai, transfert incomplet, doublon, dataset isolé, absence d'action externe non autorisée ; critères vérifiables.
5. Contrôles de sécurité et proposition de protection de main à valider côté GitHub. Pas de modification des règles sans accord.
6. Découpage en lots d'implémentation et retour arrière ; mapping aux compétences DP-700 (ingestion, orchestration, sécurité, monitoring, optimisation).
7. Faire relire la spécification, traiter les objections et ouvrir une PR de documentation pour validation. Pas de code d'intégration ni de déploiement dans DE-01.

## Suite ordonnée (après validation de DE-01)
- DE-02 : adaptateur simulé, tests, accès en lecture seule à un workspace de test si autorisé.
- DE-03 : transfert de petits exports synthétiques vers OneLake, vérification et reprises idempotentes.
- DE-04 : déclenchement contrôlé des notebooks et suivi d'exécution ; audit et validation de bout en bout.
- DE-05 : sécurité du mode professionnel, authentification réelle, isolation des utilisateurs, approbateur authentifié, limites de requêtes et mémoire ; préserver les restrictions de la démo publique.
- DE-06 : sources SQL/API, ingestion incrémentale, plus grands volumes ; validation sémantique des chiffres et anonymisation à renforcer.
- DE-07 : observabilité, RTI (Eventstream, Eventhouse, KQL, Activator), puis automatisation Power BI si techniquement justifiée.
- Garder le workflow CI et les tests existants ; aucune fusion ou action de production non approuvée.

## Rythme et pédagogie
Chaque tâche : spécification, développement, tests, revue indépendante, PR, validation humaine, déploiement autorisé. Le travail de formation DP-700 ne doit pas être délégué aux agents : pour chaque lot, proposer au mainteneur un exercice, des questions de raisonnement et une explication des décisions techniques. Ne jamais publier ses réponses ou scores personnels. Ne pas assimiler un projet fonctionnel à la réussite de la certification.

## Fin de session
Mettre à jour docs/reprise.md et docs/journal.md avec état réel, liens PR/commits, preuves de test, limites, blocages, prochaine tâche précise. Ne pas inventer de résultats. L'orchestrateur ne doit pas demander de redéfinir toute la stratégie à chaque session.
