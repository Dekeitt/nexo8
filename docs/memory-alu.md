# ISA v0.2: operar A con memoria

2026-12-30. Siete instrucciones nuevas: `ADDM SUBM ANDM ORM XORM CMPM ADCM`, opcodes 28–2E. Son las inmediatas (20–26) con el bit 3 a uno y una dirección de 16 bits: 3 bytes, 4 ciclos, los mismos indicadores. Todo programa v0.1 sigue funcionando igual.

**Por qué.** En v0.1 no se podía sumar ni comparar A con una variable. El port de [AtomOS](https://github.com/Dekeitt/AtomOS) lo conseguía con código que se modificaba a sí mismo en RAM.

## Resultado

Atom, misma fuente y misma salida que la ROM original de AtomOS H01:

| | v0.1 | v0.2 | |
|---|---:|---:|---:|
| Código (B) | 702 | **672** | −4,3 % |
| Instrucciones | 2.256 | **1.969** | −12,7 % |
| Ciclos, bus ideal | 6.537 | **5.722** | −12,5 % |
| Ciclos, SoC | 7.441 | **6.484** | −12,9 % |
| iCEBreaker, estimado (µs) | 345 | **303** | −12 % |

La cifra en µs se midió antes de integrar M3. Con el SoC actual, Atom tarda 324 µs estimados; la CPU de M1 en ese SoC, 849: [tabla completa](m1-optimization.md).

La versión v0.1 se genera de la misma fuente con `benchmarks/v01.py`, así que solo cambia la ISA. Sus 702 B incluyen los 15 de las rutinas que se copian a RAM.

El ahorro real de ciclos es algo menor que el 14,0 % estimado antes de implementarlo: aquella cuenta suponía direcciones de un byte. En bytes pasa lo mismo: 4,3 % frente a 6,3 %.

## Coste

Medido sobre el SoC de M2, justo antes y después del cambio:

| Mediana de 9 semillas | v0.1 (`807a3ca`) | v0.2 (`991a4c6`) |
|---|---:|---:|
| Núcleo, LUT4 UP5K | 435 | 440 |
| SoC iCEBreaker, celdas | 706 | 714 |
| SoC iCEBreaker, MHz | 21,6 | 21,4 |
| SoC ECP5, celdas | 885 | 936 |
| SoC ECP5, MHz | 65,3 | 67,0 |

Las diferencias de reloj quedan dentro de la dispersión entre semillas. No hay estados nuevos: la lectura usa el mismo camino que LDA, y la ALU sigue sin ver el bus.

## Qué queda fuera

Lo que ahorrarían dos codificaciones que **no existen**, sobre el Atom de v0.2:

| Hipotética | Sitios | Bytes | Ciclos |
|---|---:|---:|---:|
| Dirección corta a una página de datos | 76 | −11,3 % | −8,6 % |
| Salto relativo de 8 bits | 43 | −6,4 % | −7,3 % |

- La dirección corta es ahora la candidata con más ahorro. No se añade todavía: duplicaría instrucciones y fijaría dónde van las variables con un solo programa medido.
- Sin variantes indexadas por X (`CMPX tabla`): Atom no las necesita. Una búsqueda en tabla o un CRC podría justificarlas.
- 27 y 2F siguen siendo ilegales.

La evidencia es un solo programa. NexoOS no gana nada con estas instrucciones, porque todas sus comparaciones y restas son con constantes. La ISA sigue siendo un borrador.

## Verificación

- 460 simulaciones idénticas al emulador (92 programas; tres niveles de espera y las dos RAM del SoC), con las siete instrucciones nuevas retiradas. Los programas de v0.1 dan los mismos ciclos que antes, incluida la versión v0.1 de Atom.
- Operandos en RAM, ROM y FF01. Un operando no mapeado o en FF00 falla sin tocar A ni los indicadores.
- En el emulador, cada instrucción coincide con su inmediata para 9×9 valores y los cuatro estados de Z y C.
- 11 errores introducidos a propósito en el núcleo y el bus, los 11 detectados.

```sh
python3 benchmarks/density.py
python3 benchmarks/rtl.py --timing   # todo, frente a M3.2
# Solo el cambio de ISA, desde el commit 991a4c6:
python3 benchmarks/rtl.py --timing --baseline 807a3ca
```

Las cifras de reloj y tiempo son estimaciones de nextpnr 0.6; no hay nada medido en placa.
