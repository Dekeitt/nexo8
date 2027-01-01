# Multitarea en NexoOS 0.7

2026-12-31. Hasta tres programas en segundo plano, además de la consola y su aplicación. Sustituye a los dos trabajos fijos de [M3.3](m33-storage.md). Probado en simulación, no en placa.

![Consola con el reloj en segundo plano](img/tasks.png)

| Orden | Función |
|---|---|
| `bg NOMBRE` | Arranca un programa de la FRAM en segundo plano |
| `ps` | Número, dirección y nombre de cada tarea, y memoria libre en hexadecimal |
| `kill 1`–`kill 3` | La termina y libera su memoria |

```sh
python3 tools/task.py os/apps/clock.asm -o build/clock.bin
python3 tools/upload_app.py /dev/ttyUSB1 build/clock.bin --store clock
# y en la consola: bg clock
```

## Cómo se turnan

Es **cooperativa**: una tarea sigue hasta que llama a uno de estos servicios. Una que no llame a ninguno para a las demás.

| Vector | Servicio | Qué hace |
|---|---|---|
| 0012 | yield | Deja pasar a las demás y vuelve |
| 0018 | sleep | Descansa los milisegundos que diga A; el primero puede ser incompleto |
| 0006 | getc | Espera un carácter; solo debe leer la consola o su aplicación |

Los tres conservan X y la pila; A y los indicadores cambian, y también pueden cambiar FF06 y FF07. Se elige siempre la siguiente que pueda seguir, en orden. Si todas esperan, la CPU se duerme con WFE. Un `RET` desde el nivel principal termina la tarea.

## Memoria

| Rango | Uso |
|---|---|
| 2100 en adelante | Aplicación de la consola |
| Hasta 3EFF, de arriba abajo | Tareas, en páginas de 256 bytes |
| 3F00–3F3F | Tabla de tareas |
| 3F40–3F9F | Pilas de las tareas 1 a 3, 32 bytes cada una |
| 3FA0–3FFF | Pila de la consola y su aplicación: **96 bytes, antes 256** |

- Una tarea se coloca debajo de la más baja. El hueco de una terminada solo se recupera cuando no queda ninguna por debajo.
- `load` y `run` rechazan lo que no cabe. Una tarea nueva sí puede ocupar el sitio de la aplicación cargada; entonces `run` responde `ERR no app`.
- El monitor solo conoce el tamaño de la imagen. Una aplicación que use más memoria debe quedarse por debajo de las tareas.
- **No hay protección:** una tarea que desborde sus 32 bytes de pila daña a otra.

## Programas que se pueden mover

`tools/task.py` ensambla el programa para 2100 y para 2200. Los bytes que cambian son los altos de sus propias direcciones; sus posiciones van en una lista al final de la imagen, y `bg` los corrige. No hace falta cabecera en el código fuente. Con `run`, el mismo archivo funciona como una aplicación normal.

Sus variables deben ser bytes propios: 2040–20FF es de la consola. Puede usar [archivos](nexofs.md#desde-un-programa) desde NexoOS 0.8.

## Dos instrucciones nuevas: ISA v0.4

No había forma de leer ni cambiar SP, así que una pila por tarea era imposible.

| Opcode (hex) | Sintaxis | Bytes | Efecto |
|---|---|---:|---|
| 06 | TXS | 1 | SP = 3F00h + X; indicadores intactos |
| 19 | TSX | 1 | X = byte bajo de SP, Z |

| Coste, estimado | v0.3 | v0.4 |
|---|---:|---:|
| Puertas de la CPU | 2.136 | 2.184 (+2,2 %) |
| Celdas de la iCEBreaker, de 5.280 | 2.702 | 2.750 |
| Reloj máximo, una semilla (hacen falta 12,57 MHz) | 20,5 MHz | 20,3 MHz |

Los binarios anteriores funcionan igual. Las demostraciones formales de la pila y del bus se mantienen.

## Coste en ejecución

`python3 benchmarks/tasks.py`, en ciclos con memoria ideal:

| | Ciclos |
|---|---:|
| Un turno, con 1, 2 o 3 tareas que nunca descansan | 217, 151 y 129 |
| Una tarea que descansa de 1 en 1 ms | 485 por ms, el 3,9 % de la CPU |
| El reloj | 214 por ms, el 1,7 % |

Cuando hay alguna tarea descansando, el temporizador despierta la CPU cada milisegundo. Sin tareas no se despierta.

## Comprobado

- Orden de los turnos, y tareas que ceden a seis llamadas de profundidad sin mezclar sus pilas.
- Descansos de 1, 7 y 255 ms exactos, también cuando el contador da la vuelta. Un tic en cada instrucción posible no hace que nadie duerma de más.
- Un programa movido a cada página posible es igual que ensamblado allí.
- Memoria llena, programas dañados, y cargar y guardar archivos con tareas en marcha.
- En el SoC simulado, con las dos memorias: dos tareas avanzan por igual, y tras `kill` no se ejecutan más.
- 7 errores introducidos a propósito, los 7 detectados.

## Límites

- Una tarea no puede usar los [punteros](pointers.md) de la ISA v0.5: la página 20h es de la consola.
- Mientras una orden usa la FRAM o una aplicación no cede el turno, las tareas esperan. La serpiente no cede: el reloj se para y después se pone al día si fueron menos de 32 s.
- `kill` no borra lo que la tarea dejó en pantalla. `cls` sí.
