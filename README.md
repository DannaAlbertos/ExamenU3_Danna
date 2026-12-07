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

# 2. Crear y activar el ambiente virtual Windows
py -m venv .venv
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

### 2.1 TODO 1 — Aislamiento entre empresas (`app/services.py`)

- **Síntoma y causa:** Empresa A consultaba y modificaba cuentas de B y consultaba cuentas inactivas.
  `get_account_for_session` solo comprobaba que la cuenta existiera.
- **Solución:** una única condición: si la cuenta no existe, **o** está inactiva, **o** su
  `company_id` difiere del de la **sesión**, se lanza `ValidationError("Cuenta no disponible")`.
  El permiso `accounts.read` se exige antes y la empresa sale siempre de la sesión (no hay selector
  de empresa). Al estar en la función compartida protege consultas **y** mutaciones.
  Orden de errores: token ausente/inválido → `No autorizado`; token válido sin permiso → `Permiso insuficiente`.
- **Alternativas descartadas:**
  - *Mensajes distintos por causa* («no existe», «es de otra empresa»): permitiría descubrir qué
    cuentas existen en otras empresas. Un único mensaje evita ese oráculo.
  - *Recibir la empresa desde el cliente o filtrarla solo en el frontend*: el cliente no es de confianza.
  - *Filtrar dentro de `Store.get_account`*: mezclaría una regla de autorización con la capa de
    almacenamiento; prefiero tener la regla en un solo lugar de la capa de servicios.
- **Evidencia:** `test_foreign_account_is_not_visible`, `test_inactive_account_is_not_available`,
  `test_company_owner_can_read_its_account`, `test_consulta_cannot_create_transactions`,
  `test_query_requires_a_valid_token` y la prueba propia
  `test_student_foreign_company_cannot_mutate_and_errors_do_not_leak` (mutación cruzada, cuenta
  inexistente con el mismo mensaje, sin filtración de datos y sin filas nuevas). Verificado además a mano:
  Samuel recibe `Permiso insuficiente`; un token inventado o ausente recibe `No autorizado`.

### 2.2 TODO 2 — Serie financiera correcta (`app/services.py`)

- **Síntoma y causa:** tres defectos: ignoraba movimientos activos anteriores al período (saldo
  inicial erróneo), incluía inactivos, y omitía los días sin movimientos.
- **Solución:**
  - `openingBalance = saldo base + net de los movimientos activos con fecha < fromDate`
    (ingreso suma, egreso resta).
  - Los inactivos se descartan una sola vez al principio, así que no participan en ningún cálculo.
  - Se recorre **cada día** de `fromDate` a `toDate`, ambos incluidos, con `from_date + timedelta(days=n)`;
    los días sin datos usan `Decimal("0.00")`. `net = ingresos − egresos`; cada saldo suma el `net` del
    día, así que el último punto coincide con `closingBalance`.
  - Todo se calcula con `Decimal` (sin `float`) y nada está escrito a mano: los importes salen de los datos.
- **Alternativas descartadas:**
  - *Completar con huecos después de agrupar por día*: dos pasos que pueden desincronizarse; el
    recorrido directo del rango garantiza «un punto por día» por construcción.
  - *`while día <= toDate: día += 1`*: lanzaría `OverflowError` si `toDate` es `9999-12-31`; recorrer por
    desplazamiento no tiene ese borde.
  - *`float`*: acumula error de representación en dinero.
- **Evidencia:** `test_series_preserves_financial_invariants`, `test_partial_period_uses_prior_active_transactions`,
  `test_cash_account_can_close_negative`, `test_savings_account_returns_zero_days`, la prueba propia
  `test_student_one_day_period_keeps_opening_balance_and_decimal_invariants` (período de un día y día que
  solo tiene un movimiento inactivo) y una verificación adicional con **300 escenarios aleatorios**
  (movimientos activos/inactivos, períodos antes, dentro y después de los datos) comparados contra un
  cálculo independiente: saldo inicial, fechas, `net`, último punto = `closingBalance` y tipo `Decimal`.
  También endurecí `create_transaction`: `NaN` e `Infinity` (que `Decimal` acepta) ahora dan `Importe inválido`
  en lugar de un error genérico.

### 2.3 TODO 3 — Idempotencia (`app/store.py`)

