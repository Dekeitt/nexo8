# Arquitectura experimental v0.1

## Principios

1. Codesarrollar ISA, microarquitectura, interconexión, memoria, aceleradores y SO.
2. Priorizar rendimiento por energía y área, densidad de código, latencia y determinismo.
3. Mantener el camino crítico corto y minimizar accesos a memoria antes de añadir complejidad.
4. Cada optimización debe demostrar equivalencia funcional y una mejora en una carga reproducible.

## CPU

- ALU, registros A y X y bus de datos de 8 bits; PC y SP de 16 bits.
- Espacio de direcciones plano de 64 KiB, sin MMU en v0.1.
- ISA original v0.5 de acumulador, instrucción de 1 a 3 bytes, operandos de 16 bits little-endian.
- Referencia funcional no temporizada. Primera microarquitectura RTL implementada: máquina de estados fetch/decode/execute con protocolo valid/ready/error; permite memoria síncrona. Ver [contrato M1](microarchitecture.md).
- Ejecución solapada con el fetch siguiente y lectura adelantada en la memoria, medidas frente al multiciclo de M1: [optimización](m1-optimization.md).
- No cachés, ejecución especulativa ni predicción de saltos iniciales. Evaluarlas únicamente si existe una ganancia medible.
- El ancho de 8 bits no limita los punteros a 256 direcciones, pero los cálculos de más de 8 bits requieren varias operaciones.

## Memoria y mapa de E/S provisional

| Rango | Tamaño | Uso |
|---|---:|---|
| 0000–1FFF | 8 KiB | ROM de arranque/firmware, solo lectura |
| 2000–3FFF | 8 KiB | SRAM de trabajo; la DMA de Nexo2D la lee cuando la CPU no la usa |
| 4000–BFFF | 32 KiB | RAM de vídeo de [Nexo2D](gpu-m4.md) |
| C000–FDFF | 15.5 KiB | Reservado/no mapeado |
| FE00–FE1F | 32 bytes | Registros de Nexo2D |
| FE20–FEFF | 224 bytes | Reservado/no mapeado |
| FF00 | 1 byte | UART TX, escritura |
| FF01 | 1 byte | UART status R: b0 TX listo, b1 RX disponible, b2 framing, b3 overrun |
| FF02 | 1 byte | UART RX R: extrae un byte si disponible; 0 si vacío |
| FF03 | 1 byte | UART control W: b0 limpia errores, b1 vacía FIFO y aborta trama en curso |
| FF04 | 1 byte | Temporizador R: bajo y captura 16 bits |
| FF05 | 1 byte | Temporizador R: alto capturado |
| FF06 | 1 byte | Máscara de eventos R/W: b0 RX/error, b1 timer |
| FF07 | 1 byte | Eventos R: causa sin máscara; W1C b1 timer |
| FF08 | 1 byte | FRAM: dirección baja R/W |
| FF09 | 1 byte | FRAM: dirección alta R/W (7 bits) |
| FF0A | 1 byte | FRAM: dato R/W; incrementa la dirección |
| FF0B–FF0C | 2 bytes | FRAM: CRC de los datos, R/W, parte baja primero |
| FF0D | 1 byte | CRC W: añade un byte sin tocar la FRAM |
| FF0E | 1 byte | [Puerto serie](serial-load.md#circuito): ciclos por bit menos uno, R/W |
| FF0F–FFFF | 241 bytes | Reservado/no mapeado |

La CPU arranca en 0000, SP=4000 (pila descendente; primer byte en 3FFF). Acceder a direcciones no mapeadas, violar permisos o desbordar la pila provoca error en el simulador.

En FPGA, usar BRAM en primera instancia. La memoria propia significa diseñar su mapa, interfaces, arbitraje, controlador y jerarquía; una celda SRAM/DRAM física propia es una línea de investigación de ASIC distinta que requiere caracterización y fabricación. No partir de DRAM discreta moderna como requisito del MVP.

## SoC y GPU

- E/S por memoria: UART TX/RX, temporizador de 1 ms, WFE, IRQ no anidada y SPI FRAM implementados; GPIO después. Ver [M3.3](m33-storage.md).
- [Nexo2D](gpu-m4.md): texto, teselas, sprites y copias por DMA, 320×240 sin framebuffer. Memoria de vídeo propia, para que la CPU no compita por la suya; prioridades, esperas máximas y coherencia definidas y medidas en simulación.

## Prototipo físico

Primero FPGA, después PCB propia con FPGA o chips externos; ASIC solo con capacidad de diseño físico y presupuesto. Hardware documentado mediante esquemas y PCB editables (KiCad propuesto), interfaces y plan de verificación.

La comparación con SoC modernos es de método (integración y especialización), no de rendimiento absoluto.
