# Feuille de route technique

| Priorité | Chantier | Critère de réussite |
|---|---|---|
| P0 | Protection de main et CI | Revue et test obligatoires avant fusion (réglages GitHub à valider par le mainteneur) |
| P0 | Intégration Fabric : spécification et simulation | Authentification minimale, interfaces testables sans clé, décisions explicites et audit |
| P1 | OneLake : lecture puis export contrôlé | Validation sur données synthétiques ; erreurs et reprises testées |
| P1 | Notebooks et orchestration | Déclenchement en environnement de test, suivi d'état, reprise idempotente et journal |
| P1 | Sécurité du mode professionnel | Authentification réelle et isolation ; données et accès vérifiés |
| P2 | Sources SQL et API | Contrats et incrémentalité ; tests d'erreurs |
| P2 | Temps réel et observabilité | Scénario RTI synthétique, KQL, indicateurs, alertes et mesures |

Toute intégration réelle est précédée d'une spécification, de tests locaux et d'une autorisation sur les ressources concernées. Aucun calendrier ou résultat commercial n'est promis.
