; Assemble for the 0x2100 application page, using NexoOS ABI putc.
  LDX 0
loop:
  LDAX message
  JZ done
  CALL 0x0003
  INX
  JMP loop
done:
  RET
message:
  .ascii "HELLO APP\r\n"
  .byte 0
