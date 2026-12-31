; Snake for NexoOS 0.8: load it with `loadw`. Keys: w a s d, q quits, r plays again.
; The best score is kept in the file snake.hi.
;
; The board is the text map itself: a cell holds what is in it, and the program keeps
; only the addresses of the body, in a ring. This CPU has no pointers, so the two
; routines that reach a cell patch their own operands. The food is a sprite over a
; cell that is blank to the eye. Between frames the CPU sleeps.
putc = 0x0003
cls = 0x0015
file_read = 0x001b
file_write = 0x001e
WALL = 1
BODY = 2
FOOD = 3
FACE = 4
ring_low = 0x2600       ; addresses of the body, by order
ring_high = 0x2700
DIGIT = 0x4022          ; units of the score at +4
; Variables, in the free part of the system page, which the file calls overwrite: only
; `chance` must outlive them.
cell = 0x2050
cell1 = 0x2051
ink = 0x2052
what = 0x2053
head = 0x2054           ; address of the head
head1 = 0x2055
first = 0x2056          ; place in the ring of the head and of the tail
last = 0x2057
turn = 0x2058           ; direction asked for: 0 up, 1 down, 2 left, 3 right
moved = 0x2059          ; and the one of the last step
key = 0x205a
speed = 0x205b          ; frames per step
wait = 0x205c
eaten = 0x205d
quit = 0x2060
grow = 0x2061
was = 0x2062
place = 0x2063
shown = 0x2064
.compact

  LDI 0x5a
  STA chance
  STA chance1
start:
  LDA request_at        ; the best score, or 000 if there is none
  TAX
  LDA request_at + 1
  CALL file_read
  JC best_ready
  LDI 48
  STA best
  STA best + 1
  STA best + 2
best_ready:
  CALL cls
  LDX 0
title_loop:
  LDAX title
  JZ title_done
  CALL putc
  INX
  JMP title_loop
title_done:
  LDA best
  STA 0x403a
  LDA best + 1
  STA 0x403c
  LDA best + 2
  STA 0x403e
  LDX 0
glyph_loop:             ; characters 1 to 4
  LDAX glyphs
  STAX 0x5008
  INX
  TXA
  CMP 32
  JNZ glyph_loop
  LDX 0
apple_loop:             ; sprite 1
  LDAX apple
  STAX 0x6020
  INX
  TXA
  CMP 32
  JNZ apple_loop
  LDI 16                ; its colours
  STA 0xfe10
  LDX 0
colour_loop:
  LDAX colours
  STA 0xfe11
  INX
  LDAX colours
  STA 0xfe12
  INX
  TXA
  CMP 10
  JNZ colour_loop
  LDX 0                 ; block fills: hide every sprite, then the four walls
fill_loop:
  LDAX fills
  STA 0xfe1c
  INX
  LDAX fills
  STA 0xfe1d
  INX
  LDAX fills
  STA 0xfe16
  INX
  LDAX fills
  STA 0xfe17
  INX
  LDAX fills
  STA 0xfe18
  INX
  LDAX fills
  STA 0xfe19
  INX
  LDAX fills
  STA 0xfe1b
  INX
  LDI 1
  STA 0xfe1e
  TXA
  CMP 35
  JNZ fill_loop
  LDI 4                 ; sprite patterns at 6000, table at 6100
  STA 0xfe04
  LDI 0x21
  STA 0xfe05
  LDI 0x17              ; display, text layer and sprites
  STA 0xfe00
fill_wait:              ; the walls must be there before anything looks at them
  LDA 0xfe0e
  JNZ fill_wait

  LDI 0
  STA eaten
  STA quit
  STA last
  LDI 3
  STA turn
  STA moved
  STA first
  LDI 8
  STA speed
  LDX 0                 ; four cells to the right, on row 15
body_loop:
  TXA
  STA what
  ADDM what
  ADD 0x94
  STAX ring_low
  STA cell
  STA head
  LDI 0x47
  STAX ring_high
  STA cell1
  STA head1
  LDI 0x1a
  STA ink
  LDI BODY
  CALL set_cell
  INX
  TXA
  CMP 4
  JNZ body_loop
  LDI 0x1e
  STA ink
  LDI FACE
  CALL set_cell
  CALL place_food
  LDI 1                 ; wake on every frame, and on the keyboard as the monitor does
  STA 0xfe0d
  STA 0xfe0f

