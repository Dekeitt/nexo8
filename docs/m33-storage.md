# M3.3 — NexoOS 0.3: cooperación y persistencia mínima

## Objetivo y límites

Dar utilidad a una CPU de 8 bits con un presupuesto estricto sin añadir instrucciones, registros arquitectónicos, pila por tarea, MMU ni caché. Se conserva la ISA v0.2 y la interconexión de lectura adelantada de M3+. La ROM ensamblada tiene 2312 bytes (objetivo <3072); reserva de sistema 64 B, aplicación 256 B, pila 256 B, RAM no reservada 7616 B. La etapa es prototipo digital: no hay prueba eléctrica ni medida de consumo.

## Planificador

**Sustituido en NexoOS 0.7 por [tareas de verdad](tasks.md).** Lo que sigue describe el despacho antiguo.

Dos trabajos estáticos, cada uno ilustra un handler de ejecución acotada que incrementa un contador modulo 256. `jobs 0..3` define máscara; `jobs` imprime máscara:contador0:contador1 en hexadecimal. El vector 0012h (`CALL 0x0012`) usa un solo stack; X intacto, A/flags volátiles. No hay creación de procesos, ni cambio de contexto arbitrario. La aplicación debe cooperar y no habilitar IRQ.

El dispatcher se llama en getc y en yield; comprueba el evento sticky del timer, lo reconoce una vez, invoca cada handler seleccionado en orden fijo y retorna. Los eventos se coalescen: un contador de servicios NO es un reloj, y trabajo largo (incluyendo UART bloqueante, FRAM o una app sin yield) puede retrasar un handler. El reloj coherente de 16 bits sigue disponible mediante ABI. Sin tareas (valor por defecto), solo RX despierta WFE, conservando el reposo sin transacciones. Con tareas, RX y timer despiertan; los handlers no bloquean. No se promete latencia real sin medición.

## Interfaz de almacenamiento

Un controlador sin memoria interna de almacenamiento conecta un dispositivo SPI FRAM externo compatible con protocolo READ=03, WRITE=02 y WREN=06 (modo 0, dirección de 15 bits en dos bytes, MSB primero). Objetivo provisional: FM25V02A, 32 KiB, 3.3 V; comprobar referencia y revisión reales. No se sobrescribe la flash de configuración. Conexión en el Pmod 2 desde M4 (antes Pmod 1A, que ahora ocupa el vídeo): [PCF de referencia](https://github.com/YosysHQ/icestorm/blob/main/examples/icebreaker/icebreaker.pcf). [Hoja de datos FM25V02A](https://www.infineon.com/assets/row/public/documents/10/49/infineon-fm25v02a-256-kbit-32k-8-serial-spi-f-ram-datasheet-en.pdf).

| Registro | Contrato |
|---|---|
| FF08 | Parte baja de dirección, R/W |
| FF09 | Parte alta, R/W; bit 7 ignorado |
| FF0A | Dato, R/W; una lectura espera al dato, una escritura solo si la anterior no ha salido; auto-incremento módulo 32768 |
| FF0B | Parte baja del CRC de lo que pasa por FF0A, R/W |
| FF0C | Parte alta del CRC, R/W |

CS se libera entre WREN y WRITE y al acabar cada [ráfaga](#ráfagas); SCK solo con trabajo, a 6,3 MHz. No hay polling del firmware. No hay DMA. No hay enumeración del dispositivo, identificación JEDEC, protección contra accesos de código no confiable ni garantía eléctrica. Un dispositivo ausente con MISO alto deja bancos inválidos y las escrituras devuelven ERR storage por verificación. Si se desconecta durante una actualización no se puede certificar qué ocurrió. No se expone el resto de la FRAM como un sistema de archivos arbitrario.

## Ráfagas

2027-01-01. Antes, cada byte repetía la orden y la dirección: 32 bits para leer 8, y 40 para escribirlos. La [hoja de datos](https://www.infineon.com/assets/row/public/documents/10/49/infineon-fm25v02a-256-kbit-32k-8-serial-spi-f-ram-datasheet-en.pdf) permite seguir con CS bajo, así que los accesos seguidos comparten una orden. **Los programas no cambian.**

- **Lectura:** tras entregar un byte se pide el siguiente, mientras la CPU trabaja con el anterior.
- **Escritura:** la CPU sigue en cuanto la deja pedida. El orden se conserva, y una lectura posterior espera a que termine; por eso una comprobación lee de verdad lo escrito.
- **Fin:** cambiar FF08 o FF09, pasar de leer a escribir o al revés, o 256 ciclos sin pedir nada. En reposo, CS está alto y el reloj parado.
- **Reloj:** de 1 a 6,3 MHz, la mitad del reloj de la CPU. El chip admite 25 o más. Con 16 ciclos por byte, el bucle de copia de NexoOS ya no espera. Si en la placa hiciera falta ir más despacio, `HALF_PERIOD=2` en `nexo8_fram` lo deja en 3,1 MHz.
- **CS:** se queda alto al menos dos ciclos, 160 ns; el chip pide entre 40 y 60. Y sube al menos un ciclo, 80 ns, después de que baje el reloj. Antes subía a la vez, y el chip pide 10 ns.

| | Ciclos de CPU en espera |
|---|---:|
| Primer byte de una lectura | unos 66, antes unos 390 |
| Los siguientes, si pasan 16 ciclos entre uno y otro | 0 |
| Escritura | 0 si la anterior ya ha salido |

Cuesta 134 puertas, el 1,9 % del sistema, y unas 30 celdas de la iCEBreaker. El reloj máximo estimado sigue en unos 20 MHz. Ver [tiempos con archivos](nexofs.md#comprobado).

`rtl/soc/tb_fram.sv` comprueba la orden única, la vuelta de 7FFF a 0, el reposo, un corte por reset, cada cambio de dirección en cada instante de un byte, y 10.000 accesos al azar contra un modelo que también vigila los márgenes de CS. 14 errores introducidos a propósito en el controlador, los 14 detectados. Sin probar con una FRAM real.

## CRC en el circuito

2027-01-01. Cada byte leído o escrito en FF0A entra también en un CRC-16/CCITT-FALSE, sin ciclos de más. Un programa escribe FF en FF0B y FF0C, pasa los datos y lee ahí el resultado. Cambiar la dirección no lo altera, así que un archivo repartido en varios bloques da un solo CRC; para continuar uno, se escribe el valor guardado. Un byte escrito en FF0D solo entra en el CRC: lo usa la [carga por el cable](serial-load.md).

NexoOS lo usa en todos los archivos. El formato del disco no cambia.

| | CRC en el programa | CRC en el circuito |
|---|---:|---:|
| Trabajo de la CPU por byte, además de copiarlo | una tabla y 12 instrucciones | 0 |
| ROM de NexoOS, en bytes | 5.013 | 4.446 |
| Puertas del sistema, con el bus más rápido | 7.321 | 7.462 (+1,9 %) |
| Celdas de la iCEBreaker | 2.775 | 2.832 |

El reloj máximo estimado sigue en unos 20 MHz. `rtl/soc/tb_fram.sv` compara el CRC con su definición, bit a bit, mezclado con los accesos al azar: 7 errores más introducidos a propósito, los 7 detectados.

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
