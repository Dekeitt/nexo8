# RTL Nexo8

- `alu.sv`: ALU combinacional de 8 bits con un solo sumador, C preservado para AND/OR/XOR, C=sin préstamo para SUB/CMP.
- `cpu.sv`: núcleo sintetizable de 27 opcodes, un ciclo por transacción de bus, bus valid/ready/error, reset, halt/fault y puertos de retiro.
- `memory.sv`: ROM y RAM de 8 KiB en BRAM síncrona con lectura adelantada, permisos y registros UART (sin transmisor serie).
- `timing_top.sv`: CPU + memoria para estimar temporización y área. No es el SoC de M2.
- `tb_alu.sv`: barrido exhaustivo de operandos y carry-in para 6 operaciones (786.432 vectores).
- `tb_cpu.sv`: memoria y MMIO de simulación, esperas, aserciones de estabilidad, traza verificable.
- `tb_system.sv`: CPU con `memory.sv`; misma traza que `tb_cpu.sv`.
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
tests/formal.sh
python3 benchmarks/rtl.py
```

## Síntesis genérica (Yosys)

```sh
yosys -p 'read_verilog -sv rtl/alu.sv rtl/cpu.sv; synth -top nexo8_cpu; check -assert; stat'
```

Los bancos no sintetizables quedan fuera del diseño. La síntesis genérica no da área FPGA, frecuencia física, consumo ni certifica timing. `benchmarks/rtl.py --timing` añade estimaciones de nextpnr para dos familias. Cifras: [optimización](../docs/m1-optimization.md). El SoC real (UART, reloj, pines, placa) corresponde a M2.
