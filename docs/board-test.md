# Primera prueba en la placa

Qué hacer el día que llegue la iCEBreaker: unos 20 minutos con la placa delante, y una hora más si se deja la prueba de resistencia. Un programa de prueba dentro de la FPGA y otro en el ordenador comprueban memoria, vídeo, FRAM, botón, luces, puerto serie y reloj, y escriben un informe. Los dos están probados en simulación; **ninguno se ha ejecutado aún en una placa**.

## Qué hace falta

| Pieza | Para qué |
|---|---|
| iCEBreaker v1.x y cable USB de datos | La máquina |
| [Módulo DVI de 12 bits](gpu-m4.md#placa-y-salida-de-vídeo), monitor y cable | Vídeo; sin él fallan las tres preguntas de imagen |
| FRAM FM25V02A montada en un adaptador | Archivos; sin ella falla solo su prueba |
| Ordenador con Python 3.10, `pyserial` e `iceprog` | Programar la placa y hacer las pruebas |
| Medidor de corriente USB, opcional | Consumo |
| Termómetro de infrarrojos o termopar, opcional | Temperatura |

## 1. Conectar, sin corriente

1. El módulo DVI, en los conectores PMOD 1A y 1B.
2. La FRAM, en el PMOD 2. Alimentarla **solo a 3,3 V**.

El PMOD 2 comparte pines con las luces y botones de la parte separable de la placa: no pulsarlos durante la prueba. Antes de conectar la FRAM, comprobar en el esquema de la placa que el contacto 4 del PMOD 2 va al pin 19 de la FPGA; solo tengo una fuente que lo diga.

| FRAM | PMOD 2 | |
|---|---|---|
| 1, CS | 1 | con 10 kΩ a 3,3 V |
| 5, SI | 2 | |
| 2, SO | 3 | |
| 6, SCK | 4 | |
| 4, VSS | 5 | masa |
| 8, VDD | 6 | 3,3 V, con 100 nF a masa junto al chip |
| 3, WP y 7, HOLD | 6 | a 3,3 V |

## 2. Programar

El archivo `nexo8-icebreaker.bin` sale de `make fpga-test`, o del artefacto `nexo8-test-icebreaker` de la última ejecución de Actions. Sustituye lo que haya en la memoria de la placa; la primera línea guarda una copia de sus primeros 256 KiB:

```sh
iceprog -r copia-de-la-placa.bin
iceprog build/nexo8-icebreaker.bin
```

## 3. Probar

La placa crea dos puertos serie; el bueno es el segundo (`/dev/ttyUSB1` en Linux).

```sh
python3 tools/board_test.py --port /dev/ttyUSB1
```

El programa pide pulsar el botón, hace solo las pruebas de memoria, FRAM, puerto serie y reloj, y pregunta lo que solo se ve mirando. La pantalla tiene que mostrar esto:

![Carta de prueba](img/board-test.png)

El informe queda en `build/board-report.md`. No usa los archivos de la FRAM: guarda 16 bytes, prueba en su sitio y los devuelve. Si se corta la corriente o se pulsa el botón durante esa prueba, de milésimas de segundo, esos bytes se pierden.

## 4. Si algo falla

| Lo que se ve | Mirar primero |
|---|---|
| Nada en el puerto, luces apagadas | El otro puerto serie; el cable, que puede ser solo de carga; repetir la programación |
| Luz roja al arrancar | Fallo de la CPU: guardar el informe y probar `make fpga FIRMWARE=firmware/soc_selftest.asm` |
| Puerto serie: bytes mal | Que nadie más tenga abierto el puerto; otro cable u otro puerto USB |
| Memoria: siempre los mismos bits | La FPGA o su alimentación; no depende del cableado externo |
| Memoria: bits o direcciones distintos cada vez | Alimentación o reloj; probar sin módulos conectados |
| FRAM: `dirección 0000, bits que fallan 11111111` | No contesta: alimentación, CS, SO, y HOLD a 3,3 V |
| FRAM: falla y lee siempre lo que ya tenía | WP a 3,3 V, y SI |
| FRAM: datos distintos cada vez | Masa, condensador de 100 nF, cables de menos de 10 cm |
| Sin imagen y lo demás bien | Los dos conectores del módulo, el cable y otro monitor |
| Una franja de color negra | Ningún hilo de ese color llega |
| Una franja con escalones repetidos o desordenados | Un hilo de ese color cortado o cambiado con otro |
| Puntos que parpadean o columnas borrosas | El hilo de reloj; fijarse también en si el monitor escala la imagen |
| Falta el marco en un borde | El ajuste de posición del monitor, antes que la placa |

A mano también funciona: un terminal a 115200 baudios, 8N1, y una letra por prueba.

| Letra | Prueba |
|---|---|
| `m` `v` `f` | Memoria principal, de vídeo y FRAM: `OK`, o `BAD`, la dirección y los bits que fallan |
| `t` | Milisegundos desde el arranque, en hexadecimal |
| `e` | Devuelve los 256 bytes siguientes invertidos |
| `b` | Trabaja sin parar hasta la siguiente tecla |
| `o` | Apaga la imagen hasta la siguiente tecla |
| `g` | Para: luz verde |
| `x` | Falla a propósito: luz roja |

La prueba `m` no toca los últimos 256 bytes de la RAM, donde están sus variables y la pila.

## 5. Medir

**Consumo.** Con el medidor entre el ordenador y la placa:

```sh
python3 tools/board_test.py --port /dev/ttyUSB1 --power
```

Pide tres lecturas: en reposo, trabajando y sin vídeo. El medidor ve la placa entera, con su chip USB, sus luces y el módulo; lo que gasta la CPU trabajando y lo que gasta el vídeo son las diferencias entre lecturas.

**Resistencia y temperatura.** `--minutes 60` repite las pruebas de memoria durante una hora. Medir la FPGA al empezar y al acabar, y apuntar también la temperatura de la habitación.

**Frecuencia estable.** `PLL` acelera la máquina entera. Subir por pasos, y repetir las pruebas en cada uno:

| Orden | Frecuencia |
|---|---:|
| `make fpga-test` | 12,56 MHz |
| `make fpga-test PLL=74` | 14,06 MHz |
| `make fpga-test PLL=80` | 15,19 MHz |
| `make fpga-test PLL=87` | 16,50 MHz, el máximo de este PLL |

El puerto serie y el reloj siguen bien porque se recalculan. El vídeo se acelera igual, así que el monitor puede dejar de aceptarlo: eso no es un fallo de la máquina. La herramienta estima un límite de unos 20 MHz para la FPGA en su peor caso, así que lo esperable es que los cuatro pasos funcionen.

Esta prueba no mide la latencia de la entrada: desde el ordenador se mediría sobre todo el USB. Hace falta un analizador lógico en los pines 6 y 9.

## 6. Después

1. Guardar el informe con la revisión de la placa, el módulo y el monitor usados.
2. `make fpga-os` y programar otra vez, para poner NexoOS. Comprobar que un archivo creado con `save` sigue ahí después de quitar la corriente.

## Comprobaciones sin placa

- `tests/test_board_test.py`: el programa entero en el emulador, contra una máquina sana y contra máquinas estropeadas: cada bit de datos y cada hilo de dirección de las tres memorias, bytes sueltos, la FRAM ausente y un puerto serie que cambia o pierde bytes.
- `tests/board_integration.py`: el diseño completo de la FPGA visto desde sus pines, con una FRAM simulada: respuestas, dos luces, FRAM intacta e imagen de 640×480 idéntica al modelo. Para acabar antes, prueba solo 512 bytes de cada memoria.
