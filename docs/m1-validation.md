# M1 — resultado reproducible de validación

Núcleo validado: commit [424e81d](https://github.com/Dekeitt/nexo8/commit/424e81de4f3fb7bf430a16852aaec3bd25344c36).
Fecha: 2026-12-30. [Ejecución CI #3](https://github.com/Dekeitt/nexo8/actions/runs/52847747956), con tres jobs exitosos (reference, rtl, synthesis).

## Pruebas

- **15/15** tests Python de ISA, assembler, arranque, permisos y pila.
- **786.432/786.432** vectores exhaustivos ALU: 6 operaciones × 256 × 256 × 2 entradas carry.
- **87/87** ejecuciones diferenciales: 29 ROMs dirigidas/aleatorias × 3 límites de espera (0, 3, 7).
- **27/27** opcodes retirados al menos una vez en la colección de programas.
- Reset con escritura pendiente: no se acepta escritura cancelada. Reset después de HLT: estado de arranque restaurado.
- Comparación exacta de eventos de bus, instrucciones retiradas, estado arquitectónico y fallos. **No** es prueba formal de todas las secuencias posibles.

Simulador de la CI: Icarus Verilog 12.0. El simulador emite aviso no fatal acerca de la sensibilidad de constantes seleccionadas en always_comb; la compilación, ejecución y comparación finalizaron correctamente.

## Ciclos medidos por simulación RTL

Cada columna WAIT limita el número pseudoaleatorio de ciclos de espera de cada transacción; no es una latencia fija de memoria ni una placa real.

| Carga | Instrucciones | Lecturas | Escrituras | WAIT=0 ciclos | WAIT=3 ciclos | WAIT=7 ciclos |
|---|---:|---:|---:|---:|---:|---:|
| boot (ROM 28 B) | 59 | 164 | 11 | 234 | 497 | 844 |
| arithmetic256 | 771 | 1541 | 0 | 2312 | 4624 | 7709 |
| copy256 (inicializa y copia 256 B) | 2050 | 4867 | 512 | 7429 | 15497 | 26252 |

Fuente: [log del job RTL](https://github.com/Dekeitt/nexo8/actions/runs/52847747956/job/163597345133). En boot con WAIT=7, 610 de 844 ciclos son espera (72,3%). El perfil es artificial: indica sensibilidad a latencia, no un porcentaje extrapolable a una FPGA. En boot sin espera, CPI=234/59≈3,97; no implica rendimiento por segundo sin Fmax. La carga copy256 de este test inicializa los datos en CPU y los copia; es distinta de la prueba de copia preinicializada de M0.

## Síntesis genérica

Yosys 0.52, comando documentado en rtl/README.md. [Log de síntesis](https://github.com/Dekeitt/nexo8/actions/runs/52847747956/job/163597345707).

| Componente | Celdas lógicas genéricas |
|---|---:|
| ALU | 266 |
| Núcleo sin instancia ALU | 1301 |
| Total jerárquico | **1567** |

El chequeo estructural reportó 0 problemas. Incluye puertos/registros de observabilidad de retiro. No son LUTs, transistores ni celdas físicas; no incluye memoria o periféricos. El número depende de versión, optimizaciones y biblioteca de síntesis. No se ha medido frecuencia máxima, consumo, área física ni timing.

## Conclusiones de ingeniería M1

1. Si la CPU debe ser pequeña, reducir tráfico de instrucciones y estados internos merece prioridad antes de especular o añadir paralelismo complejo.
2. La memoria y los waits pueden dominar la latencia. En M2 medir la BRAM real y UART; luego evaluar prefetch de 1–3 bytes e instrucciones compactas con el mismo programa. Un prefetch sobre bus único no elimina ancho de banda requerido: solo puede solapar transferencias con trabajo interno y debe vaciarse tras saltos.
3. Medir una variante con puertos de traza no usados/eliminados para separar coste de depuración de lógica funcional.
4. La ISA sigue siendo v0.1 hasta tener monitor/NexoOS, ABI y trazas de carga reales. No existe todavía IRQ/timer, UART RX ni aislamiento de aplicaciones.
