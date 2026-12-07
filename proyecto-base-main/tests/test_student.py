"""Pruebas que debe completar el estudiante.

Reemplaza los tres ejemplos omitidos por pruebas reales. No basta con copiar las
pruebas visibles: cada caso debe comprobar una condición adicional.
"""

import pytest


@pytest.mark.skip(reason="TODO EXAMEN 5: agrega una prueba financiera")
def test_student_financial_invariant() -> None:
    # Ejemplos posibles: período de un día, cuenta sin movimientos o saldo rojo.
    raise NotImplementedError


@pytest.mark.skip(reason="TODO EXAMEN 5: agrega una prueba de seguridad")
def test_student_security_case() -> None:
    # Ejemplos posibles: token inválido, permiso faltante o mutación entre empresas.
    raise NotImplementedError


@pytest.mark.skip(reason="TODO EXAMEN 5: agrega una prueba de idempotencia")
def test_student_idempotency_case() -> None:
    # Ejemplos posibles: otra llave crea otra fila o una llave resiste un reintento.
    raise NotImplementedError
