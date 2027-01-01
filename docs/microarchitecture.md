# Nexo8 — microarquitectura RTL

Describe el núcleo actual. Cifras y decisiones respecto a M1: [optimización](m1-optimization.md).

## Datapath y control

El núcleo SystemVerilog implementa los 58 opcodes de la [ISA v0.5](isa.md). A/X son de 8 bits, PC/SP de 16 bits, Z/C de 1 bit; ALU combinacional de 8 bits con un único sumador, compartido por la aritmética, INX y el byte bajo de la dirección indexada. La ALU opera solo con registros. La dirección de la siguiente transacción se calcula al aceptar la actual y se guarda en un registro. En una forma corta se forma juntando dos bytes, sin sumar, porque el segundo acaba de salir de la memoria.

```mermaid
flowchart LR
  PC[PC 16] --> MUX[Dirección siguiente]
  SP[SP 14] --> MUX
  MUX --> MAR[Registro de dirección]
  MAR --> BUS[Bus 8 datos / 16 dirección]
  BUS --> IR[Opcode y operandos]
  IR --> FSM[Control]
  IR --> ALU[ALU 8]
  A[A 8] --> ALU
  X[X 8] --> ALU
  ALU --> A
  ALU --> X
  ALU --> MUX
  ALU --> FLAGS[Z/C]
  FSM --> MUX
  FSM --> PC
  FSM --> SP
  A --> BUS
```

Estados de control: FETCH, IMM8, IMM16_LO, IMM16_HI, PTR_LO, PTR_HI, MEM_READ, MEM_WRITE, PUSH_A, POP_A, CALL_HI, CALL_LO, RET_LO, RET_HI, SLEEP, IRQ_ENTRY, IRQ_RETURN, STOP. Cada estado salvo los cuatro últimos es una transacción de bus. No hay estado de ejecución: el resultado para A, X, Z y C se calcula en el primer ciclo del FETCH siguiente. Los saltos se resuelven al aceptar su último byte. CALL deposita PC siguiente alto/bajo; RET recupera bajo/alto. CALL/RET comprueban dos bytes disponibles antes de hacer cualquier acceso. No se usan microcódigo, cachés ni ejecución especulativa.

## Espera e interrupciones

Semántica: [eventos](events-m3.md). El evento se muestrea en el flanco que retira cada instrucción. IRQ_ENTRY dura un ciclo sin bus. En él la instrucción interrumpida puede estar aún calculando su resultado, así que se guardan los valores que muestran los puertos A/X/Z/C, no los registros. IRET ocupa dos ciclos, su fetch e IRQ_RETURN. EI, DI y WFE ocupan uno. SLEEP no usa el bus y dura hasta que hay un evento.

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

Reset cancela una solicitud aún no aceptada; slave/árbitro debe compartir reset o cancelar correctamente la petición. Una transacción aceptada anteriormente no se revierte. Sin reset, HALT y fault no generan accesos. ROM/RAM/MMIO y permisos son responsabilidad del bus del SoC.

## Retiro y fallos

retire_valid dura un ciclo tras aceptarse el último byte de cada instrucción, incluido HLT; desde ahí la instrucción ya no puede fallar. En ese ciclo su resultado puede estar aún calculándose, y los puertos A/X/Z/C lo muestran ya; retire_pc es la dirección del opcode y retire_opcode su byte. PC/SP/A/X/Z/C son el estado arquitectónico posterior al retiro. El estado terminal de fallo queda latched con fault_code: 1=bus; 2=opcode ilegal; 3=stack overflow; 4=stack underflow. Las instrucciones con fallo no se retiran. PC avanza tras cada byte leído correctamente. Una falla arbitraria externa a mitad de CALL/RET puede dejar visible el primer acceso aceptado: es un fallo terminal, no excepción transaccional reanudable. El mapa de pila evita accesos no mapeados en funcionamiento normal.

## Latencias de referencia (sin wait states)

Un ciclo por transacción de bus, más uno en IRET: NOP/INX/HLT/WFE/EI/DI=1, LDI/ADD=2, JMP/JZ=3 (tomado o no), LDA/STA/ADDM=4, sus [formas cortas](short-forms.md) uno menos, PUSH/POP=2, CALL=5, RET=3, IRET=2; entrar en una IRQ añade 1. No representan tiempos físicos ni Fmax.

En el [SoC](soc-m2.md) se añade un ciclo a cada lectura que no siga a la anterior en su memoria: el destino de un salto o retorno, un dato no consecutivo, y el primer fetch tras acceder a un dato de la misma memoria que el código. Escrituras y fetch secuencial no esperan.

Para la ROM de arranque de M0: 59 instrucciones, 164 lecturas y 11 escrituras (incluye fetches y UART); 175 ciclos sin espera (234 en M1) y 212 en el SoC, sin contar la UART.

## Verificación

`tests/rtl_equivalence.py`: genera binarios y una traza independiente del modelo Python, ejecuta la misma ROM en el testbench con esperas pseudoaleatorias, compara en orden cada lectura, escritura, error, instrucción retirada, registros/flags/PC/SP y contadores. Cobertura funcional por retiro de 56 de los 58 opcodes (WFE e IRET tienen pruebas propias), no equivalencia formal exhaustiva. Casos: saltos tomados/no tomados, overflow y underflow de pila, llamadas anidadas, aritmética en límite, código en RAM, MMIO, direcciones inválidas, los 198 opcodes no definidos, programas aleatorios con semilla fija. Además, test de reset durante escritura detenida y desde HALT, y banco exhaustivo de ALU (786.432 combinaciones).

`tests/formal.sh` demuestra por inducción los invariantes de pila, dirección, handshake e interrupción, y la equivalencia de la ALU con la de M1. Las mismas trazas se comparan también con la CPU en el bus del SoC.

`tests/events_integration.py` prueba WFE e IRQ: un caso dirigido con CALL en espera, el temporizador real, y 200 programas aleatorios con esperas e interrupciones en cualquier momento cuyo estado se compara con el emulador tras cada retiro.

Siguientes pasos: test de fallos externos adicionales, cobertura de transiciones de FSM y medición en placa.
