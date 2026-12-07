"""Pruebas propias del estudiante (TODO EXAMEN 5).

Cada prueba comprueba condiciones ADICIONALES a las de tests/test_visible.py:
no repite sus escenarios ni sus valores esperados.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient

from app.store import store

from .conftest import graphql


SERIES = """
query Series($accountId: ID!, $fromDate: Date!, $toDate: Date!) {
  accountFinancialSeries(accountId: $accountId, fromDate: $fromDate, toDate: $toDate) {
    openingBalance
    closingBalance
    points { date totalIncome totalExpense net balance }
  }
}
"""

CREATE = """
mutation Create($input: CreateTransactionInput!) {
  createTransaction(input: $input) { id accountId transactionDate transactionType amount }
}
"""


def tx_input(**overrides: str) -> dict:
    data = {
        "accountId": "account-a-bank",
        "transactionDate": "2026-11-07",
        "transactionType": "INCOME",
        "amount": "25.00",
        "idempotencyKey": "student-key-001",
    }
    data.update(overrides)
    return data


def series(client: TestClient, token: str, account: str, start: str, end: str) -> dict:
    payload = graphql(
        client, token, SERIES, {"accountId": account, "fromDate": start, "toDate": end}
    )
    assert "errors" not in payload, payload
    return payload["data"]["accountFinancialSeries"]


def test_student_one_day_period_keeps_opening_balance_and_decimal_invariants(
    client: TestClient,
) -> None:
    """Un período de UN solo día (from == to) devuelve un único punto y respeta
    openingBalance + net == closingBalance, tanto en un día con movimientos
    como en el día en que solo existe un movimiento inactivo."""
    # 2026-11-02: saldo base 1000 + 200 (31 oct) + 300 (1 nov) = 1500; egreso de 100.
    busy = series(client, "admin-empresa-a", "account-a-bank", "2026-11-02", "2026-11-02")
    assert busy["openingBalance"] == "1500.00"
    assert len(busy["points"]) == 1
    assert busy["points"][0]["totalExpense"] == "100.00"
    assert busy["closingBalance"] == "1400.00"

    # 2026-11-03: el único movimiento del día es inactivo (9999.00) y no cuenta.
    inactive_day = series(
        client, "admin-empresa-a", "account-a-bank", "2026-11-03", "2026-11-03"
    )
    assert inactive_day["openingBalance"] == "1400.00"
    assert inactive_day["points"][0]["net"] == "0.00"
    assert inactive_day["closingBalance"] == "1400.00"

    # Invariantes con Decimal sobre ambas series: net = ingresos - egresos y
    # closing = opening + suma de net; el último punto coincide con closing.
    for result in (busy, inactive_day):
        total_net = Decimal("0.00")
        for point in result["points"]:
            income = Decimal(point["totalIncome"])
            expense = Decimal(point["totalExpense"])
            assert Decimal(point["net"]) == income - expense
            total_net += Decimal(point["net"])
        assert Decimal(result["openingBalance"]) + total_net == Decimal(
            result["closingBalance"]
        )
        assert result["points"][-1]["balance"] == result["closingBalance"]


def test_student_foreign_company_cannot_mutate_and_errors_do_not_leak(
    client: TestClient,
) -> None:
    """Empresa B no puede escribir en una cuenta de Empresa A: recibe el mismo
    mensaje que para una cuenta inexistente (sin oráculo de existencia), no se
    revela ningún dato y el almacén queda intacto. Un token inválido en una
    mutación recibe 'No autorizado'."""
    rows_before = len(store.transactions)

    foreign = graphql(
        client, "admin-empresa-b", CREATE,
        {"input": tx_input(idempotencyKey="student-sec-1")},  # cuenta de Empresa A
    )
    missing = graphql(
        client, "admin-empresa-b", CREATE,
        {"input": tx_input(accountId="account-no-existe", idempotencyKey="student-sec-2")},
    )

    assert foreign["data"] is None and missing["data"] is None
    assert foreign["errors"][0]["message"] == "Cuenta no disponible"
    assert foreign["errors"][0]["message"] == missing["errors"][0]["message"]
    for secret in ("Banco", "company-a", "1000.00", "account-a-bank"):
        assert secret not in str(foreign["errors"])  # ni nombre, ni saldo, ni empresa, ni id
    assert len(store.transactions) == rows_before  # no se insertó nada

    invalid_token = graphql(client, "token-inventado", CREATE, {"input": tx_input()})
    assert invalid_token["data"] is None
    assert invalid_token["errors"][0]["message"] == "No autorizado"
    assert len(store.transactions) == rows_before


def test_student_idempotency_normalizes_data_scopes_keys_and_resists_concurrency(
    client: TestClient,
) -> None:
    """La comparación usa datos normalizados (25.0 == 25.00); cambiar CUALQUIER
    campo con la misma llave se rechaza sin insertar; otra llave crea otra fila;
    la llave es por empresa; y varios hilos con la misma llave crean una sola fila."""
    first = graphql(client, "admin-empresa-a", CREATE, {"input": tx_input()})
    first_id = first["data"]["createTransaction"]["id"]

    # Importe escrito distinto ("25.0") pero el mismo Decimal: es la misma operación.
    retry = graphql(client, "admin-empresa-a", CREATE, {"input": tx_input(amount="25.0")})
    assert retry["data"]["createTransaction"]["id"] == first_id

    # Cambiar cada campo (fecha, tipo, cuenta) con la misma llave se rechaza.
    for change in (
        {"transactionDate": "2026-11-06"},
        {"transactionType": "EXPENSE"},
        {"accountId": "account-a-cash"},
    ):
        rejected = graphql(client, "admin-empresa-a", CREATE, {"input": tx_input(**change)})
        assert rejected["data"] is None, change
        assert "otros datos" in rejected["errors"][0]["message"]
    assert sum(t.idempotency_key == "student-key-001" for t in store.transactions) == 1

    # Datos iguales con OTRA llave son un movimiento legítimo distinto.
    other = graphql(
        client, "admin-empresa-a", CREATE, {"input": tx_input(idempotencyKey="student-key-002")}
    )
    assert other["data"]["createTransaction"]["id"] != first_id

    # Alcance por empresa: Empresa B puede usar la misma llave sin chocar con A.
    b_first = graphql(
        client, "admin-empresa-b", CREATE, {"input": tx_input(accountId="account-b-private")}
    )
    assert "errors" not in b_first
    assert b_first["data"]["createTransaction"]["id"] != first_id

    # Concurrencia: 16 hilos con la misma llave producen una sola fila.
    def submit(_: int) -> str:
        return store.create_transaction(
            account_id="account-a-savings",
            transaction_date=date(2026, 11, 5),
            transaction_type="INCOME",
            amount=Decimal("5.00"),
            idempotency_key="student-race-key",
        ).id

    with ThreadPoolExecutor(max_workers=16) as pool:
        ids = set(pool.map(submit, range(16)))
    assert len(ids) == 1
    assert sum(t.idempotency_key == "student-race-key" for t in store.transactions) == 1
