# RTL Nexo8

- `alu.sv`: ALU combinacional de 8 bits con un solo sumador, C preservado para AND/OR/XOR, C=sin préstamo para SUB/CMP.
- `cpu.sv`: núcleo sintetizable de 38 opcodes, un ciclo por transacción de bus, IRQ precisa y WFE, bus valid/ready/error, reset, halt/fault y puertos de retiro.
- `soc/`: ROM, RAM, UART TX, bus con lectura adelantada y sus bancos.
- `gpu/`: [Nexo2D](../docs/gpu-m4.md), motor de texto, teselas y sprites con DMA. Aún sin conectar al SoC.
- `tb_alu.sv`: barrido exhaustivo de operandos y carry-in para 6 operaciones (786.432 vectores).
- `tb_cpu.sv`: memoria y MMIO de simulación, esperas, aserciones de estabilidad, traza verificable.
- `tb_system.sv`: CPU en el bus del SoC; misma traza que `tb_cpu.sv`.
- `tb_cpu_events.sv`, `tb_cpu_irq.sv`: WFE e IRQ, caso dirigido y programas aleatorios comparados con el emulador.
- `tb_reset.sv`: reset cancela escritura no aceptada y reinicia desde HALT.

Contrato del bus, estados y semántica: [microarquitectura](../docs/microarchitecture.md).

## Verificación (Icarus Verilog + Python 3.10+)

```sh
python3 -m unittest discover -s tests -v
python3 tests/rtl_equivalence.py --reference-only
python3 tests/rtl_equivalence.py
iverilog -g2012 -s tb_alu -o alu.vvp rtl/alu.sv rtl/tb_alu.sv
vvp alu.vvp
iverilog -g2012 -s tb_reset -o reset.vvp rtl/alu.sv rtl/cpu.sv rtl/tb_reset.sv
vvp reset.vvp
python3 tests/soc_integration.py
python3 tests/os_integration.py
python3 tests/events_integration.py
python3 tests/gpu_integration.py
tests/formal.sh
python3 benchmarks/rtl.py
```

## Síntesis genérica (Yosys)

```sh
yosys -p 'read_verilog -sv rtl/alu.sv rtl/cpu.sv; synth -top nexo8_cpu; check -assert; stat'
```

Los bancos no sintetizables quedan fuera del diseño. La síntesis genérica no da área FPGA, frecuencia física, consumo ni certifica timing. `benchmarks/rtl.py --timing` añade estimaciones de nextpnr. Cifras: [optimización](../docs/m1-optimization.md). El SoC M2 implementa memoria, ROM, UART y reset en `rtl/soc/`; consulta [contrato SoC](../docs/soc-m2.md), [validación](../docs/m2-validation.md) y [FPGA](../hardware/icebreaker/README.md).
