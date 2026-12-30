# Hoja de ruta

| Fase | Entrega | Criterio de aceptación |
|---|---|---|
| M0 | ISA, emulador, assembler, firmware demo | Pruebas automáticas de semántica y arranque UART |
| M1 ✅ | CPU completa RTL y testbench | Comparación de trazas con emulador, reset, saltos, pila, fallos y ALU exhaustiva: [validado en CI](m1-validation.md) |
| M2 (digital validado) | SoC FPGA: ROM, SRAM, UART | [CI, bitstream, recursos y timing completados](m2-validation.md); ejecución en placa de desarrollo pendiente |
| M2+ ✅ | CPU sin ciclos muertos, lectura adelantada en el SoC, densidad con código real | Mismas trazas, menos ciclos y área que M2: [medidas](m1-optimization.md) |
| M3 | NexoOS y herramientas | Prompt interactivo; presupuesto de ROM, RAM, pila y latencia registrado |
| M4 | DMA/GPU 2D, vídeo y memoria | Salida correcta, throughput y pruebas de contención CPU/vídeo |
| M5 | PCB personalizada | Esquemático, ERC/DRC, BOM, alimentación/reloj, arranque y mediciones |
| M6 | Optimización y ASIC exploratorio | Benchmarks reproducibles; síntesis física, verificación y viabilidad económica antes de fabricar |

## Decisiones abiertas

- Congelar ISA después de evaluar el código real de NexoOS. Primera evidencia, con AtomOS H01: falta sobre todo operar A con memoria ([densidad](m1-optimization.md#densidad-con-código-real)).
- Objetivo provisional iCEBreaker UP5K a 12 MHz elegido; confirmar placa física, presupuesto energético, memoria futura y tipo de vídeo.
- Licencias de software y hardware (evaluar MIT/Apache-2.0 y CERN-OHL-P-2.0, respectivamente, con el propietario).
- Evaluar AtomOS sin asumir que una ISA no compatible puede ejecutarlo directamente.

Cada fase debe mantener un camino ejecutable extremo a extremo y no depende de completar toda la siguiente fase.

M1 validado. M2 digital validado en simulación y place-and-route: queda bring-up en placa y medición física. M3 puede comenzar en simulación en paralelo a la prueba en hardware.
