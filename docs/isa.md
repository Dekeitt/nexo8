# ISA Nexo8 v0.5 (experimental, compatible con las anteriores)

v0.2 añade a v0.1 dos grupos de instrucciones y no cambia nada más: 02–05, [espera e interrupciones](events-m3.md), y 28–2E, [operar A con memoria](memory-alu.md). v0.3 añade solo [formas cortas](short-forms.md) de 14 instrucciones que ya existían. v0.4 añade TXS y TSX, para [una pila por tarea](tasks.md#dos-instrucciones-nuevas-isa-v04). v0.5 añade cuatro accesos a través de un [puntero](pointers.md).

Estado arquitectónico: A y X (8 bits), PC y SP (16 bits), indicadores Z (cero) y C (acarreo), HALT. Reset: A=X=0, PC=0, SP=4000h, Z=C=0. Los operandos de 16 bits son little-endian. La aritmética de A y X es módulo 256; PC y dirección efectiva módulo 65536.

| Opcode (hex) | Sintaxis | Bytes | Efecto |
|---|---|---:|---|
| 00 | NOP | 1 | sin cambios |
| 01 | HLT | 1 | detiene la CPU hasta reset |
| 02 | WFE | 1 | espera evento enmascarado, sin bus |
| 03 | EI | 1 | habilita IRQ, sin anidamiento |
| 04 | DI | 1 | deshabilita IRQ |
| 05 | IRET | 1 | restaura contexto sombra de IRQ; fallo fuera del handler |
| 06 | TXS | 1 | SP=3F00h+X, sin cambiar indicadores |
| 10 | LDI imm8 | 2 | A=imm8, Z |
| 11 | LDA addr16 | 3 | A=M[addr], Z |
| 12 | STA addr16 | 3 | M[addr]=A |
| 13 | LDX imm8 | 2 | X=imm8, Z |
| 14 | INX | 1 | X=X+1, Z |
| 15 | LDAX addr16 | 3 | A=M[addr+X], Z |
| 16 | STAX addr16 | 3 | M[addr+X]=A |
| 17 | TAX | 1 | X=A, Z |
| 18 | TXA | 1 | A=X, Z |
| 19 | TSX | 1 | X=byte bajo de SP, Z |
| 20 | ADD imm8 | 2 | A=A+imm8, Z,C |
| 21 | SUB imm8 | 2 | A=A-imm8, Z,C (C=sin préstamo) |
| 22 | AND imm8 | 2 | A=A & imm8, Z |
| 23 | OR imm8 | 2 | A=A OR imm8, Z |
| 24 | XOR imm8 | 2 | A=A XOR imm8, Z |
| 25 | CMP imm8 | 2 | Z=(A==imm8), C=(A>=imm8), A intacto |
| 26 | ADC imm8 | 2 | A=A+imm8+C, Z,C |
| 28 | ADDM addr16 | 3 | A=A+M[addr], Z,C |
| 29 | SUBM addr16 | 3 | A=A-M[addr], Z,C (C=sin préstamo) |
| 2A | ANDM addr16 | 3 | A=A & M[addr], Z |
| 2B | ORM addr16 | 3 | A=A OR M[addr], Z |
| 2C | XORM addr16 | 3 | A=A XOR M[addr], Z |
| 2D | CMPM addr16 | 3 | Z=(A==M[addr]), C=(A>=M[addr]), A intacto |
| 2E | ADCM addr16 | 3 | A=A+M[addr]+C, Z,C |
| 30 | JMP addr16 | 3 | PC=addr |
| 31 | JZ addr16 | 3 | salto si Z |
| 32 | JNZ addr16 | 3 | salto si !Z |
| 33 | JC addr16 | 3 | salto si C |
| 34 | JNC addr16 | 3 | salto si !C |
| 35 | CALL addr16 | 3 | apila PC siguiente (alto, bajo), salta |
| 36 | RET | 1 | desapila PC (bajo, alto) |
| 37 | PUSH | 1 | apila A |
| 38 | POP | 1 | recupera A, Z |

### Formas cortas (v0.3)

El mismo opcode más 40h y un solo byte de dirección. Efecto e indicadores no cambian.

| Opcode (hex) | Sintaxis | Bytes | Dirección completa |
|---|---|---:|---|
| 51, 52 | LDA.S, STA.S | 2 | 20h : byte |
| 68–6E | ADDM.S SUBM.S ANDM.S ORM.S XORM.S CMPM.S ADCM.S | 2 | 20h : byte |
| 70–74 | JMP.S JZ.S JNZ.S JC.S JNC.S | 2 | página del operando : byte |

### Punteros (v0.5)

| Opcode (hex) | Sintaxis | Bytes | Efecto |
|---|---|---:|---|
| 59, 5A | LDAP p, STAP p | 2 | como LDA y STA, en la dirección guardada en p y p+1 |
| 5D, 5E | LDAPX p, STAPX p | 2 | como LDAX y STAX, en esa dirección más X |

`p` es una dirección par de la página 20h, con el byte bajo primero; el ensamblador rechaza las demás. Con un operando impar, la CPU lee los dos bytes de esa misma dirección. Detalles y medidas en [punteros](pointers.md).

En los saltos cuenta la página donde está el **byte del operando**: si el opcode ocupa el último byte de una página, el destino está en la siguiente. En ensamblador se escribe la dirección completa. La directiva `.compact` elige la forma corta en todo lo que la sigue siempre que quepa.

Solo se modifican los indicadores indicados. Incremento y copias no modifican C. push decrementa SP antes de almacenar; pop lee y luego incrementa SP. El emulador avanza PC tras cada byte recuperado. Opcode desconocido es error, no NOP silencioso.

La ISA inicial permite rutinas, control de flujo, acceso absoluto e indexado por X. Todavía no incluye desplazamientos, operaciones entre A y X ni comparación de X. Esas limitaciones son deliberadas para validar el modelo y deben resolverse con mediciones de código del SO antes de congelar la ISA. Mediciones: [Atom en v0.1](m1-optimization.md#densidad-con-código-real), [en v0.2](memory-alu.md), y [Atom y NexoOS en v0.3](short-forms.md).
