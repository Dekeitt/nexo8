# NexoFS 1: archivos con nombre en la FRAM

2026-12-31, desde NexoOS 0.6; los programas pueden usarlos [desde la 0.8](#desde-un-programa). Sustituye al almacén de dos archivos de 24 caracteres de [M3.3](m33-storage.md). Un disco con el formato anterior se ve vacío. Probado en simulación, no con una FRAM real.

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

## Desde un programa

Cuatro servicios, para aplicaciones y tareas. Cada llamada hace la operación entera: no hay que abrir ni cerrar nada, y un corte de luz deja el archivo viejo o el nuevo.

| Vector | Servicio | Qué hace |
|---|---|---|
| 001B | file_read | Copia el archivo entero en memoria. Devuelve su longitud: A el byte alto, X el bajo |
| 001E | file_write | Crea el archivo o lo sustituye |
| 0021 | file_append | Añade al final, o crea el archivo |
| 0024 | file_delete | Lo borra; de la ficha solo mira el nombre |

A y X llevan la dirección de una ficha de 18 bytes, A el byte alto:

| Byte | Campo |
|---:|---|
| 0–12 | Nombre, de 1 a 12 caracteres, y un cero |
| 13 | `T` o `P`; tiene que ser el del archivo si ya existe, salvo al sustituirlo |
| 14–15 | Dirección de los datos, byte bajo primero |
| 16–17 | Longitud; al leer, la máxima que cabe |

C=1 si ha ido bien. Si no, C=0 y A dice por qué: 1 nombre, 2 no existe, 3 tipo, 4 longitud (cero, o no cabe al leer), 5 lleno, 6 fallo de la FRAM o datos dañados.

```asm
  LDA at
  TAX
  LDA at + 1
  CALL 0x001e       ; file_write
  JNC failed
  ...
at:
  .word request
request:
  .ascii "notas"
  .byte 0,0,0,0,0,0,0,0
  .ascii "T"
  .word text, 6
text:
  .ascii "hola\r\n"
```

- **Cambian A, X, los indicadores y toda la zona 2040–20FF**, también para la aplicación si quien llama es una tarea. Lo que deba durar tiene que estar en otro sitio.
- Usan 10 bytes de pila.
- Las demás tareas esperan mientras dura. Si la consola está recibiendo un programa con `load`, la llamada espera a que termine.
- Si `file_read` devuelve 6, los datos dañados ya están copiados.
- No se comprueba la dirección: se puede leer encima de otro programa.

La serpiente guarda así su récord, en `snake.hi`.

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

CRC-16/CCITT-FALSE, que calcula [el circuito](m33-storage.md#crc-en-el-circuito). No hay lista de bloques libres: libre es el que ninguna entrada válida usa, así que no hace falta formatear.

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
- Los cuatro servicios: 370 llamadas al azar contra el modelo, con nombres, tipos y longitudes malos incluidos; tres tareas que escriben a la vez, y con una carga o una línea a medias en la consola. De siete versiones rotas a propósito, seis fallan las pruebas; la séptima solo cambiaba qué error se devuelve en un caso, que ahora también se prueba.
- Cada byte de una entrada alterado, datos alterados, FRAM ausente y FRAM con contenido al azar.
- En el SoC simulado: consola, pantalla y los 32 KiB de la FRAM iguales que en el emulador. La serpiente se carga, se guarda, se reinicia la máquina, se juega con `run` y deja su récord.

| Serpiente, 1.063 B, en ciclos | Byte a byte | [Ráfagas](m33-storage.md#ráfagas) | [CRC en el circuito](m33-storage.md#crc-en-el-circuito) | Y bus a 6,3 MHz | Guardar por bloques | A 12,56 MHz |
|---|---:|---:|---:|---:|---:|---:|
| `store` | 1.262.777 | 222.345 | 123.625 | 102.881 | **60.097** | 4,8 ms |
| `run NOMBRE`, hasta la primera instrucción | 611.570 | 91.301 | 49.274 | **31.482** | 32.605 | 2,6 ms |

Al principio casi todo el tiempo era el bus SPI, y después el CRC. Ahora es el bucle de la CPU que copia cada byte. Al guardar, las cuentas del tamaño se hacen una vez por bloque, no por byte; después se lee todo otra vez para comprobarlo.

## Límites

- No se puede leer un trozo de un archivo: hace falta memoria para entero.
- El monitor usa 2040–20FF entre órdenes. Una aplicación no debe esperar encontrar ahí lo que dejó.
- `store` guarda la imagen como esté en RAM. Si el programa se modifica a sí mismo, hay que guardarlo antes de ejecutarlo.
- El CRC detecta daños accidentales. No protege contra un disco preparado con mala intención.
