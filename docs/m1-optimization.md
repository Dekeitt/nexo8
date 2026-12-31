# Optimización del núcleo y su memoria

2026-12-31 · [issue #8](https://github.com/Dekeitt/nexo8/issues/8). Línea base: `9367631`, el SoC de [M3.2](m32-validation.md) con la CPU de M1 más IRQ y WFE. "Ahora" tiene esas mismas funciones y además [opera A con memoria](memory-alu.md); los programas anteriores no cambian de resultado.

**Resultado:** la misma tarea tarda menos de la mitad en la iCEBreaker, con un 1 % más de celdas. En ECP5 el reloj estimado baja un 8 % y el área sube un 8 %, pero cada tarea tarda entre un 42 % y un 49 % menos. Son estimaciones de nextpnr, no medidas en placa.

| SoC completo, mediana de 9 semillas | iCEBreaker, M3.2 | iCEBreaker, ahora | ECP5 25F-6, M3.2 | ECP5, ahora |
|---|---:|---:|---:|---:|
| Celdas | **1.083** | 1.098 | **1.296** | 1.401 |
| Fmax estimada (MHz) | 17,3 | **20,0** | **67,2** | 62,0 |
| boot (µs) | 23,02 | **10,61** | 5,92 | **3,42** |
| arithmetic256 (µs) | 222,85 | **89,89** | 57,34 | **28,99** |
| copy256 (µs) | 711,16 | **307,45** | 182,98 | **99,16** |
| Atom, código v0.1 (µs) | 848,93 | **372,24** | 218,42 | **120,05** |
| Atom, código v0.2 (µs) | — | **324,36** | — | **104,61** |

Tiempos a la Fmax estimada y sin contar esperas de la UART. A los 12 MHz fijos de la placa la mejora es la de los ciclos: entre 1,9 y 2,1 veces, y 2,3 en Atom con v0.2.

**Lo que depende del puerto serie apenas cambia.** NexoOS llega al primer prompt en 22.806 ciclos (antes 22.825) y completa su sesión de prueba en 561.013 (antes 563.584): lo limitan los 115.200 baudios. Al despertar de WFE lee el byte recibido en 18 ciclos (antes 40), y en reposo sigue sin usar el bus.

## Decisiones

**1. Un sumador en la ALU.** `a − b` es `a + ~b + 1`, y su acarreo ya es C. Por sí solo ahorra 38 celdas en la iCEBreaker y 68 en ECP5, sin diferencia de reloj fuera del ruido. El mismo sumador calcula ahora también INX y la parte baja de la dirección indexada.

**2. EXEC solapado con el fetch siguiente.** M1 dejaba el bus libre un ciclo por instrucción. Ahora el resultado se calcula mientras se lee el opcode siguiente. No hacen falta ni vaciado ni adelantamiento de datos: ese fetch siempre es el correcto, y durante él nadie lee A, X, Z ni C. Sin esperas, los ciclos son exactamente las transacciones de bus, y el bus nunca está libre.

**3. Sin cola de prefetch en la CPU.** Consecuencia de lo anterior: con una transacción en curso y el bus siempre ocupado no queda hueco que aprovechar, y cada byte leído de más tras un salto costaría un ciclo. Es el argumento, no una medida: no se ha construido una cola.

**4. Lectura adelantada en el SoC.** La memoria síncrona responde un ciclo después, así que cada lectura costaba dos. `rtl/soc/bus.sv` pide el byte `n+1` de ROM al entregar el `n`. En RAM aprovecha que cada acceso ya trae dos bytes, y pide la palabra siguiente al entregar el impar. ROM y RAM llevan su propia cuenta, de modo que leer o guardar datos en RAM no interrumpe el código en ROM. Solo se adelanta dentro de ROM y RAM: **los registros de E/S solo ven peticiones reales de la CPU**: adelantar una lectura de FF02 perdería un byte recibido. Escribir en RAM descarta lo adelantado.

**5. Dirección de bus en un registro.** En M1 el cálculo de la dirección iba delante de la memoria en el mismo ciclo. SP se guarda en 14 bits, suficientes para todo valor alcanzable.

## Ciclos

| Carga | M3.2, bus ideal | Ahora, bus ideal | M3.2, SoC | Nueva CPU, bus de M3.2 | Ahora, SoC |
|---|---:|---:|---:|---:|---:|
| boot | 234 | 175 | 398 | 339 | **212** |
| arithmetic256 | 2.312 | 1.541 | 3.853 | 3.082 | **1.797** |
| copy256 | 7.429 | 5.379 | 12.296 | 10.246 | **6.146** |
| Atom, código v0.1 | 8.793 | 6.537 | 14.678 | 12.422 | **7.441** |
| Atom, código v0.2 | — | 5.722 | — | 11.003 | **6.484** |

Con las esperas pseudoaleatorias de M1 (WAIT=3 / WAIT=7) y las mismas semillas: boot 438 / 785, arithmetic256 3.853 / 6.938, copy256 13.447 / 24.202. Los ciclos de espera no cambian; desaparecen los internos.

## Área del núcleo y coste de la traza

| Yosys 0.33, `-flatten` | Celdas genéricas | LUT4 UP5K | FF UP5K |
|---|---:|---:|---:|
| M3.2 | 1.689 | 551 | 138 |
| M3.2, con puertos de retiro | 1.737 | 561 | 179 |
| Ahora | 1.702 | 535 | 146 |
| Ahora, con puertos de retiro | 1.838 | 620 | 187 |

La traza cuesta 85 LUT4 y 41 FF. El SoC no la conecta y la síntesis la elimina: no hay dos versiones del núcleo.

## Densidad con código real

Hecho antes de que existiera NexoOS. Como código real se reescribió el [AtomOS H01](https://github.com/Dekeitt/AtomOS) en ISA v0.1 (la actual `firmware/atom.asm` ya usa v0.2): consola, editor, guardado protegido de dos copias e intérprete. Con las mismas teclas imprime byte a byte lo mismo que la ROM original. Las teclas salen de un guion en ROM, porque entonces no había UART RX, y los registros están en RAM.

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

El primer punto se resolvió después en la [ISA v0.2](memory-alu.md). La tabla supone direcciones de un byte en las tres filas; lo implementado usa 16 bits y ahorra algo menos. Es una sola carga y el port no está optimizado a fondo; falta repetirlo con NexoOS, que hoy no usa las instrucciones nuevas: todas sus comparaciones y restas son con constantes.

## Probado y descartado

Cifras de un arnés CPU + BRAM anterior a integrar M2; valen para comparar entre sí, no con las tablas de arriba.

| Idea | Resultado |
|---|---|
| Ejecutar en el mismo flanco que acepta el último byte | Mismos ciclos, pero la ALU queda detrás de la BRAM: ECP5 cae a 56 MHz |
| Evaluar Z al leerla, y fijar la función de la ALU en FETCH | Ayudaban a la variante anterior en ECP5 (56 → 64 MHz); innecesarios con el solapamiento |
| CALL que salta antes de apilar | Sin diferencia fuera del ruido, y cambia el PC visible en un fallo |
| Ciclo extra solo al cruzar página con índice | Sin diferencia fuera del ruido |

De [dekeOS](https://github.com/Dekeitt/DekeOS) y [NanoOS](https://github.com/Dekeitt/nano-os) se toma el método: medir antes y después, quitar esperas solapando trabajo en vez de añadir máquinas, y publicar lo descartado y lo que empeora.

## Verificación

- 786.432 vectores de ALU, y equivalencia con la ALU de M1 demostrada por SAT para toda entrada.
- 460 simulaciones comparadas evento a evento con el emulador: 92 programas; bus ideal con esperas 0/3/7, y el bus del SoC con RAM portable y con SPRAM. 36 de 38 opcodes; WFE e IRET, en la prueba siguiente.
- 200 programas aleatorios con esperas y 23.695 interrupciones en momentos aleatorios: el estado coincide con el emulador tras cada uno de los 229.884 retiros.
- Invariantes demostrados por inducción para cualquier comportamiento del bus: límites de pila, dirección registrada, petición estable en espera e interrupciones sin anidar. No es una prueba completa de la CPU.
- Pruebas del SoC de M2, de NexoOS y de eventos (M3.2) completas: toda la RAM, permisos, UART por los pines, temporizador y placa. La sesión de NexoOS da los mismos bytes que antes, salvo el reloj. El banco exige ahora la latencia exacta de cada lectura.
- Reset con escritura pendiente y desde HALT. 37 pruebas de Python.
- Pruebas de mutación manuales: se rompió el diseño a propósito para confirmar que las pruebas fallan.

Los casos nuevos cubren lo que puede romper el adelanto: código que sobrescribe la instrucción siguiente, dato que se escribe tras adelantarse, paso de ROM a RAM y fallo de bus mientras se ejecuta la instrucción anterior.

```sh
python3 benchmarks/rtl.py --timing   # ciclos, área y nextpnr; alrededor de 1 minuto con 4 núcleos
tests/formal.sh
```

Herramientas: Yosys 0.33, Icarus 12.0, nextpnr 0.6. Las pruebas formales pasan también con Yosys 0.72.

## Límites

- Fmax es una estimación de la herramienta, con una dispersión entre semillas de hasta ±3 % en UP5K y ±8 % en ECP5. ECP5 va sin restricciones de pines.
- El camino crítico está cerca de 50 ns en UP5K: sobra para 12 MHz, pero queda trabajo si se quiere subir el reloj.
- **Energía sin medir.** Menos ciclos y las mismas transacciones apuntan a menos energía por tarea, pero la lectura adelantada hace accesos de memoria que luego no se usan.
