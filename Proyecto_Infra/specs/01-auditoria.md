# Entregable 1 — Auditoría del estado actual

> App "Finanzas Claras" — calculadora financiera con dashboard de balance, presupuestos, tarjetas y movimientos, desplegada en AWS.
> Esta auditoría describe **cómo funciona hoy**, con rutas de archivo y líneas. No propone cambios (eso es el entregable 3).

## 0. Arquitectura general

- **Infra**: `Proyecto_Infra/template.yaml` (CloudFormation/SAM) es la fuente de verdad. El CDK (`Proyecto_Infra/cdk/lib/finanzas-claras-stack.ts`) solo incluye ese template con `CfnInclude` y reempaqueta el código de las tres Lambdas como assets de S3; **no redefine** infraestructura.
- **Backend**: 3 Lambdas Python 3.12 independientes, una por dominio, detrás de un único HTTP API (API Gateway v2) con autorizador JWT de Cognito.
- **Datos**: 3 tablas DynamoDB separadas (no single-table), `PAY_PER_REQUEST`, `DeletionPolicy: Retain`.
- **Frontend**: React + Vite, cliente `fetch` centralizado en `frontend/src/services/api.js`. La identidad del usuario siempre es el claim `sub` del JWT.
- **Hallazgo transversal clave**: **todo** el cálculo de balance, saldo de tarjetas y consumo de presupuestos ocurre en el **frontend**, sobre un `Query` limitado a los **100 movimientos más recientes**. El backend solo guarda y lista ítems crudos.

## 1. Modelo de datos / Infraestructura AWS

### Tablas DynamoDB (`template.yaml`)

| Tabla | PK (HASH) | SK (RANGE) | GSI | Notas |
|---|---|---|---|---|
| `TransactionsTable` | `userId` (S) | `transactionId` (S) | ninguno | `transactionId = "{createdAt}#{uuid}"`, ordenable por fecha. `SSEEnabled`. |
| `BudgetsTable` | `userId` (S) | `budgetKey` (S) | ninguno | `budgetKey = "{month}#{category}"`. `SSEEnabled`. |
| `CardsTable` | `userId` (S) | `cardId` (S) | ninguno | Nombre físico `${AWS::StackName}-CardsTable`. |

Solo se declaran los atributos de clave; el resto es schemaless y lo escriben las Lambdas.

### Lambdas, rutas y permisos IAM

| Lambda | Código | Rutas HTTP | Permisos DynamoDB |
|---|---|---|---|
| `DemoFunction` (transactions) | `backend/src/transactions` | `POST /transactions`, `GET /transactions`, `POST /receipts/upload-url`, `GET /receipts/{receiptId}` | **solo** `PutItem`, `Query` sobre `TransactionsTable` + S3 `receipts/*` |
| `CardsFunction` | `backend/src/cards` | `GET /cards`, `POST /cards` | `GetItem`, `PutItem`, `Query` sobre `CardsTable` |
| `BudgetsFunction` | `backend/src/budgets` | `GET /budgets`, `POST /budgets` | **solo** `PutItem`, `Query` sobre `BudgetsTable` |

- **Ningún rol tiene `UpdateItem` ni `DeleteItem`.** Toda "actualización" es un `PutItem` (sobrescritura total del ítem).
- Otros recursos: bucket S3 `ReceiptsBucket` (privado, cifrado, lifecycle 30 días), Cognito `FinanceUserPool` + `FinanceWebClient`.

## 2. Backend (Lambdas Python)

### Movimientos — `backend/src/transactions/handler.py`

Campos del ítem (`create_transaction`, construido ~L116-146):

- `userId`, `transactionId` (`{createdAt}#{uuid}`).
- `type`: `expense` | `income` (default `expense`).
- `status`: `actual` (realizado) | `planned` (previsto), default `actual` (L90-92).
- `amount` (Decimal > 0), `tax` (opcional ≥ 0), `category` (texto libre, truncado a 60, **no** validado contra lista), `description` (≤ 200), `date` (`YYYY-MM-DD`).
- `paymentMethod`: `cash` | `debit` | `credit`, default `cash` (L102-107).
- `cardId`: **se acepta y se guarda tal cual** si viene no vacío (L135-137), pero **no se valida** que exista en `CardsTable` ni que `paymentMethod == credit/debit`.
- `receiptId` (opcional, verificado en S3), `createdAt`.

**Hallazgos:**
- Persistencia siempre con `put_item`. **No existe endpoint ni acción para editar un movimiento o cambiar su `status` de `planned` a `actual`.** No hay `PUT`/`PATCH`/`DELETE`.
- `list_transactions` hace `Query` por `userId`, `ScanIndexForward=False`, `Limit=100`.
- **No hay ningún cálculo de balance, saldo de tarjeta ni consumo de presupuesto en el backend.** El `cardId` guardado nunca se usa para actualizar la tarjeta.
- Existe un atajo de demo (`action == "save-demo"`) que inserta un movimiento con `userId = "demo-user"` sin autenticación.

### Tarjetas — `backend/src/cards/handler.py`

Atributos del ítem (`save_card`, L108-146):

