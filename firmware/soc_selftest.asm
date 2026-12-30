; Built-in diagnostic: SRAM clear and byte lane isolation, MMIO status, stack.
  LDA 0x2000
  JNZ fail
  LDA 0x3fff
  JNZ fail
  LDI 0xaa
  STA 0x2000
  LDI 0x55
  STA 0x2001
  LDA 0x2000
  CMP 0xaa
  JNZ fail
  LDA 0x2001
  CMP 0x55
  JNZ fail
  LDI 1
  STA 0x3ffe
  LDI 0xfe
  STA 0x3fff
  LDA 0x3ffe
  CMP 1
  JNZ fail
  LDA 0x3fff
  CMP 0xfe
  JNZ fail
  LDI 0x42
  PUSH
  LDI 0
  POP
  CMP 0x42
  JNZ fail
  LDA 0xff01
  CMP 1
  JNZ fail
  LDI 79
  STA 0xff00
  LDA 0xff01
  JNZ fail ; real TX remains busy
wait:
  LDA 0xff01
  JZ wait
  LDI 75
  STA 0xff00
  LDI 10
  STA 0xff00
  HLT
fail:
  LDI 70
  STA 0xff00
  LDI 10
  STA 0xff00
  HLT
