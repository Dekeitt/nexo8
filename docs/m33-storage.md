# M3.3 — NexoOS 0.3: cooperación y persistencia mínima

## Objetivo y límites

Dar utilidad a una CPU de 8 bits con un presupuesto estricto sin añadir instrucciones, registros arquitectónicos, pila por tarea, MMU ni caché. Se conserva la ISA v0.2 y la interconexión de lectura adelantada de M3+. La ROM ensamblada tiene 2312 bytes (objetivo <3072); reserva de sistema 64 B, aplicación 256 B, pila 256 B, RAM no reservada 7616 B. La etapa es prototipo digital: no hay prueba eléctrica ni medida de consumo.

## Planificador

**Sustituido en NexoOS 0.7 por [tareas de verdad](tasks.md).** Lo que sigue describe el despacho antiguo.

Dos trabajos estáticos, cada uno ilustra un handler de ejecución acotada que incrementa un contador modulo 256. `jobs 0..3` define máscara; `jobs` imprime máscara:contador0:contador1 en hexadecimal. El vector 0012h (`CALL 0x0012`) usa un solo stack; X intacto, A/flags volátiles. No hay creación de procesos, ni cambio de contexto arbitrario. La aplicación debe cooperar y no habilitar IRQ.

El dispatcher se llama en getc y en yield; comprueba el evento sticky del timer, lo reconoce una vez, invoca cada handler seleccionado en orden fijo y retorna. Los eventos se coalescen: un contador de servicios NO es un reloj, y trabajo largo (incluyendo UART bloqueante, FRAM o una app sin yield) puede retrasar un handler. El reloj coherente de 16 bits sigue disponible mediante ABI. Sin tareas (valor por defecto), solo RX despierta WFE, conservando el reposo sin transacciones. Con tareas, RX y timer despiertan; los handlers no bloquean. No se promete latencia real sin medición.

## Interfaz de almacenamiento

