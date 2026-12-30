# RTL experimental

ALU combinacional de 8 bits, con salida Z y C preservado para AND/OR/XOR. SUB/CMP usan C=sin préstamo. La ALU no constituye una CPU completa; CMP requiere que el control omita la escritura de A.

```sh
iverilog -g2012 -o alu.vvp rtl/alu.sv rtl/tb_alu.sv
vvp alu.vvp
```

Este banco de pruebas recorre todos los operandos y carry-in para las operaciones implementadas. Pendiente de ejecución en un entorno con Icarus Verilog. Próximo paso: datapath, FSM, memoria síncrona y equivalencia de traza contra la referencia.
