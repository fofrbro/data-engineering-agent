"""Probe conditional creation of a single synthetic JSON file in OneLake."""

import argparse
import json
import re
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, BrokenBarrierError
from time import monotonic
from uuid import UUID, uuid4

CANDIDATES = {"A": b'{"essai":"A"}', "B": b'{"essai":"B"}'}
CONFLICTS = {(409, "BlobAlreadyExists"), (412, "ConditionNotMet")}
MAX_RESPONSE_BYTES = 4096
MAX_REQUEST_SECONDS = 10
TOTAL_SECONDS = 120


class ProbeError(RuntimeError):
    """The pilot could not establish the expected behavior."""


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def code(self) -> str:
        value = self.headers.get("x-ms-error-code")
        if value is None:
            try:
                document = json.loads(self.body)
                if isinstance(document, dict):
                    error = document.get("error")
                    if isinstance(error, dict):
                        value = error.get("code")
            except (UnicodeDecodeError, json.JSONDecodeError):
                match = re.search(rb"<Code>([A-Za-z0-9_]{1,64})</Code>", self.body)
                if match:
                    value = match[1].decode("ascii")
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_]{1,64}", value):
            return value
        return ""

    def describe(self) -> str:
        return f"HTTP {self.status}" + (f" {self.code}" if self.code else "")


def run_probe(request: Callable[[str, bytes | None], HttpResponse]) -> str:
    before = request("GET", None)
    print(f"Contrôle initial · {before.describe()}", flush=True)
    if (before.status, before.code) != (404, "BlobNotFound"):
        raise ProbeError("Le contrôle initial n’a pas confirmé l’absence du fichier.")

    start = Barrier(2, timeout=2)

    def put(body: bytes) -> HttpResponse:
        try:
            start.wait()
        except BrokenBarrierError:
            raise ProbeError("Le départ simultané des créations a échoué.") from None
        return request("PUT", body)

    responses = {}
    uncertain = False
    with ThreadPoolExecutor(max_workers=2) as workers:
        requests = {workers.submit(put, body): label for label, body in CANDIDATES.items()}
        for finished in as_completed(requests):
            label = requests[finished]
            try:
                result = finished.result()
            except ProbeError:
                print(f"Création {label} · résultat indéterminé", flush=True)
                uncertain = True
            else:
                print(f"Création {label} · {result.describe()}", flush=True)
                responses[label] = result

    # A transport error can leave the file already created. Read once and report
    # what the service returned, without inferring which request succeeded.
    after = request("GET", None)
    print(f"Relecture · {after.describe()}", flush=True)
    if uncertain:
        raise ProbeError("Au moins une création reste incertaine. Conservez le résultat de la relecture.")
    if any(response.headers.get("x-ms-rejected-headers") for response in responses.values()):
        raise ProbeError("OneLake signale un en-tête rejeté sur une création.")
    winners = [label for label, response in responses.items() if response.status == 201]
    losers = [response for response in responses.values() if (response.status, response.code) in CONFLICTS]
    if len(winners) != 1 or len(losers) != 1:
        raise ProbeError("Les réponses ne démontrent pas une création unique avec conflit explicite.")
    winner = winners[0]
    if after.status != 200 or after.body != CANDIDATES[winner]:
        raise ProbeError("Le contenu relu ne correspond pas exactement à la création gagnante.")
    return winner


def remaining_time(deadline: float, limit: float) -> float:
    remaining = min(deadline - monotonic(), limit)
    if remaining <= 0:
        raise ProbeError("Échéance globale du pilote atteinte.")
    return remaining