- **Síntoma y causa:** `Store.create_transaction` ignoraba la llave y siempre insertaba.
- **Solución:** dentro del **mismo** `with self._lock` se busca una transacción con esa llave; si existe:
  - mismos datos normalizados (cuenta, fecha, tipo, importe como `Decimal`) → devuelve la existente (mismo id, sin fila nueva);
  - algún dato distinto → `ValidationError("La llave de idempotencia ya se usó con otros datos")`
    (importada de `app.errors`; con `ValueError` GraphQL ocultaría el mensaje);
  - si no existe → inserta.
  Dos movimientos con datos iguales y llaves distintas son legítimos y se crean ambos.
- **Alcance de la llave: única por empresa** (la empresa se deduce de la cuenta). Lo elegí porque con una
  llave global, Empresa B podría probar llaves y, según el error, descubrir cuáles usa Empresa A
  (mismo problema de «oráculo» que en el TODO 1), y dos empresas legítimas podrían chocar por casualidad.
- **Alternativas descartadas:**
  - *Llave global*: más simple, pero filtra información entre empresas.
  - *Comprobar antes de tomar el lock*: dos peticiones simultáneas podrían pasar ambas la comprobación (carrera).
  - *Comparar el importe como texto*: `"25.0"` y `"25.00"` serían «datos distintos» y un reintento legítimo fallaría.
  - *Índice `dict` en memoria*: más rápido, pero otro estado que sincronizar con `reset()`; en un sistema real
    la solución correcta sería una restricción `UNIQUE (company_id, idempotency_key)` en la base de datos.
    Aquí el recorrido lineal es suficiente y más simple.
- **Evidencia:** `test_repeating_the_same_key_returns_the_same_transaction`,
  `test_reusing_a_key_with_different_data_is_rejected` y la prueba propia
  `test_student_idempotency_normalizes_data_scopes_keys_and_resists_concurrency` (`25.0` ≡ `25.00`; cambiar
  fecha, tipo o cuenta se rechaza; otra llave crea otra fila; alcance por empresa; **16 hilos con la misma
  llave producen una sola fila**).

### 2.4 TODO 4 — Respuestas fuera de orden (`dashboard/app.js`)

- **Síntoma y causa:** `loadSeries` pintaba cada respuesta al llegar. Una respuesta lenta (1.2 s) que
  terminaba después de otra más reciente reemplazaba el período correcto por el viejo. Además, el `catch`
  llamaba a `clearDashboard()` ante cualquier error, incluida una cancelación.
- **Solución: `AbortController` + número de secuencia.**
  - `beginRequest()` aborta la petición anterior (`abort()`), crea un controlador nuevo y asigna un
    número de secuencia creciente.
  - Al terminar, solo se pinta si esa petición **sigue siendo la más reciente** (`isLatest()`).
  - En el `catch`, un `AbortError` o una petición obsoleta se ignoran: **no** se muestra error ni se
    limpia el dashboard (de lo contrario la cancelación borraría el resultado nuevo).
  - Cambiar de sesión (`loadAccounts`) también invalida cualquier consulta en vuelo de la sesión anterior,
    porque sus datos serían de otra empresa. El argumento `delayMs` se conserva.
- **Qué ocurre con la petición anterior:** el navegador cancela el `fetch`, su promesa se rechaza con
  `AbortError`, el código lo detecta y sale sin tocar la pantalla ni el estado. Aclaración honesta: el
  servidor puede terminar de procesar (y dormir el retraso) esa petición, pero el navegador ya no espera ni
  usa su respuesta.
- **Alternativas descartadas:**
  - *Solo número de secuencia*: evita pintar datos viejos pero deja la petición viajando; no ahorra red.
  - *Solo `AbortController`*: no cubre el caso de una respuesta que ya llegó y está esperando en la cola de
    microtareas cuando se pide la siguiente; el número de secuencia es la red de seguridad.
  - *Deshabilitar el botón mientras carga*: impide el uso normal (cambiar el período) en lugar de resolver el
    orden, y no cubre el cambio de sesión.
  - *Debounce*: reduce peticiones pero no garantiza el orden de las respuestas.
- **Evidencia:** este TODO no tiene prueba automatizada. Reproduje exactamente los pasos 1–3 del
  enunciado ejecutando el `app.js` real contra el servidor real sobre un DOM simulado (jsdom):
  `evidencia/todo4_respuestas_fuera_de_orden.js` (`npm install --no-save jsdom`, servidor en marcha,
  `node evidencia/todo4_respuestas_fuera_de_orden.js`; para el control, copiar el `app.js` original como
  `dashboard/app_orig.js` y pasarlo como argumento).

  | Versión | Tras la petición rápida | Tras llegar la lenta |
  |---|---|---|
  | Original | 4–7 nov, 4 filas | **1–7 nov, 7 filas (datos obsoletos)** |
  | Corregida | 4–7 nov, 4 filas | **4–7 nov, 4 filas (se mantiene)** |

  Comprobación manual en navegador (pasos del enunciado): sesión de Ana → 1–7 nov, retraso 1.2 s,
  *Actualizar* → cambiar a 4–7 nov, *Sin retraso*, *Actualizar* → la gráfica debe quedar en 4–7 y la tabla
  mostrar 4 filas aunque pasen más de 1.2 s.

