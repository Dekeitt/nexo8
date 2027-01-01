; Loops that board_test.asm copies to 3F20: it writes the page and the key into them.
fill:
  TXA
fill_key:
  XOR 0
fill_at:
  STAX 0
  INX
  JNZ fill
  RET
check:               ; returns Z if the page is good
check_at:
  LDAX 0
check_key:
  XOR 0
  STA 0x3f00
  TXA
  CMPM 0x3f00
  JNZ check_end
  INX
  JNZ check
check_end:
  RET
cell:                ; a byte of the text on the screen
  STAX 0x4a00
  INX
  RET
shift:               ; high half of A to A, by subtraction
nibble:
  LDI 0
shift_next:
  CMP 16
  JNC shift_end
  SUB 16
  INX
  JMP shift_next
shift_end:
  TXA
  RET
