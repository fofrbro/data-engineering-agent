"""Lecture des pages JSON du pilote DE-06, avec transport simulé."""

from collections.abc import Callable
from datetime import date
import json

from src.sql_ingestion import Sale, SalesPage, SalesSource, SqlPilotError


_MAX_RESPONSE_BYTES = 128_000
_MAX_SEQUENCE = 2**63 - 1
Request = Callable[[str, dict[str, int]], tuple[int, bytes]]


class ApiSalesSource:
    def __init__(self, request: Request):
        self.request = request

    def _get(self, resource: str, **params: int) -> dict:
        status, body = self.request(resource, params)
        if status != 200:
            raise SqlPilotError(f"Lecture API en échec · HTTP {status}.")
        if len(body) > _MAX_RESPONSE_BYTES:
            raise SqlPilotError("Réponse API trop volumineuse.")
        try:
            payload = json.loads(body)
        except (ValueError, RecursionError):
            raise SqlPilotError("Réponse API JSON invalide.") from None
        if not isinstance(payload, dict):
            raise SqlPilotError("Réponse API JSON invalide.")
        return payload

    def window_end(self) -> int:
        end = self._get("/sales/window").get("through")
        if type(end) is not int or not 0 <= end <= _MAX_SEQUENCE:
            raise SqlPilotError("Borne API invalide.")
        return end

    def page(self, after: int, through: int, limit: int) -> SalesPage:
        payload = self._get("/sales", after=after, through=through, limit=limit)
        records = payload.get("rows")
        count = payload.get("row_count")
        paid_cents = payload.get("paid_cents")
        if (not isinstance(records, list) or not 1 <= len(records) <= limit
                or type(count) is not int or count != len(records)
                or type(paid_cents) is not int or not 0 <= paid_cents <= count * 1_000_000_000):
            raise SqlPilotError("Taille ou compteurs de la page API invalides.")

        rows: list[Sale] = []
        cursor = after
        for record in records:
            row = _sale(record, cursor, through)
            rows.append(row)
            cursor = row[0]
        if len(rows) < limit and cursor != through:
            raise SqlPilotError("Page API incomplète avant la borne de la fenêtre.")
        return SalesPage(rows, count, paid_cents)


def _sale(record: object, after: int, through: int) -> Sale:
    if not isinstance(record, list) or len(record) != 4:
        raise SqlPilotError("Format de ligne API invalide.")
    seq, sale_date, status, amount = record
    if type(seq) is not int or not after < seq <= through:
        raise SqlPilotError("Séquence de page API invalide.")
    if status not in ("PAID", "CANCELLED") or type(amount) is not int or not 0 <= amount <= 1_000_000_000:
        raise SqlPilotError("Statut ou montant de vente API invalide.")
    try:
        if date.fromisoformat(sale_date).isoformat() != sale_date:
            raise ValueError
    except (TypeError, ValueError):
        raise SqlPilotError("Date de vente API invalide.") from None
    return seq, sale_date, status, amount


class SimulatedSalesApi:
    """Expose la source synthétique existante sans démarrer de serveur."""

    def __init__(self, source: SalesSource, *, fail_page: bool = False):
        self.source = source
        self.fail_page = fail_page

    def get(self, resource: str, params: dict[str, int]) -> tuple[int, bytes]:
        if resource == "/sales/window":
            return 200, json.dumps({"through": self.source.window_end()}).encode()
        if resource != "/sales":
            return 404, b""
        if self.fail_page:
            return 503, b""
        page = self.source.page(**params)
        payload = {"rows": page.rows, "row_count": page.row_count, "paid_cents": page.paid_cents}
        return 200, json.dumps(payload).encode()
