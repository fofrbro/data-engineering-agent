"""Amorce et vérifie l’acheminement de ventes synthétiques DE-07."""

import argparse
from collections.abc import Callable
from contextlib import AbstractContextManager, contextmanager, suppress
from getpass import GetPassWarning, getpass
from importlib.metadata import PackageNotFoundError, version
import json
import logging
from pathlib import Path
import re
import sqlite3
from uuid import uuid4
import warnings

from scripts.check_rti_replay import reference_deliveries
from src.fabric.private_sqlite import PrivateSqliteError, open_private_sqlite


_TABLE = "DE07_Livraisons_Brutes"
_UNKNOWN = "SUBMISSION_UNKNOWN"
_SUBMITTED = "SUBMITTED"
_PreparedSend = Callable[[str, list[dict], str], AbstractContextManager[Callable[[], None]]]


class PilotError(RuntimeError):
    """Arrêt du pilote avec un message dépourvu de données de connexion."""


def _records(phase: str, batch_id: str) -> list[dict]:
    records = []
    for index, delivery in enumerate(reference_deliveries(), start=1):
        event = delivery.event
        records.append({
            "batch_id": batch_id,
            "delivery_index": index,
            "event_id": event.event_id,
            "seq": event.seq,
            "sale_date": event.sale_date.isoformat(),
            "status": event.status,
            "amount_cents": event.amount_cents,
            "event_time": event.event_time.isoformat().replace("+00:00", "Z"),
            "received_at": delivery.received_at.isoformat().replace("+00:00", "Z"),
        })
    if phase == "preview":
        return [dict(records[0], event_id="schema-preview")]
    return records


def _open_state(directory: Path, *, create: bool = False):
    return open_private_sqlite(directory, database_name="eventstream.sqlite3", lock_name="eventstream.lock", create=create)


def _sas_connection() -> str:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            return getpass("Chaîne de connexion SAS Event Hub du point de terminaison de test : ").strip()
    except (EOFError, GetPassWarning):
        raise PilotError("Une saisie masquée dans un terminal interactif est requise.") from None


def _validate_connection(connection: str) -> None:
    parts = [part.partition("=") for part in connection.rstrip(";").split(";")]
    fields = {key: value for key, separator, value in parts if separator and value}
    if (len(parts) != 4 or len(fields) != 4 or not fields.get("SharedAccessKeyName")
            or not fields.get("SharedAccessKey") or any(char.isspace() for char in connection)
            or not re.fullmatch(r"sb://[a-z0-9-]+\.servicebus\.windows\.net/?", fields.get("Endpoint", ""))
            or not re.fullmatch(r"[A-Za-z0-9_-]+", fields.get("EntityPath", ""))):
        raise PilotError("Chaîne Event Hub incomplète ou au format inattendu.")


@contextmanager
def _prepare_sender(connection: str, records: list[dict], transport: str):
    if transport == "websocket":
        try:
            version("websocket-client")
        except PackageNotFoundError:
            raise PilotError(
                "Préparation arrêtée avant envoi · websocket · DEPENDENCY_MISSING. "
                "Installe websocket-client dans l’environnement Python du pilote."
            ) from None
    try:
        from azure.eventhub import EventData, EventHubProducerClient, TransportType
        from azure.eventhub.exceptions import AuthenticationError, ConnectError, ConnectionLostError, OperationTimeoutError
    except ImportError:
        raise PilotError("Installe azure-eventhub dans l’environnement Python du pilote.") from None

    transport_type = {"websocket": TransportType.AmqpOverWebsocket, "amqp": TransportType.Amqp}[transport]
    producer = None
    try:
        producer = EventHubProducerClient.from_connection_string(
            conn_str=connection, retry_total=0, auth_timeout=15, logging_enable=False,
            transport_type=transport_type,
        )
        # Le SDK ouvre le lien AMQP pour négocier la taille avant de créer le lot.
        batch = producer.create_batch(max_size_in_bytes=16_384)
        for record in records:
            event = EventData(json.dumps(record, separators=(",", ":")).encode("utf-8"))
            event.content_type = "application/json"
            batch.add(event)
    except Exception as error:
        if isinstance(error, AuthenticationError):
            code = "AUTHENTICATION_ERROR"
        elif isinstance(error, (OperationTimeoutError, TimeoutError)):
            code = "TIMEOUT"
        elif isinstance(error, (ConnectionLostError, ConnectError, OSError)):
            code = "CONNECTION_ERROR"
        else:
            code = "PREPARATION_ERROR"
        if producer is not None:
            with suppress(Exception):
                producer.close()
        raise PilotError(f"Préparation arrêtée avant envoi · {transport} · {code}.") from None
    try:
        yield lambda: producer.send_batch(batch, timeout=20)
    finally:
        with suppress(Exception):
            producer.close()


def probe_connection(
    transport: str, *, read_connection: Callable[[], str] = _sas_connection,
    prepare_sender: _PreparedSend = _prepare_sender,
) -> None:
    connection = read_connection()
    _validate_connection(connection)
    with prepare_sender(connection, [], transport):
        pass


