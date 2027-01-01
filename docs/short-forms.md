# ISA v0.3: formas cortas

2026-12-31. Catorce instrucciones que ya existían admiten una dirección de un byte: LDA, STA, las siete de [A con memoria](memory-alu.md) y los cinco saltos. Son el mismo opcode más 40h: un byte y un ciclo menos. [Codificación](isa.md#formas-cortas-v03).

- **Datos:** el byte alto es siempre 20h, la página donde NexoOS y Atom guardan sus variables.
- **Saltos:** el byte alto es el de la página donde está el salto.

Todo binario anterior sigue funcionando igual. En ensamblador basta la directiva `.compact`.

## Resultado

Misma fuente y misma salida. Ciclos con memoria ideal, sin esperas de la UART:

| | v0.2 | v0.3 | |
|---|---:|---:|---:|
| Atom, código (B) | 672 | **558** | −17,0 % |
| Atom, ciclos | 5.722 | **4.871** | −14,9 % |
| Atom, ciclos en el SoC | 6.484 | **5.633** | −13,1 % |
| NexoOS, código (B) | 1.664 | **1.452** | −12,7 % |
| NexoOS, ciclos en una sesión con todas las órdenes | 162.327 | **139.650** | −14,0 % |

La serpiente ([`os/apps/snake.asm`](../os/README.md#serpiente)) se escribió después de fijar la v0.3, así que sirve para comprobarla: 863 → **737** B (−14,6 %) y 81.922 → **72.815** ciclos (−11,1 %). Las cifras de NexoOS son de la versión 0.4; en la 0.6, con más código y otra sesión, el ahorro es del 13,2 % en código y del 11,6 % en ciclos.

En esa sesión por el puerto serie el tiempo total solo baja un 1 %, de 1.153.283 a 1.141.630 ciclos, porque casi todo es esperar a la UART. La mejora se nota en cálculo, no en teclear.

## Coste

El mismo SoC con GPU, antes (`b520125`) y después. Estimación de nextpnr, mediana y rango de 9 semillas:

| | v0.2 | v0.3 |
|---|---:|---:|
| Núcleo, LUT4 UP5K | 535 | 596 |
| iCEBreaker, celdas de 5.280 | 2.656 | 2.716 |
| iCEBreaker, MHz | 21,1 (20,6–21,6) | 21,3 (20,2–21,8) |
| ECP5, celdas | 2.939 | 2.879 |
| ECP5, MHz | 49,9 (48,5–52,2) | 50,3 (47,4–53,0) |

El núcleo crece un 11 %. El reloj queda dentro de la dispersión entre semillas. No hay estados nuevos.

## Por qué el salto es de página y no relativo

Un salto relativo suma el PC al byte que acaba de salir de la memoria, y esa suma alargaría el camino hasta el registro de dirección. El de página solo junta dos bytes. En ahorro están casi empatados: gana en Atom y pierde en NexoOS.

| Valorado sobre v0.2 | Atom, bytes | Atom, ciclos | NexoOS, bytes | NexoOS, ciclos |
|---|---:|---:|---:|---:|
| **Dirección corta de datos** (añadida) | −10,6 % | −7,3 % | −8,2 % | −8,1 % |
| **Salto en la página** (añadido) | −7,1 % | −8,0 % | −4,3 % | −5,4 % |
| Salto relativo | −6,4 % | −7,3 % | −4,8 % | −5,9 % |
| CALL relativo | −0,3 % | −0,2 % | −1,2 % | −0,2 % |
| Dirección corta indexada | −0,7 % | −1,3 % | −0,2 % | −0,2 % |
| Dirección corta a registros FExx | 0 | 0 | −2,2 % | −3,3 % |
| Dirección corta a registros FFxx | −1,8 % | −1,8 % | −1,7 % | −1,0 % |
| INC y DEC de memoria | −2,2 % | −0,6 % | −1,2 % | −3,5 % |
| Guardar una constante | −1,6 % | −0,9 % | −2,1 % | −1,3 % |
| Cargar X de memoria | −0,7 % | −1,0 % | −0,2 % | −0,1 % |
| Comparar X | −0,7 % | −1,0 % | −0,4 % | −0,2 % |

Las filas sin añadir son un techo: suponen que cada sitio puede cambiarse sin guardar A ni los indicadores. Ninguna pasa del 4 %, tampoco en la serpiente.

### La siguiente candidata: punteros

**Hecho en la [v0.5](pointers.md):** −11 % de los ciclos de la serpiente y −7 % de los de NexoOS, medidos. Lo que sigue es la estimación previa.

La CPU no puede leer ni escribir en una dirección guardada en memoria. El cargador, `putc` y la serpiente lo resuelven modificando su propio código en RAM o pidiendo una copia de una palabra a la GPU. Estimación a mano de una carga y un guardado por puntero en la página 20h (`LDA (p)`, sin X, que esas rutinas deben conservar: 2 bytes, 5 ciclos), que **no existen**:

| | Ahora | Con puntero | En el total |
|---|---:|---:|---:|
| Poner una celda en la serpiente | 31 B, 44 ciclos | 13 B, 24 ciclos | −7 % de los ciclos del juego |
| Letra de `putc` en pantalla | 29 B, 38 ciclos | 12 B, 20 ciclos | −11 % de los de NexoOS |

Costaría dos estados nuevos en el núcleo. Hay que medirlo antes de decidir.

## Antes, el software

La mayor reducción de NexoOS no necesitó instrucciones. Tenía 17 copias de la rutina de imprimir y comparaba cada orden letra a letra con código propio. Con una tabla de mensajes y otra de órdenes, y las mismas respuestas:

| ROM de NexoOS | Bytes |
|---|---:|
| 0.4 anterior | 3.506 |
| Con tablas, ISA v0.2 | 2.951 |
| Con tablas, ISA v0.3 | **2.739** |

La ROM incluye 768 B de fuente. Reconocer una orden cuesta ahora más ciclos que antes, a cambio de ese espacio.

## Límites

- Fija la página 20h como la de variables. Quien ponga las suyas en otra usa la forma larga.
- El ahorro de los saltos depende de dónde caiga el código respecto a las páginas de 256 bytes.
- Son tres programas pequeños. La ISA sigue siendo un borrador.
- Nada está medido en placa. La energía está sin medir.

## Verificación

- 640 simulaciones idénticas al emulador (128 programas), con las 14 formas nuevas, saltos en los cinco bytes alrededor de un cambio de página y código que se sobrescribe. Los 204 opcodes no definidos paran la CPU.
- 200 programas con interrupciones aleatorias, la mitad con formas cortas. Invariantes de pila y bus demostrados de nuevo.
- 11 errores introducidos a propósito en el núcleo, los 11 detectados.
- NexoOS por los pines de la UART y en pantalla: mismas respuestas que el emulador, sin transacciones de bus en reposo.

```sh
python3 benchmarks/density.py
python3 benchmarks/rtl.py --baseline b520125 --timing   # varios minutos
```
