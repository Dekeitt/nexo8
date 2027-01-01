; Test program for the first run on a real board. tools/board_test.py adds the data and
; drives it from a computer; it also works by hand on a terminal at 115200 baud.
; Each command is one letter, and each answer ends in "> ". Memory is tested from 3F00,
; where the variables and a few loops that change themselves are.
got    = 0x3f00      ; what a bad byte read, without its key
page   = 0x3f01
first  = 0x3f02
last   = 0x3f03
invert = 0x3f04
count  = 0x3f05
low    = 0x3f06      ; address of a bad byte
high   = 0x3f07
cursor = 0x3f08
char   = 0x3f09
keep   = 0x3f10      ; 16 bytes of the FRAM, while it is tested
loops  = 0x3f20      ; the code of board_test_ram.asm
  LDX 0
copy:
  LDAX ram_code
  STAX 0x3f20
  INX
  TXA
  CMP 0x60
  JNZ copy
  LDI 1              ; the serial port wakes the CPU
  STA 0xff06
  CALL card
  LDX hello
  CALL print
prompt:
  LDX ready
  CALL print
  CALL getc
  CMP 109            ; m: main memory
  JZ main_memory
  CMP 118            ; v: video memory
  JZ video_memory
  CMP 102            ; f: FRAM
  JZ fram
  CMP 116            ; t: clock
  JZ time
  CMP 101            ; e: serial port
  JZ echo
  CMP 98             ; b: work until a key comes, to measure
  JZ busy
  CMP 111            ; o: video off until a key comes
  JZ dark
  CMP 103            ; g: stop, green light
  JZ stop
  CMP 120            ; x: a fault on purpose, red light
  JZ trap
  LDX help
  CALL print
  JMP prompt
stop:
  HLT
trap:
  LDA 0xc000

main_memory:
  LDI 0x20
  STA first
  LDI ram_end
  STA last
  CALL sweep
  JMP verdict
video_memory:
  LDI 0
  STA 0xfe00         ; the screen goes dark and is drawn again
  LDI 0x40
  STA first
  LDI video_end
  STA last
  CALL sweep
  JNZ video_bad
  CALL card
  LDI 0
  JMP verdict
video_bad:
  CALL card
  LDI 1
verdict:             ; Z: good. If not, address and wrong bits
  JNZ bad
  LDX good
  CALL print
  JMP prompt
bad:
  LDX wrong
  CALL print
  LDA high
  CALL hex
  LDA low
  CALL hex
  LDI 32
  CALL putc
  LDA got
  CALL hex
  JMP prompt

; Every byte of pages first to last-1 holds its own address folded, then the opposite.
sweep:
  LDI 0xa5
  STA invert
sweep_pass:
  LDA first
  STA page
fill_page:
  LDA page
  STA fill_at + 2
  XORM invert
  STA fill_key + 1
  LDX 0
  CALL fill
  LDA page
  ADD 1
  STA page
  CMPM last
  JNZ fill_page
  LDA first
  STA page
check_page:
  LDA page
  STA check_at + 2
  XORM invert
  STA check_key + 1
  LDX 0
  CALL check
  JNZ sweep_bad
  LDA page
  ADD 1
  STA page
  CMPM last
  JNZ check_page
  LDA invert
  XOR 0xff
  STA invert
  CMP 0xa5
  JNZ sweep_pass
  LDI 0
  RET
sweep_bad:
  TXA
  STA low
  XORM got
  STA got
  LDA page
  STA high
  LDI 1
  RET

; Sixteen places, one for each address wire, are saved, tested twice and put back.
fram:
  LDX 0
fram_save:
  CALL place
  LDA 0xff0a
  STAX 0x3f10
  CALL next
  JNZ fram_save
  LDI 0
  STA invert
fram_pass:
  LDX 0
fram_write:
  CALL place
  CALL mark
  STA 0xff0a
  CALL next
  JNZ fram_write
  LDX 0
fram_read:
  CALL place
  CALL mark
  STA char
  LDA 0xff0a
  XORM char
  JNZ fram_bad
  CALL next
  JNZ fram_read
  LDA invert
  XOR 0xff
  STA invert
  JNZ fram_pass
  CALL fram_restore
  LDX 0
fram_again:
  CALL place
  LDAX 0x3f10
  STA char
  LDA 0xff0a
  XORM char
  JNZ fram_bad
  CALL next
  JNZ fram_again
  LDI 0
  JMP verdict
fram_bad:
  STA got
  LDAX fram_low
  STA low
  LDAX fram_high
  STA high
  CALL fram_restore
  LDI 1
  JMP verdict
fram_restore:
  LDX 0
fram_back:
  CALL place
  LDAX 0x3f10
  STA 0xff0a
  CALL next
  JNZ fram_back
  RET
place:
  LDAX fram_low
  STA 0xff08
  LDAX fram_high
  STA 0xff09
  RET
mark:
  LDAX fram_marks
  XORM invert
  RET
next:
  INX
  TXA
  CMP 16
  RET

time:                ; milliseconds since the start, 16 bits
  LDA 0xff04
  STA low
  LDA 0xff05
  CALL hex
  LDA low
  CALL hex
  JMP prompt

echo:                ; 256 bytes come back with every bit changed
  LDI 0
  STA count
