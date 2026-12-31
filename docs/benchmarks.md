# Metodología de rendimiento

Una máquina de 8 bits no vence a un SoC generalista moderno por frecuencia o rendimiento absoluto. La comparación válida usa tareas equivalentes, misma salida, misma tecnología cuando se compara microarquitectura y un presupuesto explícito.

| Métrica | Método |
|---|---|
| Densidad de código | Bytes del binario y ROM/RAM máximas de cada carga |
| Trabajo de CPU | Instrucciones retiradas, lecturas/escrituras del bus |
| Latencia | Ciclos reales RTL y segundos a Fmax medida |
| IPC | Instrucciones retiradas / ciclos en RTL |
| Coste FPGA | LUT/FF/BRAM/DSP tras síntesis e implementación |
| Energía por tarea | Joules integrados durante la tarea, incluyendo memoria y E/S; anotar plataforma, tensión, reloj y método |
| Rendimiento por vatio | Tareas correctas por segundo / potencia media |

Pruebas iniciales reproducibles: arranque UART, bucle aritmético y copia de bloque. La referencia Python solo da semántica y recuentos de operaciones, no GHz, IPC ni consumo físico. Registrar tamaño de la imagen, instrucciones, lecturas y escrituras. No comparar tiempo Python con hardware.

Siguientes cargas: CRC, consola interactiva, movimiento de teselas, lectura de almacenamiento y arranque a prompt. Comparar CPU pura vs acelerador DMA/2D por energía, área y latencia. Mantener entradas, versiones, configuración y salida esperada; repetir mediciones físicas y reportar dispersión.

## Resultado inicial (referencia v0.1)

| Carga | ROM (B) | Instrucciones | Lecturas | Escrituras |
|---|---:|---:|---:|---:|
| boot | 28 | 59 | 164 | 11 |
| 256-adds | 11 | 771 | 1541 | 0 |
| 256-byte-copy | 13 | 1026 | 2819 | 256 |

Medido ejecutando `python3 benchmarks/run.py` con Python 3.12.16; las tres cargas comprobaron su salida. Los 28 B del boot incluyen código y mensaje de prueba, no un SO.

## Máquina actual frente a M3

`benchmarks/rtl.py` y `benchmarks/density.py`: [optimización](m1-optimization.md) ISA [v0.2](memory-alu.md) y [v0.3](short-forms.md).

## Línea base RTL M1

La validación diferencial registra ciclos, esperas, instrucciones y transacciones de bus reales de la simulación. Consultar [resultados M1](m1-validation.md) para el arranque a 234 ciclos sin espera y los demás perfiles; no son mediciones de potencia ni timing físico.

## Línea base SoC M2

[Validación M2](m2-validation.md): el boot SoC tiene 4096 ciclos de scrub y 11479 hasta el fin de UART, 59 instrucciones retiradas y 10234 esperas; colocación/ruteo iCE40UP5K: 730 celdas lógicas, 16 EBR, 1 SPRAM y Fmax estimada 22,84 MHz (constraint 12 MHz). Resultados de simulación/EDA, todavía sin medición física.
