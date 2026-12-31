# M6: Nexo8 como chip

**Conclusión: es viable, pero no toca todavía.** La lógica es diminuta; casi todo el chip sería memoria. Antes hay que ver el diseño funcionando en una placa. Un primer paso razonable sería fabricar solo la CPU.

Es un estudio previo: puertas genéricas con Yosys, sin biblioteca de un proceso, sin colocar ni conectar nada y sin medir frecuencia ni consumo.

## Tamaño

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

## Dónde cabe

Precios publicados, consultados el 31-12-2026, sin impuestos ni envío.

| Opción | Memoria | ¿Cabe? | Precio |
|---|---|---|---:|
| [ChipFoundry](https://chipfoundry.io/chipignite), SKY130, 15 mm² | 48 KiB en 24 bloques de 2 KiB: 6,8 mm² | Sí, unos 8 mm² en total | 14.950 $ |
| [wafer.space](https://wafer.space), GF180, 1 × 1 | Bloques de 5 V: 40 KiB como máximo | No | 8.000 $ |
| Igual | Bloques de 3,3 V: 108 KiB como máximo | Sí; los 5 bloques de la GPU necesitan un rediseño | 8.000 $ |
| [Tiny Tapeout](https://tinytapeout.com/faq/), solo la CPU | Fuera del chip | Unas 4 parcelas de ~1.000 puertas | 70–80 € por parcela más el kit, unos 300 €, [según terceros](https://github.com/pmnmalo/Silinx/issues/11108) |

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
| Frecuencia y energía | Sin datos: necesitan un proceso, colocación y conexión |

## Riesgos

- **Un error no se corrige.** Un fallo que en la FPGA cuesta un minuto aquí cuesta otra tirada y varios meses.
- Los bloques de memoria abiertos tienen poca historia en silicio. Hay que revisar qué chips los han usado con éxito.
- Un proceso de 130 o 180 nm no bate en velocidad a un chip comercial. La ventaja sería la energía por trabajo, y está sin medir.
- La ISA sigue siendo un borrador y el proyecto no tiene licencia.

## Cuándo seguir

1. Diseño probado en una iCEBreaker, con energía medida.
2. ISA congelada.
3. Colocación y conexión de la CPU con una biblioteca abierta: frecuencia, área y consumo reales.
4. CPU en Tiny Tapeout, con memoria externa.
5. Con ese chip funcionando, decidir el SoC completo.

Fabricar requiere la aprobación del propietario.
