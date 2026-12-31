# Nexo8 M1 — microarquitectura RTL

## Datapath y control

El núcleo SystemVerilog implementa los 27 opcodes de la ISA v0.1 sin cambios de codificación. A/X son de 8 bits, PC/SP de 16 bits, Z/C de 1 bit; ALU combinacional de 8 bits compartida para las operaciones aritméticas y lógicas. Se conserva cálculo independiente para direccionamiento, una ruta de operandos de 16 bits y un registro temporal para retorno de pila.

```mermaid
flowchart LR
  PC[PC 16] --> MUX[Selector dirección]
  SP[SP 16] --> MUX
  OP[Operando 16] --> EA[Dirección efectiva]
  X[X 8] --> EA
  EA --> MUX
  MUX --> BUS[Bus 8 datos / 16 dirección]
  BUS --> IR[Opcode y operandos]
  IR --> FSM[Control multiciclo]
  IR --> ALU[ALU 8]
  A[A 8] --> ALU
  ALU --> A
  ALU --> FLAGS[Z/C]
  FSM --> MUX
  FSM --> PC
  FSM --> SP
  BUS --> A
  A --> BUS
```

Estados de control: FETCH, IMM8, IMM16_LO, IMM16_HI, EXEC, MEM_READ, MEM_WRITE, PUSH_A, POP_A, CALL_HI, CALL_LO, RET_LO, RET_HI, STOP. Los saltos condicionales se resuelven en EXEC. CALL deposita PC siguiente alto/bajo; RET recupera bajo/alto. CALL/RET comprueban dos bytes disponibles antes de hacer cualquier acceso. No se usan microcódigo, cachés ni ejecución especulativa.

## Contrato de bus

| Señal | Dirección respecto al núcleo | Función |
|---|---|---|
| clk | entrada | reloj |
| rst | entrada | reset activo alto síncrono; también bloquea bus_valid |
| bus_valid | salida | petición activa |
| bus_write | salida | 1=escritura, 0=lectura |
| bus_addr[15:0] | salida | dirección de byte |
| bus_wdata[7:0] | salida | datos de escritura |
| bus_ready | entrada | aceptación en este flanco |
| bus_rdata[7:0] | entrada | byte leído cuando valid/ready y no error |
| bus_error | entrada | error terminal, solo relevante con valid/ready |

Una transferencia acontece exclusivamente en flanco de subida con valid y ready altos y sin error. Si error y ambos altos, la transacción falla sin efecto de lectura/escritura y se emite fault. El master conserva petición y payload estables mientras no se acepte; puede emitir otra petición en el ciclo inmediatamente siguiente a una aceptación. El slave con BRAM síncrona puede capturar la petición y devolver ready después de disponer de datos: no debe repetir una escritura en un ciclo de espera. No existe timeout integrado; el árbitro/slave y, eventualmente, watchdog de SoC deben garantizar progreso.

Reset cancela una solicitud aún no aceptada; slave/árbitro debe compartir reset o cancelar correctamente la petición. Una transacción aceptada anteriormente no se revierte. Sin reset, HALT y fault no generan accesos. ROM/RAM/MMIO reales y permisos son responsabilidad del bus slave en M2; el testbench los modela.

## Retiro y fallos

retire_valid dura un ciclo tras completarse cada instrucción, incluido HLT; retire_pc es la dirección del opcode y retire_opcode su byte. PC/SP/A/X/Z/C son el estado arquitectónico posterior al retiro. El estado terminal de fallo queda latched con fault_code: 1=bus; 2=opcode ilegal; 3=stack overflow; 4=stack underflow. Las instrucciones con fallo no se retiran. PC avanza tras cada byte leído correctamente. Una falla arbitraria externa a mitad de CALL/RET puede dejar visible el primer acceso aceptado: es un fallo terminal, no excepción transaccional reanudable. El mapa de pila evita accesos no mapeados en funcionamiento normal.

## Latencias de referencia (sin wait states)

Un ciclo por byte de fetch, un ciclo de EXEC en cada instrucción, y un ciclo por cada acceso adicional. Ejemplo: NOP/HLT=2, LDI/ADD=3, JMP/JZ=4, LDA/STA=5, PUSH/POP=3, CALL=6, RET=4. BRAM síncrona y arbitraje añaden espera, por lo que estos no representan tiempos físicos ni Fmax. Prefetch/pipeline son variantes posteriores.

Para la ROM de arranque de M0: 59 instrucciones, 164 lecturas y 11 escrituras (incluye fetches y UART); 234 ciclos esperados sin espera (sumar un EXEC por instrucción), confirmados en [la simulación M1](m1-validation.md).

## Verificación

`tests/rtl_equivalence.py`: genera binarios y una traza independiente del modelo Python, ejecuta la misma ROM en el testbench con esperas pseudoaleatorias, compara en orden cada lectura, escritura, error, instrucción retirada, registros/flags/PC/SP y contadores. Cobertura funcional 27/27 opcodes por retiro, no equivalencia formal exhaustiva. Casos: saltos tomados/no tomados, overflow y underflow de pila, llamadas anidadas, aritmética en límite, código en RAM, MMIO, direcciones inválidas, programas aleatorios con semilla fija. Además, test de reset durante escritura detenida y desde HALT, y banco exhaustivo de ALU (786.432 combinaciones).

Siguientes pasos: proofs de handshake y pila, test de fallos externos adicionales, cobertura de transiciones de FSM y síntesis mapeada sobre FPGA cuando se elija la plataforma.

## Extensión M3.2

La descripción anterior de M1 conserva la referencia histórica de 27 opcodes y ciclos. La [extensión de eventos v0.2](events-m3.md) añade SLEEP e IRQ_ENTRY, una entrada de evento síncrona y registros sombra; no incorpora ciclos extra al camino normal legacy.
