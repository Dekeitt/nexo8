# Nexo8

**Un computador de 8 bits, diseñado desde las puertas lógicas hasta el sistema operativo.**

Nexo8 es un laboratorio de codesarrollo de arquitectura, hardware y software. Nos inspira el enfoque de integración vertical de los SoC modernos y la construcción por capas de Nand2Tetris; la ISA, el sistema y los diseños serán originales.

## Objetivo

Construir una máquina pequeña, rápida para sus propias cargas de trabajo, predecible y eficiente en energía, área y memoria. No competir por potencia bruta con un procesador moderno: optimizar el coste total de ejecutar un sistema útil.

- ISA e implementación de CPU de 8 bits propias; direccionamiento de 16 bits.
- Memoria unificada, controladores propios y mapa de E/S definido desde el principio.
- GPU 2D especializada en texto, teselas y copias, sin cargar estas tareas en la CPU.
- Sistema operativo mínimo (nombre provisional: NexoOS). Evaluar AtomOS u otras alternativas solo tras comprobar la ISA, licencia, memoria y portabilidad.
- Simulador como referencia, HDL verificable, prototipo FPGA y, más adelante, PCB y ASIC si las mediciones lo justifican.

## Estado

**v0.1 experimental / M1** · especificación de ISA, emulador funcional, ensamblador, firmware de demostración y núcleo CPU en SystemVerilog con sus bancos de pruebas. Cada transacción de bus es un ciclo y no hay ciclos muertos; con memoria BRAM, las cargas de prueba tardan entre 1,7 y 2,5 veces menos que en el primer núcleo, según estimaciones de FPGA ([medidas y límites](docs/m1-optimization.md)). La demo no es todavía un sistema operativo. La validación RTL y síntesis genérica han pasado en CI ([resultados M1](docs/m1-validation.md)). No hay placa, CPU física, GPU ni métricas de energía/timing físico.

## Prueba rápida

Python 3.10+; la referencia no requiere paquetes externos.

```sh
python3 -m unittest discover -s tests -v
python3 tools/assemble.py firmware/hello.asm -o hello.bin
python3 -m emulator.nexo8 hello.bin
python3 benchmarks/run.py
```

La demo imprime `NEXO8 BOOT` por la UART virtual y se detiene. Los contadores son de instrucciones retiradas y transacciones de bus, no ciclos reales ni vatios.

## Diseño

```mermaid
flowchart TD
    CPU[CPU Nexo8: ALU 8 bits, PC/SP 16 bits] --> BUS[Interconexión de 8 bits]
    BUS --> ROM[ROM de arranque]
    BUS --> RAM[SRAM compartida]
    BUS --> IO[UART, temporizador, E/S]
    BUS -. futuro .-> DMA[DMA y motor gráfico 2D]
    DMA -. futuro .-> VIDEO[Salida de vídeo]
    ROM --> OS[Firmware / NexoOS]
```

| Área | Documentación |
|---|---|
| CPU y conjunto de instrucciones | [ISA v0.1](docs/isa.md) |
| SoC, memoria, GPU y PCB | [Arquitectura](docs/architecture.md) |
| Sistema operativo y ABI | [NexoOS](os/README.md) |
| Métricas y metodología | [Rendimiento](docs/benchmarks.md) |
| Fases y criterios de aceptación | [Hoja de ruta](docs/roadmap.md) |
| Núcleo RTL y bus | [Microarquitectura M1](docs/microarchitecture.md) y [pruebas](rtl/README.md) |
| Investigación bibliográfica | [Libros y decisiones de diseño](docs/phase1-research.md) |
| Optimización del núcleo, memoria y densidad de la ISA | [Resultados de la issue #8](docs/m1-optimization.md) |
| Resultados de M1 | [Validación y ciclos medidos](docs/m1-validation.md) |
| Cómo colaborar | [CONTRIBUTING](CONTRIBUTING.md) |

## Licencia y decisiones

Repositorio público. Las licencias de software y hardware quedan pendientes de aprobación del propietario; la ficha pública no implica permiso general de redistribución. Las propuestas iniciales son reversibles mediante RFC y resultados de pruebas.