def submit_once(
    directory: Path, phase: str, *,
    transport: str = "websocket",
    read_connection: Callable[[], str] = _sas_connection,
    prepare_sender: _PreparedSend = _prepare_sender,
) -> str:
    if phase not in ("preview", "send"):
        raise ValueError("Phase du pilote inconnue.")
    with _open_state(directory, create=True) as database:
        database.execute("""
            CREATE TABLE IF NOT EXISTS attempts (
                phase TEXT PRIMARY KEY, batch_id TEXT NOT NULL, status TEXT NOT NULL
            ) STRICT
        """)
        previous = database.execute("SELECT batch_id, status FROM attempts WHERE phase = ?", (phase,)).fetchone()
        if previous is not None:
            batch_id, status = previous
            raise PilotError(f"Tentative déjà enregistrée · lot {batch_id} · état {status}.")

        connection = read_connection()
        _validate_connection(connection)
        batch_id = f"de07-{phase}-{uuid4().hex}"
        records = _records(phase, batch_id)
        with prepare_sender(connection, records, transport) as send:
            with database:
                database.execute("INSERT INTO attempts VALUES (?, ?, ?)", (phase, batch_id, _UNKNOWN))
            print(f"Lot · {batch_id} · événements · {len(records)}", flush=True)
            try:
                send()
            except Exception:
                raise PilotError(f"État · {_UNKNOWN}. Vérifie le lot avant tout nouvel envoi.") from None
            with database:
                database.execute("UPDATE attempts SET status = ? WHERE phase = ?", (_SUBMITTED, phase))
    return batch_id


def _batch_id(directory: Path) -> str:
    with _open_state(directory) as database:
        attempt = database.execute("SELECT batch_id FROM attempts WHERE phase = 'send'").fetchone()
    if attempt is None:
        raise PilotError("Le journal ne contient aucun envoi des huit livraisons.")
    batch_id = attempt[0]
    if not re.fullmatch(r"de07-send-[0-9a-f]{32}", batch_id):
        raise PilotError("Identifiant du lot local invalide.")
    return batch_id


def _query(directory: Path) -> str:
    batch_id = _batch_id(directory)
    rows = []
    for row in _records("send", batch_id):
        rows.append(
            f'{row["delivery_index"]}, "{row["event_id"]}", {row["seq"]}, datetime({row["sale_date"]}), '
            f'"{row["status"]}", {row["amount_cents"]}, datetime({row["event_time"]}), datetime({row["received_at"]})'
        )
    values = ",\n    ".join(rows)
    return f'''let expected = datatable(delivery_index:long, event_id:string, seq:long, sale_date:datetime,
    status:string, amount_cents:long, event_time:datetime, received_at:datetime) [
    {values}
]
    | extend delivery_index = tostring(delivery_index), seq = tostring(seq), amount_cents = tostring(amount_cents);
let observed = {_TABLE}
    | where tostring(batch_id) == "{batch_id}"
    | project delivery_index = tostring(delivery_index), event_id = tostring(event_id), seq = tostring(seq),
        sale_date = todatetime(sale_date), status = tostring(status), amount_cents = tostring(amount_cents),
        event_time = todatetime(event_time), received_at = todatetime(received_at);
union (observed | extend reference = false), (expected | extend reference = true)
| summarize observed = countif(not(reference)), expected = countif(reference)
    by delivery_index, event_id, seq, sale_date, status, amount_cents, event_time, received_at
| summarize observed_rows = sum(observed), expected_rows = sum(expected), differences = countif(observed != expected)
| extend verdict = iff(observed_rows == 8 and expected_rows == 8 and differences == 0, "VALIDÉ", "ÉCART")
| project verdict, observed_rows, expected_rows, differences'''


def _alert_query(directory: Path) -> str:
    batch_id = _batch_id(directory)
    replay_path = Path(__file__).resolve().parents[1] / "fabric" / "kql" / "de07-replay.kql"
    replay_query = replay_path.read_text(encoding="utf-8")
    _, start, rest = replay_query.partition("// Calcul des fenêtres DE-07\n")
    calculation, end, _ = rest.partition("// Comparaison au rejeu Python\n")
    if not start or not end:
        raise PilotError("Le calcul des fenêtres DE-07 est introuvable.")
    return f'''let evaluation_times = dynamic([datetime(2026-01-03T10:12:00Z)]);
let deliveries = materialize({_TABLE}
    | where tostring(batch_id) == "{batch_id}"
    | project event_id = tostring(event_id), seq = tolong(seq), sale_date = todatetime(sale_date),
        status = tostring(status), amount_cents = tolong(amount_cents),
        event_time = todatetime(event_time), received_at = todatetime(received_at));
{calculation}observed
| project window_start, paid_count, paid_cents, cancelled_count, duplicate_count, conflict_count, late_count, alert
| order by window_start asc'''


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path)
    parser.add_argument("--transport", choices=("websocket", "amqp"), default="websocket")
    parser.add_argument("phase", choices=("preview", "send", "query", "alert-query", "probe"))
    args = parser.parse_args(argv)
    if args.phase != "probe" and args.state_dir is None:
        parser.error("--state-dir est requis pour preview, send, query et alert-query.")
    sdk_logger = logging.getLogger("azure.eventhub")
    sdk_logger.addHandler(logging.NullHandler())
    sdk_logger.propagate = False
    try:
        if args.phase == "probe":
            probe_connection(args.transport)
            print(f"CONNECTION_READY · {args.transport} · 0 événement envoyé")
        elif args.phase == "query":
            print(_query(args.state_dir))
        elif args.phase == "alert-query":
            print(_alert_query(args.state_dir))
        else:
            submit_once(args.state_dir, args.phase, transport=args.transport)
            print(f"État · {_SUBMITTED} · accusé du producteur reçu")
    except (PilotError, PrivateSqliteError) as error:
        parser.exit(1, f"Pilote arrêté · {error}\n")
    except (OSError, sqlite3.Error, KeyboardInterrupt):
        parser.exit(1, "Pilote arrêté · interruption ou erreur d’état local. Vérifie le lot avant tout nouvel envoi.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
