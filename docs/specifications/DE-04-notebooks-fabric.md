# DE-04 — Simulation du lancement et du suivi d’un notebook

Le premier lot simule la soumission et le suivi d’un notebook dans un périmètre exact. Le lancement requiert une approbation. Le journal enregistre une tentative avant la soumission, puis relie le run à l’identifiant du job. Les appels suivants relisent cet identifiant et évitent toute seconde soumission. [Plan d’action](../plan-action-codex.md)

## Comportement vérifié

| Situation | Résultat |
| --- | --- |
| Approbation absente ou notebook hors périmètre | Le runner ne reçoit aucun appel. |
| Soumission confirmée | Le journal fixe la corrélation entre le notebook, le run et le job. |
| Réponse de soumission perdue | La recherche reprend le seul job correspondant exactement. Sans résultat, le run reste `SUBMISSION_UNKNOWN`. Des résultats multiples ou inexacts provoquent un arrêt. |
| Refus explicite de soumission | L’état `SUBMISSION_REJECTED` est conservé et la relance ne soumet rien. |
| Suivi temporairement indisponible | Les lectures respectent le nombre maximal d’observations, l’échéance et le délai demandé par une erreur transitoire. La reprise utilise le même job. |
| Suivi terminé | Le résultat `SUCCEEDED`, `FAILED` ou `CANCELLED` reste associé au job et est réutilisé à la relance. |
| Exécution concurrente | Le verrou du journal empêche un autre appel de soumettre ou d’observer simultanément pour ce notebook. |

## Exemple reproductible

```python
from src.fabric.notebook_orchestration import LocalNotebookJournal, run_notebook
from src.fabric.notebook_simulation import LocalNotebookRunner, NotebookTarget
from src.fabric.simulation import FabricScope

target = NotebookTarget(
    FabricScope("tenant-test", "workspace-test", "lakehouse-test", "ventes"),
    "notebook-test",
)
journal = LocalNotebookJournal(allowed_target=target)
runner = LocalNotebookRunner(
    allowed_target=target,
    statuses=("PENDING", "SUCCEEDED"),
    lose_submit_response=True,
)
first = run_notebook(runner, journal, target, "run-test", approved=True)
second = run_notebook(runner, journal, target, "run-test", approved=True)

assert first.status == "SUCCEEDED"
assert first == second
events = journal.history(target, "run-test")
assert sum(event.stage == "SUBMISSION_STARTED" for event in events) == 1
assert any(event.stage == "SUBMISSION_UNKNOWN" for event in events)
```

Le runner et le journal utilisent des doubles en mémoire. Le verrou protège les appels qui partagent ce journal dans un processus. L’horloge borne les observations et les pauses. Un futur transport devra aussi borner la durée de chaque appel.

## Suite avant un essai Fabric

Conserver la réservation de soumission et la corrélation dans un journal durable partagé entre processus. Côté Fabric, valider le workspace, le notebook, l’hôte et le chemin de toute référence de suivi avant émission d’un jeton. Confirmer comment un lancement dont la réponse se perd peut être relié au run sans se fonder uniquement sur son heure. En l’absence de preuve exacte, garder l’état incertain et demander une intervention. Le déclenchement dans le workspace de test et toute annulation nécessitent un périmètre approuvé. [API des notebooks Fabric](https://learn.microsoft.com/fr-fr/fabric/data-engineering/notebook-public-api) · [Planificateur de jobs Fabric](https://learn.microsoft.com/fr-fr/rest/api/fabric/core/job-scheduler)

## Exercice DP-700

Un notebook a peut-être déjà démarré, mais le délai de la requête est dépassé avant la réponse. Quel événement faut-il consigner ? Quelle preuve permet de reprendre le suivi ? Expliquez pourquoi l’absence d’un résultat de recherche ne suffit pas à autoriser une seconde soumission.
