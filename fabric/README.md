# Microsoft Fabric

Artefacts exécutés dans le workspace Fabric (Lakehouse, Spark).
Ils ne sont pas lancés par les tests locaux : seule la logique
équivalente, écrite en Python dans `src/`, est testée ici.

## Chaîne cible

```
Agent -> Parquet (data/fabric_export/audit/*_structured.parquet, après chaque exécution)
      -> Fabric Files (Files/audit/)
      -> Lakehouse Delta (pipeline_runs, pipeline_steps)
      -> vue pipeline_observability
      -> Semantic Model -> Power BI
```

## Contenu

- `notebooks/load_audit_tables.py` : notebook d'origine, chargement complet
  (overwrite) et création de la vue.
- `notebooks/incremental_load_audit_tables.py` : chargement incrémental
  (anti-join sur `run_id`, puis sur `run_id` + `step_order`). Logique
  testée localement via `src/fabric/incremental_load.py`
  (`tests/test_fabric_incremental_load.py`). La source est convertie au type
  de la table existante avant l'ajout. Le 2026-09-27, après une exécution
  interrompue (étapes écrites, runs en échec), le passage suivant a ajouté les
  3 runs manquants sans dupliquer les 15 étapes déjà écrites : 4 runs et
  22 étapes au total (rattrapage confirmé dans Fabric).
  Exécuté dans Fabric le 2026-09-24 : crée les tables Delta
  `pipeline_runs` et `pipeline_steps` et la vue `pipeline_observability`
  (type VIEW confirmé). Seconde exécution : aucun `run_id` en double dans
  `pipeline_runs` (idempotence confirmée dans Fabric).
- `sql/pipeline_observability.sql` : vue d'observabilité (volumes, décisions,
  succès, échecs, taux, durée moyenne). Le notebook incrémental en embarque
  une copie exacte. `tests/test_fabric_observability_view.py` exécute ce SQL
  dans SQLite et vérifie qu'il donne les mêmes KPI que
  `calculate_pipeline_kpis()`, y compris sur une table vide.