Un controlador byte-a-byte inactivo entre solicitudes, sin memoria interna de almacenamiento, conecta un dispositivo SPI FRAM externo compatible con protocolo READ=03, WRITE=02 y WREN=06 (modo 0, dirección de 15 bits en dos bytes, MSB primero). Objetivo provisional: FM25V02A, 32 KiB, 3.3 V; comprobar referencia y revisión reales. No se sobrescribe la flash de configuración. Conexión en el Pmod 2 desde M4 (antes Pmod 1A, que ahora ocupa el vídeo): [PCF de referencia](https://github.com/YosysHQ/icestorm/blob/main/examples/icebreaker/icebreaker.pcf). [Hoja de datos FM25V02A](https://www.infineon.com/assets/row/public/documents/10/49/infineon-fm25v02a-256-kbit-32k-8-serial-spi-f-ram-datasheet-en.pdf).

| Registro | Contrato |
|---|---|
| FF08 | Parte baja de dirección, R/W |
| FF09 | Parte alta, R/W; bit 7 ignorado |
| FF0A | Dato, R/W; espera hasta fin de transacción; auto-incremento módulo 32768 |

CS se libera entre WREN y WRITE y después de cada operación; SCK solo con trabajo, divisor 6 por semiperiodo, nominal 1 MHz a 12 MHz de CPU. No hay polling del firmware. No hay DMA ni transferencia en ráfagas: cada dato requiere una transacción. No hay enumeración del dispositivo, identificación JEDEC, protección contra accesos de código no confiable ni garantía eléctrica. Un dispositivo ausente con MISO alto deja bancos inválidos y las escrituras devuelven ERR storage por verificación. Si se desconecta durante una actualización no se puede certificar qué ocurrió. No se expone el resto de la FRAM como un sistema de archivos arbitrario.

## NexoFS v0

**Sustituido en NexoOS 0.6 por [NexoFS 1](nexofs.md).** Lo que sigue describe el formato antiguo.

Dos archivos fijos, IDs 0/1, max 24 bytes de ASCII imprimible por archivo (por limitación deliberada de consola, 31 caracteres). Ocupan los primeros 128 B del medio: 4 bancos de 32 B. El resto está reservado. No hay nombres libres, directorios, ejecución desde disco ni sincronización concurrente.

| Offset de banco | Campo |
|---|---|
| 0 | A5 = commit válido; 00 = invalidado |
| 1 | Generación módulo 256 |
| 2 | Longitud 0..24; 0 = tombstone (borrado lógico) |
| 3..(2+len) | Datos |
| 3+len | CRC-8/ATM (poly 07, init 00) de generación, longitud y datos |
| restante | Sin uso |

Al leer, se validan ambas copias. Se elige la generación más reciente por diferencia modular positiva de 1..127. Empate/ambiguo: banco inferior (estado imposible en actualizaciones sanas consecutivas). CRC detecta corrupción accidental, no autentica. Al guardar o borrar, se invalida el banco no activo, verifica marcador, escribe nueva generación, longitud, datos y CRC, verifica CRC/campos y compara exactamente el payload; escribe A5 al final, verifica la copia comprometida. No se modifica la copia activa anterior. Bajo modelo de escrituras completas de byte, un corte antes del último byte deja el estado viejo, tras el commit queda el nuevo. Borrado es lógico: quedan datos anteriores. CRC-8 tiene colisiones; no sustituye protección frente a fallos múltiples, sabotaje ni una FRAM física validada. Se asume medio inicialmente vacío o previamente formateado por este firmware; no guardar sobre datos ajenos.

## Validación reproducible

```sh
python3 -m unittest discover -s tests -v
python3 tools/assemble.py os/nexoos.asm -o build/nexoos.bin
python3 -m emulator.nexo8_os build/nexoos.bin --disk build/disk.bin
make test-os
make test-soc
make fpga-os
```

- Pruebas Python ejecutan el ensamblado real: 36 puntos de interrupción/reinicio (30 en escritura máxima + 6 en borrado), aislamiento entre archivos, CRC corrupto, wrap de generación, verificación sin dispositivo, límites y wrap del puntero. Inyección de timer mientras CPU duerme y desactivación de trabajos.
- RTL: modelo SPI independiente de comandos/memoria; comprobación WREN/READ/WRITE, transacciones sin duplicados, espera, inactividad, reset y conservación, en RAM portable y SPRAM; transcript UART de NexoOS con datos de almacenamiento, timer y carga/ejecución, con WFE y polling.
- Requisitos de FPGA: síntesis y place-and-route a 12 MHz sin ignorar fallo de timing; mantener enlace con el baseline de M3+ y no comparar Fmax/potencia como si se hubiesen medido físicamente.
- Prueba física pendiente: comprobar tensiones/pinout, pull-up de CS y pull-up interno de MISO, CS de reset, captura SPI con analizador lógico, escribir/leer y apagar entre comandos, medir latencias y energía en régimen y reposo.

Próxima etapa M4.1: mapa y contrato de vídeo/controlador 2D; reservar memoria, definir propiedad de bus y un ensayo automatizado de rendimiento y contención. Revisar pines SPI vs vídeo antes de fabricar placa.

## Estado de validación 31/12/2026

Local: 43 pruebas funcionales PASS; 36 escenarios de corte/commit, incluidas 34 interrupciones antes de un byte y 2 operaciones completas; la referencia de equivalencia y densidad ejecutaron correctamente. El build ROM da 2312 B. La ejecución [Actions #42](https://github.com/Dekeitt/nexo8/actions/runs/52950898338) no llegó a iniciar ninguno de los 8 jobs: GitHub comunica pagos recientes fallidos o límite de gasto insuficiente. No se ha certificado aún el RTL nuevo ni place-and-route/bitstream; mantener PR separado hasta ejecutar esas pruebas. No se cambian privacidad, facturación ni permisos.