### 2.5 TODO 5 — Pruebas propias (`tests/test_student.py`)

Reemplacé los tres casos omitidos por pruebas ejecutables que añaden condiciones que las visibles no
cubren (no se tocó `tests/test_visible.py`: su contenido es idéntico al original):

1. **Financiera** — `test_student_one_day_period_keeps_opening_balance_and_decimal_invariants`: período de un
   solo día, día cuyo único movimiento es inactivo, `net = ingresos − egresos` y
   `opening + Σnet = closing` con `Decimal`.
2. **Seguridad** — `test_student_foreign_company_cannot_mutate_and_errors_do_not_leak`: mutación cruzada B→A,
   mismo mensaje que cuenta inexistente, sin datos filtrados, sin filas nuevas y token inválido en mutación.
3. **Idempotencia** — `test_student_idempotency_normalizes_data_scopes_keys_and_resists_concurrency`
   (descrita en 2.3).

Para comprobar que son pruebas reales, las ejecuté contra el **código original del proyecto base**: las
tres fallan allí y pasan con la solución.

---

## 3. Resultados

- **`pytest`:** `15 passed, 1 warning` — 0 fallidas, 0 omitidas. (Al inicio: `8 failed, 4 passed, 3 skipped`.)
  El aviso es una deprecación de Starlette/HTTPX y no cuenta como falla.
- **Banco, 1–7 de noviembre de 2026:** saldo inicial **`1200.00`** (1000.00 base + 200.00 del 31 de octubre)
  y saldo final **`1450.00`**. Serie: 1 nov +300 → 1500.00; 2 nov −100 → 1400.00; 3 nov 0 → 1400.00;
  4 nov +50 → 1450.00; 5, 6 y 7 nov sin cambios en 1450.00. Si el período empieza el 4 de noviembre, el
  saldo inicial es `1400.00`.
- **Un día sin movimientos** (p. ej. 3, 5, 6 y 7 de noviembre en Banco) **sigue apareciendo** en la serie,
  con ingresos `0.00`, egresos `0.00`, `net 0.00` y el saldo **arrastrado** del día anterior. No es un
  error: el saldo no cambia si no hubo movimientos, y mantener todos los días hace que la gráfica sea continua
  y que haya exactamente un punto por día entre `fromDate` y `toDate`. El movimiento inactivo del 3 de
  noviembre (9999.00) no altera ese día.
- **Identificadores al repetir una llave** (mismos datos, llave `k1`, servidor recién iniciado):
  primer envío `tx-100`, segundo envío `tx-100` → **mismo identificador** y una sola fila. En el original
  eran `tx-100` y `tx-101`. Con el botón del dashboard los números dependen de cuántos movimientos se hayan
  creado antes en esa ejecución, pero `firstId` y `secondId` siempre coinciden (`sameId: true`).
- **Seguridad (comprobado):** Empresa A sobre `account-b-private` y sobre `account-a-closed` →
  `Cuenta no disponible`; Samuel → `Permiso insuficiente`; token ausente o inválido → `No autorizado`;
  Empresa B sí puede consultar `account-b-private` (apertura `5000.00`, cierre `7500.00`).

---

## 4. Decisión arquitectónica

> La empresa quiere avisar al navegador cuando una cuenta entre en números rojos, aunque el cálculo se
> realice en segundo plano.

**Propuesta: una combinación.** Cola/pub-sub para la comunicación **interna**, SSE para el transporte **al
navegador** y polling (consulta al cargar o al reconectar) como respaldo. No usaría WebSocket porque el flujo
es solo servidor → navegador (el cliente no envía nada); SSE funciona sobre HTTP normal, reconecta solo y
envía `Last-Event-ID`.

**Flujo desde el movimiento hasta el navegador**
1. `createTransaction` guarda el movimiento y, **en la misma transacción de base de datos**, una fila de
   «evento pendiente» (patrón *outbox*). Así nunca existe un movimiento sin su evento ni al revés.