- `sql/pipeline_step_observability.sql` : vue par étape (exécutions, échecs,
  taux de succès, durée moyenne). Une étape réussie est une étape terminée
  sans erreur ; la durée moyenne reste NULL tant qu'aucune durée n'est
  connue. Même vérification SQLite contre `calculate_step_kpis()`.
  Exécutée dans Fabric le 2026-09-25 : 7 étapes, durées moyennes renseignées
  (colonnes d'horodatage ajoutées à `pipeline_steps` par `mergeSchema`).
- `notebooks/load_gold_tables.py` : chargement des tables Gold d'un dataset
  depuis `Files/gold/<dataset>/` (manifeste + Parquet). Chaque table est
  remplacée par sa dernière version vérifiée, le nombre de lignes est
  contrôlé, le chargement est tracé dans `gold_loads` et un run déjà chargé
  n'est pas rechargé. Les fichiers sont préparés par
  `src/fabric/gold_export.export_gold_for_fabric()` (exécution SUCCESS
  uniquement) dans `data/fabric_export/gold/<dataset>/`. Logique testée
  localement (`tests/test_fabric_gold_export.py`).
  Exécuté dans Fabric le 2026-09-24 pour le dataset `sales` : tables
  `fact_sales`, `dim_customer`, `dim_product`, `sales_by_product` et
  `sales_summary` créées, valeurs conformes (CA 3 110, quantité 12, 5 lignes).
  Table `gold_loads` confirmée le 2026-09-25 : 5 lignes, une par table, même
  `run_id`. Seconde exécution le 2026-09-25 : « Run … déjà chargé : aucune
  table modifiée » (idempotence confirmée dans Fabric).

## Simulation locale OneLake (DE-02)

Cet exemple vérifie un fichier synthétique en mémoire dans un périmètre exact.
Le simulateur utilise des doubles Python sans clé ni réseau.

```python
from src.fabric.simulation import FabricScope, LocalArtifactStore, simulate_read

scope = FabricScope("tenant-test", "workspace-test", "lakehouse-test", "ventes")
store = LocalArtifactStore(
    {scope: {"exemple.bin": b"export synthetique"}},
    allowed_scope=scope,
)
assert simulate_read(store, scope, "exemple.bin") == b"export synthetique"
```

`simulate_read` contrôle les métadonnées, la taille et l’empreinte SHA-256.
`RetryPolicy` borne les tentatives et l’échéance des lectures transitoires.
Les doubles de jobs et de journal vivent en mémoire pour la durée de la
simulation. Les contrats et le plan de vérification figurent dans la
[spécification DE-01](../docs/specifications/DE-01-integration-fabric.md).

## Transfert simulé OneLake (DE-03)

Cet exemple publie un export Parquet synthétique en mémoire. Le second appel
vérifie le manifeste et réutilise l’objet déjà publié.

```python
import pyarrow as pa
import pyarrow.parquet as pq

from src.fabric.simulation import FabricScope
from src.fabric.transfer import LocalTransferStore, transfer_export
from src.fabric.transfer_manifest import ExportArtifact

scope = FabricScope("tenant-test", "workspace-test", "lakehouse-test", "ventes")
store = LocalTransferStore(allowed_scope=scope)
buffer = pa.BufferOutputStream()
pq.write_table(pa.table({"montant": [10, 20]}), buffer)
artifact = ExportArtifact("ventes", buffer.getvalue().to_pybytes(), 2, {"montant": 30})

first = transfer_export(store, scope, "run-test", "v1", (artifact,), approved=True)
second = transfer_export(store, scope, "run-test", "v1", (artifact,), approved=True)

assert first.status == "PUBLISHED"
assert second.status == "RECONCILED"
assert first.manifest_sha256 == second.manifest_sha256
```

Le simulateur limite la taille de l’export Parquet encodé et le nombre de
fichiers. Il borne les tentatives par opération sous une échéance globale.
Une publication interrompue au moment de la vérification peut apparaître dans
le journal sous `PUBLICATION_UNCERTAIN`. Une nouvelle exécution avec les mêmes
données vérifie alors le manifeste et les objets déjà présents. Le pilote
distant devra mesurer les octets cumulés et limiter chaque appel de transport.
Voir le [cadrage DE-03](../docs/specifications/DE-03-transfert-onelake.md).

## Adaptateur de transfert OneLake (DE-03)

`OneLakeTransferStore` implémente le contrat de `transfer_export` avec un
transport Blob injectable. Les tests reproduisent l’envoi et la relecture du
Parquet, la publication du manifeste en dernier et la reprise après
interruption. Ils s’exécutent avec connexions bloquées.

```bash
python -m pytest -q tests/test_onelake_transfer.py
```

Le transport `CurlBlobTransport` requiert curl 8.4.0 ou ultérieur. Il reçoit un
jeton Storage obtenu par l’appelant dans le tenant approuvé. Le pilote réel
devra vérifier le compte et le tenant avant de demander le jeton avec
Azure CLI. Le jeton passe par l’entrée standard de curl. L’adaptateur fixe
l’hôte Blob OneLake, le workspace, le Lakehouse, le dataset et le run.
Il traduit `Files/de03/<dataset>/<run>/…` vers
`Files/de03-pilote/<dataset>/<run>/…`. Les dossiers du run et `objects/`
doivent exister avant l’envoi.

Chaque création utilise `If-None-Match: *`. Les écritures exigent
`write_approved=True` pour le stockage et `approved=True` pour le transfert.
Les limites par défaut sont de 32 appels, 8 Mio pour les corps envoyés et reçus,
10 secondes par requête et 120 secondes au total. Après une réponse
interrompue, la consommation de réception est estimée par excès. Ces mesures
portent sur les corps applicatifs.

Un rejet de la précondition ou un statut de création non probant marque
`UNVERIFIED_WRITE`. Il bloque la reprise dans le même adaptateur et dans les
exécutions qui réutilisent le journal du run. Avant un essai réel, conserver
cette preuve entre sessions et soumettre tout run dans cet état à inspection
humaine. Pour le stockage distant, les limites et cette procédure de reprise
restent à vérifier sur un export Parquet dans le périmètre autorisé.

## Dépannage

- **Fichier remplacé dans `Files/` mais ancien schéma lu** : une session Spark
  qui a déjà lu un fichier peut garder son ancien schéma en cache, tout en
  lisant les nouvelles lignes (constaté le 2026-09-27 : `duration_seconds`
  lu en `long` au lieu de `double`). Arrêter la session du notebook avant de
  relire des fichiers remplacés.
- **`DELTA_FAILED_TO_MERGE_FIELDS`** : la source et la table Delta typent une
  colonne différemment. Le notebook d'audit convertit désormais la source au
  type de la table ; vérifier aussi que les fichiers déposés sont les derniers
  exports.
- **Exporter les audits après les exécutions** : un export fait avant les runs
  est vide et n'ajoute rien.
- **Dimensions écrasées entre datasets** (avant le 2026-09-28) : `dim_customer`,
  `dim_product` et `dim_date` n'étaient pas préfixées par le dataset, et le
  chargement d'un dataset remplaçait celles du précédent. Elles se nomment
  désormais `<dataset>_dim_<entité>` ; les anciennes tables `dim_customer`,
  `dim_product` et `dim_date` ne sont plus alimentées et peuvent être
  supprimées du Lakehouse. Confirmé dans Fabric le 2026-09-28 : 8 tables
  `ventes_2025_2026_*` (dont les 3 dimensions préfixées), anciennes tables
  supprimées.

## Validations des tables Gold `ventes_2025_2026`

Le 2026-09-28, après retraitement avec la règle « commandes annulées
exclues », `ventes_2025_2026_summary` vaut dans Fabric : `total_sales`
811 954,17, `total_quantity` 3 304, `avg_unit_price` 243,0021,
`number_of_lines` 1 375, identique au calcul fait sur le fichier source hors
`status = CANCELLED`. `gold_loads` trace 3 runs de 9 tables pour ce dataset.

## Validations des tables Gold `sales` (Adventure Works)

Le 2026-09-28, `data/samples/sales.csv` (32 718 lignes, sans colonne de
montant) : `sales_summary` vaut dans Fabric `total_sales` 20 928 022,43
(chiffre d'affaires dérivé `quantity × unit_price`, sans arrondi par ligne),
`total_tax_amount` 1 674 241,85, `total_quantity` 32 718, `avg_unit_price`
639,6486, `number_of_lines` 32 718, identique au calcul fait sur le fichier
source. Piège rencontré : un dépôt dans `Files/gold/sales/` qui garde
l'ancien `manifest.json` fait répondre au notebook « Run … déjà chargé » ;
vider le dossier avant de déposer le nouvel export.