- `userId`, `cardId`, `name` (≤80), `issuer` (≤60).
- `creditLimit` (Decimal > 0, **obligatorio**).
- `currentBalance` (Decimal ≥ 0, default "0").
- `cutoffDay`, `paymentDueDay` (enteros 1-31, **obligatorios**).
- `createdAt`, `updatedAt`.

**Hallazgos:**
- **No se diferencia débito vs crédito.** El modelo asume crédito siempre: exige `creditLimit`, `cutoffDay` y `paymentDueDay`. No hay campo `type`/`kind`.
- **No existe borrado ni archivado**: no hay campo `active`/`archived`/`status`, ni endpoint DELETE, ni permiso IAM `DeleteItem`.
- La "actualización" es sobrescritura: `get_item` para saber si existía, luego `put_item` con todos los campos. `currentBalance` lo escribe el usuario a mano; **no se deriva de los movimientos**.

### Presupuestos — `backend/src/budgets/handler.py`

- Ítem: `userId`, `budgetKey = "{month}#{category}"`, `month` (`YYYY-MM`), `category` (validada contra `ALLOWED_CATEGORIES`, 10 categorías), `limitAmount` (Decimal > 0), `updatedAt`. Upsert por `put_item`.
- `list_budgets` solo devuelve los límites (filtro opcional por `?month=`). **No calcula consumo ni lee movimientos.**

### Patrón HTTP común
Las tres Lambdas comparten `response()`, `json_default` (Decimal→string, por eso los montos llegan como strings al frontend), y manejo de errores 400/401/500 uniforme.

## 3. Frontend (React / Vite)

### Cliente API — `frontend/src/services/api.js`
`fetch` nativo. Base URL: `/api` en dev (proxy Vite), `VITE_API_BASE_URL` en prod. Manda `Authorization: Bearer {idToken}`. Funciones: `listTransactions`, `createTransaction`, recibos, `listBudgets`/`saveBudget`, `listCards`/`saveCard`. **No hay funciones de update/delete** porque la API no las ofrece.

El hook `hooks/useTransactions.js` carga la lista una vez y la comparte entre Dashboard, Movimientos y Presupuestos.

### Movimientos — `pages/MovementsPage.jsx`
- Formulario captura `type`, `status` (Realizado/Previsto, L~L del select de estado), `amount`, `tax`, `category` (10 fijas), `date`, `paymentMethod` (Efectivo/Débito/Crédito), `description`.
- **El formulario NO tiene selector de tarjeta (`cardId`).** Aunque el backend lo acepta, la UI nunca lo envía.
- Historial: muestra `status-pill` que distingue Previsto vs Realizado. **No hay acción para confirmar un previsto ni para editar.**
- OCR de ticket: lectura local (Tesseract.js), sube a S3, prerellena el formulario y fuerza `status: 'actual'`.

### Dashboard — `pages/DashboardPage.jsx`
Cálculo 100% client-side:
- `actual = transactions.filter(status !== 'planned')`.
- **Balance registrado** = `sum(income − expense)` sobre realizados.
- Ingresos/Gastos del mes = realizados del mes. **Gastos previstos** = `planned` no-income del mes.
- Distingue bien previsto vs realizado: los previstos solo alimentan "Gastos previstos", nunca el balance.

### Tarjetas — `pages/CardsPage.jsx`
- Formulario: `name`, `issuer`, `creditLimit`, `currentBalance`, `cutoffDay`, `paymentDueDay`. **Sin campo débito/crédito** (asume crédito). Permite editar (reenvía con mismo `cardId`). **Sin botón eliminar/archivar.**
- `creditLimit` y `currentBalance` son obligatorios en la validación cliente (L~119-131).
- Métricas: `totalLimit`, `totalBalance`, crédito disponible = `limit − balance`, utilización, `nextPayment`. `currentBalance` es manual, no derivado de movimientos.

### Presupuestos — `pages/BudgetsPage.jsx`
- Cruza budgets con transactions. `spentForCategory` (L33-40) suma gastos del mes, categoría coincidente, `type !== 'income'` **y `status !== 'planned'`** → solo gastos reales.
- Lista "Gastos sin límite" para categorías con gasto real sin presupuesto.

## 4. Resumen de brechas frente a los requerimientos

| # | Requerimiento | Estado actual |
|---|---|---|
| 1 | Transición `previsto → realizado` + editar fecha/monto real | **No existe** ni API, ni permiso IAM `UpdateItem`, ni UI. El dashboard/presupuestos ya distinguen status en lectura, así que el cálculo se respetará automáticamente al confirmar. |
| 2 | Vincular movimiento a `cardId` concreto y actualizar saldo de esa tarjeta al realizarse | `cardId` se guarda pero **la UI no lo envía** y **nunca se usa** para actualizar la tarjeta. `currentBalance` es manual. |
| 3a | Atributos condicionales débito vs crédito | **No se diferencia**; modelo y formulario asumen crédito con límite y fechas obligatorias. |
| 3b | Eliminar/archivar tarjeta sin romper integridad ni historial | **No existe** borrado/archivado; sin `DeleteItem`, sin estado, sin UI. |
