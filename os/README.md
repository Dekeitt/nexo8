# NexoOS 0.5 — monitor ROM y servicios cooperativos

Sistema mínimo original para la ISA Nexo8 v0.3. Arranca en ROM, ofrece una consola por UART y en [pantalla](../docs/gpu-m4.md) (40×30), carga aplicaciones nativas en RAM y las ejecuta mediante CALL/RET. Incluye dos trabajos cooperativos estáticos y almacenamiento de dos archivos. **No** es todavía un SO multitarea general, ni ejecuta binarios de AtomOS, Unix o de otra ISA. No hay protección de memoria: usar solo código de confianza.

## Ejecutar sin FPGA

Desde la raíz, Python 3.10+:

```sh
python3 tools/assemble.py os/nexoos.asm -o build/nexoos.bin
python3 -m emulator.nexo8_os build/nexoos.bin --disk build/disk.bin
```

Crear `build/` antes si no existe. El emulador es funcional (UART sin retardos y reloj sintético de 1 tick por 100 instrucciones); no mide ciclos, caudal serie ni potencia. Los ticks sintéticos solo avanzan con instrucciones retiradas; las pruebas inyectan ticks durante WFE. El archivo `--disk` de 32 KiB se persiste al salir normalmente (snapshot atómico, no simula un corte del proceso). Para una sesión binaria reproducible, usar `--script archivo` con entrada terminada en `halt\r`. `--png archivo` guarda la pantalla final.

| Comando | Función |
|---|---|
| `help` | Lista de comandos |
| `info` | CPU y capacidades |
| `mem` | RAM reservada, aplicación, pila y espacio libre |
| `time` | Tiempo de actividad desde fin del scrub, milisegundos hexadecimales módulo 65536 |
| `jobs` / `jobs 0..3` | Máscara y dos contadores de servicio en hex; 0 deshabilita; 1/2 seleccionan un trabajo; 3 ambos |
| `save 0 texto` / `save 1 texto` | Guarda texto ASCII de 1–24 bytes en archivo fijo 0 o 1 |
| `cat 0` / `cat 1` | Lee el último registro válido |
| `del 0` / `del 1` | Borrado lógico mediante registro vacío, no borrado seguro |
| `ls` | Longitudes hex por archivo; 00 = vacío |
| `cls` | Restaura y borra la pantalla |
| `load` | Carga binaria con eco de lectura de RAM, 1–255 bytes |
| `loadw` | Igual, con la longitud en 2 bytes (bajo, alto): 1–7680 |
| `run` | CALL 2100h si se ha cargado una aplicación |
| `halt` | HLT, reiniciar placa para volver al monitor |

Entrada ASCII sensible a mayúsculas, comandos exactos de hasta 31 caracteres, CR o LF, retroceso BS/DEL; CRLF admitido en comandos ordinarios. Una línea que alguna vez supera 31 caracteres se descarta al terminar. Errores UART se notifican y se vacía la cola. A 115200 baud, 8N1, sin control de flujo, no pegar entradas largas o continuas sin esperar respuestas.

## Mapa de RAM y presupuesto

| Rango | Bytes | Uso |
|---|---:|---|
| 0000–1FFF | 8192 ROM | Monitor ensamblado (2832 B, 768 de ellos la fuente) y vectores; relleno hasta 8 KiB |
| 2000–203F | 64 | Estado del monitor, línea y temporales |
| 2040–2046 | 7 | Rutina del cargador; libre después |
| 2040–20FF | 192 | Variables de la aplicación, al alcance de las [direcciones cortas](../docs/short-forms.md) |
| 2100–3EFF | 7680 | Aplicación: imagen desde 2100, datos después |
| 3F00–3FFF | 256 | Reserva de pila descendente, SP inicial 4000h |

RAM para la aplicación: 7872 B (96%). No es un heap ni un gestor de memoria; la reserva de pila es contractual, no un límite físico adicional. De las instrucciones que añadió la ISA v0.2, el monitor utiliza WFE y DI; utiliza también las que [operan A con memoria](../docs/memory-alu.md). Mantiene ABI y páginas existentes.

