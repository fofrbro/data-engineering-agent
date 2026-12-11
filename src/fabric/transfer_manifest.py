"""Préparation locale d’un manifeste déterministe pour un export vérifié."""

import json
import math
from collections.abc import Iterator, Mapping
from dataclasses import asdict, dataclass, field, replace
from hashlib import sha256

import pyarrow as pa
import pyarrow.parquet as pq

from src.fabric.simulation import FabricScope, _validate_segment


@dataclass(frozen=True)
class ExportArtifact:
    table_name: str
    content: bytes
    expected_rows: int
    expected_totals: Mapping[str, int | float] = field(default_factory=dict)


@dataclass(frozen=True)
class PreparedExport:
    manifest: bytes
    objects: dict[str, bytes]


def _validate_declaration(artifact: ExportArtifact) -> None:
    _validate_segment(artifact.table_name)
    if type(artifact.content) is not bytes:
        raise ValueError("Le contenu de l’export doit être un instantané en octets.")
    if type(artifact.expected_rows) is not int or artifact.expected_rows < 0:
        raise ValueError("Le nombre de lignes attendu doit être un entier positif ou nul.")
    for name, value in artifact.expected_totals.items():
        _validate_segment(name)
        if type(value) is int or (type(value) is float and math.isfinite(value)):
            continue
        raise ValueError(f"Total attendu invalide pour la colonne {name}.")


def _values(parquet: pq.ParquetFile, column: str) -> Iterator[int | float]:
    for batch in parquet.iter_batches(columns=[column]):
        if batch.schema.names != [column]:
            raise ValueError(f"Projection Parquet ambiguë pour la colonne {column}.")
        for value in batch.column(0).to_pylist():
            if value is None or (type(value) is float and not math.isfinite(value)):
                raise ValueError(f"Valeur nulle ou non finie dans la colonne {column}.")
            yield value


def _verify_totals(parquet: pq.ParquetFile, totals: Mapping[str, int | float]) -> None:
    schema = parquet.schema_arrow
    for name, expected in totals.items():
        if schema.get_field_index(name) == -1:
            raise ValueError(f"Colonne d’agrégat absente du Parquet : {name}.")
        column_type = schema.field(name).type
        values = _values(parquet, name)
        if pa.types.is_integer(column_type):
            actual = sum(values)
        elif pa.types.is_floating(column_type):
            actual = math.fsum(values)
        else:
            raise ValueError(f"Colonne d’agrégat non numérique : {name}.")
        if actual != expected:
            raise ValueError(f"Somme Parquet différente du total attendu : {name}.")


def _inspect(artifact: ExportArtifact) -> list[dict]:
    try:
        parquet = pq.ParquetFile(pa.BufferReader(artifact.content))
        schema = parquet.schema_arrow
        if len(set(schema.names)) != len(schema.names):
            raise ValueError("Le Parquet contient des colonnes de même nom.")
        if parquet.metadata.num_rows != artifact.expected_rows:
            raise ValueError("Nombre de lignes Parquet différent du nombre attendu.")
        rows = sum(batch.num_rows for batch in parquet.iter_batches())
        if rows != artifact.expected_rows:
            raise ValueError("Nombre de lignes décodées différent du nombre attendu.")
        _verify_totals(parquet, artifact.expected_totals)
    except (pa.ArrowException, OSError, OverflowError) as exc:
        raise ValueError(f"Parquet ou agrégat illisible pour {artifact.table_name}.") from exc
    return [
        {"name": column.name, "type": str(column.type), "nullable": column.nullable}
        for column in schema
    ]


def prepare_export(
    scope: FabricScope,
    run_id: str,
    contract_version: str,
    artifacts: tuple[ExportArtifact, ...],
    *,
    max_bytes: int,
    max_files: int,
) -> PreparedExport:
    """Vérifie tout le lot avant de produire le manifeste et les objets à publier."""

    _validate_segment(run_id)
    _validate_segment(contract_version)
    if type(max_files) is not int or max_files < 1:
        raise ValueError("La limite de fichiers doit être un entier strictement positif.")
    if type(max_bytes) is not int or max_bytes < 1:
        raise ValueError("La limite d’octets doit être un entier strictement positif.")
    if not 1 <= len(artifacts) <= max_files:
        raise ValueError("Nombre de fichiers hors des limites autorisées.")
    artifacts = tuple(
        replace(artifact, expected_totals=dict(artifact.expected_totals))
        for artifact in artifacts
    )
    for artifact in artifacts:
        _validate_declaration(artifact)
    if len({artifact.table_name for artifact in artifacts}) != len(artifacts):
        raise ValueError("Deux artefacts déclarent la même table.")
    if sum(len(artifact.content) for artifact in artifacts) > max_bytes:
        raise ValueError("Taille cumulée des fichiers supérieure à la limite autorisée.")

    tables = []
    objects = {}
    for artifact in sorted(artifacts, key=lambda entry: entry.table_name):
        schema = _inspect(artifact)
        digest = sha256(artifact.content).hexdigest()
        path = f"objects/{digest}"
        tables.append(
            {
                "table_name": artifact.table_name,
                "file": path,
                "size_bytes": len(artifact.content),
                "sha256": digest,
                "schema": schema,
                "rows": artifact.expected_rows,
                "totals": dict(artifact.expected_totals),
            }
        )
        objects[path] = artifact.content

    manifest = json.dumps(
        {
            "version": 1,
            "scope": asdict(scope),
            "run_id": run_id,
            "contract_version": contract_version,
            "tables": tables,
        },
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return PreparedExport(manifest, objects)
