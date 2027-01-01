# Hoja de ruta

| Fase | Entrega | Criterio de aceptación |
|---|---|---|
| M0 | ISA, emulador, assembler, firmware demo | Pruebas automáticas de semántica y arranque UART |
| M1 ✅ | CPU completa RTL y testbench | Comparación de trazas con emulador, reset, saltos, pila, fallos y ALU exhaustiva: [validado en CI](m1-validation.md) |
| M2 (digital validado) | SoC FPGA: ROM, SRAM, UART | [CI, bitstream, recursos y timing completados](m2-validation.md); ejecución en placa de desarrollo pendiente |
| M3 (monitor implementado) | NexoOS y herramientas | [Prompt, ABI, carga/ejecución y presupuesto validados](m3-validation.md); [IRQ/WFE](events-m3.md) implementadas; [multitarea](tasks.md) en NexoOS 0.7; prueba física pendiente |
| M3+ ✅ | CPU sin ciclos muertos, lectura adelantada en el SoC, densidad con código real | Mismas trazas y menos ciclos que M3.2: [medidas](m1-optimization.md) |
| M3.3 | NexoOS 0.3, despacho cooperativo y FRAM | [Contrato y pruebas](m33-storage.md): [NexoFS 1](nexofs.md) (NexoOS 0.6): archivos con nombre, programas desde la FRAM, resistencia a cortes y [servicios para las aplicaciones](nexofs.md#desde-un-programa) (NexoOS 0.8). Prueba física pendiente |
| M4 (digital validado) | [Nexo2D](gpu-m4.md): GPU 2D, DMA, vídeo y consola de NexoOS | Imagen idéntica al modelo hasta los pines, esperas acotadas y mejora medida; prueba en placa pendiente |
| M5 (borrador trazado) | [PCB personalizada](../hardware/pcb/README.md) | Esquemático y trazado de cuatro capas en borrador, sin errores de ERC ni DRC; faltan revisión de un ingeniero, fabricación, arranque y mediciones |
| M6 (estudio previo) | [ASIC exploratorio](m6-asic.md): máquina completa colocada y conectada en SKY130, con bloques de memoria supuestos; opciones y precios | Benchmarks reproducibles; síntesis física, verificación y viabilidad económica antes de fabricar |

## Decisiones abiertas

- Congelar ISA después de evaluar el código real de NexoOS. Con AtomOS H01 se añadió operar A con memoria ([v0.2](memory-alu.md)); con NexoOS, [direcciones y saltos cortos](short-forms.md) (v0.3), confirmada con una aplicación, y [punteros](pointers.md) (v0.5).
- Objetivo provisional iCEBreaker UP5K a 12,56 MHz, con vídeo DVI de 12 bits; confirmar placa física, presupuesto energético y memoria futura.
- Licencias de software y hardware (evaluar MIT/Apache-2.0 y CERN-OHL-P-2.0, respectivamente, con el propietario).
- Evaluar AtomOS sin asumir que una ISA no compatible puede ejecutarlo directamente.

Cada fase debe mantener un camino ejecutable extremo a extremo y no depende de completar toda la siguiente fase.

M1 validado. M2 digital validado en simulación y place-and-route: queda bring-up en placa y medición física. M3 puede comenzar en simulación en paralelo a la prueba en hardware.

M3.2 amplía ISA v0.1 de forma compatible con cuatro opcodes de eventos. Polling es la referencia para comparar WFE e IRQ.

**Siguiente incremento:** probar en placa M2, M3.3 y M4 con el [programa y la guía de prueba](board-test.md) (arranque, FRAM en Pmod 2, imagen DVI) antes de fabricar la PCB.
