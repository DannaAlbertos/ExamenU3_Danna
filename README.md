# Auditoría y corrección de un dashboard financiero

Examen práctico · Unidad III · Fundamentos de Arquitectura de Software y Desarrollo Backend
TSU en Desarrollo e Innovación de Software

**Estudiante:** _<Danna Pamela Albertos Sosa>_
**Repositorio:** _<(https://github.com/DannaAlbertos/ExamenU3_Danna.git)>_ 

Backend FastAPI + Strawberry GraphQL con almacén en memoria y un dashboard estático en
JavaScript. El proyecto base tenía cuatro defectos intencionales (aislamiento entre empresas,
serie financiera, idempotencia y respuestas fuera de orden). Este documento explica cómo
ejecutarlo, qué encontré, qué cambié y cómo lo comprobé.

---

## 1. Ejecución

**Requisitos previos:** Python 3.10 o superior (desarrollado y probado con Python 3.12.3) y Git.
No se necesita Node.js para ejecutar el proyecto (solo para el script opcional de evidencia del
TODO 4, ver sección 2.4). No hay variables de ambiente ni configuración adicional: no agregué ninguna.

```bash
# 1. Clonar y entrar a la carpeta raíz (la que contiene app/, dashboard/, tests/ y requirements.txt)
git clone <https://github.com/Gimer0x/proyecto-base>
cd <proyecto-base-main>

# 2. Crear y activar el ambiente virtual
python3 -m venv .venv
.venv\Scripts\activate          

# 3. Instalar todas las dependencias (incluye pytest y httpx)
python -m pip install -r requirements.txt

# 4. Ejecutar todas las pruebas
pytest

# 5. Iniciar la aplicación
uvicorn app.main:app --reload
```

- **Dashboard:** abrir <http://127.0.0.1:8000>. Si el puerto 8000 está ocupado, iniciar con
  `uvicorn app.main:app --reload --port 8001` y abrir <http://127.0.0.1:8001>.
- **GraphiQL:** <http://127.0.0.1:8000/graphql> (ejemplos en `operaciones.graphql`). En el panel
  *Headers* se agrega, por ejemplo: `{ "Authorization": "Bearer admin-empresa-a" }`.
- **Sesiones/tokens de demostración** (están en `app/store.py`; son datos de práctica, no secretos):

| Token | Usuario | Empresa | Permisos |
|---|---|---|---|
| `admin-empresa-a` | Ana Administradora | A | `accounts.read`, `transactions.read`, `transactions.write` |
| `consulta-empresa-a` | Carlos Consulta | A | `accounts.read`, `transactions.read` |
| `admin-empresa-b` | Beatriz Administradora | B | los tres permisos |
| `sin-lectura-empresa-a` | Samuel Sin Permiso | A | ninguno |

- **Resultado esperado de `pytest` al terminar el examen:** `15 passed` (12 visibles + 3 propias),
  **0 fallidas y 0 omitidas**, más 1 aviso de deprecación de Starlette/HTTPX que no cuenta como falla.
- Los datos viven en memoria: `pytest` los reinicia en cada prueba, pero el servidor conserva los
  movimientos creados desde el dashboard hasta que se detiene y se vuelve a iniciar. El botón
  *Ejecutar doble envío* modifica el saldo de la sesión actual.
- No se necesita ningún paso adicional para reproducir la entrega.

---

## 2. Diagnóstico y decisiones

### 2.0 Diagnóstico inicial (TODO 0)

**Línea base.** Tras instalar, `pytest` mostró exactamente `8 failed, 4 passed, 3 skipped`, como
indicaba el enunciado. Después reproduje cada síntoma llamando al GraphQL con un script
(`TestClient`) *antes* de tocar código:

| # | Síntoma reproducido | Evidencia observada (código original) | Hipótesis inicial |
|---|---|---|---|
| 1 | Saldo y días incorrectos | Banco 1–7 nov devolvía `openingBalance 1000.00`, `closingBalance 11249.00` y **4 puntos** (días 1, 2, 3 y 4); el día 3 aparecía con `net 9999.00` | `build_financial_series` solo mira el período, no filtra `is_active` y construye los días a partir de los movimientos en lugar de recorrer el rango |
| 2 | Acceso entre empresas | Ana (Empresa A) leyó `account-b-private` («Cuenta privada B», cierre `7500.00`) y también la cuenta inactiva `account-a-closed`. **Además** creó el movimiento `tx-102` en la cuenta de Empresa B (mutación cruzada) | `get_account_for_session` solo comprueba que la cuenta exista; falta comparar empresa y estado. Como la usan consulta y mutación, un solo arreglo debía cubrir ambas |
| 3 | Llave repetida crea dos movimientos | Dos envíos con la llave `k1` devolvieron `tx-100` y `tx-101` | `Store.create_transaction` ignora `idempotency_key` y siempre inserta |
| 4 | Respuesta lenta pisa a la reciente | Con jsdom + servidor real: tras la petición rápida se veía el período 4–7 (4 filas) y, al llegar la lenta, **volvía al período 1–7 (7 filas)** | `loadSeries` pinta cualquier respuesta cuando llega, sin saber si sigue siendo la más reciente |

**Orden de trabajo y por qué:**
1. **TODO 1 (aislamiento)**: es el defecto más grave (fuga de datos y escritura entre empresas) y todos
   los demás pasan por `get_account_for_session`.
2. **TODO 2 (serie financiera)**: es la mayor parte de las pruebas fallidas y es lógica pura.
3. **TODO 3 (idempotencia)**: depende de que la cuenta ya esté validada para poder decidir el alcance de la llave.
4. **TODO 4 (dashboard)**: independiente del backend; sin prueba automática, así que requiere
   reproducirlo y verificarlo aparte.
5. **TODO 5 (pruebas propias)** al final, cuando el comportamiento correcto ya estaba definido.

**Hipótesis corregida durante el trabajo:** pensé que el «día 3 incorrecto» era solo un día de más. La
evidencia mostró que era el movimiento *inactivo* de 9999.00 creando un «día con movimientos»; es decir,
los defectos «incluye inactivos» y «omite días vacíos» se combinaban para producir una serie con días
equivocados y un saldo muy inflado.