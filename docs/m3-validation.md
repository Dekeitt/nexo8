# M3 — validación de NexoOS 0.1

Resultados reproducibles del commit `e0dd4974d6cb9e41508857203a674234a4a415f1`, [GitHub Actions #18](https://github.com/Dekeitt/nexo8/actions/runs/52861941648), 31-12-2026 (hora de España). Las cifras de simulación y place-and-route no son mediciones eléctricas.

## Firmware y simulación

| Métrica | Resultado |
|---|---:|
| ROM ensamblada | 1164 B / 8192 B (14,21%) |
| Estado del sistema reservado | 64 B |
| Pila reservada | 256 B |
| Pico de pila observado en guion OS | 5 B |
| Página de app reservada | 256 B |
| App de demostración | 28 B |
| RAM libre fuera de reservas | 7616 B (92,97%) |
| Primer prompt completo por TX (desde fin del reset externo, incluye scrub) | 22.825 ciclos = 1,902 ms a 12 MHz |
| Instrucciones retiradas al primer prompt TX | 243 |
| Guion punta a punta (ambos backends de RAM) | 551.314 ciclos, 26.880 instrucciones retiradas |
| Bytes TX decodificados por sesión | 482 |

Pasan 25 pruebas Python en ese commit (se añadió después una prueba de carga máxima de 255 B e invalidación tras carga fallida), regresiones previas de CPU y SoC, barrido de RX de los 256 valores, falsos arranques, framing, FIFO de 16 bytes, overrun, limpieza, flush, divisor de timer, snapshot coherente y rollover. El banco integrado envía caracteres por RX físico simulado, recibe y decodifica TX (115200, 8N1), comprueba prompt, comandos, retroceso, longitud máxima, error de carga cero, carga binaria por eco, `run`, retorno con pila inicial y `halt`. Transcript de 482 B idéntico al emulador funcional salvo hex del reloj (las bases de tiempo son distintas). El emulador usa una cola abstracta, no verifica tiempos serie. Pico de pila de 5 B solo para el guion ensayado; no garantiza aplicaciones arbitrarias.

## FPGA iCEBreaker iCE40UP5K-SG48

Artefacto [nexo8-os-icebreaker](https://github.com/Dekeitt/nexo8/actions/runs/52861941648/artifacts/18286397768). Reloj objetivo 12 MHz y seed 1; informe final nextpnr, no frecuencia medida en placa.

| Recurso | Usado | Total |
|---|---:|---:|
| Celdas lógicas | 935 | 5280 |
| EBR | 17 | 30 |
| SPRAM | 1 | 4 |
| Buffers globales | 7 | 8 |
| I/O | 6 | 96 |
| Fmax estimada | 20,10 MHz | objetivo 12 MHz (PASS) |

Comparación orientativa con [M2](m2-validation.md): 730 LC, 16 EBR, 1 SPRAM y 22,84 MHz para el boot anterior; M3 monitor añade 205 LC, 1 EBR y reduce Fmax estimada ~12%. Cambian tanto periféricos como contenido ROM y enrutado: no es medición aislada de RX/timer. El uso de 7/8 buffers globales merece revisar resets/enables y promoción automática antes de añadir IRQ/GPU. No se ha aumentado el reloj de placa ni se infiere ahorro energético.

## Límites / próximos criterios

- No se ha programado una placa ni verificado señal eléctrica, tolerancia a baudios, espectro o consumo. Modelo SPRAM es funcional, no modelo físico del fabricante.
- Medir latencia de servicio, consumo en polling e IRQ/espera con el mismo firmware y fuente de eventos, y documentar frecuencia, versión, potencia en reposo/activa y energía por evento. 1,902 ms es tiempo simulado hasta último byte de prompt, no latencia de reacción del usuario ni tiempo desde alimentación.
- No hay IRQ, scheduler, filesystem, protección ni loader reubicable. `run` ejecuta código de confianza. Mantener compatibilidad con los 27 opcodes y medir beneficio de cada extensión.
