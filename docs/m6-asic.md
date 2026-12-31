# M6: Nexo8 como chip

**Conclusión: es viable, pero no toca todavía.** La lógica es diminuta; casi todo el chip sería memoria. La CPU ya está colocada y conectada en SKY130 (130 nm): 0,026 mm², 91 MHz en el peor caso y 11 pJ por ciclo; dormida, 0,03. Son resultados de herramienta, no de un chip. Antes hay que ver el diseño funcionando en una placa.

## Tamaño, sin contar con un proceso

`python3 benchmarks/asic.py`

| | Registros | Puertas | Transistores | Miles de NAND2 equivalentes |
|---|---:|---:|---:|---:|
| CPU | 175 | 2.124 | 14.028 | 3,5 |
| GPU | 355 | 3.281 | 23.038 | 5,8 |
| SoC completo | 834 | 7.169 | 52.420 | 13,1 |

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

ISA v0.4, sin los puertos que solo sirven para que las pruebas vean su estado. Flujo completo con [Yosys y OpenROAD](../hardware/asic/run.py): síntesis con celdas reales, red de alimentación, colocación, árbol de reloj, conexión detallada y extracción de cables.

| | Resultado |
|---|---:|
| Tamaño del bloque | 0,161 × 0,161 mm |
| Celdas, a un 57 % de ocupación | 0,012 mm² |
| Frecuencia en el peor caso (100 °C, 1,60 V), con el 40 % del ciclo reservado a la memoria | 91 MHz |
| De registro a registro, caso típico (25 °C, 1,80 V) | 175 MHz |
| Energía con el programa Atom, caso típico | 11,0 pJ por ciclo, 27 pJ por instrucción |
| Energía dormida (WFE), con el reloj en marcha | 0,03 pJ por ciclo |

La placa actual va a 12,56 MHz.

- **Comprobado:** 0 infracciones de reglas de diseño según el rutador, alimentación conectada en toda la CPU, sin avisos de antena ni de señales lentas, y tiempos cumplidos en los tres casos. Las puertas ya conectadas van a la par del RTL, ciclo a ciclo, en 506 programas, 200 de ellos con interrupciones al azar: 1,27 millones de ciclos. Cuatro averías puestas a propósito en los cortes de reloj se detectan.
- **Energía:** usa la actividad real de cada celda. No cuenta la memoria ni los pulsos espurios, ni el reloj fuera del bloque, así que es un mínimo.
- **Sin cerrar:** no se han pasado las comprobaciones de fábrica (DRC y LVS sobre GDS). Falta la cadena de exploración, y con ella celdas de corte que admitan pruebas.

La lógica de todo el SoC, sintetizada con las mismas celdas y sin memorias, ocupa 0,052 mm² de celdas; la de la GPU, 0,024 mm². No están colocadas.

### Cortar el reloj

Un registro gasta en cada ciclo aunque no cambie. Los que comparten condición de escritura reciben ahora un reloj que se para cuando no la cumplen, y otro corte general para toda la CPU mientras duerme o está detenida.

| Energía por ciclo, caso típico | Trabajando (Atom) | Dormida |
|---|---:|---:|
| Con ISA v0.3 | al menos 23,6 pJ | sin medir |
| Sin los puertos de observación | 20,2 pJ | 12,9 pJ |
| Y con amplificadores de reloj más pequeños | 18,0 pJ | 10,8 pJ |
| **Y con cortes de reloj** | **11,0 pJ** | **0,03 pJ** |

