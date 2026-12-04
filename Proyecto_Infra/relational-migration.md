# Migración relacional de Finanzas Claras

## Estado

Aurora PostgreSQL Express ya existe. La base activa se determina por el parámetro `DatabaseMode` y la configuración efectiva de las tres Lambdas; la existencia del clúster no demuestra un cutover. Consulta la evidencia de despliegue más reciente para el estado verificado.

## Por qué cambiar de base

DynamoDB podía guardar tarjetas y movimientos relacionados usando un `cardId`. El vínculo de una tarjeta por sí solo no exige una base relacional. El cambio se propone para modelar con claves foráneas las relaciones entre personas, tarjetas, movimientos e ingresos/presupuestos, y facilitar reportes que cruzan esos datos. El costo es mayor complejidad de operación, conexión y migración; Aurora puede consumir créditos y no es gratis para siempre.

## Fases seguras

0. **Publicar primero los cambios compatibles con DynamoDB (opcional).** Ejecutar `DynamoDBRelease`. Actualiza el código de las funciones y las integraciones conservando DynamoDB; no crea Aurora ni la Lambda migradora. Es la opción para desplegar ahora la asociación de tarjetas, los comprobantes y los gastos previstos sin activar una base nueva.
1. **Preparar Aurora sin cambiar la aplicación.** Ejecutar el change set `PrepareAurora`: `DatabaseMode=DYNAMODB`, `EnableAuroraDatabase=true`, `EnableMigrationRunner=true`, `PauseWrites=false`. Se conserva DynamoDB como base activa y las tres tablas tienen `DeletionPolicy: Retain`.
2. **Pausar escrituras.** Ejecutar el change set `PauseWrites`. La API seguirá permitiendo consultas, pero las rutas que cambian movimientos, tarjetas, presupuestos o comprobantes responderán con HTTP 503 hasta reanudarlas. La Lambda migradora también recibe esta bandera y se niega a trabajar si la pila no está pausada.
3. **Copiar DynamoDB → Aurora.** Invocar directamente la Lambda privada `DatabaseMigrationFunction` con `{"action":"migrate","confirm":"MIGRAR","writesPaused":true}`. La función crea el esquema relacional, copia tarjetas y presupuestos antes de movimientos y verifica cantidades e identificadores. No imprime importes ni usuarios, y no borra ni cambia las tablas de origen.
4. **Revisar la verificación.** Continuar solo si devuelve `verified: true`, coinciden las cantidades, `keyMismatches` muestra cero claves faltantes/sobrantes y `valueMismatches` es cero en las tres tablas. `relations.verified` y `rollbackSerialization.verified` deben ser verdaderos. Una discrepancia revierte la transacción PostgreSQL y bloquea el cambio. Si falla, no hacer cutover; DynamoDB sigue siendo la base activa. Revisar CloudWatch Logs sin compartir datos financieros.
5. **Hacer cutover y validar en solo lectura.** Preparar/revisar un change set `Cutover` (`DatabaseMode=AURORA`, ambos flags `true`, `PauseWrites=true`) y aplicarlo. Consultar tarjetas, movimientos y presupuestos mientras las escrituras siguen pausadas.
6. **Reanudar.** Cuando las lecturas y la sesión real de Cognito estén comprobadas, ejecutar `ResumeAurora` (`PauseWrites=false`). No reanudar si las consultas del total o las relaciones fallan.
7. **Mantener el camino de regreso.** Si Aurora falla después de recibir escrituras, aplicar `PauseAurora`, copiar Aurora → DynamoDB con `{"action":"rollback","confirm":"RESTAURAR","writesPaused":true}`, exigir comparación exacta de claves y valores con `verified: true`, aplicar `Revert` (`DatabaseMode=DYNAMODB`, escrituras todavía pausadas) y finalmente `ResumeDynamoDB`. El copiado de vuelta hace upsert y no elimina filas; los adjuntos S3 siguen en su bucket privado.

El script `scripts/prepare-aurora-change-set.ps1` valida y empaqueta los cuatro paquetes Lambda, crea el change set indicado y muestra sus recursos; **no lo ejecuta**. Ejemplos desde la raíz del repositorio:

```powershell
.\scripts\prepare-aurora-change-set.ps1 -Phase DynamoDBRelease
.\scripts\prepare-aurora-change-set.ps1 -Phase PrepareAurora
.\scripts\prepare-aurora-change-set.ps1 -Phase PauseWrites
.\scripts\prepare-aurora-change-set.ps1 -Phase Cutover
.\scripts\prepare-aurora-change-set.ps1 -Phase ResumeAurora
.\scripts\prepare-aurora-change-set.ps1 -Phase PauseAurora
.\scripts\prepare-aurora-change-set.ps1 -Phase Revert
.\scripts\prepare-aurora-change-set.ps1 -Phase ResumeDynamoDB
```

La fase `Cutover` requiere que se haya migrado y verificado primero. `Revert` requiere que el copiado de regreso se haya verificado primero. Nunca ejecutar `Cutover` o `Revert` mientras haya escrituras activas.

## Modelo relacional

- `finance.app_users`: identificador Cognito validado (`sub`).
- `finance.cards`: tarjeta de crédito o débito, activa/inactiva, y datos de crédito cuando corresponden.
- `finance.transactions`: ingresos, gastos, fecha, categoría, pago, estado previsto/realizado, tarjeta opcional, presupuesto de gasto opcional y referencia al comprobante privado.
- `finance.budgets`: límite por usuario, mes y categoría.
- Índices por fecha y tarjeta para historial y reportes.

Las claves foráneas incluyen `user_id` junto a `card_id` y `budget_key`, para impedir que un movimiento se vincule con una tarjeta o presupuesto de otra persona. Un gasto se enlaza al presupuesto que coincide con su usuario, mes y categoría; si el presupuesto se crea después, también se enlazan los gastos de ese periodo. Los ingresos no consumen el límite de gastos. Al marcar un gasto previsto como realizado, se recalcula el vínculo según la fecha real. El total gastado y el disponible por presupuesto los calcula PostgreSQL con una consulta, no contando solo los cien movimientos recientes del navegador. Las Lambdas de la aplicación usan el rol SQL `finanzas_app`, autenticación IAM temporal y TLS; solo la Lambda de migración usa el rol de administración y no tiene ruta pública.

## Límite de datos

La migración es de una sola pasada con reintentos por upsert. Para comparar una copia estable se pausa la escritura en la aplicación antes de invocar. La migración no replica cambios en segundo plano. Las tablas DynamoDB y el bucket de comprobantes se conservan hasta que el equipo decida, por separado, si puede limpiar datos antiguos.

## Costo y límite del plan

La cuenta usa un plan gratuito temporal con créditos limitados. Aurora PostgreSQL Express puede estar disponible en el Free Plan dentro de sus topes, pero consumir créditos; no se debe asumir costo cero indefinido. No se cambia ni se actualiza el plan. Límites y compatibilidad: [Aurora Free Tier de AWS](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-free-tier.html) y [Aurora Express Configuration](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/CHAP_GettingStartedAurora.AuroraPostgreSQL.ExpressConfig.html).

## Verificación y reversión reforzadas

- `preflight` comprueba una conexión IAM con TLS antes de pausar; no modifica datos.
- `verify` con `confirm=VERIFICAR` y `writesPaused=true` repite la comparación completa DynamoDB → Aurora.
- `rollback-check` con los mismos flags comprueba relaciones y la serialización Aurora → DynamoDB sin escribir. No sustituye una copia real de regreso.
- `rollback` lee el estado actual de Aurora, incluyendo escrituras posteriores al cutover, y hace upsert completo en DynamoDB. La lectura consistente posterior compara valores y claves exactamente. Si existen filas extra, la verificación falla y no se autoriza cambiar de base; no se eliminan automáticamente.
- Con Aurora inaccesible después de aceptar escrituras, no se considera seguro volver al DynamoDB antiguo. Se deben recuperar primero las filas actuales de Aurora o un respaldo que contenga esas escrituras.
- Mantener escrituras pausadas durante toda la restauración. Un fallo parcial en DynamoDB puede reintentarse porque los upserts son idempotentes.
- Los errores de migración solo registran tipo de excepción, nunca valores financieros del error SQL.
- Los movimientos antiguos sin fecha se conservan con fecha nula, sin asignarles un mes ni un presupuesto inventado. Las altas normales siguen validando su fecha. La comparación conserva esa ausencia como equivalente a un atributo ausente en DynamoDB.
- La conexión permite 20 segundos y un reintento de red de 5 segundos antes de cualquier SQL; API espera 29 segundos y Lambda 30 segundos. No se repiten escrituras automáticamente.