step:
  LDA speed
  STA wait
frame:
  WFE
  CALL read_key
  LDA quit
  JNZ leave
  LDA 0xfe0d
  AND 1
  JZ frame
  STA 0xfe0d
  LDA chance1           ; the moment of each key is what makes games differ
  ADD 0x35
  STA chance1
  LDA wait
  SUB 1
  STA wait
  JNZ frame

  LDA turn
  STA moved
  TAX
  LDAX delta_low
  ADDM head
  STA head
  STA cell
  LDAX delta_high
  ADCM head1
  STA head1
  STA cell1
  CALL get_cell
  LDX 0
  CMP FOOD
  JZ ahead
  CMP 32
  JNZ crash
  LDA last              ; the tail moves on
  TAX
  LDAX ring_low
  STA cell
  LDAX ring_high
  STA cell1
  INX
  TXA
  STA last
  LDI 32
  CALL set_cell
  LDX 1
ahead:
  TXA
  STA grow              ; 0 = it has eaten
  LDA first             ; the old head becomes body
  TAX
  LDAX ring_low
  STA cell
  LDAX ring_high
  STA cell1
  LDI 0x1a
  STA ink
  LDI BODY
  CALL set_cell
  INX
  TXA
  STA first
  LDA head
  STAX ring_low
  STA cell
  LDA head1
  STAX ring_high
  STA cell1
  LDI 0x1e
  STA ink
  LDI FACE
  CALL set_cell
  LDA grow
  JNZ step

  LDA eaten
  ADD 1
  STA eaten
  CMP 250               ; the ring is about to be full
  JZ crash
  AND 7
  JNZ score
  LDA speed
  CMP 4
  JNC score
  SUB 1
  STA speed
score:                  ; the digits on the screen are the only copy of the score
  LDX 4
carry_loop:
  LDAX DIGIT
  ADD 1
  CMP 58
  JNZ no_carry
  LDI 48
  STAX DIGIT
  TXA
  SUB 2
  TAX
  JMP carry_loop
no_carry:
  STAX DIGIT
  CALL place_food
  JMP step

crash:
  LDA first             ; the head turns red
  TAX
  LDAX ring_low
  STA cell
  LDAX ring_high
  STA cell1
  LDI 0x1c
  STA ink
  LDI FACE
  CALL set_cell
  LDX 0
over_loop:
  LDAX over
  STAX 0x4712
  INX
  TXA
  CMP 44
  JNZ over_loop
  CALL keep_best
  LDI 0                 ; now only a key wakes the CPU
  STA 0xfe0f
over_wait:
  WFE
  LDA 0xff01
  AND 2
  JZ over_wait
  LDA 0xff02
  CMP 114
  JZ start
  CMP 113
  JNZ over_wait
leave:
  CALL keep_best
  CALL cls
  RET

; Write the score if it is the best one.
keep_best:
  LDX 0
best_compare:
  LDAX best
  STA was
  CALL score_digit
  CMPM was
  JNC best_kept
  JNZ best_new
  INX
  TXA
  CMP 3
  JNZ best_compare
best_kept:
  RET
best_new:
  LDX 0
best_copy:
  CALL score_digit
  STAX best
  INX
  TXA
  CMP 3
  JNZ best_copy
  LDA request_at
  TAX
  LDA request_at + 1
  JMP file_write        ; if there is no room, it is not kept
; Digit X of the score, which are two bytes apart on the screen. Preserves X.
score_digit:
  TXA
  STA place
  ADDM place
  TAX
  LDAX DIGIT
  STA shown
  LDA place
  TAX
  LDA shown
  RET

; A key, if there is one, sets `turn` or `quit`. It cannot turn back on itself.
read_key:
  LDA 0xff01
  AND 2
  JZ key_done
  LDA 0xff02
  STA key
  LDX 0
key_loop:
  LDAX keys
  CMPM key
  JZ key_found
  INX
  TXA
  CMP 5
  JNZ key_loop
key_done:
  RET
key_found:
  TXA
  CMP 4
  JZ key_quit
  XORM moved
  CMP 1
  JZ key_done
  TXA
  STA turn
  LDA chance1
  ADD 0x35
  STA chance1
  RET
key_quit:
  LDI 1
  STA quit
  RET

