# M6: Nexo8 como chip

**Conclusión: es viable, pero no toca todavía.** La lógica es diminuta; casi todo el chip sería memoria. La CPU ya está colocada y conectada en SKY130 (130 nm): 0,035 mm², 71 MHz en el peor caso y 24 pJ por ciclo. Son resultados de herramienta, no de un chip. Antes hay que ver el diseño funcionando en una placa.

## Tamaño, sin contar con un proceso

`python3 benchmarks/asic.py`

| | Registros | Puertas | Transistores | Miles de NAND2 equivalentes |
|---|---:|---:|---:|---:|
| CPU | 187 | 2.136 | 14.126 | 3,5 |
| GPU | 355 | 3.281 | 23.038 | 5,8 |
| SoC completo | 846 | 7.222 | 52.760 | 13,2 |

Con Yosys 0.33; la versión del CI da un 4 % menos. No incluye memorias, árbol de reloj, amplificadores ni circuitería de prueba.

| Memoria | Tamaño | Accesos por ciclo |
|---|---:|---|
| Vídeo | 32 KiB | 1 |
| RAM | 8 KiB | 1 |
| ROM | 8 KiB | 1 |
| Líneas y paleta de la GPU | 1,4 KiB en 5 bloques | 1 lectura y 1 escritura |

Los 1,4 KiB de la GPU hechos con registros costarían unas 68.000 NAND2: cinco veces toda la lógica.

## La CPU en SKY130

![CPU Nexo8 conectada en SKY130](img/cpu-sky130.png)

CPU con la ISA v0.3; la v0.4 tiene un 2 % más de puertas. Flujo completo con [Yosys y OpenROAD](../hardware/asic/run.py): síntesis con celdas reales, red de alimentación, colocación, árbol de reloj, conexión detallada y extracción de cables.

| | Resultado |
|---|---:|
| Tamaño del bloque | 0,186 × 0,186 mm |
| Celdas lógicas, a un 55 % de ocupación | 0,016 mm² |
| Frecuencia en el peor caso (100 °C, 1,60 V), con el 40 % del ciclo reservado a la memoria | 71 MHz |
| Igual, solo de registro a registro | 85 MHz |
| De registro a registro, caso típico (25 °C, 1,80 V) | 160 MHz |
| Energía con el programa Atom, caso típico | 23,6 pJ por ciclo, 58 pJ por instrucción |

La placa actual va a 12,56 MHz.

- **Comprobado:** 0 infracciones de reglas de diseño según el rutador, alimentación conectada en toda la CPU, tiempos de retención cumplidos en los tres casos y 256 ejecuciones (114.440 instrucciones) de los programas de prueba idénticas en las puertas ya conectadas.
- **Energía:** usa la actividad real de cada celda. No cuenta la memoria ni los pulsos espurios, así que es un mínimo.
- **Dónde se va:** el reloj y los registros gastan el 69 %, porque los 187 registros reciben reloj en cada ciclo. Cortárselo a los que no cambian es la mejora con más recorrido.
- **Sin cerrar:** la versión de 71 MHz tiene 13 avisos de señales algo lentas o cargadas y 2 de antena, y le faltan 0,04 ns en una salida. No se han pasado las comprobaciones de fábrica (DRC y LVS sobre GDS).
- Las tres frecuencias salen de dos ejecuciones, a 14 y 12 ns.

La lógica de todo el SoC, sintetizada con las mismas celdas y sin memorias, ocupa 0,060 mm² de celdas; la de la GPU, 0,026 mm². No están colocadas.

```sh
python hardware/asic/run.py --pdk RUTA/sky130A --top nexo8_cpu --period 14 -o build/asic-cpu
```

Necesita el paquete `openroad` de Python y los archivos sky130A de open_pdks. No va en el CI: son 1,3 GB. `hardware/asic/gate_check.py` ejecuta los programas sobre las puertas y saca la actividad para la energía.

## Dónde cabe

Precios publicados, consultados el 31-12-2026, sin impuestos ni envío.

| Opción | Memoria | ¿Cabe? | Precio |
|---|---|---|---:|
| [ChipFoundry](https://chipfoundry.io/chipignite), SKY130, 15 mm² | 48 KiB en 24 bloques de 2 KiB: 6,8 mm² | Sí, unos 8 mm² en total | 14.950 $ |
| [wafer.space](https://wafer.space), GF180, 1 × 1 | Bloques de 5 V: 40 KiB como máximo | No | 8.000 $ |
| Igual | Bloques de 3,3 V: 108 KiB como máximo | Sí; los 5 bloques de la GPU necesitan un rediseño | 8.000 $ |
| [Tiny Tapeout](https://tinytapeout.com/faq/), solo la CPU | Fuera del chip | De 2 a 4 parcelas de ~0,016 mm² | 70–80 € por parcela más el kit, unos 300 €, [según terceros](https://github.com/pmnmalo/Silinx/issues/11108) |

Los tamaños salen de los archivos publicados de cada bloque: [SKY130](https://github.com/efabless/sky130_sram_macros), 0,285 mm² por 2 KiB; [GF180](https://github.com/google/globalfoundries-pdk-ip-gf180mcu_fd_ip_sram), 0,209 mm² por 512 bytes.

## Qué cambiar en el diseño

| Punto | Estado |
|---|---|
| Valores iniciales de la FPGA | Ningún registro depende de ellos |
| ROM | Se carga con el bitstream. En un chip: ROM fija, o RAM y un cargador desde flash |
| PLL | No existe en el chip: entrar con 25,175 MHz y dividir entre 2 |
| RAM y vídeo | Un acceso por ciclo: encajan en bloques simples |
| Líneas y paleta de la GPU | Lectura y escritura a la vez: bloques de dos puertos o repartir los accesos |
| Pruebas de fábrica | Faltan cadena de exploración y prueba de memorias |
| Frecuencia y energía | Datos solo de la CPU; faltan los del SoC con sus memorias |

## Riesgos

- **Un error no se corrige.** Un fallo que en la FPGA cuesta un minuto aquí cuesta otra tirada y varios meses.
- Los bloques de memoria abiertos tienen poca historia en silicio. Hay que revisar qué chips los han usado con éxito.
- Un proceso de 130 o 180 nm no bate en velocidad a un chip comercial. La ventaja sería la energía por trabajo, y solo está estimada.
- La ISA sigue siendo un borrador y el proyecto no tiene licencia.

## Cuándo seguir

1. Diseño probado en una iCEBreaker, con energía medida.
2. ISA congelada.
3. Cortar el reloj a los registros que no cambian y cerrar los avisos pendientes de la CPU.
4. CPU en Tiny Tapeout, con memoria externa.
5. Con ese chip funcionando, decidir el SoC completo.

Fabricar requiere la aprobación del propietario.
