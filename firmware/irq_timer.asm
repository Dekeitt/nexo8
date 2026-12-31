; Demonstrate original v0.2 IRQ ABI with no stack traffic in the ISR.
; Fixed vector 000fh: five 3-byte table slots before IRQ.
  JMP start
  JMP start
  JMP start
  JMP start
  JMP start
  JMP timer_irq
start:
  DI
  LDI 2
  STA 0xff07  ; acknowledge stale tick
  STA 0xff06  ; enable timer source only
  LDX 0x3c
  LDI 0xa5
  CMP 0xa5   ; Z=C=1, A=0xa5, X=0x3c
  EI
  WFE
  JNZ fail
  JNC fail
  CMP 0xa5
  JNZ fail
  TXA
  CMP 0x3c
  JNZ fail
  ; Foreground event loop. While masked, inspect software event count.
  ; WFE can wake with IE=0; EI immediately dispatches pending work.
loop:
  DI
  LDA 0x2000
  CMP 4
  JC done
  WFE
  EI
  NOP
  JMP loop
done:
  LDI 0
  STA 0xff06
  LDI 0x5a
  STA 0x2001
  HLT
fail:
  LDI 0xff
  STA 0x2001
  HLT
timer_irq:
  LDI 2
  STA 0xff07
  LDA 0x2000
  ADD 1
  STA 0x2000
  LDX 0x99
  CMP 0xff
  EI          ; no nested entry even when invoked in handler
  IRET
