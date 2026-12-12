"""Transport Blob OneLake à jeton Bearer et réponse bornée."""

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from xml.etree import ElementTree


_HOST = "onelake.blob.fabric.microsoft.com"
_HEADER_NAME = re.compile(r"[A-Za-z0-9-]+")
_HEADER_VALUE = re.compile(r"[\x20-\x7e]*")
_PATH_SEGMENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
_BEARER = re.compile(r"[A-Za-z0-9._~+/=-]+")
_ERROR_CODE = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,127}")
_MAX_HEADER_BYTES = 1024 * 1024
_FORBIDDEN_HEADERS = {
    "authorization", "connection", "content-length", "expect", "host",
    "proxy-authorization", "proxy-connection", "transfer-encoding", "upgrade",
    "x-ms-copy-source", "x-ms-copy-source-authorization",
}


class BlobTransportError(OSError):
    """La requête Blob n’a pas rendu de réponse HTTP exploitable."""


class BlobResponseTooLarge(BlobTransportError):
    """La réponse dépasse la limite de lecture."""


@dataclass(frozen=True)
class BlobResponse:
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def code(self) -> str | None:
        for name, value in self.headers.items():
            if name.lower() == "x-ms-error-code" and _ERROR_CODE.fullmatch(value):
                return value
        try:
            document = json.loads(self.body)
        except (ValueError, RecursionError):
            try:
                xml = self.body.decode("utf-8-sig")
                if "<!" in xml:
                    return None
                root = ElementTree.fromstring(xml)
                value = root.findtext("./{*}Code")
            except (ElementTree.ParseError, ValueError):
                return None
        else:
            if not isinstance(document, dict):
                return None
            error = document.get("error")
            value = error.get("code") if isinstance(error, dict) else None
            value = value or document.get("errorCode") or document.get("code")
        return value if isinstance(value, str) and _ERROR_CODE.fullmatch(value) else None


def _check_curl() -> None:
    try:
        version = subprocess.run(
            ["curl", "--disable", "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise BlobTransportError("curl est indisponible.") from None
    match = re.match(rb"curl (\d+)\.(\d+)\.(\d+)", version.stdout)
    if version.returncode or not match or tuple(map(int, match.groups())) < (8, 4, 0):
        raise BlobTransportError("curl 8.4.0 ou ultérieur est requis.")


def _validate_request(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
) -> None:
    try:
        destination = urlsplit(url)
    except ValueError:
        raise ValueError("Destination Blob OneLake invalide.") from None
    if (
        destination.scheme != "https"
        or destination.netloc != _HOST
        or not destination.path.startswith("/")
        or url != f"https://{_HOST}{destination.path}"
        or not all(
            _PATH_SEGMENT.fullmatch(part) and not part.endswith(".")
            for part in destination.path[1:].split("/")
        )
    ):
        raise ValueError("Destination Blob OneLake invalide.")
    if method not in {"GET", "PUT"} or (method == "PUT") != isinstance(body, bytes):
        raise ValueError("Méthode ou corps de requête Blob invalide.")
    if method != "PUT" and body is not None:
        raise ValueError("La lecture Blob ne doit pas contenir de corps.")
    normalized = {}
    for name, value in headers.items():
        key = name.lower()
        if (
            not _HEADER_NAME.fullmatch(name)
            or not _HEADER_VALUE.fullmatch(value)
            or key in _FORBIDDEN_HEADERS
            or key in normalized
        ):
            raise ValueError("En-tête de requête Blob invalide.")
        normalized[key] = value
    if method == "PUT" and (
        normalized.get("if-none-match") != "*" or normalized.get("x-ms-blob-type") != "BlockBlob"
    ):
        raise ValueError("La création Blob exige If-None-Match: * et le type BlockBlob.")


def _parse_headers(path: Path) -> dict[str, str]:
    with path.open("rb") as stream:
        raw = stream.read(_MAX_HEADER_BYTES + 1)
    if len(raw) > _MAX_HEADER_BYTES:
        raise BlobResponseTooLarge("Les en-têtes de réponse HTTP dépassent la limite.")
    headers = {}
    for line in raw.decode("iso-8859-1").split("\n"):
        if line.startswith("HTTP/"):
            headers.clear()
        name, separator, value = line.partition(":")
        if separator and _HEADER_NAME.fullmatch(name):
            key = name.lower()
            headers[key] = ", ".join(filter(None, (headers.get(key), value.strip())))
    return headers


class CurlBlobTransport:
    """Transport HTTPS OneLake pour des opérations Blob unitaires."""

    def __init__(self, token: str) -> None:
        if not isinstance(token, str) or not _BEARER.fullmatch(token):
            raise ValueError("Format du jeton Storage invalide.")
        _check_curl()
        self._token = token

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        body: bytes | None,
        max_response_bytes: int,
        timeout_seconds: float,
    ) -> BlobResponse:
        _validate_request(method, url, headers, body)
        if type(max_response_bytes) is not int or max_response_bytes < 1:
            raise ValueError("Limite de lecture Blob invalide.")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Délai de requête Blob invalide.")
        return _curl_request(
            self._token, method, url, headers, body,
            max_response_bytes, timeout_seconds,
        )


def _curl_request(
    token: str,
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
    max_response_bytes: int,
    timeout_seconds: float,
) -> BlobResponse:
    """Exécute une requête dont la destination et les en-têtes sont déjà validés."""
    try:
        with TemporaryDirectory(prefix="fabric-http-") as directory:
            return _curl_request_in(
                Path(directory), token, method, url, headers, body,
                max_response_bytes, timeout_seconds,
            )
    except BlobTransportError:
        raise
    except (OSError, subprocess.TimeoutExpired):
        raise BlobTransportError("Requête HTTP interrompue avant confirmation.") from None


def _curl_request_in(
    directory: Path,
    token: str,
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
    max_response_bytes: int,
    timeout_seconds: float,
) -> BlobResponse:
    response_headers = directory / "headers"
    response_body = directory / "body"
    response_body.touch()
    command = [
        "curl", "--disable", "--config", "-", "--silent", "--globoff",
        "--proto", "=https", "--max-redirs", "0", "--retry", "0",
        "--max-time", f"{timeout_seconds:.6f}",
        "--max-filesize", str(max_response_bytes),
        "--suppress-connect-headers",
        "--dump-header", str(response_headers),
        "--output", str(response_body), "--request", method,
        "--write-out", "%{http_code}",
    ]
    for name, value in headers.items():
        command.extend(("--header", f"{name}: {value}"))
    if body is not None:
        request_body = directory / "request"
        request_body.write_bytes(body)
        command.extend(("--data-binary", f"@{request_body}"))
    command.extend(("--url", url))
    result = subprocess.run(
        command,
        input=f'header = "Authorization: Bearer {token}"\n'.encode("ascii"),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=timeout_seconds,
        check=False,
    )
    if result.returncode == 63:
        raise BlobResponseTooLarge("La réponse HTTP dépasse la limite de lecture.")
    if result.returncode or not re.fullmatch(rb"[1-5][0-9]{2}", result.stdout):
        raise BlobTransportError("Requête interrompue ou statut HTTP indisponible.")
    with response_body.open("rb") as stream:
        content = stream.read(max_response_bytes + 1)
    if len(content) > max_response_bytes:
        raise BlobResponseTooLarge("La réponse HTTP dépasse la limite de lecture.")
    return BlobResponse(int(result.stdout), _parse_headers(response_headers), content)
