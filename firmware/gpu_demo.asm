; Nexo2D demo: tile landscape, transparent text and 16x16 sprites, then halts.
; tools/gpu_demo.py appends the data: font, tiles, ship, texts, sprites, palette. The picture stays on screen with the CPU stopped.
  LDI 0
  STA 0xfe00       ; display off while loading
  STA 0xfe10
  LDX 0
colours:           ; 128 palette entries, low byte then high byte
  LDAX palette
  STA 0xfe11
  INX
  LDAX palette
  STA 0xfe12
  INX
  JNZ colours
  LDX 0
patterns:          ; one X loop copies every page of patterns
  LDAX font
  STAX 0x7100     ; character 32
  LDAX font1
  STAX 0x7200
  LDAX font2
  STAX 0x7300
  LDAX tiles
  STAX 0x8000
  LDAX tiles1
  STAX 0x8100
  LDAX ship
  STAX 0x9000
  LDAX sprites
  STAX 0x9f00
  INX
  JNZ patterns
; Sky: one fill for the whole 64x32 map of layer A.
  LDI 0
  STA 0xfe16
  STA 0xfe1b
  LDI 0x50
  STA 0xfe17
  LDI 0x00         ; tile 0, palette 1
  STA 0xfe1c
  LDI 0x01
  STA 0xfe1d
  LDI 64
  STA 0xfe18
  LDI 32
  STA 0xfe19
  LDI 1
  STA 0xfe1e
; The fill is still running: wait before writing inside its target.
sky:
  LDA 0xfe0e
  JNZ sky
; Hills: map rows 18 to 21, prepared in ROM.
  LDX 0
land:
  LDAX hills
  STAX 0x5900
  LDAX hills1
  STAX 0x5a00
  INX
  JNZ land
  LDI 0x00         ; ground: 8 rows of tile 1, palette 2
  STA 0xfe16
  LDI 0x5b
  STA 0xfe17
  LDI 1
  STA 0xfe1c
  LDI 2
  STA 0xfe1d
  LDI 8
  STA 0xfe19
  LDI 1
  STA 0xfe1e
; Text map: character 0 in colour 0 is transparent. Then the texts.
  LDI 0
  STA 0xfe16
  LDI 0x40
  STA 0xfe17
  LDI 0
  STA 0xfe1c
  STA 0xfe1d
  LDI 32
  STA 0xfe19
  LDI 1
  STA 0xfe1e
blank:
  LDA 0xfe0e
  JNZ blank
; Each text is a list of {character, colour} cells ending in 0.
  LDX 0
print0:
  LDAX text0
  JZ end0
  STAX 0x411a
  INX
  JMP print0
end0:
  LDX 0
print1:
  LDAX text1
  JZ end1
  STAX 0x420e
  INX
  JMP print1
end1:
  LDX 0
print2:
  LDAX text2
  JZ end2
  STAX 0x4318
  INX
  JMP print2
end2:
  LDX 0
print3:
  LDAX text3
  JZ end3
  STAX 0x4d8e
  INX
  JMP print3
end3:
  LDI 0x01         ; layer A map 5000, layer B map 4000
  STA 0xfe02
  LDI 0x68         ; layer A tiles 8000, layer B font 7000
  STA 0xfe03
  LDI 0x0a         ; sprites 9000, table 9F00
  STA 0xfe04
  LDI 0x5f
  STA 0xfe05
  LDI 0
  STA 0xfe01
  STA 0xfe06
  STA 0xfe07
  STA 0xfe08
  STA 0xfe09
  STA 0xfe0a
  STA 0xfe0b
  LDI 0x6f         ; display, A, sprites, B; B is text; 16x16 sprites
  STA 0xfe00
  HLT
