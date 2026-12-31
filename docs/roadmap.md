# Hoja de ruta

| Fase | Entrega | Criterio de aceptación |
|---|---|---|
| M0 | ISA, emulador, assembler, firmware demo | Pruebas automáticas de semántica y arranque UART |
| M1 ✅ | CPU completa RTL y testbench | Comparación de trazas con emulador, reset, saltos, pila, fallos y ALU exhaustiva: [validado en CI](m1-validation.md) |
| M2 (digital validado) | SoC FPGA: ROM, SRAM, UART | [CI, bitstream, recursos y timing completados](m2-validation.md); ejecución en placa de desarrollo pendiente |
| M3 (monitor implementado) | NexoOS y herramientas | [Prompt, ABI, carga/ejecución y presupuesto validados](m3-validation.md); [IRQ/WFE](events-m3.md) implementadas; almacenamiento, scheduler general y prueba física pendientes |
| M3+ ✅ | CPU sin ciclos muertos, lectura adelantada en el SoC, densidad con código real | Mismas trazas y menos ciclos que M3.2: [medidas](m1-optimization.md) |
| M4 | DMA/GPU 2D, vídeo y memoria | Salida correcta, throughput y pruebas de contención CPU/vídeo |
| M5 | PCB personalizada | Esquemático, ERC/DRC, BOM, alimentación/reloj, arranque y mediciones |
| M6 | Optimización y ASIC exploratorio | Benchmarks reproducibles; síntesis física, verificación y viabilidad económica antes de fabricar |

## Decisiones abiertas

- Congelar ISA después de evaluar el código real de NexoOS. Con AtomOS H01 se añadió operar A con memoria ([v0.2](memory-alu.md)); la siguiente candidata es una dirección corta.
- Objetivo provisional iCEBreaker UP5K a 12 MHz elegido; confirmar placa física, presupuesto energético, memoria futura y tipo de vídeo.
- Licencias de software y hardware (evaluar MIT/Apache-2.0 y CERN-OHL-P-2.0, respectivamente, con el propietario).
- Evaluar AtomOS sin asumir que una ISA no compatible puede ejecutarlo directamente.

Cada fase debe mantener un camino ejecutable extremo a extremo y no depende de completar toda la siguiente fase.

M1 validado. M2 digital validado en simulación y place-and-route: queda bring-up en placa y medición física. M3 puede comenzar en simulación en paralelo a la prueba en hardware.

M3.2 amplía ISA v0.1 de forma compatible con cuatro opcodes de eventos. Polling es la referencia para comparar WFE e IRQ.
