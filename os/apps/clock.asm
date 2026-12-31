; Clock: time since it started, on the top right corner, over whatever the console
; writes. Made with tools/task.py to run in the background: `bg clock`.
; It uses layer B of Nexo2D, with its map at 7000 and the letters of the console.
sleep = 0x0018
  LDA 0xff04
  STA last
  LDA 0xff05
  STA last1
  LDI 0                ; clear the map: 64 x 32 cells, transparent
  STA 0xfe16
  STA 0xfe1b
  STA 0xfe1d
  STA 0xfe09
  STA 0xfe0a
  STA 0xfe0b
  LDI 0x70
  STA 0xfe17
  LDI 64
  STA 0xfe18
  LDI 32
  STA 0xfe19
  STA 0xfe1c
  LDI 1
  STA 0xfe1e
show:                  ; `cls` turns the layer off, so set it every time
  LDI 0
  STA at
digit:
  LDA at
  TAX
  LDAX text
  STA char
  LDA at
  ADDM at
  TAX
  LDA char
  STAX 0x7046          ; row 0, column 35
  LDI 0xf1             ; dark on light
  STAX 0x7047
  LDA at
  ADD 1
  STA at
  CMP 5
  JNZ digit
  LDI 0x30             ; map B at 7000, map A at 4000
  STA 0xfe02
  LDI 0x22             ; both with the letters at 5000
  STA 0xfe03
  LDI 0x3b             ; display, layers A and B, both of text
  STA 0xfe00
wait:                  ; until 1000 ms after the last second
  LDI 50
  CALL sleep
  LDA 0xff04
  SUBM last
  STA char
  LDA last1
  XOR 255
  STA at
  LDA 0xff05
  ADCM at
  CMP 3
  JNC wait
  JNZ second
  LDA char
  CMP 232
  JNC wait
second:
  LDA last
  ADD 232
  STA last
  LDA last1
  ADC 3
  STA last1
  LDX 4                ; add one to the text, 59:59 is followed by 00:00
carry:
  LDAX text
  ADD 1
  STAX text
  STA char
  LDAX limits
  CMPM char
  JNZ show
  LDI 48
  STAX text
  TXA
  JZ show
  SUB 1
  TAX
  CMP 2
  JNZ carry
  LDX 1
  JMP carry
text:
  .ascii "00:00"
limits:                ; one past the last digit of each place
  .ascii "6:;6:"
last:
  .byte 0
last1:
  .byte 0
at:
  .byte 0
char:
  .byte 0
