; Fills the screen with everything Nexo2D can draw, to exercise the gates of the chip.
; Run from NexoOS. Every byte that it shows is written first: a memory starts unknown.
wait = 0xfe0e
.compact
  LDI 0                 ; 5400-BFFF, after the font, in rows of 256 words
  LDX 0
fill:
  LDAX fill_all
  STAX 0xfe14
  INX
  TXA
  CMP 11
  JNZ fill
  LDX 0
noise:                  ; tiles, sprites and colours that are all different
  TXA
  XOR 0x5a
  STAX 0x9000
  ADD 0x35
  STAX 0x9100
  STA 0xfe11
  XOR 0x0f
  STA 0xfe12
  ADD 0x47
  STAX 0x5000
  STAX 0x6100
  INX
  JNZ noise
  LDX 0
paint:                  ; the program itself over the map of layer B, colour 0 left out
  LDAX copy_keyed
  STAX 0xfe14
  INX
  TXA
  CMP 11
  JNZ paint
  LDX 0
again:                  ; and once more from video memory, a byte written meanwhile
  LDAX copy_back
  STAX 0xfe14
  INX
  TXA
  CMP 11
  JNZ again
  LDI 0x12
  STA 0x6484
  STA 0x6485
  STA 0x6488
  LDX 0
look:
  LDAX registers
  STAX 0xfe01
  INX
  TXA
  CMP 11
  JNZ look
  LDI 0x5f              ; big sprites, layer A as text, layer B as tiles
  STA 0xfe00
finish:
  LDA wait
  JNZ finish
  HLT
; source, target, width, height, two skips, colours, order
fill_all: .word 0, 0x5400
  .byte 0, 54, 0, 0, 0x21, 0x43, 1
copy_keyed: .word 0x2100, 0x6000
  .byte 40, 6, 0, 24, 0, 0, 2
copy_back: .word 0x6102, 0x6482
  .byte 60, 4, 3, 5, 0, 0, 2
; FE01 to FE0B
registers: .byte 0x21, 0x20, 0x82, 0x08, 0x10, 0, 0, 0, 5, 0, 3
