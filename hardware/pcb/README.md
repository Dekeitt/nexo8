# Placa Nexo8, borrador A (M5)

**Es un borrador trazado, no una placa probada.** Falta la revisión de un ingeniero y probar antes el diseño en una iCEBreaker. No pedir fabricación con estos archivos.

![Cara superior de la placa](../../docs/img/pcb-top.png)

[Esquemático en PDF](nexo8.pdf) · [lista de materiales](bom.csv) · abrir `nexo8.kicad_pro` con KiCad 9.

## Qué lleva

| Bloque | Pieza | Motivo |
|---|---|---|
| FPGA | iCE40UP5K-SG48 | Mismos pines que [`pins.pcf`](../icebreaker/pins.pcf): sirve el mismo bitstream |
| Flash | W25Q32JV, 4 MiB | Configuración de la FPGA |
| Archivos | FM25V02A, 32 KiB | La FRAM de [M3.3](../../docs/m33-storage.md), ya soldada |
| Vídeo | TFP410 y conector tipo A | Señal DVI de 640 × 480 sin módulo aparte |
| USB-C | FT2232H | Alimentación, consola y grabación con `iceprog` |
| Reloj | 12 MHz | El PLL de la FPGA saca los de vídeo y del SoC |
| Expansión | 4 señales, 3,3 V y masa | Pines libres 26, 23, 20 y 18 |

## Alimentación

USB de 5 V → 1,2 V (núcleo) → 3,3 V (todo lo demás).

