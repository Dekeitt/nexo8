# M4 — Nexo2D, motor gráfico 2D

2026-12-31 · [issue #4](https://github.com/Dekeitt/nexo8/issues/4). Estado: circuito, modelo y pruebas listos. **Falta conectarlo al bus del SoC y a una salida de vídeo**, y no hay nada medido en placa.

![Demo de Nexo2D](img/gpu-demo.png)

La imagen la prepara una ROM de 2.770 B (`firmware/gpu_demo.asm`). Después la CPU se detiene y el vídeo sigue.

## Idea

**No hay framebuffer.** Un único pintor compone cada línea justo antes de mostrarla: capa A, sprites y capa B, en ese orden. Texto, teselas y sprites son la misma operación, poner grupos de 4 píxeles en cualquier posición, y solo cambia de dónde salen. Con eso basta un camino de datos para todo.

Mover algo cuesta escribir su posición. Desplazar una capa entera cuesta un registro. La CPU no toca píxeles.

| Para una pantalla de 320×240 | Memoria | Bytes que cambian al subir una línea de texto |
|---|---:|---:|
| Framebuffer de 16 colores | 38.400 B | 37.120 |
| Framebuffer de 2 colores | 9.600 B | 9.280 |
| **Mapa de caracteres (elegido)** | 4 KiB + 2 KiB de fuente | 2.320, o 80 con el registro de desplazamiento |

El framebuffer de 16 colores ni siquiera cabe en un bloque de 32 KiB.

Los motores de teselas, los sprites, los buffers de línea y los copiadores de bloques son técnicas conocidas. El diseño es propio, pero no se afirma que las ideas sean nuevas.

## Características

- 320×240 píxeles, mostrados como 640×480 a 60 Hz. 256 colores a la vez de 4.096.
- Dos capas de 64×32 celdas de 8×8, con desplazamiento suave. Cada una puede ser de texto o de teselas de 16 colores.
- 64 sprites de 8×8 o 16×16, con espejo en ambos ejes. **Caben los 64 en la misma línea.**
- Copiador de rectángulos por DMA: copiar, rellenar y copiar con transparencia, desde la RAM principal o la de vídeo.
- Avisos de fin de imagen, de línea y de copia, con máscara.

## Memoria y reparto

32 KiB de RAM de vídeo propia: uno de los tres bloques SPRAM que estaban sin usar. Así la CPU nunca compite por su memoria de trabajo.

El reloj es de 12,5625 MHz, justo la mitad del de píxel (25,125 MHz, que el PLL obtiene de los 12 MHz de la placa). Un ciclo es un píxel. Cada línea se muestra dos veces, lo que deja **800 accesos** para componer la siguiente:

| Prioridad | Quién | Garantía |
|---:|---|---|
| 1 | CPU, en 1 de cada 8 ciclos | Espera 8 ciclos como mucho |
| 2 | Pintor | Necesita 630 como máximo y dispone de 700 |
| 3 | CPU, si el pintor no usa el ciclo | |
| 4 | Copiador | Lo que sobre: al menos 70 accesos por línea |

Los 630 son 123 por cada capa de teselas (41 celdas × 3) y 384 de 64 sprites (× 6). Medido en ese caso, con la CPU pidiendo memoria sin parar: 722 ciclos de 800. Si alguna vez no llegara, lo indica el bit 7 de FE0D.

**Coherencia.** La copia avanza en paralelo con la CPU. Antes de escribir en su destino, o de cambiar su origen, hay que esperar al fin de la copia (FE0E o el aviso). La primera versión de la demo no lo hacía, y la prueba con la CPU real lo detectó.

## Registros

RAM de vídeo en 4000–BFFF. Registros en FE00–FE1F, de escritura salvo que se indique; el resto da error de bus. Tras un reset, CTRL y la máscara valen 0; los demás registros y la memoria quedan sin definir.

| Dirección | Contenido |
|---|---|
| FE00 | CTRL: b0 pantalla, b1 capa A, b2 sprites, b3 capa B, b4 A es texto, b5 B es texto, b6 sprites de 16×16 |
| FE01 | Paleta del texto: b0–3 capa A, b4–7 capa B |
| FE02 | Mapa, × 4 KiB: b0–2 capa A, b4–6 capa B |
| FE03 | Patrones, × 2 KiB: b0–3 capa A, b4–7 capa B |
| FE04 | Patrones de sprites, × 2 KiB |
| FE05 | Tabla de sprites, × 256 B |
| FE06–08 | Capa A: desplazamiento X (9 bits) e Y |
| FE09–0B | Capa B: desplazamiento X (9 bits) e Y |
| FE0C | W: línea que avisa. R: línea en composición |
| FE0D | R: b0 fin de imagen, b1 línea compuesta, b2 copia terminada, b7 línea tarde. Se borran escribiendo un 1 |
| FE0E | R: b0 copia en curso |
| FE0F | R/W: máscara de avisos b0–2 |
| FE10–12 | Paleta: índice; verde y azul; rojo. La última escritura guarda el color y avanza el índice |
| FE14–15, FE16–17 | Copia: origen y destino. Por debajo de 4000, el origen es la RAM principal |
| FE18, FE19 | Ancho en palabras y alto en filas (0 = 256) |
| FE1A, FE1B | Palabras que se saltan entre filas, en origen y destino |
| FE1C–1D | Palabra de relleno |
| FE1E | Empezar: b0 rellenar, b1 el color 0 es transparente, b2 hacia atrás, para rectángulos solapados |

Escribir en FE14–FE1E durante una copia hace esperar a la CPU hasta que acaba. No se pierde nada. Al terminar, origen y destino quedan listos para continuar.

El aviso de línea llega cuando esa línea ya está compuesta, así que un cambio de registros afecta a partir de la siguiente. Sirve para partir la pantalla.

## Formatos

Pensados para una CPU de 8 bits: cada campo que cambia a menudo ocupa un byte, y la tabla de sprites entera se recorre con X.

| Dato | Byte 0 | Byte 1 | Byte 2 | Byte 3 |
|---|---|---|---|---|
| Celda de texto | carácter | b0–3 tinta, b4–7 fondo | | |
| Celda de teselas | tesela, 8 bits bajos | b0–3 paleta, b4 espejo X, b5 espejo Y, b6–7 tesela alta | | |
| Sprite | Y | X, 8 bits bajos | tesela | b0–3 paleta, b4 espejo X, b5 espejo Y, b6 tesela alta (8×8), b7 X alta |

- Glifo: 8 bytes, el bit 7 a la izquierda. Tesela: 32 bytes. Sprite de 16×16: 128 bytes, fila a fila.
- En teselas y sprites, cada byte son dos píxeles, el izquierdo en los 4 bits altos.
- El color 0 es transparente en los sprites y en la capa B. En la capa A se pinta.
- X es de 9 bits y da la vuelta: 505 es −7. Un sprite se oculta con Y = 240.
- Entre sprites, el de número más alto queda delante.

## Resultados

Mismas imágenes finales, con la CPU real en simulación y la pantalla encendida con dos capas y la tabla de sprites. Los programas de CPU están desenrollados a mano.

| Ciclos | CPU sola | CPU ocupada con Nexo2D | Tarea terminada | Mejora |
|---|---:|---:|---:|---:|
| Borrar texto 40×30 | 10.125 | 52 | 1.249 | 8,1× |
| Subir una línea de texto 40×29 | 25.905 | 58 | 3.603 | 7,2× |
| Cargar 4 KiB desde la RAM | 44.465 | 58 | 6.027 | 7,4× |
| Imagen de 16×16 con transparencia | 7.674 | 58 | 262 | 29,3× |

La DMA lee la RAM principal solo en los ciclos en que la CPU no la usa. Esa parte es de simulación: el puerto aún no existe en `bus.sv`, y puede costar a la CPU algún ciclo de lectura adelantada perdida.

| iCEBreaker, estimado | Sin GPU | CPU, SoC y GPU |
|---|---:|---:|
| Celdas (de 5.280) | 1.098 | 2.509 |
| Bloques de RAM (de 30) | 17 | 22 |
| SPRAM (de 4) | 1 | 2 |
| Reloj máximo, mediana (MHz) | 20,0 | 20,5 (19,8–20,5; 5 semillas) |

Hacen falta 12,6 MHz. La GPU sola son 1.085 LUT. La segunda columna es un montaje de medida (`hardware/icebreaker/gpu_probe.sv`), sin restricciones de pines ni salida DVI. La energía está sin medir.

## Verificación

`python3 tests/gpu_integration.py`, unos 45 s:

- 12 fotogramas completos comparados píxel a píxel con un modelo escrito aparte (`emulator/gpu.py`), entre ellos el caso de máxima carga. En casi todos, la CPU y la DMA saturan la memoria.
- 1.000 copias aleatorias comparadas palabra a palabra: solapes, transparencia, marcha atrás y cruce de los límites de memoria.
- Sincronismos de 640×480, espera máxima de la CPU y ausencia de líneas tarde.
- Registros: accesos no válidos, los tres avisos con su máscara y su borrado, línea tarde y espera durante una copia.
- La demo y las ocho versiones de las tareas, ejecutadas por la CPU real.
- 27 errores introducidos a propósito, los 27 detectados; la versión intacta pasa la misma prueba.

## Decisiones pendientes

1. **Conector de vídeo.** Se propone el [módulo DVI de 12 bits](https://docs.icebreaker-fpga.org/hardware/pmod/dvi/). La FRAM de la PR #13 usa P1A y puede chocar con él: habría que llevarla a otro conector.
2. **Conexión al bus.** La PR #13 cambia `bus.sv` y `soc.sv`. Conviene integrarla antes y añadir después la GPU, su puerto de DMA y su aviso en FF06/FF07.
3. **Reloj.** El SoC pasaría de 12 a 12,5625 MHz. La UART sigue dentro de margen: 109 ciclos por bit, un 0,05 % de error.

Después: consola de NexoOS en pantalla y prueba en placa.
