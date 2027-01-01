# Objetivo FPGA: iCEBreaker (M2)

**Provisional y sin compra:** iCEBreaker v1.x, iCE40UP5K-SG48 y oscilador de placa 12 MHz. Se elige un dispositivo pequeño con flujo de herramientas abierto. La CPU sigue teniendo bus de datos de 8 bits.

## Recursos disponibles

5.280 celdas lógicas (LUT4+FF), 30 EBR de 4 Kibit = 120 Kibit (15 KiB), cuatro macros SPRAM de 32 KiB = 128 KiB y 8 DSP. Se emplea un SPRAM de 16.384 palabras de 16 bits para alojar los 8 KiB lógicos de RAM (4096 palabras físicas), sin exponer direcciones extra. El programa reside en ROM de 8 KiB sintetizada con EBR. Dejar los restantes recursos para experimentos con GPU/DMA.

| Puerto Nexo8 | Pin SG48 | Función |
|---|---:|---|
| clk_12mhz | 35 | oscilador 12 MHz |
| btn_n | 10 | botón activo bajo, reset sincronizado |
| uart_tx | 9 | TX FPGA hacia FTDI RX |
| uart_rx | 6 | RX FPGA desde FTDI TX (M3) |
| led_r_n | 11 | LED rojo activo bajo: fallo CPU |
| led_g_n | 37 | LED verde activo bajo: HLT y UART vacía |
| fram_cs_n | 27 / P2_1 | selección SPI externa |
| fram_mosi | 25 / P2_2 | salida de datos a FRAM |
| fram_miso | 21 / P2_3 | entrada de datos desde FRAM |
| fram_sck | 19 / P2_4 | reloj SPI modo 0, 6,3 MHz |
| dvi_* | Pmod 1A y 1B | [módulo DVI de 12 bits](../../docs/gpu-m4.md#placa-y-salida-de-vídeo), pines en `pins.pcf` |

Se presupone revisión compatible y jumpers serie estándar; comprobar la placa concreta antes de programar. No se toca configuración de jumpers ni se compran componentes. La UART es lógica de placa, no niveles RS-232; el USB integrado hace de puente. El botón no tiene debouncing explícito: un rebote reinicia otra vez el arranque y scrub.

Fuentes verificadas:
- [Documentación iCEBreaker](https://docs.icebreaker-fpga.org/hardware/icebreaker/)
- [Hoja de datos iCE40 UltraPlus](https://www.latticesemi.com/api/document/download?id=51968)
- [Guía SPRAM Lattice](https://www.latticesemi.com/-/media/LatticeSemi/Documents/ApplicationNotes/IK2/FPGA-TN-02022-1-3-iCE40-SPRAM-Usage-Guide.ashx?document_id=51966)
- [PCF de referencia Project IceStorm](https://github.com/YosysHQ/icestorm/blob/main/examples/icebreaker/icebreaker.pcf)
- [Restricciones iCE40 nextpnr](https://github.com/YosysHQ/nextpnr/blob/main/docs/ice40.md)

## Compilar

Desde raíz. Python 3.10+, GNU Make, Yosys, nextpnr-ice40 y Project IceStorm. En Ubuntu: `sudo apt-get install yosys nextpnr-ice40 fpga-icestorm make`. Para simulación, instalar además Icarus Verilog.

```sh
make test-soc
make fpga
# Alternativa con monitor interactivo:
make fpga-os
# Demo de la GPU:
make fpga-gpu
# Programa de prueba para la primera vez que se use una placa:
make fpga-test
```

Entregables: `build/nexo8-icebreaker.bin`, `build/icebreaker-report.json`, `build/synthesis.log` y `build/place-route.log`. No se permite ignorar fallos de timing. [Artefacto y resultados verificados en CI](../../docs/m2-validation.md). `make fpga FIRMWARE=firmware/soc_selftest.asm` recompila con el diagnóstico de SRAM y UART (122 B, salida OK seguida de LF en el SoC real; no en emulador M0, que no modela busy).

## Prueba física (pendiente)

**Empezar por la [primera prueba en la placa](../../docs/board-test.md)**, con `make fpga-test`: comprueba cada parte y escribe un informe. Lo que sigue es la prueba mínima de arranque.

1. Verificar que la placa es iCEBreaker compatible y que usa el pinout anterior.
2. Conectar USB; usar el procedimiento de programación de la placa. Con cable y placa compatibles, `iceprog build/nexo8-icebreaker.bin` programa la memoria de configuración de la placa (no ejecutar sin que el propietario lo autorice y haya verificado el objetivo; sobrescribe la imagen existente). Si se usa otra herramienta o configuración directa SRAM, seguir el manual de la placa.
3. Abrir la interfaz serie USB correspondiente en modo 115200 baud, 8N1, sin control de flujo. Abrir terminal antes de pulsar BTN_N: se limpiará RAM y se imprimirá una vez `NEXO8 BOOT` y LF. LED verde tras completar transmisión, rojo apagado.
4. Si LED rojo: fallo CPU. Si no hay texto verificar primero puerto serie, configuración y reloj. Repetir con ROM de diagnóstico; debe imprimir OK, no F.
5. Registrar revisión de placa, bitstream/commit, versión de herramientas, informe de timing, captura serial y potencia/energía medida con instrumentación adecuada, separando consumo de FTDI/LEDs/reguladores.

La generación del bitstream y un timing aprobado en herramientas no demuestran que se haya programado o medido una placa física.

Con `make fpga-os`, tras reset se espera `NexoOS 0.8` y `nexo> `; el LED verde solo se activa cuando se ejecuta `halt` y termina TX. Ver [NexoOS](../../os/README.md) para comandos y carga.

El PLL genera los relojes de vídeo (25,125 MHz) y del SoC (12,5625 MHz) a partir de los 12 MHz de la placa. Se usa `--no-promote-globals` en nextpnr para reservar los demás buffers globales. La opción más selectiva `--no-promote-ce` no está disponible en la versión 0.9-3 del CI, por eso no se usa. Para comparar la promoción automática: `make fpga-os NEXTPNR_GLOBALS=`. [Referencia de opciones de nextpnr](https://github.com/YosysHQ/nextpnr/blob/main/ice40/main.cc).

[Resultado de la compilación M3.2](../../docs/m32-validation.md): 1/8 buffers globales y Fmax 19,31 MHz estimada, PASS a 12 MHz.

FRAM externa opcional: conexión de 3,3 V compatible verificada antes de alimentar, tierra común, CS desactivado durante reset, pull-up externo en CS (y MISO si se necesita; PCF habilita el interno de MISO), WP/HOLD desactivados según hoja de datos del componente; no conectar módulos de 5 V directamente. No se usa la flash de configuración. [Contrato y plan de validación M3.3](../../docs/m33-storage.md). Va en el Pmod 2 porque el vídeo ocupa el 1A y el 1B.
