# Reprise — Data Engineering Agent

## État initial (10 décembre 2026)
Le dépôt dispose d'une chaîne PLAN / VALIDATE / EXECUTE / VERIFY / AUDIT, d'une démo limitée aux exemples et de tests GitHub Actions. Le dernier contrôle pytest connu sur main (commit 2d6a64c) est réussi. Les expérimentations Fabric documentées dans fabric/README.md comprennent le chargement Delta incrémental et idempotent, la reprise après interruption et la vérification des agrégats. Ces résultats historiques n'ont pas été reproduits dans cette session.

## Prochain chantier
Spécifier une intégration OneLake/Fabric progressive : accès en lecture seule, environnement de test, authentification à privilèges minimaux, transfert de petits exports, déclenchement contrôlé des notebooks, suivi d'état et reprise sans doublon. Aucun accès cloud ni déploiement dans la PR d'initialisation.

## Équipe
Lire AGENTS.md et les définitions .codex/agents/. Vérifier leur découverte dans une session Codex compatible avant de considérer l'équipe opérationnelle. Les sous-agents héritent des permissions du parent ; une revue indépendante nécessite une session isolée en lecture seule.

## Vérification de l’initialisation
La configuration a été validée sur Codex CLI `0.172.0-alpha.2`. Les sept profils apparaissent dans l’outil de délégation du CLI quand la configuration du projet est chargée. Deux sous-agents Cloud ont été mobilisés et la suite locale a réussi avec 486 tests sous Python 3.14.10. Voir le [rapport d’initialisation](rapport-initialisation.md) pour les limites de la vérification.
