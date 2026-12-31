# M2 — SoC de arranque Nexo8

## Arquitectura

```mermaid
flowchart TD
    CLK[Reloj 12 MHz / reset] --> INIT[Secuenciador de reset + scrub]
    INIT --> CPU[CPU Nexo8 8 bits]
    CPU <-->|valid / ready / error| FABRIC[Decodificador de direcciones 16 bits]
    FABRIC -->|0000–1FFF| ROM[ROM síncrona 8 KiB]
    FABRIC <-->|2000–3FFF| SRAM[SRAM lógica 8 KiB]
    SRAM --> ADAPT[Adaptador byte/word y máscara]
    ADAPT --> SPRAM[SPRAM 32 KiB física · UP5K]
    FABRIC -->|FF00 / FF01| UART[UART TX 8N1 115200]
    UART --> FTDI[USB serie]
    INIT --> ADAPT
```

ISA y mapa M0/M1 preservados. La memoria se decodifica de la siguiente manera (sin alias):

| Rango | Permisos | Backend | Latencia de interfaz |
|---|---|---|---|
| 0000..1FFF | R | ROM 8192 bytes | secuencial: inmediata; si no, 1 espera |
| 2000..3FFF | R/W | SPRAM 4096 words de 16 bits, o RAM portable | R: inmediata si la palabra ya está leída, si no 1 espera; W: inmediata |
| 4000..FEFF | ninguno | reservado | error al aceptar |
| FF00 | W | UART TX | espera hasta TX disponible |
| FF01 | R | bit 0 = TX disponible, resto 0 | inmediata |
| FF02..FFFF | ninguno | reservado | error al aceptar |

El controlador solo escribe cuando se acepta la petición. Para lecturas síncronas se captura el índice en un flanco; el siguiente flanco acepta el dato. Cada memoria recuerda qué dirección tiene a la salida y, al aceptarse una lectura, adelanta la siguiente: byte a byte en ROM, palabra a palabra en RAM. Escribir en RAM o el reset descartan lo adelantado. FF00/FF01 nunca se adelantan. La CPU puede mantener la solicitud durante backpressure. El adaptador selecciona byte par/impar y traduce dos máscaras byte a cuatro máscaras de nibble. Se utiliza un único macro SPRAM, con entradas de modo normal; no se presume inicialización por configuración.

## Reset y arranque

La RAM SPRAM no tiene inicialización por bitstream. Un scrub explícito pone a cero 4096 words mientras mantiene CPU y UART en reset. Coste de 4096 ciclos (341,33 us nominales a 12 MHz), más sincronización de reset y ejecución. El arranque ROM empieza en 0000, SP=4000. Una solicitud no aceptada se cancela durante reset; los contenidos previos de SRAM se borran intencionadamente. La ROM no se modifica.

## UART

115200 baud, 8N1, LSB primero, sin control de flujo. Divisor 104 a 12 MHz (115384,6 baud efectivos, +0,1603%); 10 bits por carácter. Mientras ocupado, una nueva escritura a FF00 no es aceptada, evita pérdida de bytes. El firmware puede consultar FF01. No hay FIFO, RX ni IRQ todavía. Si la CPU ejecuta HLT antes del fin del último carácter, UART sigue funcionando; LED verde solo se activa cuando ambos han finalizado.

El emulador funcional M0/M1 trata FF01 como siempre disponible; es deliberadamente no temporizado. El SoC sí modela y prueba busy; firmware que dependa de observar ese estado debe validarse en RTL.

## Verificación implementada

- Ejecutar el mismo hello.bin en CPU+ROM+RAM+UART y decodificar el pin serie de salida, no la señal interna.
- Diagnóstico de memoria y MMIO, código desde RAM, errores de permisos y fallos de CPU.
- Escribir y leer todos los 8192 bytes, verificar scrub completo antes y después de reset, byte lanes y latencia.
- Probar UART para los 256 bytes posibles, duración 8N1 y reinicio; comprobar arranque del wrapper de placa sin reset externo, botón y LEDs.
- Ejecutar cada caso con RAM portable y un modelo normal-mode independiente de la interfaz SPRAM (no modelo físico del fabricante).
- Ejecutar síntesis para UP5K, colocación/ruteo con PCF, clock constraint 12 MHz y generación de bitstream. Conservar resultados y versiones reproducibles. Ver [objetivo iCEBreaker](../hardware/icebreaker/README.md).

Resultados: [validación M2 y bitstream](m2-validation.md), anterior a la lectura adelantada; [cifras actuales](m1-optimization.md).

Pendiente de hardware real: comprobar memoria física, programar placa, confirmar texto/diagnóstico, medir energía, latencia y condiciones de reloj. No se puede afirmar Fmax física real, consumo o compatibilidad de una placa específica desde la simulación.

## Extensión M3 (vigente para el monitor)

El mapa M2 anterior describe la demo TX original. M3 añade UART RX 8N1 con sincronizador de dos FF, muestreo a mitad de bit y FIFO de 16 bytes (descarta el nuevo al llenarse, errores sticky), además de temporizador de 16 bits a 1 ms, captura coherente bajo/alto y pin RX 6 de iCEBreaker. Ver [mapa actual](architecture.md) y [ABI de NexoOS](../os/README.md). CPU, bus de 8 bits, RAM/ROM y scrub permanecen compatibles. La IRQ no se ha implementado.