- Las tres primeras filas están corregidas: antes el árbol de reloj se contaba a un ritmo menor que el resto. Los 20,2 y 12,9 pJ se han deducido de la medida original, no se han vuelto a medir.
- 11 cortes para 134 registros. El RTL no contiene ninguno: los pone [`run.py`](../hardware/asic/run.py), así que la FPGA no cambia.
- En el RTL, cada registro tiene ahora una condición clara. La mitad alta del PC y de la dirección solo se escribe al cambiar de página o saltar, y el operando no se carga con los códigos de operación. En la FPGA son 2.741 celdas, 6 menos.
- El corte general usa la señal `quiet`. Está demostrado, no solo probado, que cuando vale 1 no cambia ningún registro (`tests/formal.sh`).
- También ahorra sitio: cada corte sustituye a un multiplexor por bit. En la lógica del SoC completo afecta a 661 de 830 registros y reduce un 11 % el área.
- Trabajando, la mitad del gasto ya es la lógica, y no el reloj.

```sh
python hardware/asic/run.py --pdk RUTA/sky130A --top nexo8_cpu --period 11 -o build/asic-cpu
```

Necesita el paquete `openroad` de Python y los archivos sky130A de open_pdks. No va en el CI: son 1,3 GB. `hardware/asic/gate_check.py` ejecuta los programas sobre las puertas y saca la actividad para la energía.

## Dónde cabe

Precios publicados, consultados el 31-12-2026, sin impuestos ni envío.

| Opción | Memoria | ¿Cabe? | Precio |
|---|---|---|---:|
| [ChipFoundry](https://chipfoundry.io/chipignite), SKY130, 15 mm² | 40 KiB en 5 bloques de 8 KiB, más la ROM en puertas | Sí, 3,3 mm² en total | 14.950 $ |
| [wafer.space](https://wafer.space), GF180, 1 × 1 | Bloques de 5 V: 40 KiB como máximo | No | 8.000 $ |
| Igual | Bloques de 3,3 V: 108 KiB como máximo | Sí; los 5 bloques de la GPU necesitan un rediseño | 8.000 $ |
| [Tiny Tapeout](https://tinytapeout.com/faq/), solo la CPU | Fuera del chip | De 2 a 4 parcelas de ~0,016 mm² | 70–80 € por parcela más el kit, unos 300 €, [según terceros](https://github.com/pmnmalo/Silinx/issues/11108) |

El tamaño de cada bloque es el publicado: SKY130, 0,450 mm² por 8 KiB (ver [arriba](#la-máquina-completa-en-sky130)); [GF180](https://github.com/google/globalfoundries-pdk-ip-gf180mcu_fd_ip_sram), 0,209 mm² por 512 bytes.

## Qué cambiar en el diseño

| Punto | Estado |
|---|---|
| Valores iniciales de la FPGA | Ningún registro depende de ellos |
| ROM | Hecha con puertas: 0,05 mm² de celdas. Cambiar NexoOS exige otro chip |
| PLL | No existe en el chip: entrar con 25,175 MHz y dividir entre 2 |
| RAM y vídeo | Hechas: 5 bloques de 8 KiB y 64 bits, un acceso por ciclo |
| Líneas y paleta de la GPU | Hechas con registros. Ocupan tres cuartas partes de las celdas: un bloque de dos puertos las reduciría mucho |
| Pruebas de fábrica | Faltan cadena de exploración y prueba de memorias |
| Frecuencia y energía | Falta el modelo real de los bloques de memoria: tiempos, patillas y consumo |

## Riesgos

- **Un error no se corrige.** Un fallo que en la FPGA cuesta un minuto aquí cuesta otra tirada y varios meses.
- Los bloques de memoria abiertos tienen poca historia en silicio. Hay que revisar qué chips los han usado con éxito.
- Un proceso de 130 o 180 nm no bate en velocidad a un chip comercial. La ventaja sería la energía por trabajo, y solo está estimada.
- La ISA sigue siendo un borrador y el proyecto no tiene licencia.

## Cuándo seguir

1. Diseño probado en una iCEBreaker, con energía medida.
2. ISA congelada.
3. CPU en Tiny Tapeout, con memoria externa.
4. Con ese chip funcionando, decidir el SoC completo.

Fabricar requiere la aprobación del propietario.
