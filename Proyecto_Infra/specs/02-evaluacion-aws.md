# Entregable 2 — Evaluación de cambios necesarios en AWS

> Qué cambia (y qué NO) en la infraestructura para soportar los 3 requerimientos.
> Principio rector: **cambios mínimos, reversibles y sin pérdida de datos.** `DeletionPolicy: Retain` ya protege las tablas.

## Resumen ejecutivo

| Área AWS | ¿Cambia? | Detalle |
|---|---|---|
| Esquema de tablas (PK/SK) | **No** | El esquema actual soporta todo con atributos nuevos schemaless. |
| Nuevos GSIs | **No (recomendado)** | Con el saldo de tarjeta mantenido de forma incremental, no hace falta consultar movimientos por `cardId`. Ver §4. |
| Permisos IAM | **Sí (crítico)** | Falta `UpdateItem` en las 3 Lambdas relevantes y `GetItem` en transactions. |
| Nuevas rutas API Gateway | **Sí** | `PATCH /transactions/{transactionId}`, `PATCH /cards/{cardId}` (o reutilizar POST). |
| Migración de datos | **Mínima / retrocompatible** | Atributos opcionales con defaults; sin backfill obligatorio. Ver §5. |
| Tablas / servicios nuevos | **No** | No se necesitan tablas, colas, ni otros servicios. |

## 1. Esquema de tablas: sin cambios de clave

DynamoDB es schemaless fuera de las claves. Los atributos nuevos se agregan escribiéndolos:

- **TransactionsTable**: nuevos atributos opcionales `realizedDate`, `realizedAmount`, `confirmedAt` (al confirmar un previsto). `cardId` ya está contemplado en el código.
- **CardsTable**: nuevos atributos `type` (`credit` | `debit`), `status` (`active` | `archived`), y para débito `accountReference`/`availableBalance` según diseño. `creditLimit`/`cutoffDay`/`paymentDueDay` pasan a ser condicionales (solo crédito).

**No se tocan `AttributeDefinitions` ni `KeySchema`.** Esto evita reemplazo de tabla y es 100% retrocompatible.

## 2. Permisos IAM — cambio obligatorio

Para confirmar un previsto y para actualizar el saldo de la tarjeta se requiere `UpdateItem` (con `ConditionExpression` para integridad):

| Rol | Permiso a añadir | Para qué |
|---|---|---|
| `LambdaExecutionRole` (transactions) | `dynamodb:GetItem`, `dynamodb:UpdateItem` sobre `TransactionsTable` | Leer el movimiento y cambiar `status`/fecha/monto. |
| `LambdaExecutionRole` (transactions) | `dynamodb:UpdateItem` sobre `CardsTable` **o** invocar vía un patrón acoplado | Actualizar el saldo de la tarjeta al realizarse (ver §3, decisión de dueño del saldo). |
| `CardsLambdaExecutionRole` | `dynamodb:UpdateItem` sobre `CardsTable` | Archivar/activar tarjeta (soft-delete) y editar atributos sin sobrescritura total. |

**Nota de diseño importante (acoplamiento entre dominios):** hoy transactions no tiene acceso a `CardsTable`. Dos opciones:
- **(A) Transactions escribe el saldo de la tarjeta** → añadir acceso cruzado `UpdateItem` sobre `CardsTable` al rol de transactions. Más simple, menos round-trips.
- **(B) Saldo derivado on-read en Cards** → Cards recalcula el consumo consultando movimientos. Requiere que Cards lea `TransactionsTable` (acceso cruzado + probablemente un GSI por `cardId`).

**Recomendación: opción A con mantenimiento incremental** (el saldo de la tarjeta se ajusta con `UpdateItem ... ADD currentBalance :delta` dentro de la misma operación que confirma/crea el movimiento realizado). Evita GSIs y escaneos, y mantiene el saldo siempre consistente. Se detalla en el diseño (entregable 3).

## 3. Rutas de API Gateway

Nuevas rutas en `TransactionsHttpApi` (todas con `AuthorizationType: JWT`, mismo autorizador):

- `PATCH /transactions/{transactionId}` → confirmar previsto→realizado y editar fecha/monto. (Alternativa sin cambiar método: `POST /transactions/{transactionId}/confirm`.)
- `PATCH /cards/{cardId}` → editar atributos / archivar / reactivar. (Alternativa: `DELETE /cards/{cardId}` para archivar, manteniendo soft-delete en backend.)

Requiere añadir las `AWS::ApiGatewayV2::Route` correspondientes y, para `PATCH`, incluir `PATCH`/`DELETE` en `CorsConfiguration.AllowMethods` del API (hoy solo GET, POST, OPTIONS).

## 4. Índices (GSI): no necesarios con la estrategia recomendada

- Si el saldo se mantiene incrementalmente (opción A), **no se necesita** consultar movimientos por `cardId`, por lo que **no hace falta un GSI**.
- Solo si se opta por recálculo on-read (opción B) convendría un GSI `cardId-index` (PK `userId`, SK `cardId#...`) para no escanear. Se documenta como alternativa descartada.

## 5. Migración de datos

Estrategia retrocompatible, sin backfill bloqueante:

- **Tarjetas existentes sin `type`**: tratarlas como `credit` por defecto en lectura (ya tienen `creditLimit`/fechas). Opcional: script idempotente que setee `type="credit"` y `status="active"` donde falten.
- **Tarjetas existentes sin `status`**: tratar ausencia como `active`.
- **Movimientos existentes sin `cardId`**: siguen válidos; representan pago sin tarjeta vinculada.
- **Saldo de tarjeta**: hoy es manual. Al adoptar mantenimiento incremental hay que decidir el punto de partida (ver riesgo abajo). Recomendación: un reconciliador único opcional que calcule `currentBalance` a partir de movimientos `realizados` con ese `cardId`, ejecutado una sola vez.

**Riesgo / decisión para el dueño del producto:** si el saldo pasa a ser derivado de movimientos, los saldos manuales actuales pueden no cuadrar. Hay que decidir: (a) respetar el saldo manual como "saldo inicial" y sumar deltas, o (b) recalcular desde cero ignorando el valor manual. Esto lo dejamos marcado como **decisión abierta** antes de implementar.

## 6. Qué NO hace falta

- No se crean tablas nuevas, colas, streams ni funciones adicionales.
- No se cambia el billing mode ni las políticas de retención/cifrado.
- No se toca Cognito ni el bucket de recibos.
