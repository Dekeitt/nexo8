# NexoOS

Nombre de trabajo para un SO mínimo, no un sistema terminado. AtomOS o un equivalente podrá evaluarse como opción si su arquitectura, licencia y necesidades de recursos son compatibles; no se presupone que pueda ejecutarse sin port.

`firmware/atom.asm` es el AtomOS H01 reescrito en ISA v0.1 para medirla: sin UART RX lee un guion en ROM y guarda en RAM. Sirve de referencia para M3, no es el monitor.

## Contrato inicial

- Boot desde ROM en 0000h. Firmware inicial escribe por UART MMIO.
- RAM inicial: 8 KiB. Dirección de pila inicial: 4000h.
- ABI experimental: parámetros/resultado de 8 bits en A; X índice temporal; A, X y flags caller-saved; CALL/RET anidados. Parámetros largos en zonas RAM acordadas.
- Primer servicio: putc (A=carácter, escritura a FF00).
- Próxima revisión: UART RX, timer/IRQ, ABI de servicios, almacenamiento persistente, monitor y cargador.

## Objetivos propuestos (no medidos)

Arranque a prompt en ROM de 8 KiB y menos de 2 KiB de RAM usada por monitor/núcleo en reposo, sin GPU obligatoria. Medir bytes exactos de imagen, máximo uso de pila y RAM, instrucciones hasta prompt y latencia de servicio.

Después: intérprete de comandos, pequeño sistema de archivos, aplicaciones y multitarea cooperativa si las cargas lo requieren. Sin memoria virtual ni compatibilidad Unix como condición inicial. Acceso sin privilegios no implica aislamiento; no dar acceso a código no confiable como si fuera seguro.
