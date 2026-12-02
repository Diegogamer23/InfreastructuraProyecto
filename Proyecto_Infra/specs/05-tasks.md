# Entregable 3c — Tasks (plan de implementación)

> Plan incremental. Cada tarea cita el requisito que cubre. **Nada se implementa hasta que el dueño apruebe esta especificación y resuelva las decisiones abiertas** (ver §Decisiones).
> Orden pensado para evitar regresiones: infra/permisos → backend → frontend → migración/verificación.

## Decisiones abiertas a confirmar antes de empezar
- [ ] D1. Dueño del saldo de tarjeta: confirmar **opción A** (transactions mantiene `currentBalance` incremental). (Req. 2, Design §3)
- [ ] D2. Punto de partida del saldo para tarjetas con saldo manual existente: respetar como inicial **o** recalcular desde cero. (Evaluación AWS §5)
- [ ] D3. Método HTTP para confirmar/archivar: `PATCH` dedicado (preferido) vs `POST .../confirm` y `DELETE` para archivar. (Design §2, §5)
- [ ] D4. Reglas de signo del delta de saldo (gasto crédito suma consumo; ¿cómo se modela un pago/abono?). (Design §3)

## Fase 0 — Infraestructura y permisos
- [ ] 0.1 Añadir IAM `GetItem` + `UpdateItem` sobre `TransactionsTable` al rol de transactions. _(Req. 1)_
- [ ] 0.2 Añadir IAM `GetItem` + `UpdateItem` sobre `CardsTable` al rol de transactions (acceso cruzado para saldo). _(Req. 2)_
- [ ] 0.3 Añadir IAM `UpdateItem` sobre `CardsTable` al rol de cards (archivar/editar). _(Req. 3, 4)_
- [ ] 0.4 Crear rutas API Gateway `PATCH /transactions/{transactionId}` y `PATCH /cards/{cardId}` (reusando integraciones). _(Req. 1, 3, 4)_
- [ ] 0.5 Añadir `PATCH` (y `DELETE` si aplica) a `CorsConfiguration.AllowMethods`. _(Req. 1, 3, 4)_

## Fase 1 — Backend: movimientos (ciclo de vida)
- [ ] 1.1 Enrutar `PATCH /transactions/{transactionId}` en `transactions/handler.py`. _(Req. 1.1)_
- [ ] 1.2 Implementar `confirm_transaction`: `GetItem`, validar pertenencia y `status=planned`, validar `amount`/`date` nuevos, `UpdateItem` condicional a `actual` + `confirmedAt`. _(Req. 1.1–1.4)_
- [ ] 1.3 Reglas de error: 404 si no existe/no es del usuario; 409/400 si ya es `actual`. _(Req. 1.3, 1.4)_

## Fase 2 — Backend: vínculo tarjeta y saldo
- [ ] 2.1 En `create_transaction`, validar `cardId`: existe, es del usuario, `status=active`. _(Req. 2.3)_
- [ ] 2.2 Al crear/confirmar un movimiento `actual` con `cardId`, aplicar delta `ADD currentBalance :delta` con `ConditionExpression`. _(Req. 2.4)_
- [ ] 2.3 Garantizar que previstos no alteran el saldo. _(Req. 2.5)_
- [ ] 2.4 Compatibilidad: movimientos sin `cardId` siguen válidos. _(Req. 2.7)_

## Fase 3 — Backend: reglas y ciclo de vida de tarjetas
- [ ] 3.1 `save_card`: aceptar y validar `type`; validación condicional de campos crédito vs débito. _(Req. 3.1–3.4)_
- [ ] 3.2 Lectura: normalizar tarjetas sin `type` a `credit` y sin `status` a `active`. _(Req. 3.5, 4)_
- [ ] 3.3 Enrutar `PATCH /cards/{cardId}`: archivar (`status=archived`), reactivar (`active`), editar atributos con `UpdateItem` condicional (sin sobrescritura total). _(Req. 4.1, 4.4)_

## Fase 4 — Frontend
- [ ] 4.1 `MovementsPage`: cargar tarjetas activas; mostrar selector de tarjeta cuando `paymentMethod` sea débito/crédito; enviar `cardId`. _(Req. 2.1, 2.2)_
- [ ] 4.2 `MovementsPage`: acción "Confirmar" en filas `planned` con ajuste opcional de fecha/monto → `PATCH`. _(Req. 1.2, 1.6)_
- [ ] 4.3 `api.js`: añadir `confirmTransaction`, `archiveCard`/`updateCard`. _(Req. 1, 4)_
- [ ] 4.4 `CardsPage`: selector `type`, render condicional de campos de crédito/débito, métricas por tipo. _(Req. 3)_
- [ ] 4.5 `CardsPage`: botón Archivar/Reactivar y sección de archivadas; excluir archivadas del selector de movimientos. _(Req. 4.2, 4.4)_
- [ ] 4.6 Mostrar consumo por tarjeta derivado de `currentBalance` mantenido. _(Req. 2.6)_

## Fase 5 — Migración y verificación
- [ ] 5.1 (Si D2 lo requiere) script idempotente de reconciliación de `currentBalance` desde movimientos realizados. _(Evaluación AWS §5)_
- [ ] 5.2 Verificar sin regresión: dashboard (balance ignora previstos), presupuestos (consumo ignora previstos), OCR intacto. _(NFR4)_
- [ ] 5.3 Pruebas de los flujos: confirmar previsto, vincular tarjeta, archivar/reactivar, tarjeta débito vs crédito, movimiento antiguo sin `cardId`.
- [ ] 5.4 Validar `ConditionExpression` en cada `UpdateItem` (sin carreras, sin escribir ítems inexistentes). _(NFR3)_

## Riesgos
- Acoplamiento transactions→CardsTable (acceso cruzado IAM): aceptado a cambio de evitar GSIs/escaneos.
- Límite de 100 ítems del `Query` actual hace inviable el recálculo on-read: por eso se mantiene saldo incremental.
- Saldos manuales previos pueden no cuadrar tras adoptar saldo derivado (D2).
