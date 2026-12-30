; AtomOS H01 (github.com/Dekeitt/AtomOS, src/atom.asm) rewritten for Nexo8 v0.1.
; It exists to measure the ISA with real operating-system code, not as NexoOS:
; there is no UART RX yet, so keys come from a script in ROM, and the two note
; records live in RAM instead of NVRAM. Commands, record format, commit order and
; output are H01's: ? help, e edit, r read, s save, x run.

TX = 0xff00
RECORDS = 0x2100        ; two 64-byte records: a5, generation, length, xor, data
; v0.1 has no ALU operation between A and memory. Each variable used as a right
; operand is the immediate byte of a two-instruction routine kept in RAM.
STUBS = 0x2000
ADD_PTR = 0x2000
PTR = 0x2001            ; 00 or 40, the record in use
XOR_SUM = 0x2003
SUM = 0x2004
CMP_COUNT = 0x2006
COUNT = 0x2007
CMP_LEN = 0x2009
LEN = 0x200a
SUB_GEN = 0x200c
GEN = 0x200d
ACTIVE = 0x2010
ACC = 0x2011
NEXT_KEY = 0x2012
TEMP = 0x2013
INDEX = 0x2014
NOTE = 0x2020

    LDX 0
copy_stubs:
    LDAX stub_image
    STAX STUBS
    INX
    TXA
    CMP 15
    JNZ copy_stubs
    LDI 0xff
    STA ACTIVE
    CALL valid
    JNC second
    CALL restore
second:
    LDI 0x40
    STA PTR
    CALL valid
    JNC prompt
    LDA ACTIVE
    CMP 0x80
    JC use_second
    LDX 0x41
    LDAX RECORDS
    CALL SUB_GEN
    JZ prompt
    CMP 0x80
    JC prompt
use_second:
    CALL restore

prompt:
    CALL newline
    LDI 0x3e
    STA TX
    CALL getc
    CMP 0x65
    JZ edit
    CMP 0x72
    JZ read
    CMP 0x73
    JZ save_cmd
    CMP 0x78
    JZ execute_cmd
    CMP 0x3f
    JZ help_cmd
    CMP 0
    JNZ prompt
    HLT                 ; end of the script
help_cmd:
    LDX 0
help_loop:
    LDAX help
    JZ prompt
    STA TX
    INX
    JMP help_loop

edit:
    CALL newline
    LDI 0
    STA LEN
edit_next:
    CALL getc
    CMP 0x0d
    JZ prompt
    CMP 0x08
    JZ erase
    CMP 0x7f
    JZ erase
    JC edit_next
    CMP 0x20
    JNC edit_next
    STA TEMP
    LDA LEN
    CMP 60
    JC edit_next
    TAX
    ADD 1
    STA LEN
    LDA TEMP
    STAX NOTE
    STA TX
    JMP edit_next
erase:
    LDA LEN
    JZ edit_next
    SUB 1
    STA LEN
    LDI 0x08
    STA TX
    LDI 0x20
    STA TX
    LDI 0x08
    STA TX
    JMP edit_next

read:
    CALL newline
    LDX 0
read_next:
    TXA
    CALL CMP_LEN
    JZ prompt
    LDAX NOTE
    STA TX
    INX
    JMP read_next
save_cmd:
    CALL save
    LDI 0x2b
    STA TX
    JMP prompt
execute_cmd:
    CALL newline
    CALL execute
    JMP prompt

; C=1 if the record at PTR has its mark, a legal length and a matching XOR.
valid:
    LDA PTR
    TAX
    LDAX RECORDS
    CMP 0xa5
    JNZ invalid
    INX
    LDAX RECORDS
    STA SUM
    INX
    LDAX RECORDS
    CMP 61
    JC invalid
    STA TEMP
    CALL XOR_SUM
    STA SUM
    LDA TEMP
    ADD 4
    CALL ADD_PTR
    STA COUNT
    INX
    INX
