# M3.2 — resultados de WFE, IRQ y optimización de RX

Datos digitales reproducibles del 31-12-2026. **No son vatios ni mediciones de una placa física.**

## Comparación controlada

Commit `b72c500a69233962d1f525a846654e29ff7a3241`, [CI #30](https://github.com/Dekeitt/nexo8/actions/runs/52927552936), trabajos OS/SoC/reference superados. A/B con idéntico núcleo, periféricos y ROM de 1177 B salvo un único byte (WFE 02 vs NOP 00). Ambas variantes completan el mismo transcript UART de 482 B (excepto el valor concreto del reloj), obtienen resultados idénticos en los dos backends SRAM. Ventana de reposo de 12000 ciclos a 12 MHz: 1 ms desde consola estable, sin datos RX. Latencia medida desde byte disponible en FIFO RX hasta aceptación de lectura FF02, no desde inicio de trama.

| Métrica | Polling | WFE |
|---|---:|---:|
| Instrucciones retiradas en 1 ms de reposo | 2087 | 0 |
| Transacciones de bus en reposo | 5217 | 0 |
| Ciclos quietos WFE durante esa ventana | 0 | 12000 |
| RX FIFO a pop | 32 ciclos / 2,67 us | 40 ciclos / 3,33 us |
| Instrucciones de sesión completa | 32447 | 6291 |
| Ciclos de sesión completa | 563666 | 563584 |
| Primer prompt completo, incluyendo scrub | 22825 ciclos | 22825 ciclos |
| Pico de pila de la sesión | 5 B | 5 B |

El camino que despierta añade 8 ciclos (0,67 us) frente a polling para ese estímulo concreto, y elimina el 100% de instrucciones y transferencias en la ventana inactiva; retiradas de sesión -80,61%. Esto reduce actividad del núcleo/bus, pero no garantiza una reducción equivalente de potencia: el reloj, UART, timer y estática de FPGA permanecen. La latencia observada no es un peor caso general bajo backpressure o IRQ. El monitor ocupa 1177 B (+13 B frente al 0.1 de 1164 B) y conserva las reservas de RAM (7616 B libres fuera de reservas). El primer prototipo tenía 1183 B y 55 ciclos de respuesta WFE; se sustituyeron dos lecturas de status por una y evitó JMP después de WFE, ahorrando 6 B y 15 ciclos bajo este estímulo.

## Interrupciones

- 31 pruebas Python (incluido impacto de IRQ a CALL y conservación de A/X/PC/Z/C); 29 opcodes por retiro sin fuente activa, WFE e IRET por pruebas de eventos.
- Banco dirigido: evento durante CALL con siete ciclos de backpressure, transferencias no canceladas, IRQ en frontera, sin anidamiento, contexto intacto, IRET, WFE con IE=0 y evento previo a la espera, reset y HLT terminal.
- Demo de 103 bytes con cuatro IRQ de timer, 3624 ciclos en espera, 210 transacciones totales y **0 transacciones de pila** en ambos backends. Reloj parametrizado de 1 MHz para esta prueba (cada tick 1000 ciclos), no medición del prototipo 12 MHz.
- MMIO: máscara R/W, causas independientes de máscara, W1C simultáneo a tick nuevo (nuevo gana), reset de máscara; pruebas en ambas RAM. Continúan regresiones ALU, CPU, UART y SoC.

## FPGA

Primera síntesis de la extensión, promoción por defecto ([CI #28](https://github.com/Dekeitt/nexo8/actions/runs/52927297028)): 1028/5280 LC, 17/30 EBR, 1/4 SPRAM, 8/8 buffers globales, Fmax final estimada 19,92 MHz a objetivo 12 MHz. Frente a M3 anterior, +93 LC para toda la extensión; comparar con cautela al cambiar netlist, firmware y ruta. La saturación de buffers globales limita futuras ampliaciones. El intento `--no-promote-ce` en CI #30 falló porque la versión nextpnr 0.9-3 no reconoce esa opción. Se implementó buffer explícito de reloj y `--no-promote-globals` para repetir la colocación sin promoción automática de otras señales.

## Mapeo final con reloj explícito

Commit `1269372ea8ba298bf90c3d138767057a263a3c84`, [CI #32](https://github.com/Dekeitt/nexo8/actions/runs/52927894083). El wrapper de iCEBreaker instancia un SB_GB solo para el reloj de placa; `--no-promote-globals` evita promoción automática de otras señales. Mismo objetivo de 12 MHz y seed 1, con nextpnr 0.9-3:

| Recurso | Promoción automática (CI #28) | Reloj explícito (CI #32) |
|---|---:|---:|
| Celdas lógicas | 1028 | 1049 de 5280 |
| EBR | 17 | 17 de 30 |
| SPRAM | 1 | 1 de 4 |
| Buffers globales | 8 | **1 de 8** |
| Fmax final estimada | 19,92 MHz | 19,31 MHz (PASS a 12 MHz) |

Se liberan siete buffers globales a costa de 21 LC adicionales y una caída estimada de Fmax del 3,06% vs promoción automática. No atribuir la diferencia a la CPU: cambia el mapeo de señales. El reloj global sigue a la frecuencia de placa de 12 MHz, sin clock gating, y el modelo SB_GB de testbench es funcional, sin skew real. No se presupone que los siete buffers libres basten para cualquier GPU.

Artefacto [bitstream de NexoOS 0.2 con reloj explícito](https://github.com/Dekeitt/nexo8/actions/runs/52927894083/artifacts/18313989182) y [boot legacy](https://github.com/Dekeitt/nexo8/actions/runs/52927894083/artifacts/18314137059). Se generaron por separado; validación física pendiente.

## Con la CPU sin ciclos muertos

Las cifras anteriores son de la CPU multiciclo. Con la [CPU actual](m1-optimization.md) y la misma ROM, WFE sigue sin instrucciones ni transacciones en los 12.000 ciclos de reposo. De RX a pop pasan 18 ciclos (17 con polling), y la sesión completa tarda 561.013.

## Alcance

IRQ no anidadas, WFE quiescente sin clock gating, bucle de eventos de demostración. Pendientes: scheduler general de NexoOS, almacenamiento persistente, programación y consumo físico, y evaluación de prefetch/pipeline con las ROM reales.