; Food in a random blank cell of the board. The two sequences have periods 255 and
; 256, so between them they reach every cell.
place_food:
  LDA chance
  ADDM chance
  JNC chance_ok
  XOR 0x1d
chance_ok:
  STA chance
  AND 0xfe
  STA cell
  AND 127
  CMP 78                ; beyond column 38
  JC place_food_next
  LDA chance1
  AND 15
  JZ place_food_next    ; rows 0 and 1
  CMP 15                ; rows 30 and 31
  JZ place_food_next
  ADD 0x40
  STA cell1
  CALL get_cell
  CMP 32
  JZ food_here
place_food_next:
  LDA chance1
  ADD 0x35
  STA chance1
  JMP place_food
food_here:
  LDI 0x11
  STA ink
  LDI FOOD
  CALL set_cell
  LDA cell              ; x = 8 * column, of 9 bits. The address holds 2 * column
  AND 127
  STA what
  ADDM what
  STA what
  LDX 1
  ADDM what
  JNC food_left
  LDX 0x81
food_left:
  STA 0x6101
  TXA
  STA 0x6103            ; colours 1, and bit 8 of x
  LDI 1
  STA 0x6102
  LDA cell1             ; y = 8 * row: 16 for each 256 bytes, 8 more if bit 7
  AND 15
  STA what
  ADDM what
  STA what
  ADDM what
  STA what
  ADDM what
  STA what
  ADDM what
  STA what
  LDA cell
  AND 128
  JZ food_even
  LDI 8
food_even:
  ADDM what
  STA 0x6100
  RET

; The cell at `cell`: A is the character, `ink` its colours. Both preserve X.
set_cell:
  STA what
  LDA cell
  STA set_char + 1
  OR 1
  STA set_ink + 1
  LDA cell1
  STA set_char + 2
  STA set_ink + 2
  LDA what
set_char:
  STA 0x4000
  LDA ink
set_ink:
  STA 0x4001
  RET
get_cell:
  LDA cell
  STA get_char + 1
  LDA cell1
  STA get_char + 2
get_char:
  LDA 0x4000
  RET

request_at:
  .word request
request:
  .ascii "snake.hi"
  .byte 0,0,0,0,0
  .ascii "T"
  .word best, 5
best:
  .ascii "000\r\n"
chance:
  .byte 0
chance1:
  .byte 0
keys:
  .ascii "wsadq"
delta_low:
  .byte 0x80,0x80,0xfe,0x02
delta_high:
  .byte 0xff,0x00,0xff,0x00
title:
  .ascii "SERPIENTE PUNTOS 000  RECORD 000 wasd q"
  .byte 0
over:                   ; " FIN  r:OTRA  q:SALIR "
  .byte 32,79,70,79,73,79,78,79,32,79,32,79,114,79,58,79,79,79,84,79,82,79
  .byte 65,79,32,79,32,79,113,79,58,79,83,79,65,79,76,79,73,79,82,79,32,79
glyphs:                 ; wall, body, food (nothing) and head
  .byte 0xee,0xee,0xee,0x00,0xbb,0xbb,0xbb,0x00
  .byte 0x3c,0x7e,0xff,0xff,0xff,0xff,0x7e,0x3c
  .byte 0,0,0,0,0,0,0,0
  .byte 0x7e,0xff,0xdb,0xff,0xff,0xe7,0x7e,0x3c
apple:
  .byte 0x00,0x03,0x40,0x00, 0x00,0x03,0x00,0x00, 0x01,0x13,0x11,0x00, 0x11,0x21,0x11,0x10
  .byte 0x12,0x11,0x11,0x10, 0x11,0x11,0x11,0x10, 0x01,0x11,0x11,0x00, 0x00,0x10,0x10,0x00
colours:                ; from 16: none, red, pink, brown, green
  .byte 0,0, 0x22,14, 0xaa,15, 0x40,8, 0xc3,4
fills:                  ; word, destination, columns, rows, words skipped between rows
  .byte 0xf0,0xf0,0x00,0x61,128,1,0
  .byte WALL,0x19,0x80,0x40,40,1,0
  .byte WALL,0x19,0x80,0x4e,40,1,0
  .byte WALL,0x19,0x80,0x40,1,29,63
  .byte WALL,0x19,0xce,0x40,1,29,63