- El iCE40 pide que 1,2 V suba antes que 3,3 V y rampas de 0,6 a 10 V/ms ([hoja de datos](https://pages.hmc.edu/brake/class/e155/fa23/assets/doc/FPGA-DS-02008-2-0-iCE40-UltraPlus-Family-Data-Sheet.pdf), 4.3 y 4.5). Un regulador lineal como el AP2112 arranca en unos 20 µs, demasiado rápido. El [TLV62569P](https://www.ti.com/lit/ds/symlink/tlv62569.pdf) tarda 0,9 ms: 1,3 y 3,7 V/ms.
- La señal de «tensión correcta» de 1,2 V enciende el de 3,3 V, y la de 3,3 V suelta el reset de la FPGA.
- R8 y R9 son puentes que se quitan para intercalar un amperímetro en el núcleo y en las E/S de la FPGA. Es la medida de energía que falta en el proyecto.
- El mayor consumo es el del [TFP410](https://www.ti.com/lit/ds/symlink/tfp410.pdf): 200 mA, 250 como máximo.

`power.py` estima el peor caso sobre las pistas reales. Usa los máximos de las hojas de datos donde los hay; el consumo de la FPGA, el rendimiento de los reguladores, las ferritas y el aire son suposiciones, anotadas en el archivo. No es una medida.

| Peor caso | Estimado | Límite |
|---|---:|---:|
| Corriente del USB | 395 mA | 500 mA |
| Caída del regulador al TFP410, con su ferrita | 52 mV | unos 190 mV |
| Caída del regulador al núcleo de la FPGA | 1,5 mV | unos 20 mV |
| Calor total | 1,8 W | |
| Placa sobre el aire, sin ventilador | +28 °C | |
| Chip más caliente (TFP410 y FT2232H) | +40 °C | +60 °C con aire a 40 °C |

## Trazado

90 × 60 mm, cuatro capas y todas las piezas en la misma cara. `layout.py` coloca a mano las piezas grandes y los pares rápidos, y pone cada pieza pequeña junto al pin al que sirve. `route.cpp` traza el resto: dibuja todas las redes aunque se crucen y sube el precio de cada cruce hasta que no queda ninguno. Tarda unos 25 segundos y, en el mismo ordenador, repite la misma placa.

| Capa | Uso |
|---|---|
| 1 | Señales y masa |
| 2 | Masa, sin cortes |
| 3 | 3,3 V, sin cortes |
| 4 | Señales y masa |

- **Vídeo**: los cuatro pares van rectos del TFP410 al conector, pasando por los pads de la protección, sin cambiar de cara. Sus ocho pistas miden lo mismo, 10,06 mm. Con pistas de 0,25 mm separadas 0,25 mm sobre 0,21 mm de FR-4, el cálculo de campo da 99,5 Ω.
- **USB**: 14,4 y 15,4 mm, sin cambiar de cara. El ancho de 0,28 mm busca 90 Ω; entre el protector y el FT2232H los hilos se separan y ahí no se cumple. A 480 Mb/s el tramo es corto, pero hay que revisarlo.
- **Reguladores y cristal**: la salida que conmuta mide 2,8 mm y no baja a la otra cara; la del cristal tampoco.
- **Reglas**: pista de 0,15 mm, separación de 0,125 mm, vía de 0,45 mm con agujero de 0,25 mm. Los agujeros de calor de la huella del TFP410 son de 0,2 mm.

## Comprobado

`make pcb` regenera el esquemático desde `generate.py`, pasa las reglas eléctricas de KiCad (0 errores, 0 avisos), coloca y traza la placa, y pasa las reglas de trazado de KiCad: 0 errores, 0 conexiones abiertas y 0 diferencias con el esquemático. Queda un aviso: KiCad ve la huella de J1 distinta de la de su biblioteca, y no se ha encontrado en qué. Después ejecuta `tests/test_pcb.py` sobre la lista de conexiones que exporta KiCad y sobre el archivo de la placa:

- cada señal de `pins.pcf` llega a su pin en el otro chip;
- tensiones, orden de encendido, rampas y capacidad en el USB;
- pares de vídeo y configuración del TFP410;
- EEPROM del puente USB y capacidad total que ve cada regulador;
- corriente, tensión en cada pieza y calor (`tests/test_pcb_power.py`);
- cada pad lleva la red del esquemático, y el cobre de cada red es una sola pieza;
- los pares miden lo mismo y no cambian de cara.

La prueba detecta los once errores de cableado que se metieron a propósito y los cortes de pista y cambios de red hechos sobre la placa. Cada pin tiene su pad en la huella. El CI ejecuta la prueba, pero no KiCad: tras tocar `generate.py` hay que ejecutar `make pcb`.

## Por confirmar

1. **Arranque del USB**: la norma permite 100 mA hasta que el ordenador acepta la placa, y aquí el TFP410 se enciende antes. Muchos puertos lo toleran, pero no se cumple la norma. Tampoco se apaga nada cuando el ordenador se duerme. Lo resolvería que el FT2232H apagase el TFP410, pero entonces la placa no daría vídeo con un cargador.
2. **Filtro del PLL** (R28, 100 Ω, con 10 µF y 100 nF): coincide con lo que se ha podido leer de una versión de 2015 de la guía de Lattice. Falta contrastar la actual, FPGA-TN-02006 2.4.
3. **Piezas por elegir con cuidado**: el cristal Y1 debe ser de 18 pF de carga para los 27 pF que pide FTDI; L1 y L2, de al menos 1 A de saturación; los condensadores, X5R o X7R; F2 debe perder menos de 0,3 V con 55 mA. Referencias de fabricante, existencias y precio. No se ha comprado ni pedido nada.
4. La EEPROM se programa aparte: debe declarar 500 mA al USB.
5. **Fabricante**: la impedancia supone 0,21 mm de FR-4 entre las capas 1 y 2. Hay que repetir el cálculo con su apilado y pasar sus propias reglas.
6. Ruido de la alimentación: sin calcular. TI pide 22 µF en cada alimentación del TFP410 en el texto y 10 µF en su dibujo; aquí hay 4,7 µF para no pasar de los 47 µF que admite el regulador.
7. El conector es de tipo HDMI, pero el nombre y el logotipo HDMI requieren licencia.

## Revisión con las hojas de datos

Esquemático contrastado con las de [FT2232H 2.6](https://www.fdi.ucm.es/profesor/mendias/das/docs/DS_FT2232H-1621240.pdf), [TFP410](https://www.ti.com/lit/ds/symlink/tfp410.pdf) y [TLV62569](https://www.ti.com/lit/ds/symlink/tlv62569.pdf). Corregido:

- la resistencia de 10 kΩ de la EEPROM estaba en su entrada de datos y va en la salida; faltaban las de CS y CLK;
- la salida de 3,3 V sumaba unos 60 µF y el regulador admite de 10 a 47;
- la alimentación digital del TFP410 no tenía ferrita, y su PLL tenía un condensador de 100 nF en vez de tres;
- C15 pasa de 4,7 a 3,3 µF, y F2 de 0,1 a 0,2 A.

## Lo siguiente

1. Probar M2, M3.3 y M4 en una iCEBreaker.
2. Revisión del esquemático y del trazado por un ingeniero, y decisión sobre tamaño, conectores y presupuesto.
3. Elegir fabricante, ajustar las pistas a su apilado y repetir las comprobaciones con sus reglas.
4. Encendido de la primera placa, con R8 y R9 sin montar: medir 5 V, 1,2 V y 3,3 V y su orden. Montar R8 y R9 antes de usar el puente USB, para no alimentar la FPGA por sus entradas; leer la flash con `iceprog -t`; grabar el bitstream; consola, FRAM y vídeo.
