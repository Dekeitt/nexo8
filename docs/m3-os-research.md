# M3 — investigación de sistemas mínimos y elección de NexoOS

Consulta documental 31-12-2026. Criterios Nexo8: ISA original de 27 opcodes, ROM 8 KiB, SRAM 8 KiB, sin MMU; presupuesto de monitor residente <= 2 KiB RAM. La comparación no equipara un monitor con un núcleo multitarea completo. No se ha importado código de estos proyectos.

| Referencia | Arquitectura y requisitos documentados | Decisión |
|---|---|---|
| AtomOS (amaneureka) | x86, C#, núcleo monolítico, paginación y multitarea. BSD-3-Clause; no hay una cifra de RAM verificada para Nexo8 | No compatible binariamente; no portar de momento |
| AtomOS (lightning-speed) | x86, C/C++, QEMU x86-64, licencia GPL-3.0 | Otro proyecto homónimo; no asumir que es el pedido |
| FUZIX | Guía de port: Z80 128K de memoria, 32–40K de código y 8–16K de memoria R/W del núcleo aprox.; bancos, disco e IRQ. El port 6809 tiene otras necesidades. Wiki recomienda como mínimo práctico ~96K RAM en Z80 | Incompatible con presupuesto actual; estudiar su separación de servicios y disco, no replicar la API Unix |
| Collapse OS | Forth/assembler, Z80, 8086, 6809, 6502. El autor describe un ejemplo anterior Z80 en RC2014 con shell ROM 5K, ensamblador 5K y 8K RAM | Inspiración para herramientas y autonomía; considerar intérprete bytecode compacto solo si los benchmarks lo respaldan |
| Contiki (artículo 2004) | Núcleo por eventos, implementación C; tabla 1: núcleo 1044 B AVR, 810 B MSP430; RAM del núcleo 10+4e+2p (e=cola, p=procesos). No son cifras de todo el SO ni resultados Nexo8 | Mejor modelo conceptual: bucle de eventos y pila única; multitarea opcional en biblioteca |

AtomOS es un nombre ambiguo; si se identifica un repositorio concreto de 8 bits, reevaluar su ISA, requisitos, código y licencia. No hay un port disponible para nuestra ISA en las referencias revisadas. No se afirma que la licencia de un repositorio autorice copiar todo su código; revisar avisos de cada componente si se reutiliza en el futuro. Las licencias de Nexo8 siguen pendientes de decisión del propietario.

## Diseño propuesto a partir del monitor medible

1. Conservar vectores ABI ROM y asignación de RAM actual, y medir primero el polling.
2. Definir eventos RX y timer como bits pendientes; explorar espera de bajo consumo, IRQ en frontera de instrucción y preservación de registros. Comparar área, timing, latencia y ciclos ociosos; no modificar ISA sin pruebas de regresión ni tratamiento de interrupciones anidadas.
3. Implementar un pequeño bucle cooperativo de handlers que retornan, sin una pila por tarea. Presupuesto experimental para 8 eventos: 16–32 B, sujeto a diseño; medir en vez de asumir.
4. Separar controladores de bloque y mecanismo de carga del formato de almacenamiento. Sin ELF completo, MMU o red antes de justificar el coste.
5. Investigar un lenguaje de alto nivel compacto (Forth o bytecode propio) después de benchmarks de densidad de código; una VM puede ahorrar ROM a costa de ciclos, no asumir mejora.

## Fuentes primarias

- [AtomOS de amaneureka: README](https://github.com/AMANEUREKA/ATOMOS) y [licencia](https://github.com/amaneureka/AtomOS/blob/master/LICENSE.md).
- [AtomOS de lightning-speed](https://github.com/lightning-speed/AtomOS).
- [FUZIX: porting guide](https://github.com/EtchedPixels/FUZIX/blob/master/Kernel/PORTING) y [wiki](https://github.com/EtchedPixels/FUZIX/wiki).
- [Collapse OS](https://collapseos.org/) y [Why Forth?](https://collapseos.org/forth.html).
- Dunkels, Grönvall y Voigt, *Contiki — A Lightweight and Flexible Operating System for Tiny Networked Sensors*, 2004: [paper, tabla 1 y arquitectura](https://dunkels.com/adam/dunkels04contiki.pdf).
