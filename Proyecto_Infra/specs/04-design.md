# Entregable 3b — Design

> Diseño técnico de la solución. Objetivo: la opción más limpia y sin regresiones, reutilizando el patrón actual (una Lambda por dominio, tablas separadas, montos como Decimal/string, identidad = `sub`).

## 1. Modelo de datos (atributos nuevos, sin cambiar claves)

### TransactionsTable (PK `userId`, SK `transactionId`)
Atributos nuevos, todos opcionales:
- `confirmedAt` (ISO, se escribe al pasar de planned→actual).
- `plannedAmount` / `plannedDate` (opcional, para conservar lo originalmente previsto cuando se ajusta al confirmar).
- `cardId` (ya soportado en código; se formaliza su validación).

`status` sigue siendo `actual` | `planned`. No se añade `AttributeDefinition` nueva.

### CardsTable (PK `userId`, SK `cardId`)
Atributos nuevos:
- `type`: `credit` | `debit` (requerido en altas nuevas; ausencia ⇒ se interpreta `credit`).
- `status`: `active` | `archived` (ausencia ⇒ `active`).
- Crédito: `creditLimit`, `cutoffDay`, `paymentDueDay` (solo si `type = credit`).
- Débito: `accountReference` (opcional, texto), `availableBalance` (opcional). Sin `creditLimit`.
- `currentBalance` (consumo): pasa a mantenerse de forma incremental (ver §3).

## 2. Ciclo de vida de movimientos (Req. 1)

### Endpoint nuevo
`PATCH /transactions/{transactionId}` (JWT). Body opcional: `{ "amount"?, "date"?, "status": "actual" }`.

### Lógica en `transactions/handler.py`
1. Leer el ítem con `GetItem` (requiere nuevo permiso IAM `GetItem`).
2. Validar pertenencia (`userId == sub`) y que `status == planned` (si ya es `actual`, 409/400).
3. Validar `amount`/`date` nuevos si se envían (misma validación que `create_transaction`).
4. `UpdateItem` con `ConditionExpression` `attribute_exists(transactionId) AND #status = :planned`:
   - `SET #status = :actual, confirmedAt = :now`, y `amount`/`date` si cambian.
5. Si el movimiento tiene `cardId`, aplicar el delta de saldo a la tarjeta (ver §3) **dentro de la misma operación lógica**.

### Enfoque elegido vs alternativas
- **Elegido:** endpoint `PATCH` dedicado + `UpdateItem` condicional. Mínimo, atómico por ítem, sin tocar claves.
- **Descartado:** reusar `POST /transactions` con el mismo `transactionId` (sobrescritura total) — frágil, pierde `createdAt`, no distingue crear de confirmar.

## 3. Vínculo movimiento↔tarjeta y saldo (Req. 2) — dueño del saldo

**Decisión: la Lambda de transactions es dueña del saldo de la tarjeta, mantenido incrementalmente.**

- Al **crear** un movimiento `actual` con `cardId` (o al **confirmar** un previsto con `cardId`):
  `UpdateItem` sobre `CardsTable` con `ADD currentBalance :delta` bajo `ConditionExpression attribute_exists(cardId) AND #status = :active`.
  - Gasto con tarjeta de crédito ⇒ `+amount`. Pago/abono (income asociado) ⇒ `−amount`, según reglas de producto a confirmar.
- Previstos (`planned`) **no** tocan el saldo.
- Validación de `cardId`: `GetItem` a `CardsTable` (nuevo acceso cruzado IAM) para confirmar existencia, propiedad y `status = active` antes de aceptar.

**Por qué incremental y no derivado on-read:** evita GSIs y escaneos, mantiene consistencia fuerte por `UpdateItem` atómico, y encaja con el límite de 100 ítems del `Query` actual (un recálculo on-read sería incorrecto con >100 movimientos). Alternativa on-read documentada en el entregable 2 §4 y descartada.

**Decisión abierta (producto):** punto de partida del saldo para tarjetas existentes con saldo manual (respetar como inicial vs recalcular). Resolver antes de implementar la tarea de reconciliación.

## 4. Reglas por tipo de tarjeta (Req. 3)

### Backend `cards/handler.py`
- `save_card` recibe `type`. Validación condicional:
  - `credit` ⇒ exige `creditLimit` (>0), `cutoffDay`, `paymentDueDay` (1-31).
  - `debit` ⇒ ignora/rechaza `creditLimit`/`cutoffDay`/`paymentDueDay`; acepta `accountReference`/`availableBalance` opcionales.
- Lectura: items sin `type` se normalizan a `credit` en la respuesta.

### Frontend `CardsPage.jsx`
- Selector `type` (Crédito/Débito). Render condicional del formulario (campos de crédito solo si `type = credit`).
- Métricas por tipo: crédito disponible solo para tarjetas de crédito; saldo disponible para débito.

## 5. Archivado de tarjetas (Req. 4)

### Backend
- Endpoint `PATCH /cards/{cardId}` (o `DELETE /cards/{cardId}` que internamente archiva):
  `UpdateItem SET #status = :archived` con `ConditionExpression attribute_exists(cardId)`. Soft-delete; nunca `DeleteItem`.
- Reactivación: `status = active` por el mismo endpoint.
- `list_cards` devuelve todas; el frontend separa activas de archivadas.

### Frontend
- Botón "Archivar" por tarjeta + sección/estado "Archivadas". Las archivadas no aparecen en el selector de tarjeta de Movimientos.
- Historial de movimientos sigue resolviendo el nombre de la tarjeta por `cardId` aunque esté archivada (integridad referencial preservada).

## 6. Frontend — selector de tarjeta en Movimientos (Req. 2)
- `MovementsPage` carga tarjetas activas (`listCards` filtrando `status = active`).
- Si `paymentMethod ∈ {debit, credit}`, mostrar selector de tarjeta; enviar `cardId`. Si `cash`/transferencia, no enviar `cardId`.
- Acción "Confirmar" en filas con `status = planned` que abre el ajuste de fecha/monto y llama al `PATCH`.

## 7. Infraestructura (`template.yaml`)
- IAM: añadir `GetItem`+`UpdateItem` sobre `TransactionsTable` y `GetItem`+`UpdateItem` sobre `CardsTable` al rol de transactions; `UpdateItem` sobre `CardsTable` al rol de cards.
- Rutas: `PATCH /transactions/{transactionId}`, `PATCH /cards/{cardId}` (reusando integraciones existentes).
- CORS: añadir `PATCH` (y `DELETE` si se usa) a `AllowMethods`.
- Sin tablas nuevas, sin GSIs, sin cambios de claves.

## 8. Compatibilidad y no regresión
- Dashboard y Presupuestos ya filtran por `status !== 'planned'`: al confirmar, los montos entran al cálculo sin cambios de código en esas páginas.
- Montos siguen como Decimal/string.
- OCR/recibos intactos.
- Todos los `UpdateItem` usan `ConditionExpression` (NFR3).
