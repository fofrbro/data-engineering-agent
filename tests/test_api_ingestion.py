from contextlib import closing
import json
import sqlite3

import pytest

from src.api_ingestion import ApiSalesSource, SimulatedSalesApi
from src.sql_ingestion import BatchReceipt, SqlPilotError, SqlSalesSource, append_late_sale, load_batch, prepare


def test_503_retries_the_same_page_after_reopening_and_freezes_the_window(tmp_path):
    state = tmp_path / "de06"
    prepare(state)
    requests = []

    def factory(database):
        api = SimulatedSalesApi(SqlSalesSource(database), fail_page=fail_page)

        def request(resource, params):
            requests.append((resource, params))
            return api.get(resource, params)

        return ApiSalesSource(request)

    fail_page = False
    assert load_batch(state, source_factory=factory) == BatchReceipt(0, 3, 6, 2, 1_000)
    fail_page = True
    with pytest.raises(SqlPilotError, match="HTTP 503"):
        load_batch(state, source_factory=factory)
    with closing(sqlite3.connect(state / "de06.sqlite3")) as database:
        assert database.execute("SELECT MAX(cursor) FROM batch_receipts").fetchone() == (3,)
        assert database.execute("SELECT seq FROM loaded_sales ORDER BY seq").fetchall() == [(1,), (3,)]

    assert append_late_sale(state)
    fail_page = False
    assert load_batch(state, source_factory=factory) == BatchReceipt(3, 6, 6, 2, 7_000)
    resumed_page = ("/sales", {"after": 3, "through": 6, "limit": 2})
    assert requests == [
        ("/sales/window", {}), ("/sales", {"after": 0, "through": 6, "limit": 2}),
        resumed_page, resumed_page,
    ]
    assert load_batch(state, source_factory=factory) == BatchReceipt(6, 9, 9, 1, 5_000)
    assert load_batch(state, source_factory=factory) == BatchReceipt(9, 9, 9, 0, 0)


@pytest.mark.parametrize("body, error", [
    (b"{", "JSON invalide"),
    (b" " * 128_001, "volumineuse"),
    (b'{"rows": [], "row_count": 0, "paid_cents": 0}', "Taille"),
    (b'{"rows": [[4,"2026-01-03","PAID",3000]],"row_count":1,"paid_cents":3000}', "incomplète"),
    (b'{"rows": [[6,"2026-01-02","PAID",4000],[4,"2026-01-03","PAID",3000]],'
     b'"row_count":2,"paid_cents":7000}', "Séquence"),
    (b'{"rows": [[4,"2026-01-03","PAID",3000],[7,"2026-01-02","PAID",4000]],'
     b'"row_count":2,"paid_cents":7000}', "Séquence"),
    (b'{"rows": [[6,"2026-01-02","PAID",true]],"row_count":1,"paid_cents":1}', "montant"),
    (b'{"rows": [[6,"2026-01-02","PAID",4000]],"row_count":1,"paid_cents":3999}', "Contrôle du lot"),
])
def test_invalid_api_page_preserves_the_receipt(tmp_path, body, error):
    state = tmp_path / "de06"
    prepare(state)
    assert load_batch(state) == BatchReceipt(0, 3, 6, 2, 1_000)

    def factory(database):
        def request(resource, params):
            assert resource == "/sales"
            return 200, body

        return ApiSalesSource(request)

    with pytest.raises(SqlPilotError, match=error):
        load_batch(state, source_factory=factory)
    assert load_batch(state) == BatchReceipt(3, 6, 6, 2, 7_000)


@pytest.mark.parametrize("through", [True, -1, 2**63])
def test_invalid_api_window(through):
    client = ApiSalesSource(lambda resource, params: (200, json.dumps({"through": through}).encode()))
    with pytest.raises(SqlPilotError, match="Borne API invalide"):
        client.window_end()
