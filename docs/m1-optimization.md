# Optimización de M1: ALU, solapamiento, memoria y densidad

2026-12-30 · [issue #8](https://github.com/Dekeitt/nexo8/issues/8). Línea base: `948bbc5` ([validación M1](m1-validation.md)). La ISA y las salidas de todas las cargas no cambian.

**Resultado:** la misma tarea tarda entre 2,1 y 2,5 veces menos en iCE40 y entre 1,7 y 1,9 en ECP5, con menos celdas. Son estimaciones de nextpnr, no medidas en placa.

| CPU + memoria, mediana de 9 semillas | iCE40 HX8K, M1 | iCE40, ahora | ECP5 25F-6, M1 | ECP5, ahora |
|---|---:|---:|---:|---:|
| Celdas | 758 | **678** | 828 | **702** |
| Fmax estimada (MHz) | 53,6 | **61,3** | **74,1** | 67,3 |
| boot (µs) | 7,42 | **3,46** | 5,37 | **3,15** |
| arithmetic256 (µs) | 71,84 | **29,31** | 52,03 | **26,71** |
| copy256 (µs) | 229,27 | **96,09** | 166,03 | **87,55** |
| atom (µs) | 273,69 | **121,07** | 198,19 | **110,31** |

"M1" usa BRAM síncrona simple; "ahora", la nueva CPU con lectura adelantada. **En ECP5 el reloj baja un 9 %**: allí toda la ganancia viene de los ciclos.

## Decisiones

**1. Un sumador en la ALU.** `a − b` es `a + ~b + 1`, y su acarreo ya es C. La ALU sola pasa de 96 a 66 LUT4; dentro del núcleo M1, de 506 a 489. Aislado en ECP5 no sale a cuenta: el mapeo de M1 con esta ALU ocupa más (828 → 985 celdas), aunque sube el reloj un 4 %. El mismo sumador calcula ahora también INX y la parte baja de la dirección indexada.

**2. EXEC solapado con el fetch siguiente.** M1 dejaba el bus libre un ciclo por instrucción. Ahora el resultado se calcula mientras se lee el opcode siguiente. No hacen falta ni vaciado ni adelantamiento de datos: ese fetch siempre es el correcto, y durante él nadie lee A, X, Z ni C. Sin esperas, los ciclos son exactamente las transacciones de bus, y el bus nunca está libre.

**3. Sin cola de prefetch en la CPU.** Consecuencia de lo anterior: con una transacción en curso y el bus siempre ocupado no queda hueco que aprovechar, y cada byte leído de más tras un salto costaría un ciclo. Es el argumento, no una medida: no se ha construido una cola.

**4. Lectura adelantada en la memoria.** Una BRAM síncrona responde un ciclo después, así que cada lectura costaba dos. `rtl/memory.sv` pide el byte `n+1` al entregar el `n`. ROM y RAM llevan su propia cuenta, de modo que guardar en RAM no interrumpe el código en ROM. Solo se adelanta dentro de ROM y RAM: **FF00/FF01 solo ven peticiones reales de la CPU**, y el banco falla si no es así. Una escritura sobre el byte ya adelantado lo invalida.

**5. Dirección de bus en un registro.** En M1 el cálculo de la dirección iba delante de la memoria en el mismo ciclo. SP se guarda en 14 bits, suficientes para todo valor alcanzable.

## Ciclos

| Carga | M1, bus ideal | Ahora, bus ideal | M1, BRAM | Ahora, BRAM simple | Ahora, BRAM adelantada |
|---|---:|---:|---:|---:|---:|
| boot | 234 | 175 | 398 | 339 | **212** |
| arithmetic256 | 2.312 | 1.541 | 3.853 | 3.082 | **1.797** |
| copy256 | 7.429 | 5.379 | 12.296 | 10.246 | **5.891** |
| atom | 8.793 | 6.537 | 14.678 | 12.422 | **7.423** |

Con las esperas pseudoaleatorias de M1 (WAIT=3 / WAIT=7) y las mismas semillas: boot 438 / 785, arithmetic256 3.853 / 6.938, copy256 13.447 / 24.202. Los ciclos de espera no cambian; desaparecen los internos.

## Coste de la traza

Conectar los puertos de retiro cuesta 41 celdas en iCE40 (6 %) y 54 en ECP5 (8 %). El efecto en el reloj queda dentro de la dispersión entre semillas. Basta con no conectarlos para que la síntesis los elimine: no hay dos versiones del núcleo.

## Área del núcleo

| Con todos los puertos | Celdas genéricas | LUT4 iCE40 | FF iCE40 |
|---|---:|---:|---:|
| M1 | 1.536 | 506 | 142 |
| M1 + sumador compartido | 1.468 | 489 | 142 |
| Ahora | 1.428 | 468 | 147 |

Yosys 0.33 con `-flatten`; por eso M1 no da las 1.567 celdas publicadas con Yosys 0.52 y jerarquía.

## Densidad con código real

Nexo8 aún no tiene monitor. Como código real se ha reescrito el [AtomOS H01](https://github.com/Dekeitt/AtomOS) en ISA v0.1 (`firmware/atom.asm`): consola, editor, guardado protegido de dos copias e intérprete. Con las mismas teclas imprime byte a byte lo mismo que la ROM original. Las teclas salen de un guion en ROM, porque no hay UART RX, y los registros están en RAM.

| | AtomOS H01, W65C02 | Port, Nexo8 v0.1 |
|---|---:|---:|
| Código y datos | 498 B (imagen con vectores) | 687 B de código + 25 B de datos |
| Instrucciones, misma sesión | 2.196 | 2.256 |
| Ciclos modelados, misma sesión | 7.032 | 6.537 |

El W65C02 incluye el sondeo de su ACIA. No es una comparación entre chips.

**La ISA v0.1 necesita alrededor de un 40 % más de bytes.** Lo que falta, y lo que ahorraría en esta carga cada codificación *hipotética*:

| Codificación (no existe) | Sitios | Bytes | Ciclos |
|---|---:|---:|---:|
| ALU con operando en memoria | 14 | −6,3 % | **−14,0 %** |
| Salto relativo de 8 bits | 43 | −6,1 % | −6,4 % |
| Dirección corta a una página de datos | 62 | −8,8 % | −6,0 % |
| Las tres | | −21,2 % | −26,4 % |

- **Operar A con una variable es imposible en v0.1.** El port lo resuelve con código que se modifica a sí mismo en RAM. Es la carencia más grave y la primera que hay que decidir.
- No hay desplazamiento a la derecha: sacar un dígito hexadecimal cuesta un bucle de restas.
- El direccionamiento indirecto no ha hecho falta: los registros caben en una página y basta X. Un cargador o un sistema de archivos puede cambiarlo.

No se cambia la ISA. Es una sola carga y el port no está optimizado a fondo; hay que repetirlo con el monitor de M3.

## Probado y descartado

| Idea | Resultado |
|---|---|
| Ejecutar en el mismo flanco que acepta el último byte | Mismos ciclos, pero la ALU queda detrás de la BRAM: ECP5 cae a 56 MHz |
| Evaluar Z al leerla, y fijar la función de la ALU en FETCH | Ayudaban a la variante anterior en ECP5 (56 → 64 MHz); innecesarios con el solapamiento |
| CALL que salta antes de apilar | Sin diferencia fuera del ruido, y cambia el PC visible en un fallo |
| Ciclo extra solo al cruzar página con índice | Sin diferencia fuera del ruido |

De [dekeOS](https://github.com/Dekeitt/DekeOS) y [NanoOS](https://github.com/Dekeitt/nano-os) se toma el método: medir antes y después, quitar esperas solapando trabajo en vez de añadir máquinas, y publicar lo descartado y lo que empeora.

## Verificación

- 786.432 vectores de ALU, y equivalencia con la ALU de M1 demostrada por SAT para toda entrada.
- 390 simulaciones comparadas evento a evento con el emulador: 65 programas; bus ideal con esperas 0/3/7, BRAM simple y BRAM adelantada con la UART libre y ocupada. 27/27 opcodes.
- Invariantes demostrados por inducción para cualquier comportamiento del bus: límites de pila, dirección registrada y petición estable en espera. No es una prueba completa de la CPU.
- Reset con escritura pendiente y desde HALT. 19 pruebas de Python.
- Pruebas de mutación manuales: se rompió el diseño a propósito para confirmar que las pruebas fallan.

Los casos nuevos cubren lo que puede romper el adelanto: código que sobrescribe la instrucción siguiente, dato que se escribe tras adelantarse, paso de ROM a RAM y fallo de bus mientras se ejecuta la instrucción anterior.

```sh
python3 benchmarks/rtl.py --timing   # ciclos, área y nextpnr; alrededor de 1 minuto con 4 núcleos
python3 benchmarks/density.py
tests/formal.sh
```

Herramientas: Yosys 0.33, Icarus 12.0, nextpnr 0.6. Las pruebas formales pasan también con Yosys 0.72.

## Límites

- Fmax es una estimación de la herramienta, con una dispersión de ±5–8 % entre semillas. No hay placa elegida ni restricciones de pines.
- **Energía sin medir.** Menos ciclos y las mismas transacciones apuntan a menos energía por tarea, pero la lectura adelantada hace accesos de BRAM que luego no se usan.
- La comparación con M1 usa el esclavo de memoria escrito aquí; M1 no tenía ninguno.