2. Un publicador lee el outbox y publica `TransactionCreated` en una **cola** (RabbitMQ, SQS, etc.).
3. Un **worker en segundo plano** consume el mensaje, recalcula el saldo de la cuenta y, si pasó de ≥ 0 a < 0
   (solo en la *transición*, para no avisar con cada movimiento posterior), guarda una notificación y publica
   `AccountOverdrawn` en un tema de **pub/sub** por empresa.
4. Un servicio de **SSE** suscrito a ese tema reenvía el evento a los navegadores conectados **de esa
   empresa** (la empresa sale de la sesión, igual que en el TODO 1) con un `id` de evento.
5. El dashboard muestra el aviso y se actualiza la serie.

**Comunicación interna vs. transporte al navegador.** La interna (outbox → cola → worker → pub/sub) conecta
servicios de confianza y necesita *garantías de entrega*: confirmaciones (ack), reintentos, orden y cola de
mensajes fallidos. El transporte al navegador resuelve otro problema: cruzar internet hasta un cliente
no confiable, autenticado por sesión y que se conecta y desconecta. Un navegador no debe suscribirse
directamente al broker (protocolo, credenciales, aislamiento entre empresas), por eso hay una pasarela SSE
en medio. Que el cálculo sea asíncrono no implica que el navegador deba hablar con la cola.

**Si el consumidor está desconectado**
- *Worker caído:* la cola es durable; el mensaje espera sin ack y se reentrega cuando el worker vuelve (con
  reintentos y cola de mensajes fallidos si falla repetidamente).
- *Navegador desconectado:* pub/sub por sí solo pierde los mensajes, así que la notificación **también se
  guarda en base de datos**. Al reconectar, `EventSource` envía `Last-Event-ID` y el servidor reenvía lo que
  se perdió; además, al cargar la página se consultan las notificaciones no leídas (el polling de respaldo).

**Cómo evitar repetir el efecto de un evento duplicado.** Colas y pub/sub suelen dar entrega *al menos una
vez*, así que habrá duplicados. Es el mismo principio del TODO 3: **idempotencia**. Cada evento lleva un
`eventId` único; el worker lo registra en una tabla `processed_events` con restricción `UNIQUE` **en la misma
transacción que su efecto**, y si ya existe lo ignora. La notificación tiene además una llave natural
(`account_id` + inicio del episodio en rojo), así que aunque dos workers procesen el mismo evento solo puede
existir una. El navegador también descarta ids ya mostrados. Como en el examen: misma llave y mismos datos →
mismo resultado, sin repetir el efecto.

---

## 5. Uso responsable de IA

- **En qué tareas la usé:** utilicé Claude (Anthropic) para leer las instrucciones y el proyecto, reproducir los
  síntomas, proponer e implementar las correcciones de los cinco TODO, escribir las pruebas, preparar el
  script de verificación del TODO 4 y redactar este README.
- **Qué tuve que corregir o reforzar de la respuesta/código de la IA:**
  - Un primer borrador de la prueba de seguridad usaba un filtro poco claro para comprobar que no se
    filtraban datos y un `__import__("datetime")` dentro de la prueba de concurrencia; los reescribí para que
    fueran legibles y comprobaran directamente el texto del error.
  - Al revisar los bordes de `create_transaction` encontré que `Decimal` acepta `NaN`/`Infinity` y daban un error
    genérico; agregué la validación `is_finite()`.
  - No pude abrir un navegador real en el entorno de trabajo, así que el TODO 4 lo verifiqué con jsdom sobre
    el `app.js` real y el servidor real, y dejé los pasos de comprobación manual descritos en 2.4.
- **Cómo comprobé que se respetaban las invariantes:** ejecuté `pytest` (15 correctas, 0 fallidas, 0 omitidas);
  confirmé que `tests/test_visible.py` es idéntico al original; ejecuté mis tres pruebas contra el código
  original y fallan (detectan los defectos); comparé la serie contra un cálculo independiente en 300 escenarios
  aleatorios (no solo los datos visibles); probé tokens y permisos a mano; y reproduje el defecto del TODO 4
  con el código original antes de comprobar que la corrección lo elimina.

---

## Estructura del repositorio

```
app/            Backend (auth, errors, models, schema, services, store, main)
dashboard/      Dashboard estático (index.html, app.js, styles.css)
tests/          test_visible.py (sin cambios), test_student.py (propias), conftest.py
evidencia/      Script de verificación del TODO 4 (opcional)
requirements.txt · pytest.ini · operaciones.graphql · INSTRUCCIONES_EXAMEN.md
```
