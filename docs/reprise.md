# Reprise — Data Engineering Agent

## État initial (10 décembre 2026)
Le dépôt dispose d'une chaîne PLAN / VALIDATE / EXECUTE / VERIFY / AUDIT, d'une démo limitée aux exemples et de tests GitHub Actions. Le dernier contrôle pytest connu sur main (commit 2d6a64c) est réussi. Les expérimentations Fabric documentées dans fabric/README.md comprennent le chargement Delta incrémental et idempotent, la reprise après interruption et la vérification des agrégats. Ces résultats historiques n'ont pas été reproduits dans cette session.

## Prochain chantier
Spécifier une intégration OneLake/Fabric progressive : accès en lecture seule, environnement de test, authentification à privilèges minimaux, transfert de petits exports, déclenchement contrôlé des notebooks, suivi d'état et reprise sans doublon. Aucun accès cloud ni déploiement dans la PR d'initialisation.

## Équipe
Lire AGENTS.md et les définitions .codex/agents/. Vérifier leur découverte dans une session Codex compatible avant de considérer l'équipe opérationnelle. Les sous-agents héritent des permissions du parent ; une revue indépendante nécessite une session isolée en lecture seule.

## Vérification de l’initialisation
La configuration a été validée sur Codex CLI `0.172.0-alpha.2`. Les sept profils apparaissent dans l’outil de délégation du CLI quand la configuration du projet est chargée. Deux sous-agents Cloud ont été mobilisés et la suite locale a réussi avec 486 tests sous Python 3.14.10. Voir le [rapport d’initialisation](rapport-initialisation.md) pour les limites de la vérification.

## DE-01 — Spécification Fabric et OneLake

La [spécification DE-01](specifications/DE-01-integration-fabric.md) a été validée et fusionnée dans `codex/plan-action` au commit `9c503af`. [PR nº 2](https://github.com/fofrbro/data-engineering-agent/pull/2) La suite existante a réussi avec 486 tests sous Python 3.14.10. Quatre sous-agents Cloud génériques ont contribué. Les profils TOML correspondants et les accès Fabric distants restent à vérifier dans les environnements concernés.

## DE-02 — Simulation locale

La simulation lit un artefact synthétique et vérifie son périmètre exact, sa taille et son empreinte SHA-256. Les contrats et les doubles en mémoire couvrent le stockage, les jobs et le journal. Les lectures transitoires ont une échéance et un plafond de tentatives. Voir l’[exemple exécutable](../fabric/README.md#simulation-locale-onelake-de-02).

La suite complète a réussi avec 500 tests sous Python 3.14.10, dont 14 tests ciblés sur la simulation. Après validation du lot local, un essai en lecture requiert une autorisation distincte et l’identification du tenant, de la capacité, du workspace et du Lakehouse de test. Le pilote devra démontrer un accès au dossier synthétique, un refus sur un dossier voisin et des limites effectives de durée et d’octets côté transport. La simulation travaille sur des données en mémoire. Le journal en mémoire est limité à la session.

Exercice DP-700 à faire dans ChatGPT. Simuler une lecture qui reçoit une demande d’attente de trois secondes avec deux secondes restantes. Expliquer pourquoi le second appel est évité, quelle preuve consigner et comment distinguer ce cas d’un refus de permissions.

### Contrôle manuel dans Fabric et suite

Le contrôle manuel du 11 décembre a reproduit la lecture du fichier autorisé et le masquage du dossier témoin dans Fabric. Son lien a ouvert la liste **Files** sans afficher le fichier témoin. Il reste à comparer deux lectures directes via l’API OneLake avec la même identité de test et à relever le résultat de chacune, puis à vérifier les limites de lecture côté transport. [Journal DE-02](journal.md#2026-12-11--de-02-contrôle-manuel-dans-fabric) · [API OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-access-api)

Réutiliser ce scénario anonymisé comme premier cas d’évaluation du RAG professionnel dans son périmètre propre. La réponse attendue explique les droits d’élément et de dossier, cite la documentation Microsoft et distingue le masquage observé dans Fabric du refus API attendu. Dans l’exercice DP-700, demander au mainteneur pourquoi la lecture réussie du fichier autorisé avec cette même identité est nécessaire pour interpréter le résultat du témoin. [Sécurité OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/security/get-started-security)
