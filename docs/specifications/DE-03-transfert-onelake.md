# DE-03 — Transfert synthétique et reprise OneLake

Le lot vise à déposer un petit export sous un préfixe OneLake de test et à le rendre consommable après vérification. Le lot local peut être développé et vérifié avant l’essai distant. L’essai réel requiert une autorisation d’écriture distincte et un dossier synthétique dédié. [Spécification DE-01](DE-01-integration-fabric.md)

## Contrat de publication

1. Figer les fichiers d’un run validé. Préparer un manifeste versionné et déterministe contenant le périmètre, le dataset, le run, la version de contrat et, par table, le chemin relatif, la taille, le SHA-256, le schéma, le nombre de lignes et les agrégats attendus. Conserver les horodatages d’exécution dans le journal afin que la même entrée produise le même manifeste à la reprise.
2. Sous `Files/de03/<dataset>/<run_id>/`, utiliser des objets immuables par empreinte. Vérifier la clé et les chemins avant tout accès. Vérifier les lignes et agrégats sur l’export figé, puis la taille et le SHA-256 des objets relus avant publication. Les lecteurs découvrent les objets à partir de `manifest.json`.
3. Publier le manifeste d’un seul geste, uniquement si son chemin est absent. Une lecture du manifeste existant et la vérification des objets établissent une reprise réussie quand le contenu est identique. Un manifeste différent pour le même run est un conflit. Après un délai dépassé ou une réponse perdue, relire et réconcilier avant toute nouvelle tentative.
4. Journaliser le run, les transitions, le nombre de tentatives, les octets et le résultat. Appliquer les limites à la préparation et pendant les lectures et écritures. Pour le premier pilote, proposer un seul fichier synthétique de 1 Mio au plus, trois tentatives au maximum dans une échéance globale de deux minutes. Ces seuils sont des paramètres proposés pour le pilote.

## Preuves attendues

| Situation | Résultat observable |
| --- | --- |
| Interruption avant le manifeste | Les objets partiels restent hors de la découverte par manifeste. La reprise vérifie les objets présents et termine avec un seul manifeste. |
| Réponse perdue après publication | Le manifeste identique et ses objets permettent de déclarer le succès sans nouvelle publication. |
| Deux publications concurrentes du même run | Un seul manifeste final. Un contenu identique se réconcilie. Un contenu différent produit un conflit sans écrasement. |
| Artefact altéré, hors périmètre ou au-delà des limites | Échec audité avant publication. Les erreurs d’autorisation arrêtent le traitement. |
| Mise en pause du pilote | Suspendre les nouvelles publications et préserver les runs déjà validés. Examiner le staging orphelin et autoriser son nettoyage séparément. |

## Expérience locale reproductible

Dans un répertoire temporaire, publier un manifeste complet par création exclusive d’un lien vers le fichier préparé. Les fichiers candidats sont fermés avant la publication et leur contenu reste intact après la création du lien physique. Cette expérience vérifie la visibilité et l’absence d’écrasement. La durabilité après un arrêt brutal de la machine reste hors de cet essai.

```python
import json
import os
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

with TemporaryDirectory() as folder:
    run = Path(folder)
    objects = run / "objects"
    objects.mkdir()
    target = run / "manifest.json"

    def prepare(name, payload):
        digest = sha256(payload).hexdigest()
        artifact = objects / digest
        artifact.write_bytes(payload)
        manifest = {"version": 1, "file": f"objects/{digest}", "sha256": digest}
        candidate = run / name
        candidate.write_text(json.dumps(manifest, sort_keys=True))
        assert sha256(artifact.read_bytes()).hexdigest() == manifest["sha256"]
        return candidate

    def publish(candidate):
        try:
            os.link(candidate, target)
        except FileExistsError:
            if target.read_bytes() == candidate.read_bytes():
                return "reconciled"
            return "conflict"
        return "published"

    first = prepare("first.json", b"id,montant\n1,10\n")
    second = prepare("second.json", b"id,montant\n1,20\n")
    assert not target.exists()
    print("Interruption avant publication : aucun manifeste visible")

    start = Barrier(2)

    def publish_concurrently(candidate):
        start.wait()
        return publish(candidate)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(publish_concurrently, [first, second]))
    assert sorted(results) == ["conflict", "published"]
    winner = first if results[0] == "published" else second
    assert target.read_bytes() == winner.read_bytes()
    assert publish(winner) == "reconciled"
    assert target.read_bytes() == winner.read_bytes()
    print("Concurrence : un manifeste publié, un conflit, reprise sans réécriture")
```

## Essai distant à autoriser

L’adaptateur évaluera d’abord `Put Blob` avec `If-None-Match: *` et un corps complet en une seule requête. La documentation Azure décrit cette précondition. La parité OneLake précise que certains en-têtes peuvent être rejetés ou ignorés. Sur le dossier autorisé, deux créations concurrentes avec des contenus distincts devront donner une seule création et une relecture des octets intacts. Un en-tête rejeté, deux écritures acceptées ou une divergence à la relecture arrêtent l’essai. [Parité OneLake](https://learn.microsoft.com/fr-fr/fabric/onelake/onelake-api-parity) · [Conditions Azure Blob](https://learn.microsoft.com/en-us/rest/api/storageservices/specifying-conditional-headers-for-blob-service-operations)

Utiliser une identité d’écriture distincte avec `Read` sur l’élément et un rôle OneLake `ReadWrite` limité au dossier synthétique, si ce périmètre est pris en charge. Ce droit permet aussi la suppression dans le dossier. Le pilote autorise uniquement la création conditionnelle et la relecture. Le test de refus d’écriture utilise un second chemin synthétique explicitement inclus dans l’autorisation d’essai, hors du rôle d’écriture prévu. Choisir un nom inédit et une création conditionnelle, car une permission trop large pourrait créer l’objet témoin. Consigner le périmètre, la limite de durée, la limite d’octets et le résultat sans identifiants réels. [Modèle de permissions Microsoft](https://learn.microsoft.com/fr-fr/fabric/onelake/security/data-access-control-model)

## Exercice DP-700

Un transfert écrit l’artefact, puis s’arrête avant le manifeste. Lors du second passage, la réponse à la publication se perd. Dessiner ce que le lecteur voit à chaque étape et indiquer les deux preuves à relever pour conclure à une reprise réussie. La prochaine étape de développement est le moteur local de transfert, avec injection de ces deux pannes dans les tests.