def check_curl() -> None:
    try:
        result = subprocess.run(
            ["curl", "--disable", "--version"], capture_output=True, text=True, timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ProbeError("curl est indisponible.") from None
    version = re.match(r"curl (\d+)\.(\d+)\.(\d+)", result.stdout)
    if result.returncode or not version or tuple(map(int, version.groups())) < (8, 4, 0):
        raise ProbeError("curl 8.4.0 ou ultérieur est requis pour borner les réponses.")


def azure_cli(arguments: list[str], deadline: float) -> str:
    try:
        result = subprocess.run(
            ["az", *arguments],
            capture_output=True,
            text=True,
            timeout=remaining_time(deadline, 25),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ProbeError("Azure CLI indisponible ou délai dépassé.") from None
    if result.returncode or not result.stdout.strip():
        raise ProbeError("Azure CLI n’a pas confirmé la session ou délivré le jeton attendu.")
    return result.stdout.strip()


def request_one_file(
    url: str, token: str, method: str, body: bytes | None, deadline: float
) -> HttpResponse:
    with TemporaryDirectory(prefix="de03-") as directory:
        headers_file = Path(directory) / "headers"
        body_file = Path(directory) / "body"
        body_file.touch()
        seconds = remaining_time(deadline, MAX_REQUEST_SECONDS)
        command = [
            "curl", "--disable", "--config", "-", "--silent", "--show-error",
            "--proto", "=https", "--max-redirs", "0", "--retry", "0",
            "--max-time", str(seconds), "--max-filesize", str(MAX_RESPONSE_BYTES),
            "--suppress-connect-headers",
            "--request", method, "--header", "x-ms-version: 2021-12-02",
            "--dump-header", str(headers_file), "--output", str(body_file),
            "--write-out", "%{http_code}",
        ]
        if body is not None:
            command.extend([
                "--header", "x-ms-blob-type: BlockBlob",
                "--header", "If-None-Match: *",
                "--header", "Content-Type: application/json",
                "--data-binary", body.decode("ascii"),
            ])
        command.extend(["--url", url])
        try:
            result = subprocess.run(
                command,
                input=f'header = "Authorization: Bearer {token}"\n',
                capture_output=True,
                text=True,
                timeout=seconds,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise ProbeError(f"{method} interrompu avant confirmation.") from None
        if result.returncode or not re.fullmatch(r"[1-5][0-9]{2}", result.stdout):
            raise ProbeError(f"{method} interrompu ou réponse HTTP indisponible.")
        with body_file.open("rb") as response:
            payload = response.read(MAX_RESPONSE_BYTES + 1)
        if len(payload) > MAX_RESPONSE_BYTES:
            raise ProbeError("La réponse dépasse la limite de lecture.")
        headers = {}
        for line in headers_file.read_text(encoding="iso-8859-1").splitlines():
            if line.startswith("HTTP/"):
                headers.clear()
            name, separator, value = line.partition(":")
            if separator:
                key = name.lower()
                headers[key] = ", ".join(filter(None, (headers.get(key), value.strip())))
        return HttpResponse(int(result.stdout), headers, payload)


def azure_token(expected_user: str, tenant_id: UUID, deadline: float, *, resource: str) -> str:
    session = azure_cli([
        "account", "show", "--query", "{user:user.name,tenant:tenantId}", "-o", "json",
    ], deadline)
    try:
        identity = json.loads(session)
        session_matches = (
            expected_user and identity["user"].casefold() == expected_user.casefold()
            and UUID(identity["tenant"]) == tenant_id
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        session_matches = False
    if not session_matches:
        raise ProbeError("La session Azure CLI ne correspond pas au compte ou au tenant attendu.")
    token = azure_cli([
        "account", "get-access-token", "--tenant", str(tenant_id),
        "--resource", resource,
        "--query", "accessToken", "-o", "tsv",
    ], deadline)
    if not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", token):
        raise ProbeError("Format du jeton Azure inattendu.")
    return token


def storage_token(expected_user: str, tenant_id: UUID, deadline: float) -> str:
    return azure_token(expected_user, tenant_id, deadline, resource="https://storage.azure.com/")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant-id", type=UUID)
    parser.add_argument("--workspace-id", required=True, type=UUID)
    parser.add_argument("--lakehouse-id", required=True, type=UUID)
    parser.add_argument("--execute", action="store_true", help="Exécuter le pilote autorisé.")
    options = parser.parse_args(argv)
    if not options.execute:
        print("Simulation de la commande · 2 lectures et 2 créations conditionnelles prévues.")
        return 0
    if options.tenant_id is None:
        parser.error("--tenant-id est requis avec --execute")

    started = None
    try:
        expected_user = input("Compte DE03Writer attendu (adresse de connexion) : ").strip()
        started = monotonic()
        deadline = started + TOTAL_SECONDS
        check_curl()
        token = storage_token(expected_user, options.tenant_id, deadline)

        file_name = f"preuve-{uuid4()}.json"
        url = (
            f"https://onelake.blob.fabric.microsoft.com/{options.workspace_id}/"
            f"{options.lakehouse_id}/Files/de03-pilote/{file_name}"
        )
        print(f"Fichier d’essai · {file_name}", flush=True)

        def request(method: str, body: bytes | None) -> HttpResponse:
            return request_one_file(url, token, method, body, deadline)

        winner = run_probe(request)
    except (ProbeError, EOFError) as error:
        print(f"Pilote non validé · {error}")
        return 1
    finally:
        if started is not None:
            print(f"Durée · {monotonic() - started:.1f} s")
    print(f"Pilote validé · création {winner} confirmée par relecture exacte.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