## ABI v0.1 experimental

Vectores ROM de 3 bytes (JMP absoluto); llamar siempre al vector y terminar con RET. No depender de direcciones internas del monitor. A, X y flags caller-saved salvo garantías expresas. Little endian para punteros.

| Vector | Servicio | Contrato |
|---|---|---|
| 0003 | putc | A = byte; bloquea hasta aceptar TX; preserva A y X; escribe también en pantalla (CR, LF y BS; ignora otros controles) |
| 0006 | getc | bloquea hasta dato o error; C=1 dato válido en A, C=0 error; preserva X; en error no consume el dato |
| 0009 | ticklo | A = contador bajo y captura lectura coherente de 16 bits |
| 000C | tickhi | A = alto capturado por ticklo; leer después de ticklo |
| 0012 | yield | Despacha trabajos habilitados si hay evento de timer; preserva X; A/flags volátiles |
| 0015 | cls | Restaura la pantalla de texto desde cualquier estado de la GPU y la borra; A, X y flags volátiles |

Una aplicación puede usar Nexo2D directamente. Si cambia registros, fuente o paleta, debe llamar a `cls` antes de volver, o pedir al usuario que lo haga.

## Aplicaciones nativas y carga

```sh
python3 tools/assemble.py os/apps/hello.asm --origin 0x2100 --max-size 255 -o build/hello-app.bin
make fpga-os
# Después de programar una placa compatible y abrir su puerto serie:
python3 -m pip install pyserial
python3 tools/upload_app.py /dev/ttyUSB1 build/hello-app.bin
```

El puerto en el ejemplo es ilustrativo: comprobar su identificación. El uploader espera un prompt fresco (reset si es necesario), envía `load\r` **sin LF**, espera `READY\r\n`, envía longitud binaria 1–255 y espera su eco (`loadw` y dos bytes si la aplicación es mayor); envía cada byte solo tras recibir el eco del anterior, que se lee de RAM. Finalmente exige `\r\nLOADED\r\nnexo> `. Si hay timeout o discrepancia, no ejecutar y reiniciar antes de repetir. La utilidad no ejecuta automáticamente, ni valida firmas, ni impide código hostil. Después, abrir terminal en el mismo puerto y escribir `run`: la demo de 28 B imprime `HELLO APP` y retorna. No es un formato ejecutable general ni reubicable. Una carga invalida la aplicación previa al comenzar; el código no se borra al fallar, pero `run` no lo acepta hasta completar otra carga.

### Serpiente

![Serpiente](../docs/img/snake.png)

`os/apps/snake.asm`, 942 B. Teclas `w a s d`, `q` sale y `r` repite. El tablero es el propio mapa de texto, la comida es un sprite y la CPU duerme entre fotogramas: en el más cargado está despierta 1.016 de 210.000 ciclos. Sin placa, se puede jugar una partida escrita y ver el resultado:

```sh
python3 tools/play.py os/apps/snake.asm --frames 60 --keys 20:w --png build/snake.png
```

La prueba `tests/apps_integration.py` la carga por los pines de la UART en el SoC simulado, juega y compara toda la RAM de vídeo con el emulador.

[Resultados M3 inicial](../docs/m3-validation.md) y [benchmark de NexoOS 0.2 (M3.2)](../docs/m32-validation.md).

## Atom, carga de medida

`firmware/atom.asm` es el AtomOS H01 reescrito para medir la ISA: lee un guion en ROM y guarda en RAM. No forma parte del monitor.

## Próximos pasos

[Comparativa de AtomOS, FUZIX, Collapse OS y Contiki](../docs/m3-os-research.md).

- [IRQ, contexto sombra y WFE](../docs/events-m3.md) implementados. Medir potencia real; ampliar el bucle de eventos a handlers cooperativos.
- [M3.3: almacenamiento y despacho cooperativo](../docs/m33-storage.md). Ampliar trabajos a productores/consumidores reales; aprovechar los avisos de Nexo2D.
- Medir latencia, potencia y estabilidad en FPGA física. Validar portabilidad de otros SO solo con su ISA y licencia verificadas.
