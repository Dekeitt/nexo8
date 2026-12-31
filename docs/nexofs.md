# NexoFS 1: archivos con nombre en la FRAM

2026-12-31, NexoOS 0.6. Sustituye al almacén de dos archivos de 24 caracteres de [M3.3](m33-storage.md). Un disco con el formato anterior se ve vacío. Probado en simulación, no con una FRAM real.

| | |
|---|---|
| Archivos | 16; con 15 siempre se puede modificar cualquiera |
| Nombre | De 1 a 12 caracteres, sin espacios |
| Tamaño | De 1 a 7.680 bytes, lo mismo que una aplicación |
| Espacio | 31 KiB, en bloques de 256 bytes |
| Tipos | Texto (T) y programa (P) |

## Órdenes

| Orden | Función |
|---|---|
| `ls` | Nombre, tipo y tamaño de cada archivo, y bytes libres; en hexadecimal |
| `save NOMBRE texto` | Crea o sustituye un archivo con una línea |
| `add NOMBRE texto` | Añade una línea al final, o crea el archivo |
| `cat NOMBRE` | Muestra un texto |
| `store NOMBRE` | Guarda como programa la aplicación cargada |
| `run NOMBRE` | Carga un programa y lo ejecuta |
| `del NOMBRE` | Lo borra; los datos siguen en la FRAM hasta que se reutilicen |

Errores: `ERR no file`, `ERR type` (por ejemplo, `run` de un texto), `ERR full` y `ERR storage` (la FRAM falta o devuelve otra cosa).

## Formato

128 bloques de 256 bytes. Los cuatro primeros son el directorio: 16 entradas de 64 bytes.

| Byte | Campo |
|---:|---|
| 0 | `N` válida; `C` válida, pero falta borrar la que sustituye; otro valor, libre |
| 1 | Entrada que sustituye, o 255 |
| 2 | `T` o `P` |
| 3–14 | Nombre, relleno con ceros |
| 15–16 | Tamaño, byte bajo primero |
| 17–46 | Sus bloques, hasta 30 |
| 47–48 | CRC-16 de los datos, byte alto primero |
| 49–50 | CRC-16 de los bytes 1 a 48 |

CRC-16/CCITT-FALSE. No hay lista de bloques libres: libre es el que ninguna entrada válida usa, así que no hace falta formatear.

## Cortes de luz

Ninguna orden escribe sobre los datos de un archivo vigente:

1. Escribe los datos en bloques libres y los relee.
2. Escribe la entrada nueva en un hueco, sin marcar, y la compara.
3. La marca con `C`. **Ese byte es el cambio:** antes vale el archivo viejo y después el nuevo.
4. Libera la entrada vieja y pone `N` en la nueva. Si la luz se va aquí, el siguiente arranque lo termina.

`add` escribe tras el final del último bloque, que el archivo viejo no usa, y comparte el resto. Se supone que la FRAM escribe cada byte entero o no lo escribe.

Por eso sustituir un archivo necesita sitio para los dos a la vez.

## Comprobado

- Un corte en cada escritura de `save`, `add`, `store` y `del`, y otro durante la reparación: siempre queda el archivo viejo o el nuevo, completo, y los demás intactos. Dos versiones rotas a propósito fallan la prueba.
- Sesiones al azar contra un modelo en Python, que además lee el disco siguiendo esta página.
- Cada byte de una entrada alterado, datos alterados, FRAM ausente y FRAM con contenido al azar.
- En el SoC simulado: consola, pantalla y los 32 KiB de la FRAM iguales que en el emulador. La serpiente se carga, se guarda, se reinicia la máquina y se juega con `run`.

| Serpiente, 942 B | Ciclos | A 12,56 MHz |
|---|---:|---:|
| `store` | 1.135.181 | 90 ms |
| `run NOMBRE`, hasta la primera instrucción | 562.661 | 45 ms |

Casi todo el tiempo es el bus SPI a 1 MHz, que transfiere un byte por operación.

## Límites

- Las aplicaciones y las tareas no pueden abrir archivos: falta esa parte de la ABI.
- El monitor usa 2040–20FF entre órdenes. Una aplicación no debe esperar encontrar ahí lo que dejó.
- `store` guarda la imagen como esté en RAM. Si el programa se modifica a sí mismo, hay que guardarlo antes de ejecutarlo.
- El CRC detecta daños accidentales. No protege contra un disco preparado con mala intención.
