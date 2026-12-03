# Revisión visual del rediseño local

**Final result: blocked**

## Artefactos y estado

- Fuente visual: `C:\Users\santy\.codex\generated_images\01a17ea4-dd72-75c2-8c79-bbee70a466c8\exec-c67279b8-748f-46f4-9a1b-6db5f06c2298.png` (mockup de Resumen, 1487 × 1024 px).
- Implementación: `http://127.0.0.1:5173/app/dashboard`.
- Captura de implementación: observada en el navegador local mediante CUA; el navegador no expuso una ruta local exportable, así que no se guardó un PNG dentro del repositorio.
- Viewport de la implementación observada: aproximadamente 794 × 700 CSS px; densidad del dispositivo no disponible.
- Normalización: no realizada. La fuente es una vista de escritorio con datos demostrativos; la implementación observada es una vista estrecha con la cuenta autenticada y datos reales. No representan el mismo viewport ni el mismo estado.
- Estados revisados: Resumen tras cargar datos, Movimientos con dos registros existentes, Presupuestos sin límites configurados y Tarjetas sin tarjetas registradas. No se cambiaron datos.

## Evidencia y hallazgos

- En el Resumen, la jerarquía mantiene saldo mensual, estimación separada, presupuesto, movimientos recientes, gastos por categoría y acciones para registrar. La cuenta real no tiene movimientos en diciembre; muestra saldo de $0.00 y el promedio histórico de noviembre como estimación orientativa.
- En Movimientos, una captura inicial a 794 px mostró desbordamiento horizontal y dos columnas comprimidas. Se ajustaron las reglas para apilar el formulario y el historial hasta 820 px y limitar el desplazamiento de la tabla a su propio contenedor. En la captura posterior, la página ya no muestra una barra horizontal global y el historial conserva lectura en una tabla desplazable.
- Presupuestos y Tarjetas muestran los formularios y paneles en un orden legible en la vista estrecha. La captura de Tarjetas mostró cuatro métricas en dos columnas y el reporte mensual debajo.
- No se encontró un defecto funcional durante la revisión visual. Las dos filas Chedraui visibles son datos de la cuenta y se dejaron intactas.

## Comparación visual requerida

- Vista completa: la fuente y la implementación se abrieron y observaron, pero no se pudieron colocar juntas en una composición de comparación con tamaño y estado iguales. Por ello no se declara fidelidad visual aprobada.
- Regiones enfocadas: se inspeccionaron por separado saldo/estimación del Resumen y el formulario/historial de Movimientos. No se usaron capturas equivalentes de igual tamaño y contenido, así que sirven como revisión de legibilidad y responsive, no como medición de fidelidad.
- Tipografía: la app usa Segoe UI/system-ui; se ve consistente entre pantallas, pero no se hizo una comparación tipográfica normalizada contra la fuente.
- Espaciado y composición: el Resumen conserva la estructura de la referencia y se apila en la vista estrecha; las secciones secundarias quedaron legibles al apilarse.
- Colores: se mantiene la paleta verde, crema y acentos por tipo de dato. No se midieron muestras de color debido a la diferencia de captura.
- Imágenes e iconos: no hay fotografía o ilustración central en el Resumen; se emplean iconos Tabler consistentes en navegación, métricas y acciones.
- Copy: se usan datos y textos de la cuenta. No se sustituyó el saldo vacío por cifras del mockup.

## Iteraciones P0/P1/P2

1. **P2, corregido:** en Movimientos, la captura inicial mostraba el formulario y el historial comprimidos en paralelo, además de desplazamiento horizontal global. Se añadió una regla final de hasta 820 px para apilar los paneles y mantener el scroll horizontal dentro de la tabla. La captura posterior al cambio mostró el formulario de ancho completo, el historial debajo y sin barra horizontal global.
2. **P2, corregido:** en la vista estrecha, el formulario ocupaba demasiado alto y repetía instrucciones largas del comprobante. Se retiró ese texto, se agruparon monto/impuestos, categoría/fecha y estado/pago en filas compactas, y se dio más altura visual al historial con un contador de movimientos. La captura posterior mostró los dos botones de archivo en una sola línea, campos agrupados y el historial con dos filas visibles y más espacio.
3. **Bloqueo de QA, pendiente:** no se dispone de un PNG exportable de la implementación ni de una captura de la fuente normalizada al mismo viewport/estado. No se puede hacer la comparación lado a lado requerida; no se marca como aprobado.

## Checklist

- [x] Revisar visualmente Resumen, Movimientos, Presupuestos y Tarjetas en la vista local.
- [x] Corregir composición estrecha de Movimientos y compactar la captura del comprobante.
- [ ] Capturar fuente e implementación al mismo viewport y con estado comparable.
- [ ] Completar comparación lado a lado normalizada antes de declarar QA aprobado.

Bloqueo: falta una captura exportable para comparar fuente e implementación al mismo viewport y estado.

final result: blocked
