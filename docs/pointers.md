# Punteros: ISA v0.5

2027-01-01. Cuatro instrucciones que leen o escriben en una dirección guardada en memoria. Hasta ahora había que cambiar el propio código en RAM o pedir una copia a la GPU. Probado en simulación, no en placa.

| Opcode (hex) | Sintaxis | Bytes | Ciclos | Efecto |
|---|---|---:|---:|---|
| 59 | LDAP p | 2 | 5 | A = M[puntero], Z |
| 5A | STAP p | 2 | 5 | M[puntero] = A |
| 5D | LDAPX p | 2 | 5 | A = M[puntero + X], Z |
| 5E | STAPX p | 2 | 5 | M[puntero + X] = A |

`p` es una dirección **par** de la página 20h, con el byte bajo primero. El ensamblador rechaza las demás. X no cambia y el acarreo tampoco. Los programas anteriores funcionan igual.

```asm
source = 0x2050          ; dos bytes cada uno
target = 0x2052
  LDX 0
copy:
  LDAPX source
  STAPX target
  INX
  JNZ copy
```

Que sea par evita una suma: el segundo byte está en la misma dirección con el último bit a 1, y la RAM ya lo ha leído con el primero. Los códigos son los de LDA, STA, LDAX y STAX más 48h, así que usan el mismo camino de datos.

## Qué se gana

Mismo trabajo y mismo resultado, antes y después de usarlas. `python3 benchmarks/density.py`, con memoria ideal:

| | Código | Ciclos |
|---|---:|---:|
| NexoOS, sesión de prueba | −2,4 % | **−6,8 %** |
| Serpiente, una partida | −3,7 % | **−11,0 %** |

En el SoC simulado, con sus memorias:

| | v0.4 | v0.5 |
|---|---:|---:|
| Serpiente, fotograma más cargado, en ciclos | 821 | 691 |
| Arrancarla desde la FRAM, en ciclos | 644.630 | 611.570 |
| ROM de NexoOS, en bytes | 5.013 | 4.940 |

Después, las [ráfagas de la FRAM](m33-storage.md#ráfagas) bajaron el arranque a 91.301 ciclos.

NexoOS ya no modifica su propio código. Atom no cambia: no calcula direcciones.

## Qué cuesta

Estimaciones de las herramientas, con 9 colocaciones por versión:

| | v0.4 | v0.5 |
|---|---:|---:|
| Puertas de la CPU | 2.124 | 2.188 (+3,0 %) |
| iCEBreaker, celdas de 5.280 | 2.750 | 2.727 |
| iCEBreaker, reloj máximo (hacen falta 12,57 MHz) | 20,3 MHz | 20,3 MHz |
| ECP5, reloj máximo | 51,9 MHz | 51,2 MHz |

Las diferencias de celdas y de reloj están dentro de la dispersión entre colocaciones. La energía está sin medir; el estudio del [chip](m6-asic.md) se hizo con la v0.4.

## Límites

- El puntero no avanza solo: recorrer más de 256 bytes exige sumar 1 al byte alto en cada página.
- Las tareas en segundo plano no pueden usarlos, porque la página 20h es de la consola y de su aplicación.
- No hay salto ni llamada a través de un puntero.

## Comprobado

- 980 simulaciones idénticas al modelo, con punteros a RAM, ROM y registros, acarreo entre páginas, la vuelta de FFFF a 0000, un puntero que se escribe a sí mismo y direcciones prohibidas. Los 198 códigos sin definir paran la CPU.
- 200 programas con interrupciones en momentos aleatorios.
- Los invariantes de la pila y del bus, demostrados de nuevo con los dos estados añadidos.
- 11 errores introducidos a propósito en la CPU, los 11 detectados.
