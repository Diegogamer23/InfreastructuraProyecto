# Entregable 3a — Requirements

> Especificación de requisitos en formato EARS (Easy Approach to Requirements Syntax).
> Alcance: ciclo de vida de movimientos, vínculo movimiento–tarjeta, reglas de negocio y ciclo de vida de tarjetas. Sin regresiones en dashboard, presupuestos ni OCR.

## Requisito 1 — Transición de "previsto" a "realizado"

**Historia:** Como usuario, quiero confirmar un movimiento previsto como realizado y ajustar su fecha y monto reales, para que mi balance refleje lo que de verdad ocurrió.

#### Criterios de aceptación
1. CUANDO el usuario confirma un movimiento con `status = planned`, EL SISTEMA DEBERÁ cambiar su `status` a `actual` y registrar `confirmedAt`.
2. CUANDO el usuario confirma un previsto, EL SISTEMA DEBERÁ permitir editar opcionalmente el `date` y el `amount` reales, validándolos (fecha `YYYY-MM-DD`, monto > 0) antes de persistir.
3. SI el movimiento ya está en `status = actual`, ENTONCES EL SISTEMA DEBERÁ rechazar la confirmación con un error claro y no modificar el ítem.
4. SI el movimiento no existe o no pertenece al usuario autenticado, ENTONCES EL SISTEMA DEBERÁ responder 404 sin filtrar datos de otros usuarios.
5. MIENTRAS un movimiento siga en `status = planned`, EL SISTEMA DEBERÁ excluirlo del balance registrado, de los gastos reales del mes y del consumo de presupuestos, mostrándolo solo como "previsto".
6. CUANDO un previsto pasa a realizado, EL SISTEMA DEBERÁ reflejarlo en el balance, los gastos del mes y el consumo de presupuestos sin recargar manualmente más allá del refresco existente.

## Requisito 2 — Vínculo explícito movimiento ↔ tarjeta

**Historia:** Como usuario con varias tarjetas, quiero indicar con qué tarjeta específica hice un movimiento, para saber cuánto he consumido en cada una.

#### Criterios de aceptación
1. CUANDO el usuario registra o confirma un movimiento con forma de pago con tarjeta, EL SISTEMA DEBERÁ permitir seleccionar una tarjeta registrada y guardar su `cardId`.
2. CUANDO la forma de pago es `cash` o transferencia sin tarjeta, EL SISTEMA DEBERÁ permitir no asociar ninguna tarjeta (`cardId` ausente).
3. SI se envía un `cardId`, ENTONCES EL SISTEMA DEBERÁ validar que la tarjeta exista, pertenezca al usuario y esté activa antes de aceptar el movimiento.
4. CUANDO un movimiento con `cardId` queda en `status = actual`, EL SISTEMA DEBERÁ actualizar el saldo/consumo de **esa** tarjeta de forma consistente.
5. MIENTRAS un movimiento con `cardId` siga en `status = planned`, EL SISTEMA NO DEBERÁ alterar el saldo real de la tarjeta (podrá mostrarse como consumo previsto, por separado).
6. CUANDO el usuario visualiza una tarjeta, EL SISTEMA DEBERÁ mostrar el consumo derivado de sus movimientos realizados asociados.
7. EL SISTEMA DEBERÁ preservar la compatibilidad con movimientos antiguos sin `cardId`, tratándolos como pagos sin tarjeta vinculada.

## Requisito 3 — Atributos condicionales por tipo de tarjeta

**Historia:** Como usuario, quiero que la app distinga tarjetas de crédito y de débito, para capturar solo los datos que aplican a cada una.

#### Criterios de aceptación
1. CUANDO el usuario registra una tarjeta, EL SISTEMA DEBERÁ requerir elegir su `type`: `credit` o `debit`.
2. SI `type = credit`, ENTONCES EL SISTEMA DEBERÁ requerir `creditLimit`, `cutoffDay` y `paymentDueDay`, y calcular crédito disponible como `creditLimit − consumo`.
3. SI `type = debit`, ENTONCES EL SISTEMA NO DEBERÁ pedir ni asignar `creditLimit`, `cutoffDay` ni `paymentDueDay`, y manejará saldo disponible o cuenta asociada sin límite de crédito.
4. SI el usuario envía atributos que no aplican a su tipo (ej. `creditLimit` en una de débito), ENTONCES EL SISTEMA DEBERÁ rechazarlos o ignorarlos de forma explícita y documentada.
5. EL SISTEMA DEBERÁ tratar las tarjetas existentes sin `type` como `credit` para no romper datos previos.

## Requisito 4 — Eliminación / archivado de tarjetas

**Historia:** Como usuario, quiero quitar una tarjeta que ya no uso, sin perder el historial de los movimientos que hice con ella.

#### Criterios de aceptación
1. CUANDO el usuario archiva una tarjeta, EL SISTEMA DEBERÁ marcarla con `status = archived` (soft-delete) en lugar de borrar el registro.
2. CUANDO una tarjeta está archivada, EL SISTEMA NO DEBERÁ ofrecerla para nuevos movimientos, pero DEBERÁ conservarla visible como referencia histórica.
3. EL SISTEMA DEBERÁ preservar la integridad referencial: los movimientos pasados con el `cardId` de una tarjeta archivada DEBERÁN seguir mostrando correctamente su tarjeta.
4. CUANDO el usuario reactiva una tarjeta archivada, EL SISTEMA DEBERÁ volver a permitir su uso.
5. SI el usuario solicita borrado definitivo, ENTONCES EL SISTEMA DEBERÁ advertir el impacto y solo proceder si no rompe el historial (recomendado: no exponer borrado duro en la primera versión).

## Requisitos no funcionales / sin regresión
- NFR1: Los montos siguen viajando como strings (Decimal→str) y convirtiéndose con `Number(...)`.
- NFR2: Toda operación nueva exige JWT válido y opera solo sobre datos del `sub` autenticado.
- NFR3: Las operaciones de escritura usan `ConditionExpression` para evitar condiciones de carrera y escrituras sobre ítems inexistentes.
- NFR4: El flujo de OCR/recibos y el cálculo existente de dashboard/presupuestos no deben cambiar su comportamiento salvo lo descrito.
- NFR5: Cambios de infra reversibles; sin reemplazo de tablas ni pérdida de datos.