valid_next:
    TXA
    CALL CMP_COUNT
    JZ valid_sum
    LDAX RECORDS
    CALL XOR_SUM
    STA SUM
    INX
    JMP valid_next
valid_sum:
    LDA PTR
    ADD 3
    TAX
    LDAX RECORDS
    CALL XOR_SUM
    JNZ invalid
    CMP 0
    RET
invalid:
    LDI 0
    CMP 1
    RET

restore:
    LDA PTR
    STA ACTIVE
    TAX
    INX
    LDAX RECORDS
    STA GEN
    INX
    LDAX RECORDS
    STA LEN
    LDX 0
restore_next:
    TXA
    CALL CMP_LEN
    JZ restored
    STA INDEX
    ADD 4
    CALL ADD_PTR
    TAX
    LDAX RECORDS
    STA TEMP
    LDA INDEX
    TAX
    LDA TEMP
    STAX NOTE
    INX
    JMP restore_next
restored:
    RET

; Invalidate the other record, write it, publish its mark last.
save:
    LDA ACTIVE
    XOR 0x40
    AND 0x40
    STA PTR
    TAX
    LDI 0
    STAX RECORDS
    LDA GEN
    ADD 1
    STA GEN
    STA SUM
    INX
    STAX RECORDS
    INX
    LDA LEN
    STAX RECORDS
    CALL XOR_SUM
    STA SUM
    LDX 0
save_next:
    TXA
    CALL CMP_LEN
    JZ save_sum
    STA INDEX
    LDAX NOTE
    STA TEMP
    CALL XOR_SUM
    STA SUM
    LDA INDEX
    ADD 4
    CALL ADD_PTR
    TAX
    LDA TEMP
    STAX RECORDS
    LDA INDEX
    TAX
    INX
    JMP save_next
save_sum:
    LDA PTR
    ADD 3
    TAX
    LDA SUM
    STAX RECORDS
    LDA PTR
    STA ACTIVE
    TAX
    LDI 0xa5
    STAX RECORDS
    RET

; 0-9 set the accumulator, + - step it, . prints hex, ! prints a character.
execute:
    LDI 0
    STA ACC
    LDX 0
exec_next:
    TXA
    CALL CMP_LEN
    JZ exec_done
    LDAX NOTE
    CMP 0x2b
    JZ exec_inc
    CMP 0x2d
    JZ exec_dec
    CMP 0x2e
    JZ exec_hex
    CMP 0x21
    JZ exec_char
    SUB 0x30
    CMP 10
    JC exec_step
    STA ACC
exec_step:
    INX
    JMP exec_next
exec_inc:
    LDA ACC
    ADD 1
    STA ACC
    JMP exec_step
exec_dec:
    LDA ACC
    SUB 1
    STA ACC
    JMP exec_step
exec_char:
    LDA ACC
    STA TX
    JMP exec_step
exec_hex:
    TXA
    STA INDEX
    LDX 0
    LDA ACC
shift:                  ; no right shift in v0.1: count sixteens
    CMP 16
    JNC shifted
    SUB 16
    INX
    JMP shift
shifted:
    STA TEMP
    TXA
    CALL nibble
    LDA TEMP
    CALL nibble
    LDA INDEX
    TAX
    JMP exec_step
exec_done:
    RET
nibble:
    CMP 10
    JNC digit
    ADD 7
digit:
    ADD 0x30
    STA TX
    RET

getc:
    LDA NEXT_KEY
    TAX
    ADD 1
    STA NEXT_KEY
    LDAX script
    RET
newline:
    LDI 0x0d
    STA TX
    LDI 0x0a
    STA TX
    RET

code_end:
stub_image:
    .byte 0x20,0,0x36,0x24,0,0x36,0x25,0,0x36,0x25,0,0x36,0x21,0,0x36
help:
    .ascii "e r s x ?"
    .byte 0
script:
    .ascii "?e9+.0-.8\x087.+.\rsxre48+!A0-.\rrsx"
    .byte 0
