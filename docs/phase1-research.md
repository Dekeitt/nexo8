# Investigación y decisiones de microarquitectura (M1)

## Alcance y método

El objetivo es una CPU **de datos de 8 bits** (A/X/ALU y bus) con PC/SP y direcciones de 16 bits, capaz de iniciar un SO mínimo. No se busca copiar un procesador existente ni competir en throughput absoluto con Apple M; se busca reducir energía, área y memoria para cargas equivalentes. Las referencias siguientes se verificaron en índices/descripciones públicas de editoriales y autores, no mediante lectura íntegra de ediciones de pago. Las decisiones de Nexo8 son propuestas de ingeniería propias, comprobables con experimentos.

## Bibliografía y aplicación específica

| Prioridad | Referencia | Lectura recomendada | Aplicación y experimento |
|---|---|---|---|
| P0 | J. L. Hennessy, D. A. Patterson, C. Kozyrakis, *Computer Architecture: A Quantitative Approach*, 7.ª ed., Morgan Kaufmann, 2025, ISBN 9780443154065 | capítulos 1–3, 7 y apéndices A/C | Medir trabajo por tarea; separar ISA y microarquitectura; comparar multiciclo/prefetch, SRAM compartida y acelerador 2D por energía/área/latencia. |
| P0 | S. Harris, D. Harris, *Digital Design and Computer Architecture: RISC-V Edition*, Morgan Kaufmann, 2021, ISBN 9780128200643 | lógica combinacional/secuencial, HDLs y microarquitectura | ALU, FSM y datapath síntetizable propios; contrastar monociclo, multiciclo y pipeline con la misma ISA Nexo8. |
| P1 | J. P. Shen, M. H. Lipasti, *Modern Processor Design: Fundamentals of Superscalar Processors*, edición Waveland, ISBN 9781478607830 | dependencias, paralelismo de instrucciones y técnicas de front-end | Identificar cuándo un buffer de prefetch o pipeline sencillo oculta latencia. No introducir renombrado, ejecución fuera de orden ni especulación sin evidencia de beneficio. |
| P1 | C. Spear, G. Tumbush, *SystemVerilog for Verification*, 3.ª ed., Springer, 2012, DOI 10.1007/978-1-4614-0715-7 | caps. 2, 5, 7, 10–12 | Oráculo funcional independiente, comparación de trazas, casos límite, backpressure, cobertura de opcodes. Añadir verificación formal y cobertura más rica posteriormente. |
| P2 | N. H. E. Weste, D. Harris, *CMOS VLSI Design: A Circuits and Systems Perspective*, 4.ª ed., Pearson | circuitos, temporización, consumo, datapaths y arrays | Analizar camino crítico, costes de sumadores de 8/16 bits, habilitaciones, síntesis física; primero medir FPGA, después ASIC. |
| P2 | J. M. Rabaey, A. Chandrakasan, B. Nikolić, *Digital Integrated Circuits: A Design Perspective*, 2.ª ed., Pearson | consumo, interconexión y temporización | Reducir conmutación y longitud de interconexión; comparar energy/task y distribución de reloj. No inferir potencia de FPGA a partir de puertas CMOS ideales. |

Fuentes bibliográficas (consultadas 2026-12-30):

