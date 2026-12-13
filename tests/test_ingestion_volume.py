import json

import pytest

from scripts.check_ingestion_volume import MAX_VOLUME, check_volume
from src.api_ingestion import SimulatedSalesApi
from src.sql_ingestion import SqlPilotError


def test_volume_with_full_pages_and_a_partial_page():
    result = check_volume(2_003)

    assert result.row_count == 2_003
    assert result.paid_cents == 1_766_306
    assert result.batches == 3
    assert result.api_requests == 5
    assert 0 < result.largest_api_body < 128_000


def test_detects_an_identifier_leaking_into_api_metadata(monkeypatch):
    original_get = SimulatedSalesApi.get

    def get_with_leak(api, resource, params):
        status, body = original_get(api, resource, params)
        if resource == "/sales":
            email = api.source.database.execute("SELECT email FROM source_sales LIMIT 1").fetchone()[0]
            payload = json.loads(body)
            payload["diagnostic"] = email
            body = json.dumps(payload).encode()
        return status, body

    monkeypatch.setattr(SimulatedSalesApi, "get", get_with_leak)
    with pytest.raises(SqlPilotError, match="valeur exclue"):
        check_volume(1)


@pytest.mark.parametrize("row_count", [0, MAX_VOLUME + 1])
def test_rejects_an_invalid_volume(row_count):
    with pytest.raises(ValueError, match="Le volume doit être compris"):
        check_volume(row_count)
