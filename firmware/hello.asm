; ROM de arranque de demostración, no sistema operativo
  LDX 0
loop:
  LDAX message
  JZ done
  STA 0xff00
  INX
  JMP loop
done:
  HLT
message:
  .ascii "NEXO8 BOOT\n"
  .byte 0
