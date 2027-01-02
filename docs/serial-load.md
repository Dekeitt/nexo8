# Carga por el cable serie

2027-01-01. NexoOS recibe un programa de una vez, lo comprueba con un CRC y puede subir la velocidad del puerto mientras tanto. Antes devolvía cada byte y esperaba a que el ordenador lo confirmara. **Probado en simulación; falta la placa.**

| Programa | Byte a byte con eco, a 115.200 baudios | Seguido, a 115.200 | Seguido, a 1,57 Mbaudios |
|---|---:|---:|---:|
| Serpiente, 1.063 B | 184 ms o más | 93 ms | **6,9 ms** |
| El más grande, 7.680 B | 1,3 s o más | 0,67 s | **49 ms** |

Solo es el tiempo del cable, con la placa a 12,56 MHz. Los 6,9 ms están medidos en la simulación del circuito (87.007 ciclos); el resto se calcula con 10 bits por byte. El USB añade una espera en cada respuesta: antes había una por byte, y ahora unas pocas por programa.

## Uso

```sh
python3 tools/upload_app.py /dev/ttyUSB1 build/snake.bin --store snake
```

- `--slow` se queda en 115.200 baudios, para un adaptador que no llegue a más.
- `--pll N` si la placa se compiló con otro valor de `PLL`.

## Órdenes

| Orden | Función |
|---|---|
| `loadc` | Tras `READY`: longitud en 2 bytes (bajo, alto), programa y CRC (alto, bajo). Sin eco |
| `fast` | Puerto a 8 ciclos por bit: 1,57 Mbaudios a 12,56 MHz |
| `slow` | Vuelve a la velocidad de arranque |

- El CRC es CRC-16/CCITT-FALSE de la longitud y el programa. Cada byte se cuenta como queda en la RAM, no como llegó.
- `fast` y `slow` responden `OK` a la velocidad vieja y dan el prompt a la nueva. Quien escriba `fast` en un terminal a 115.200 deja de entenderse con la placa hasta cambiar el terminal o reiniciarla.
- Si falla el CRC, hay un error de trama o la línea calla más de 0,2 s, NexoOS descarta lo que siga llegando hasta 0,1 s de silencio, responde `ERR RX; retry` y `run` no tiene nada que ejecutar.
- Las tareas en segundo plano esperan durante la carga, porque el puerto solo guarda 16 bytes.
- `load` y `loadw`, con eco, siguen igual.

## Circuito

| Registro | Contrato |
|---|---|
| FF0D | W: el byte entra en el [CRC de FF0B y FF0C](m33-storage.md#crc-en-el-circuito), sin tocar la FRAM |
| FF0E | R/W: ciclos por bit del puerto serie, menos uno. Un reset vuelve a 115.200 baudios |

Cambiar FF0E con un byte a medias lo estropea: hay que esperar a que FF01 indique que el envío ha acabado.

| | Antes | Ahora |
|---|---:|---:|
| Puertas del sistema | 7.462 | 7.605 (+1,9 %) |
| Celdas de la iCEBreaker, de 5.280 | 2.832 | 2.864 |
| ROM de NexoOS, en bytes | 4.446 | 4.765 |

El reloj máximo estimado sigue en unos 20 MHz. El chip USB de la iCEBreaker, un FT2232H, puede dar 1.573.770 baudios según el [controlador de Linux](https://github.com/torvalds/linux/blob/master/drivers/usb/serial/ftdi_sio.c): un 0,22 % de diferencia.

## Comprobado

- El puerto a 104 y a 8 ciclos por bit, los 256 valores seguidos y sin pausas, con el emisor hasta un 3 % más lento o más rápido.
- La serpiente entra por el cable simulado, se guarda, se reinicia la máquina y se juega.
- Bytes cambiados, perdidos y repetidos, y cable cortado, en diez sitios de la carga: nunca queda un programa malo para ejecutar, y la carga siguiente funciona.
- Tamaños a ambos lados de cada página, el máximo, longitudes que no caben, cargas lentas y tareas en marcha.
- 12 errores provocados en NexoOS y 4 en el puerto, los 16 detectados.
