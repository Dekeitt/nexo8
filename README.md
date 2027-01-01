# Nexo8

**Un computador de 8 bits, diseñado desde las puertas lógicas hasta el sistema operativo.**

Nexo8 es un laboratorio de codesarrollo de arquitectura, hardware y software. Nos inspira el enfoque de integración vertical de los SoC modernos y la construcción por capas; la ISA, el sistema y los diseños serán originales.

## Objetivo

Construir una máquina pequeña, rápida para sus propias cargas de trabajo, predecible y eficiente en energía, área y memoria. No competir por potencia bruta con un procesador moderno: optimizar el coste total de ejecutar un sistema útil.

- ISA e implementación de CPU de 8 bits propias; direccionamiento de 16 bits.
- Memoria unificada, controladores propios y mapa de E/S definido desde el principio.
- GPU 2D especializada en texto, teselas y copias, sin cargar estas tareas en la CPU.
- Sistema operativo mínimo (nombre provisional: NexoOS). Evaluar AtomOS u otras alternativas solo tras comprobar la ISA, licencia, memoria y portabilidad.
- Simulador como referencia, HDL verificable, prototipo FPGA y, más adelante, PCB y ASIC si las mediciones lo justifican.

## Estado

**ISA v0.5 experimental / M4** · CPU sin ciclos muertos, SoC RTL con ROM, RAM, UART TX/RX y temporizador y [lectura adelantada](docs/m1-optimization.md), más [NexoOS 0.8](os/README.md): monitor ROM interactivo, [multitarea](docs/tasks.md), [archivos con nombre](docs/nexofs.md), aplicaciones nativas de hasta 7,5 KiB que arrancan desde la FRAM y [un juego](os/README.md#serpiente). La ISA v0.2 añade [operar A con memoria](docs/memory-alu.md) e [IRQ y WFE](docs/events-m3.md); la v0.3, [direcciones y saltos cortos](docs/short-forms.md); la v0.4, acceso al puntero de pila; la v0.5, [punteros](docs/pointers.md). [Resultados M1](docs/m1-validation.md) · [M2](docs/m2-validation.md) · [M3](docs/m3-validation.md) · [M3.2](docs/m32-validation.md). [M3.3](docs/m33-storage.md) añade controlador SPI FRAM y almacén persistente. [M4](docs/gpu-m4.md) añade Nexo2D: texto, teselas, sprites, DMA y salida DVI. [M5](hardware/pcb/README.md): esquemático en borrador de la placa propia. [M6](docs/m6-asic.md): estudio previo del chip. Pruebas físicas pendientes.

## Prueba rápida

Python 3.10+; la referencia no requiere paquetes externos.

```sh
python3 -m unittest discover -s tests -v
python3 tools/assemble.py firmware/hello.asm -o hello.bin
python3 -m emulator.nexo8 hello.bin
python3 benchmarks/run.py
```

La demo imprime `NEXO8 BOOT` por la UART virtual y se detiene. Los contadores son de instrucciones retiradas y transacciones de bus, no ciclos reales ni vatios.

Para entrar en la consola NexoOS:

```sh
mkdir -p build
python3 tools/assemble.py os/nexoos.asm -o build/nexoos.bin
python3 -m emulator.nexo8_os build/nexoos.bin
```

Escribir `help`, `info`, `mem`, `time`, `save notas hola`, `cat notas`, `ls`, `ps` o `halt`. Añadir `--disk build/disk.bin` para persistencia entre sesiones del emulador. Ver [protocolos y ABI](os/README.md).

### Validación y compilación FPGA

Con Icarus Verilog, Yosys, nextpnr-ice40 y IceStorm instalados:

```sh
make test-soc
make test-os
make fpga-os
```

Consulta [instrucciones de la placa](hardware/icebreaker/README.md) y el contrato [SoC M2](docs/soc-m2.md).

## Diseño

```mermaid
flowchart TD
    CPU[CPU Nexo8: ALU 8 bits, PC/SP 16 bits] --> BUS[Interconexión de 8 bits]
    BUS --> ROM[ROM de arranque]
    BUS --> RAM[SRAM compartida]
    BUS --> IO[UART, temporizador, SPI FRAM]
    BUS --> DMA[Nexo2D: DMA y motor gráfico 2D]
    DMA --> VIDEO[Salida DVI]
    ROM --> OS[Firmware / NexoOS]
```

| Área | Documentación |
|---|---|
| CPU y conjunto de instrucciones | [ISA v0.5](docs/isa.md) |
| SoC, memoria, GPU y PCB | [Arquitectura](docs/architecture.md) |
| Sistema operativo y ABI | [NexoOS](os/README.md) · [Investigación M3](docs/m3-os-research.md) · [IRQ/WFE](docs/events-m3.md) · [validación M3.2](docs/m32-validation.md) |
| Métricas y metodología | [Rendimiento](docs/benchmarks.md) |
| Fases y criterios de aceptación | [Hoja de ruta](docs/roadmap.md) |
| Núcleo RTL y bus | [Microarquitectura M1](docs/microarchitecture.md) y [pruebas](rtl/README.md) |
| Investigación bibliográfica | [Libros y decisiones de diseño](docs/phase1-research.md) |
| Optimización del núcleo, memoria y densidad de la ISA | [Resultados de la issue #8](docs/m1-optimization.md) |
| Resultados de M1 | [Validación y ciclos medidos](docs/m1-validation.md) |
| SoC FPGA M2 | [Memoria, bus, UART y reset](docs/soc-m2.md) · [iCEBreaker](hardware/icebreaker/README.md) · [primera prueba en la placa](docs/board-test.md) · [validación](docs/m2-validation.md) |
| Cómo colaborar | [CONTRIBUTING](CONTRIBUTING.md) |

## Licencia y decisiones

Repositorio privado. Las licencias de software y hardware quedan pendientes de aprobación del propietario; no se concede permiso general de redistribución. Las propuestas iniciales son reversibles mediante RFC y resultados de pruebas.
