"""Transport HTTP borné pour les soumissions et statuts de jobs Fabric."""

import math
import re

from .onelake_http import (
    BlobResponse as FabricResponse,
    BlobTransportError as FabricTransportError,
    _BEARER,
    _check_curl,
    _curl_request,
)


_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_JOB_ROOT = rf"https://api\.fabric\.microsoft\.com/v1/workspaces/{_UUID}/items/{_UUID}/jobs"
_METHOD_URL = {
    "GET": re.compile(rf"{_JOB_ROOT}/instances/{_UUID}"),
    "POST": re.compile(rf"{_JOB_ROOT}/RunNotebook/instances"),
}
_MAX_RESPONSE_BYTES = 64 * 1024


class CurlFabricJobTransport:
    """Transport à jeton Bearer limité aux deux routes du pilote Fabric."""

    def __init__(self, token: str) -> None:
        if not isinstance(token, str) or not _BEARER.fullmatch(token):
            raise ValueError("Format du jeton Fabric invalide.")
        _check_curl()
        self._token = token

    def request(self, method: str, url: str, *, timeout_seconds: float) -> FabricResponse:
        pattern = _METHOD_URL.get(method)
        if pattern is None or not isinstance(url, str) or not pattern.fullmatch(url):
            raise ValueError("Méthode ou destination de job Fabric invalide.")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Délai de requête Fabric invalide.")
        headers = {"Content-Length": "0"} if method == "POST" else {}
        return _curl_request(
            self._token, method, url, headers, None, _MAX_RESPONSE_BYTES, timeout_seconds,
        )
