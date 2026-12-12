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

## Journal durable et reprise

`open_notebook_journal` ouvre un journal SQLite privé lié au tenant, au workspace, au Lakehouse, au dataset et au notebook. Le verrou Linux est conservé durant toute la session. Le moteur valide l’événement de tentative dans SQLite avant d’appeler le runner. Une relance réutilise le même répertoire. L’ouverture sans `create=True` refuse un journal absent.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from src.fabric.notebook_journal import open_notebook_journal
from src.fabric.notebook_orchestration import PollPolicy, run_notebook
from src.fabric.notebook_simulation import LocalNotebookRunner, NotebookTarget
from src.fabric.simulation import FabricScope

target = NotebookTarget(
    FabricScope("tenant-test", "workspace-test", "lakehouse-test", "ventes"),
    "notebook-test",
)
runner = LocalNotebookRunner(
    allowed_target=target, statuses=("PENDING", "RUNNING", "SUCCEEDED"),
)
policy = PollPolicy(max_observations=1)
with TemporaryDirectory() as folder:
    directory = Path(folder) / "notebook"
    with open_notebook_journal(directory, allowed_target=target, create=True) as journal:
        first = run_notebook(runner, journal, target, "run-test", approved=True, policy=policy)
    with open_notebook_journal(directory, allowed_target=target) as journal:
        resumed = run_notebook(runner, journal, target, "run-test", approved=True, policy=policy)
        events = journal.history(target, "run-test")

assert first.status == "PENDING"
assert resumed.status == "SUCCEEDED"
assert first.job_id == resumed.job_id
assert sum(event.stage == "SUBMISSION_STARTED" for event in events) == 1
```

Utiliser un seul journal canonique par cible. Le verrou exclut les autres processus qui ouvrent ce répertoire Linux. Des copies ou une recréation du journal ne coordonnent pas les soumissions entre elles. Après un arrêt de processus durant la soumission, le marqueur déjà enregistré provoque une recherche du job, jamais une nouvelle soumission.

## Corrélation disponible dans Fabric

| Preuve disponible | Décision |
| --- | --- |
| Réponse `202 Accepted` et en-tête `Location` | L’exemple officiel du planificateur fournit l’URL exacte du job avec workspace, item et identifiant d’instance. Vérifier l’origine HTTPS, la route et les identifiants attendus avant usage. Extraire et enregistrer le `jobInstanceId` avec le run, puis attendre la durée demandée par `Retry-After` avant la première lecture. |
| Identifiant d’instance conservé | Reprendre par **Get Item Job Instance** et vérifier au minimum `id`, `itemId` et le type attendu. Mapper les états documentés. Le statut `Deduped` signifie que cette invocation a été ignorée en présence d’une autre du même type. Il ne prouve ni le succès de notre run ni l’identité du job à suivre. |
| Réponse de soumission entièrement perdue | **List Item Job Instances** expose les identifiants d’instance, l’item, le type, les états, les dates et `rootActivityId`. Les schémas publics de lecture et de liste ne renvoient ni l’identifiant de run du client ni les paramètres transmis à la soumission. `rootActivityId` sert au traçage Microsoft et le contrat ne le relie pas à un identifiant fourni par le client. Même une seule entrée dans une fenêtre horaire est insuffisante. |
| Recherche sans preuve exacte | Conserver `SUBMISSION_UNKNOWN`. La liste est paginée et les historiques sont limités pour la plupart des types d’items. Une liste vide ne prouve pas l’absence du job. Toute indication issue des journaux ou d’un marqueur de corrélation devra être qualifiée avant d’autoriser une association. |

Vérification du 12 décembre 2026 à partir de la documentation et des schémas publics Microsoft. Le suivi réel devra borner chaque appel et désactiver les redirections authentifiées. Le lancement et l’annulation dans Fabric restent soumis à leur propre périmètre et à une autorisation. [Soumission](https://learn.microsoft.com/en-us/rest/api/fabric/core/job-scheduler/run-on-demand-item-job) · [Lecture d’un job](https://learn.microsoft.com/en-us/rest/api/fabric/core/job-scheduler/get-item-job-instance) · [Liste des jobs](https://learn.microsoft.com/en-us/rest/api/fabric/core/job-scheduler/list-item-job-instances) · [Schéma du planificateur](https://github.com/microsoft/fabric-rest-api-specs/blob/main/platform/swagger.json) · [Schémas de réponse](https://github.com/microsoft/fabric-rest-api-specs/blob/main/platform/definitions/platform.json)

## Adaptateur Fabric vérifié hors réseau

L’adaptateur `FabricNotebookRunner` utilise le contrat générique du planificateur. Le lancement vise uniquement `POST /v1/workspaces/{workspaceId}/items/{itemId}/jobs/RunNotebook/instances`. Le suivi vise `GET /v1/workspaces/{workspaceId}/items/{itemId}/jobs/instances/{jobInstanceId}`. Le type de job et les identifiants sont vérifiés dans la réponse. Le statut `Deduped` est rapporté séparément d’une réussite. Le transport curl limite les réponses à 64 Kio et utilise la destination HTTPS exacte. Le pilote demande un jeton Azure CLI pour la ressource `https://api.fabric.microsoft.com`, puis le transmet à curl par l’entrée standard. [Planificateur Fabric](https://github.com/microsoft/fabric-rest-api-specs/blob/main/platform/swagger.json)

Pour le lancement, la réponse `202` doit fournir un `Location` dans le périmètre et un `Retry-After` en secondes. Le journal enregistre ensemble l’identifiant du job et l’heure minimale de lecture. La migration SQLite ajoute ce champ aux anciens journaux sans supprimer leurs événements. Le suivi conserve également le délai annoncé par une limitation `429`.

Appelez l’adaptateur via `run_notebook` avec le journal du run. Le moteur transmet uniquement l’identifiant validé et conservé dans ce journal. Si la réponse de lancement est perdue ou inutilisable, le résultat reste `SUBMISSION_UNKNOWN`. L’adaptateur ne tente aucune corrélation à partir de la seule liste publique des jobs. Un refus explicite `401` ou `403` arrête la tentative. L’activation de la soumission est désactivée par défaut.

Le transport et les transitions ont été vérifiés avec des réponses simulées. La compatibilité de la route générique avec le notebook de test reste à établir lors d’un essai autorisé. La procédure précise le notebook, le compte, le nombre de lectures et les limites de délai. [Procédure du pilote](DE-04-pilote-notebook.md)

```bash
python -m pytest -q tests/test_fabric_notebook_adapter.py
```

## Exercice DP-700

Un notebook a peut-être déjà démarré, mais le délai de la requête est dépassé avant la réponse. Quel événement faut-il consigner ? Quelle preuve permet de reprendre le suivi ? Expliquez pourquoi l’absence d’un résultat de recherche ne suffit pas à autoriser une seconde soumission.
