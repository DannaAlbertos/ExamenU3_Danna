from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from .auth import require_permission
from .errors import ValidationError
from .models import (
    Account,
    FinancialPoint,
    FinancialSeries,
    Session,
    Transaction,
    TransactionType,
)
from .store import Store

def _signed_amount(transaction: Transaction) -> Decimal:
    """Net con signo: los ingresos suman y los egresos restan."""
    if transaction.transaction_type == "INCOME":
        return transaction.amount
    return -transaction.amount

def get_account_for_session(
    store: Store,
    session: Session,
    account_id: str,
) -> Account:
    require_permission(session, "accounts.read")
    account = store.get_account(account_id)

    # Una sola condición y un solo mensaje para tres casos distintos (inexistente,
    # inactiva o de otra empresa): así el cliente no puede distinguirlos ni usar
    # la respuesta para descubrir qué cuentas existen en otras empresas. La empresa
    # se toma SIEMPRE de la sesión, nunca de un dato enviado por el cliente.
    if (
        account is None
        or not account.is_active
        or account.company_id != session.company_id
    ):
        raise ValidationError("Cuenta no disponible")
    return account


def build_financial_series(
    store: Store,
    session: Session,
    account_id: str,
    from_date: date,
    to_date: date,
) -> FinancialSeries:
    require_permission(session, "transactions.read")
    if from_date > to_date:
        raise ValidationError("El período no es válido")

    account = get_account_for_session(store, session, account_id)
    transactions = store.list_transactions(account.id)

    zero = Decimal("0.00")

    # Saldo inicial = saldo base + net de los movimientos ACTIVOS anteriores a
    # from_date. Los movimientos inactivos no participan en ningún cálculo.
    active = [t for t in transactions if t.is_active]
    opening_balance = account.opening_balance
    for transaction in active:
        if transaction.transaction_date < from_date:
            opening_balance += _signed_amount(transaction)

    # Totales por día, solo del período (ambos extremos incluidos).
    income_by_day: dict[date, Decimal] = {}
    expense_by_day: dict[date, Decimal] = {}
    for transaction in active:
        if from_date <= transaction.transaction_date <= to_date:
            target = (
                income_by_day
                if transaction.transaction_type == "INCOME"
                else expense_by_day
            )
            day = transaction.transaction_date
            target[day] = target.get(day, zero) + transaction.amount

    # Una fila por cada día de from_date a to_date, incluso sin movimientos.
    # Se itera por desplazamiento (from_date + n días) y no con "while día <=
    # to_date", para no desbordar date.max cuando to_date es la última fecha.
    balance = opening_balance
    points: list[FinancialPoint] = []
    for offset in range((to_date - from_date).days + 1):
        current_date = from_date + timedelta(days=offset)
        income = income_by_day.get(current_date, zero)
        expense = expense_by_day.get(current_date, zero)
        net = income - expense
        balance += net
        points.append(
            FinancialPoint(
                date=current_date,
                total_income=income,
                total_expense=expense,
                net=net,
                balance=balance,
            )
        )

    return FinancialSeries(
        account=account,
        from_date=from_date,
        to_date=to_date,
        opening_balance=opening_balance,
        closing_balance=balance,
        points=tuple(points),
    )


def create_transaction(
    store: Store,
    session: Session,
    *,
    account_id: str,
    transaction_date: date,
    transaction_type: str,
    amount_text: str,
    idempotency_key: str,
) -> Transaction:
    require_permission(session, "transactions.write")
    account = get_account_for_session(store, session, account_id)

    normalized_type = transaction_type.upper()
    if normalized_type not in {"INCOME", "EXPENSE"}:
        raise ValidationError("Tipo de movimiento inválido")

    try:
        amount = Decimal(amount_text)
    except InvalidOperation as error:
        raise ValidationError("Importe inválido") from error

    if not amount.is_finite():
        raise ValidationError("Importe inválido")
    if amount <= 0 or amount.as_tuple().exponent < -2:
        raise ValidationError("El importe debe ser positivo y tener máximo dos decimales")
    if not idempotency_key.strip():
        raise ValidationError("La llave de idempotencia es obligatoria")

    return store.create_transaction(
        account_id=account.id,
        transaction_date=transaction_date,
        transaction_type=normalized_type,  # type: ignore[arg-type]
        amount=amount,
        idempotency_key=idempotency_key.strip(),
    )