echo_next:
  CALL getc
  XOR 0xff
  CALL send
  LDA count
  ADD 1
  STA count
  JNZ echo_next
  LDA 0xff01         ; framing and overrun
  AND 12
  STA got
  LDI 1
  STA 0xff03
  LDI 0
  STA low
  STA high
  LDA got
  JMP verdict

busy:
  LDX 0
busy_loop:
  LDAX 0x2000
  ADD 1
  STAX 0x2000
  STAX 0x2f00
  INX
  LDA 0xff01
  AND 2
  JZ busy_loop
  CALL getc
  JMP prompt
dark:
  LDI 0
  STA 0xfe00
  CALL getc
  LDI 0x2b
  STA 0xfe00
  JMP prompt

getc:
  LDA 0xff01
  AND 2
  JNZ getc_read
  WFE
  JMP getc
getc_read:
  LDA 0xff02
  RET
send:
  PUSH
send_wait:
  LDA 0xff01
  AND 1
  JZ send_wait
  POP
  STA 0xff00
  RET
print:               ; the text at `texts` + X
  LDAX texts
  JZ print_end
  CALL putc
  INX
  JMP print
print_end:
  RET
hex:
  PUSH
  STA nibble + 1
  LDX 0
  CALL shift
  CALL digit
  POP
  AND 15
digit:
  CMP 10
  JNC digit_small
  ADD 7
digit_small:
  ADD 48
; To the port and to the last lines of the screen. X is kept.
putc:
  STA char
  CALL send
  TXA
  PUSH
  LDA char
  CMP 10
  JZ line
  CMP 32
  JNC putc_end
  LDX 0
  LDA cursor
  TAX
  LDA char
  CALL cell
  LDI 15
  CALL cell
  TXA
  STA cursor
putc_end:
  POP
  TAX
  RET
line:                ; next of eight lines, which is cleared first
  LDA cursor
  AND 0x80
  ADD 0x82
  STA cursor
  LDA cell + 2
  ADC 0
  CMP 0x4e
  JNZ line_page
  LDI 0x4a
line_page:
  STA cell + 2
  STA 0xfe17
  LDA cursor
  AND 0x80
  STA 0xfe16
  LDI 0
  STA 0xfe1c
  STA 0xfe1d
  LDI 1
  STA 0xfe19
  LDI 40
  STA 0xfe18
  LDI 1
  STA 0xfe1e
line_wait:
  LDA 0xfe0e
  JNZ line_wait
  JMP putc_end

; The test card: 80 colours, patterns, rectangles of one cell each, ramps and texts.
card:
  LDI 0
  STA 0xfe00
  STA 0xfe10
  STA 0xfe1b
  LDX 0
card_colours:
  LDAX palette
  STA 0xfe11
  INX
  LDAX palette
  STA 0xfe12
  INX
  TXA
  CMP 160
  JNZ card_colours
  LDX 0
card_patterns:
  LDAX font
  STAX 0x7100
  LDAX font1
  STAX 0x7200
  LDAX font2
  STAX 0x7300
  LDAX tiles
  STAX 0x8000
  LDAX tiles1
  STAX 0x8100
  LDAX tiles2
  STAX 0x8200
  INX
  JNZ card_patterns
  LDX 0
card_fill:           ; destination, width, height, tile, palette
  LDAX rectangles
  STA 0xfe16
  INX
  LDAX rectangles
  STA 0xfe17
  INX
  LDAX rectangles
  STA 0xfe18
  STA count
  LDI 64
  SUBM count
  STA 0xfe1b
  INX
  LDAX rectangles
  STA 0xfe19
  INX
  LDAX rectangles
  STA 0xfe1c
  INX
  LDAX rectangles
  STA 0xfe1d
  INX
  LDI 1
  STA 0xfe1e
  TXA
  CMPM rectangles_end
  JNZ card_fill
card_wait:
  LDA 0xfe0e
  JNZ card_wait
  LDX 0
ramp:                ; page, place and palette of a row of sixteen shades; 0 ends
  LDAX ramps
  JZ card_labels
  STA cell + 2
  INX
  LDAX ramps
  STA cursor
  INX
  LDAX ramps
  STA first
  INX
  TXA
  PUSH
  LDI 0
  STA last
shade:
  LDA cursor
  TAX
  LDA last
  CALL cell
  LDA first
  CALL cell
  LDA last
  CALL cell
  LDA first
  CALL cell
  TXA
  STA cursor
  LDA last
  ADD 1
  STA last
  CMP 16
  JNZ shade
  POP
  TAX
  JMP ramp
card_labels:
  LDX 0
card_text:           ; page, place, letters, 0; the list ends in 0
  LDAX labels
  JZ card_show
  STA cell + 2
  INX
  LDAX labels
  STA cursor
  INX
card_letter:
  LDAX labels
  INX
  STA char
  CMP 0
  JZ card_text
  TXA
  PUSH
  LDA cursor
  TAX
  LDA char
  CALL cell
  LDI 15
  CALL cell
  TXA
  STA cursor
  POP
  TAX
  JMP card_letter
card_show:
  LDI 0x4a           ; the console starts at line 20
  STA cell + 2
  LDI 2
  STA cursor
  LDI 0
  STA 0xfe01
  STA 0xfe06
  STA 0xfe07
  STA 0xfe08
  STA 0xfe09
  STA 0xfe0a
  STA 0xfe0b
  LDI 0x01
  STA 0xfe02
  LDI 0x68
  STA 0xfe03
  LDI 0x2b
  STA 0xfe00
  RET
