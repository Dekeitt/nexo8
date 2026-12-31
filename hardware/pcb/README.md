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
- El mayor consumo conocido es el [TFP410](https://www.ti.com/lit/ds/symlink/tfp410.pdf): 200 mA, 250 como máximo.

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
- **Caída en las pistas**: 26 mΩ como mucho entre el fusible y los reguladores.
- **Reglas**: pista de 0,15 mm, separación de 0,125 mm, vía de 0,45 mm con agujero de 0,25 mm. Los agujeros de calor de la huella del TFP410 son de 0,2 mm.

## Comprobado

`make pcb` regenera el esquemático desde `generate.py`, pasa las reglas eléctricas de KiCad (0 errores, 0 avisos), coloca y traza la placa, y pasa las reglas de trazado de KiCad: 0 errores, 0 conexiones abiertas y 0 diferencias con el esquemático. Queda un aviso: KiCad ve la huella de J1 distinta de la de su biblioteca, y no se ha encontrado en qué. Después ejecuta `tests/test_pcb.py` sobre la lista de conexiones que exporta KiCad y sobre el archivo de la placa:

- cada señal de `pins.pcf` llega a su pin en el otro chip;
- tensiones, orden de encendido, rampas y capacidad en el USB;
- pares de vídeo y configuración del TFP410;
- cada pad lleva la red del esquemático, y el cobre de cada red es una sola pieza;
- los pares miden lo mismo y no cambian de cara.

La prueba detecta los once errores de cableado que se metieron a propósito y 17 de los 18 cortes de pista y cambios de red hechos sobre la placa; el otro dejaba el cobre unido, y KiCad lo confirma. Cada pin tiene su pad en la huella. El CI ejecuta la prueba, pero no KiCad: tras tocar `generate.py` hay que ejecutar `make pcb`.

## Por confirmar

1. **FT2232H**: no se pudo descargar su hoja de datos. Los pines salen de la biblioteca de KiCad; faltan por contrastar R11 (12 kΩ), los condensadores de VCORE y el circuito de la EEPROM.
2. **Filtro del PLL** (R28, 100 Ω): el valor debe salir de la nota FPGA-TN-02006 de Lattice, que no se pudo consultar.
3. Referencias de fabricante, existencias y precio. No se ha comprado ni pedido nada.
4. La EEPROM se programa aparte: debe declarar 500 mA al USB.
5. **Fabricante**: la impedancia supone 0,21 mm de FR-4 entre las capas 1 y 2. Hay que repetir el cálculo con su apilado y pasar sus propias reglas.
6. Calor del TFP410 y de los reguladores, y ruido de la alimentación: sin calcular.
7. El conector es de tipo HDMI, pero el nombre y el logotipo HDMI requieren licencia.

## Lo siguiente

1. Probar M2, M3.3 y M4 en una iCEBreaker.
2. Revisión del esquemático y del trazado por un ingeniero, y decisión sobre tamaño, conectores y presupuesto.
3. Elegir fabricante, ajustar las pistas a su apilado y repetir las comprobaciones con sus reglas.
4. Encendido de la primera placa, con R8 y R9 sin montar: medir 5 V, 1,2 V y 3,3 V y su orden. Montar R8 y R9 antes de usar el puente USB, para no alimentar la FPGA por sus entradas; leer la flash con `iceprog -t`; grabar el bitstream; consola, FRAM y vídeo.
