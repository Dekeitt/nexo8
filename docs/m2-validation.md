# M2 — resultados de SoC y FPGA

Commit de diseño validado: [8c1228f](https://github.com/Dekeitt/nexo8/commit/8c1228fda659867580cfb48408549a050bfcce32).
Fecha: 2026-12-30. [CI #9](https://github.com/Dekeitt/nexo8/actions/runs/52850980140) completó los cinco jobs reference, rtl, synthesis, soc y fpga.
Bitstream y reportes: [artefacto nexo8-icebreaker (ZIP)](https://github.com/Dekeitt/nexo8/actions/runs/52850980140/artifacts/18281692967). El artefacto tiene caducidad; se puede reproducir con `make fpga`. No es una confirmación de programación física.

## Validación RTL

- 18/18 pruebas Python + preservación de la batería M1 de 87 simulaciones CPU, 27 opcodes y 786432 vectores ALU.
- 18/18 simulaciones integradas (9 escenarios × 2 backends de RAM), incluido arranque de ROM, ejecución de RAM y fallos de bus/ISA.
- Barrido de RAM de los 8192 bytes con escritura, lectura, reinicio y scrub completo en ambos backends. Comprobación de las dos máscaras byte, límites, permisos y latencia.
- 256 valores en UART real sintetizable, con duración exacta de bits 8N1 y reinicio durante transmisión.
- Simulación de wrapper de placa: reset de configuración sin pulsar botón, reinicio por botón y estados LED. La interfaz SPRAM se verifica con modelo normal-mode propio; no es una simulación física/timing del fabricante.

| Firmware | Imagen | Salida del pin TX decodificada | Scrub (ciclos) | Ciclos después de scrub hasta fin de transmisión | Instrucciones retiradas | Ciclos de espera de bus |
|---|---:|---|---:|---:|---:|---:|
| hello.asm | 28 B | NEXO8 BOOT + LF | 4096 | 11479 | 59 | 10234 |
| soc_selftest.asm | 122 B | OK + LF | 4096 | 3376 | 180 | 1554 |

Ambos backends dieron resultados idénticos. [Log SoC](https://github.com/Dekeitt/nexo8/actions/runs/52850980140/job/163608273899).

A reloj nominal 12 MHz, desde comienzo de scrub hasta transmisión completa: hello = (4096 + 11479)/12e6 ≈ 1,298 ms; diagnóstico = (4096 + 3376)/12e6 ≈ 0,623 ms. Son conversiones de ciclos de simulación, excluyen configuración FPGA, sincronización inicial y USB/host; no son tiempos físicos medidos. UART baud efectivo ≈ 115384,6 (divisor 104).

## Síntesis y colocación/ruteo

Plataforma iCE40UP5K-SG48, Yosys 0.52, nextpnr-ice40 0.9, seed=1, constraint 12 MHz, sin relajar timing. Imagen hello de 28 B rellenada a 8192 B. [Log FPGA](https://github.com/Dekeitt/nexo8/actions/runs/52850980140/job/163608273477).

| Recurso físico (según nextpnr) | Uso | Disponible | Ocupación |
|---|---:|---:|---:|
| Celdas lógicas ICESTORM_LC | 730 | 5280 | 13,83% |
| Bloques EBR | 16 | 30 | 53,33% |
| Macros SPRAM | 1 | 4 | 25% |
| DSP | 0 | 8 | 0% |
| Buffers globales SB_GB | 5 | 8 | 62,5% |

Timing posterior al ruteo: Fmax estimada **22,84 MHz**, requisito de diseño 12 MHz superado. El camino crítico registrado termina en habilitación de PC, atraviesa lógica de control/direcciones (incluido carry de SP y decodificación de bus); su demora aproximada es 43,78 ns. El reloj físico de la placa sigue siendo 12 MHz: no hay PLL configurado. No se debe cambiar la frecuencia sin recalcular el divisor de UART y volver a verificar timing. El bitstream se generó con IceStorm y se publicó junto con reportes. La estimación de timing no es una medida eléctrica ni se ha probado en otras esquinas físicas/semillas.

## Interpretación y siguientes experimentos

- Hay margen importante de LUTs para UART RX, timer y futura GPU/DMA; EBR y buffers globales requieren atención. Se conserva el mapa lógico de 8 KiB ROM + 8 KiB RAM. Un macro de 32 KiB se usa parcialmente; el resto no es visible ni se necesita para M2.
- Para el banner, el periférico serie es la limitación: 10234/11479 ≈ 89% de los ciclos post-scrub son espera de bus, incluyendo latencia de ROM y backpressure UART. No confundir con CPI de CPU ni rendimiento de una carga computacional.
- Investigar separación de fase dirección/datos, UART con FIFO pequeña, y optimizaciones de ALU/PC/SP/prefetch comparando la línea base. El cuello de ruta crítica reportado no demuestra que una modificación concreta lo mejore.
- Queda **pendiente físico**: programar una placa compatible, verificar consola y diagnóstico, medir energía, repetir y comunicar resultados. M2 no está cerrado completamente hasta ese paso. No se ha comprado ni programado hardware ni medido consumo.