- [Hennessy/Patterson/Kozyrakis — ficha e índice de Elsevier](https://shop.elsevier.com/books/computer-architecture/hennessy/978-0-443-15406-5)
- [Harris/Harris — edición y alcance (ScienceDirect)](https://www.sciencedirect.com/book/9780128200643/digital-design-and-computer-architecture)
- [Shen/Lipasti — Waveland Press](https://ftp.waveland.com/browse.php?pgtitle=John+Paul+Shen%2C+Mikko+H.+Lipasti&t=624)
- [Spear/Tumbush — Springer](https://link.springer.com/book/10.1007/978-1-4614-0715-7)
- [Weste/Harris — Pearson](https://www.pearson.com/en-us/subject-catalog/p/cmos-vlsi-design-a-circuits-and-systems-perspective/P200000003427/9780133001471)
- [Rabaey et al. — Pearson](https://www.pearson.com/en-us/subject-catalog/p/digital-integrated-circuits/P200000003473/9780130909961) y [sitio del autor](https://www.janrabaey.com/digital-ics)

## ADR-M1 — núcleo multiciclo como línea base

**Decisión:** control FSM, una transacción de memoria en curso, sin especulación ni caches. Mantener ISA v0.1 (27 opcodes), arquitectura de acumulador y camino de direcciones de 16 bits. Separar unidad de datos de 8 bits y cálculos de dirección; los punteros no imponen una ALU general de 16 bits.

| Opción | Ventaja potencial | Coste/riesgo | Decisión |
|---|---|---|---|
| Monociclo | CPI 1 ideal | camino crítico largo, memoria de varios bytes y E/S con espera | no como base |
| Multiciclo con handshake | reutilización del ALU, E/S de latencia variable, fácil traza | CPI superior y sin solapamiento | implementar y medir |
| Prefetch de 1–3 bytes | oculta fetch cuando bus libre | flush tras saltos/PC, compite con SRAM compartida | siguiente experimento tras baseline |
| Pipeline corto in-order | potencial de mayor throughput | hazards, forwarding, control de stalls, mayor área | comparar después |
| Superscalar/OoO | ILP en cargas complejas | registros extra, colas, especulación y validación | fuera del alcance inicial |
| Instrucciones densas/zero page | menos fetch y bytes de ROM | revisión ISA y assembler | analizar trazas de código del SO |
| DMA/motor 2D | evita gastar CPU en movimiento/render | arbitraje y área adicional | M4 |

## Requisitos cuantitativos

- Carga correcta primero. Medir instrucciones retiradas, lecturas/escrituras, ciclos espera y ciclos internos del núcleo.
- Tiempo por tarea: N_inst × CPI / frecuencia efectiva (s). Ganancia = tiempo base / tiempo variante a igual salida y configuración. Una IPC mayor no basta si cae la frecuencia.
- E/tarea = integral de potencia medida durante la tarea. Potencia dinámica aproximadamente proporcional a actividad de conmutación × capacitancia × tensión² × frecuencia, más potencia estática y otra actividad del sistema. Medir en condiciones comparables.
- FPGA: LUT, FF, BRAM, DSP, Fmax con constraints y placa definidos; ASIC: área, temporización, potencia y corner de proceso concretos. Los contadores RTL y celdas genéricas no son resultados físicos.
- Requisitos del SO: ROM/firmware <= 8 KiB, RAM <= 8 KiB y objetivo de monitor <= 2 KiB RAM útil (provisionales). Reducir bytes de instrucciones, costes de llamada, punteros y manejo de memoria conforme haya código real. IRQ, timer, UART RX y protección están fuera de ISA v0.1.
- Antes de congelar ISA: obtener trazas de ensamblador/monitor real, evaluar acceso indirecto, instrucciones de ALU con registros/memoria, operaciones de puntero y direccionamiento compacto. No añadir extensiones sin pruebas de carga.

## Puertas de aceptación

1. Semántica: todos los opcodes retirados al menos una vez; trazas exactas de cada transacción y estado comparado con Python.
2. Reset/HALT/fallos: señal estable, latencias variables, no duplicación de escrituras; límites de pila, opcode inválido y accesos no permitidos.
3. Medición/síntesis: ciclos y stalls por carga en simulación; comprobación lógica genérica con Yosys; **sin afirmar Fmax, área FPGA o potencia** hasta elegir objetivo.
4. Mejora futura: conservar línea base e ISA; experimentar una técnica cada vez con misma salida y mismos límites. No aceptar una mejora de CPI que empeore energía/área sin justificar el intercambio.
