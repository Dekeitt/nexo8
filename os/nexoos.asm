; NexoOS 0.8, original bare-metal ROM monitor. Keep the ABI entries fixed.
  JMP boot
  JMP putc       ; 0003: A byte, returns A/X unchanged
  JMP getc       ; 0006: byte in A, C=1 success, C=0 RX error; preserves X
  JMP ticklo     ; 0009: snapshot milliseconds, A low
  JMP tickhi     ; 000c: A high from snapshot
  JMP unexpected_irq ; 000f: ROM IRQ vector (monitor runs with IE=0)
  JMP schedule    ; 0012: let the other tasks run; preserves X, clobbers A/flags
  JMP cls         ; 0015: restore the text screen and clear it; clobbers A/X/flags
  JMP sleep       ; 0018: rest A milliseconds; preserves X, clobbers A/flags
  JMP file_read   ; 001b: files, see `file_ask`. All clobber A/X/flags and 2040 to 20ff
  JMP file_write  ; 001e
  JMP file_append ; 0021
  JMP file_delete ; 0024
.compact           ; the vectors above are 3 bytes each, the rest may take short forms
boot:
  LDA uart_last
  STA slow_rate
  CALL cls
  CALL fs_mount
  LDX banner - text1
  CALL print1
prompt:
  DI
  LDI 0
  STA busy
  STA 0xfe0f       ; an application may have left video events on
  LDI 1
  STA 0xff06       ; and finds only those of the console
  LDX prompt_text - text1
  CALL print1
  LDX 0
  LDI 0
  STA 0x2020     ; line overflow flag
input:
  CALL getc
  JNC rx_error
  CMP 13
  JZ line_end
  CMP 10
  JZ lf
  CMP 8
  JZ backspace
  CMP 127
  JZ backspace
  CMP 32
  JNC input
  CMP 127
  JC input
  STA 0x2022
  TXA
  CMP 31
  JC line_full
  LDA 0x2022
  STAX 0x2000
  CALL putc
  INX
  JMP input
line_full:
  LDI 1
  STA 0x2020
  JMP input
backspace:
  TXA
  JZ input
  SUB 1
  TAX
  LDI 8
  CALL putc
  LDI 32
  CALL putc
  LDI 8
  CALL putc
  JMP input
lf:
  TXA
  JNZ line_end
  LDA 0x2020
  JZ input           ; ignore empty LF (including CRLF tail)
line_end:
  CALL newline
  LDA 0x2020
  JNZ too_long
  LDA 0xff01
  AND 12
  JNZ rx_error
  TXA
  JZ prompt
  JMP dispatch
too_long:
  LDX err_long - text0
  CALL print0
  JMP prompt
rx_error:
  LDI 3              ; clear sticky RX errors and flush FIFO
  STA 0xff03
  LDX err_rx - text0
  CALL print0
  JMP prompt

; Find the line in the command table and jump to its handler.
; Entry: line length (255 = any), first characters, 0, handler address.
dispatch:
  TXA
  STA length
  LDI 0
  STAX 0x2000          ; the line ends in 0, whatever the last one left
  LDX 0
entry:
  LDI 0
  STA line_at
  LDAX commands
  JZ bad_command
  CMPM length
  JZ entry_next
  CMP 255
  JNZ entry_skip
entry_next:
  INX
  LDAX commands
  JZ entry_found
  STA wanted
  TXA
  STA table_at
  LDA line_at
  TAX
  LDAX 0x2000
  INX
  CMPM wanted
  JNZ entry_differs
  TXA
  STA line_at
  LDA table_at
  TAX
  JMP entry_next
entry_differs:
  LDA table_at
  TAX
entry_skip:
  INX
  LDAX commands
  JNZ entry_skip
  INX
  INX
  INX
  JMP entry
entry_found:         ; a computed jump: RET to the address in the table
  LDAX commands + 2
  PUSH
  LDAX commands + 1
  PUSH
  RET
commands:
  .byte 4
  .ascii "help"
  .byte 0
  .word do_help
  .byte 4
  .ascii "info"
  .byte 0
  .word do_info
  .byte 3
  .ascii "mem"
  .byte 0
  .word do_mem
  .byte 4
  .ascii "time"
  .byte 0
  .word do_time
  .byte 4
  .ascii "load"
  .byte 0
  .word do_load
  .byte 5
  .ascii "loadw"
  .byte 0
  .word do_load
  .byte 5
  .ascii "loadc"
  .byte 0
  .word do_loadc
  .byte 4
  .ascii "fast"
  .byte 0
  .word do_fast
  .byte 4
  .ascii "slow"
  .byte 0
  .word do_slow
  .byte 3
  .ascii "run"
  .byte 0
  .word do_run
  .byte 4
  .ascii "halt"
  .byte 0
  .word do_halt
  .byte 2
  .ascii "ps"
  .byte 0
  .word list_tasks
  .byte 255
  .ascii "bg "
  .byte 0
  .word start_task
  .byte 6
  .ascii "kill "
  .byte 0
  .word kill_task
  .byte 255
  .ascii "run "
  .byte 0
  .word run_file
  .byte 255
  .ascii "cat "
  .byte 0
  .word cat_file
  .byte 255
  .ascii "del "
  .byte 0
  .word del_file
  .byte 255
  .ascii "save "
  .byte 0
  .word save_text
  .byte 255
  .ascii "add "
  .byte 0
  .word add_text
  .byte 255
  .ascii "store "
  .byte 0
  .word store_app
  .byte 2
  .ascii "ls"
  .byte 0
  .word list_files
  .byte 3
  .ascii "cls"
  .byte 0
  .word do_cls
  .byte 0

do_cls:
  CALL cls
  JMP prompt
bad_command:
  LDX err_cmd - text1
  CALL print1
  JMP prompt
do_help:
  LDX 0
  CALL print2
  JMP prompt
do_info:
  LDX info_text - text0
  CALL print0
  JMP prompt
do_mem:
  LDX mem_text - text0
  CALL print0
  JMP prompt
do_time:
  CALL ticklo
  STA 0x2022
  CALL tickhi
  CALL hexbyte
  LDA 0x2022
  CALL hexbyte
  LDX ms_text - text0
  CALL print0
  JMP prompt
; `load` sends one byte of length, `loadw` two: the low one, then the high one.
do_load:
  LDI 0
  STA 0x2023          ; invalidate previous application
  LDI 1
  STA busy
  LDX ready_text - text1
  CALL print1
  CALL getc
  JNC rx_error
  STA 0x2021          ; remaining bytes, 1..7680
  CALL putc           ; echo length
  LDI 0
  STA left1
  LDA length
  CMP 5
  JNZ load_length
  CALL getc
  JNC rx_error
  STA left1
  CALL putc
load_length:
  LDA left1
  ORM 0x2021
  JZ bad_load
  CALL app_room
  LDA left1
  CMPM temp
  JNC load_fits
  JNZ bad_load
  LDA 0x2021
  JNZ bad_load
load_fits:
  LDA 0x2021
  STA app0
  LDA left1
  STA app1
  CALL store_reset
  LDX 0
load_loop:
  CALL getc
  JNC rx_error
  STAPX store
  LDAPX store         ; exact RAM readback for host verification
  CALL putc
  INX
  JNZ load_count
  CALL store_page
load_count:
  LDA 0x2021
  JNZ load_low
  LDA left1
  SUB 1
  STA left1
load_low:
  LDA 0x2021
  SUB 1
  STA 0x2021
  ORM left1
  JNZ load_loop
loaded:
  LDI 1
  STA 0x2023
  LDX loaded_text - text1
  CALL print1
  JMP prompt
; `loadc`: length in two bytes, low first, the application and the CRC of it all, high
; byte first. No echo: the sender does not wait for anything, and the CRC tells. Other
; tasks are held, because the port only keeps 16 bytes. A pause of 0.2 s ends it.
do_loadc:
  LDI 0
  STA 0x2023
  LDI 1
  STA busy
  LDI 3
  STA 0xff06           ; either a byte or a tick ends WFE
  LDX ready_text - text1
  CALL print1
  CALL crc_start
  CALL rx_since
  CALL rx_byte
  JNC loadc_failed
  STA app0
  CALL rx_byte
  JNC loadc_failed
  STA app1
  ORM app0
  JZ loadc_length
  CALL app_room
  LDA app1
  CMPM temp
  JNC loadc_fits
  JNZ loadc_length
  LDA app0
  JNZ loadc_length
loadc_fits:
  CALL store_reset
loadc_page:            ; X goes to 256, or to what is left in the last page
  CALL rx_since
  LDA store1
  SUB 0x21
  CMPM app1
  JZ loadc_last
  LDI 0
  JMP loadc_limit
loadc_last:
  LDA app0
  JZ loadc_end
loadc_limit:
  STA limit
  LDX 0
loadc_byte:
  LDA 0xff01
  AND 14
  CMP 2
  JNZ loadc_wait
  LDA 0xff02
  STAPX store
  LDAPX store          ; what the RAM holds is what counts
  STA crc_data
  INX
  TXA
  CMPM limit
  JNZ loadc_byte
  LDA limit
  JNZ loadc_end
  CALL store_page
  JMP loadc_page
loadc_wait:
  CALL rx_wait
  JC loadc_byte
loadc_failed:
  CALL rx_quiet
  JMP rx_error
loadc_end:
  CALL rx_byte
  JNC loadc_failed
  CALL rx_byte
  JNC loadc_failed
  LDA crc0             ; 0 after its own CRC
  ORM crc1
  JZ loaded
  JMP loadc_failed
loadc_length:
  CALL rx_quiet
  JMP bad_load
rx_byte:               ; A = next byte, in the CRC too, and C=1. C=0 if there is none
  LDA 0xff01
  AND 14
  CMP 2
  JZ rx_take
  CALL rx_wait
  JC rx_byte
  RET
rx_take:
  LDA 0xff02
  STA crc_data
  CMP 0
  RET
rx_since:              ; the pause is measured from here
  LDA 0xff04
  STA since
  RET
; With the status in A: sleep until something happens. C=0 after an error or a long pause.
rx_wait:
  CMP 1
  JC rx_gone
  LDI 2
  STA 0xff07
  WFE
  LDA 0xff04
  SUBM since
  STA temp
  LDI 199
  CMPM temp            ; C=1 up to 199 ms
  RET
rx_gone:
  LDI 0
  CMP 1
  RET
rx_quiet:              ; drop what is still coming, until 0.1 s without any
  CALL rx_since
  LDI 3
  STA 0xff03
rx_quiet_look:
  LDA 0xff01
  AND 14
  JNZ rx_quiet
  LDI 2
  STA 0xff07
  WFE
  LDA 0xff04
  SUBM since
  CMP 100
  JNC rx_quiet_look
  RET
; The speed of the port: `fast` is 8 clocks per bit, 1.57 Mbaud at 12.56 MHz. The answer
; goes at the old speed, and the prompt at the new one.
do_fast:
  LDI 7
  JMP set_rate
do_slow:
  LDA slow_rate
set_rate:
  PUSH
  LDX saved_text - text1
  CALL print1
rate_wait:
  LDA 0xff01
  AND 1
  JZ rate_wait
  POP
  STA uart_last
  JMP prompt
store_reset:
  LDI 0
  STA store
  LDI 0x21
  STA store1
  RET
store_page:
  LDA store1
  ADD 1
  STA store1
  RET
bad_load:
  LDX err_load - text1
  CALL print1
  JMP prompt
do_run:
  LDA 0x2023
  JZ no_app
  CALL 0x2100         ; trusted program, must RET
  JMP prompt
no_app:
  LDX err_app - text1
  CALL print1
  JMP prompt
do_halt:
  LDX halt_text - text1
  CALL print1
  HLT

; Serial port and screen. Preserves A and X.
putc:
  STA 0xff00
  STA vchar
  CMP 32
  JNC vcontrol
  CMP 127
  JC vdone          ; no glyph
  STAP vcur         ; the cell: character and colours
  LDA vcur
  ADD 1
  STA vcur
  LDI 0x1f
  STAP vcur
  LDA vcur
  ADD 1
  STA vcur
  AND 127
  CMP 80            ; 40 columns of two bytes
  JNZ vdone
  LDA vcur
  AND 128
  STA vcur
  JMP vlinefeed
vcontrol:
  CMP 13
  JZ vreturn
  CMP 10
  JZ vlinefeed
  CMP 8
  JNZ vdone
  LDA vcur
  AND 127
  JZ vdone
  LDA vcur
  SUB 2
  STA vcur
vdone:
  LDA vchar
  RET
vreturn:
  LDA vcur
  AND 128
  STA vcur
  JMP vdone
vlinefeed:          ; the map is a ring of 32 rows, 128 bytes each
  LDA vcur
  ADD 128
  STA vcur
  LDA vcur1
  ADC 0
  AND 0x4f
  STA vcur1
  LDA vrow
  CMP 29
  JC vscroll
  ADD 1
  STA vrow
  JMP vdone
vscroll:            ; move the window, then blank the row that appears
  LDA vscrolly
  ADD 8
  STA vscrolly
  STA 0xfe08
  LDA vcur
  AND 128
  STA 0xfe16
  LDA vcur1
  STA 0xfe17
  LDI 32
  STA 0xfe1c
  LDI 0x1f
  STA 0xfe1d
  LDI 40
  STA 0xfe18
  LDI 1
  STA 0xfe19
  STA 0xfe1e
  JMP vdone

; Text screen from any state of Nexo2D: font, 16 colours, layer A alone.
cls:
  LDX 0
  TXA
  STA 0xfe00        ; display off
  STA 0xfe01
  STA 0xfe02        ; map at 4000
  STA 0xfe06
  STA 0xfe07
  STA 0xfe08
  STA 0xfe0f
  STA 0xfe10
  STA 0xfe1b
  STA vcur
  STA vrow
  STA vscrolly
vfont:
  LDAX font
  STAX 0x5100
  LDAX font1
  STAX 0x5200
  LDAX font2
  STAX 0x5300
  INX
  JNZ vfont
vcolour:
  LDAX colours
  STA 0xfe11
  INX
  LDAX colours
  STA 0xfe12
  INX
  TXA
  CMP 32
  JNZ vcolour
  LDI 2             ; patterns at 5000: character 32 is at 5100
  STA 0xfe03
  LDI 0
  STA 0xfe16
  LDI 0x40
  STA vcur1
  STA 0xfe17
  STA 0xfe18        ; 64 cells by 32 rows
  LDI 32
  STA 0xfe19
  STA 0xfe1c
  LDI 0x1f
  STA 0xfe1d
  LDI 1
  STA 0xfe1e
  LDI 0x13          ; display and layer A, which is text
  STA 0xfe00
  RET
getc:
  CALL schedule     ; the others go first, preserves X
getc_look:
  LDA 0xff01
  AND 14            ; RX available or either sticky error; ignore TX-ready
  JZ getc_wait
  CMP 2             ; data available with no error
  JNZ getc_error
  LDA 0xff02
  CMP 0             ; carry set for any received byte
  RET
getc_wait:
  LDA tasks
  JNZ getc_block
  LDI 1
  STA 0xff06
  WFE               ; RX is level sensitive: no check/sleep lost wakeup
  JMP getc_look
getc_block:
  LDI 3
  CALL block
  JMP getc_look
getc_error:
  LDI 0
  CMP 1               ; carry clear
  RET
unexpected_irq:
  LDI 0
  STA 0xfe0f
  STA 0xff06       ; disable sources defensively; applications must not EI
  IRET
ticklo:
  LDA 0xff04
  RET
tickhi:
  LDA 0xff05
  RET
newline:
  LDI 13
  CALL putc
  LDI 10
  CALL putc
  RET
hexbyte:
  PUSH
  AND 0xf0
  LDX 0
hex_hi:
  CMP 0
  JZ hex_hi_done
  SUB 16
  INX
  JMP hex_hi
hex_hi_done:
  LDAX digits
  CALL putc
  POP
  AND 15
  TAX
  LDAX digits
  CALL putc
  RET
digits:
  .ascii "0123456789ABCDEF"

; Messages, printed by offset. X only reaches 256 bytes, hence three tables.
print0_loop:
  CALL putc
  INX
print0:
  LDAX text0
  JNZ print0_loop
  RET
print1_loop:
  CALL putc
  INX
print1:
  LDAX text1
  JNZ print1_loop
  RET
print2_loop:
  CALL putc
  INX
print2:
  LDAX help_text
  JNZ print2_loop
  RET
help_text:
  .ascii "help info mem time cls fast slow halt\r\n"
  .ascii "ls | cat del FILE | save add FILE text\r\n"
  .ascii "load loadw loadc run | run store FILE\r\n"
  .ascii "ps | bg FILE | kill 1-3\r\n"
  .byte 0
text0:
info_text:
  .ascii "Nexo8 8-bit CPU; ROM 8KiB; RAM 8KiB\r\nVIDEO 32KiB; FILES 31KiB\r\n"
  .byte 0
mem_text:
  .ascii "SYS 64B VARS 192B APP 7680B STACKS 256B\r\n"
  .byte 0
ms_text:
  .ascii " ms (hex, mod 65536)\r\n"
  .byte 0
err_long:
  .ascii "ERR line too long\r\n"
  .byte 0
err_rx:
  .ascii "ERR RX; retry\r\n"
  .byte 0
text1:
err_file:
  .ascii "ERR no file\r\n"
  .byte 0
err_type:
  .ascii "ERR type\r\n"
  .byte 0
err_full:
  .ascii "ERR full\r\n"
  .byte 0
err_cmd:
  .ascii "ERR command\r\n"
  .byte 0
storage_error:
  .ascii "ERR storage\r\n"
  .byte 0
banner:
  .ascii "NexoOS 0.8\r\n"
  .byte 0
err_load:
  .ascii "ERR length\r\n"
  .byte 0
err_memory:
  .ascii "ERR memory\r\n"
  .byte 0
err_task:
  .ascii "ERR no task\r\n"
  .byte 0
err_app:
  .ascii "ERR no app\r\n"
  .byte 0
loaded_text:
  .ascii "\r\nLOADED\r\n"
  .byte 0
ready_text:
  .ascii "READY\r\n"
  .byte 0
prompt_text:
  .ascii "nexo> "
  .byte 0
halt_text:
  .ascii "HALT\r\n"
  .byte 0
free_text:
  .ascii "FREE "
  .byte 0
saved_text:
  .ascii "OK\r\n"
  .byte 0

; Tasks: how many besides the console, and which one runs.
tasks = 0x2024
current = 0x2025
; Files. A slot is its page (0..3) plus 64 times its place in it.
here = 0x2027          ; slot being used
found = 0x2028         ; slot of the file named in the line, 255 if none
spare = 0x2029         ; a free slot, 255 if none
slow_rate = 0x202a      ; the serial speed after a reset
since = 0x202b         ; when a wait for the serial port began
temp = 0x202d
index = 0x202e         ; X, while it does something else
text_at = 0x202f       ; where the text after the name starts
mode = 0x2030          ; scan: 1 prints. put: 1 appends
left0 = 0x2031         ; bytes to go; the high one is left1
kind = 0x2032
at0 = 0x2033           ; place in the file being read
at1 = 0x2034
; The scheduler never runs while a file is read, so these two share their bytes.
round = 0x2033         ; tasks left to look at
mask = 0x2034          ; events awaited
; Text screen: next cell, row on screen, scroll, character in putc.
vrow = 0x2035
vcur = 0x2036          ; pointer to the cell of the cursor
vcur1 = 0x2037
vscrolly = 0x2038
vchar = 0x2039
; Command search: line length, position in line and table, character sought.
length = 0x203a
line_at = 0x203b
table_at = 0x203c
wanted = 0x203d
left1 = 0x203e         ; high byte of the length left to load or copy
app0 = 0x203f          ; length of the application loaded, which may write from 2040 on
app1 = 0x2026
; From here to 20FF is also the application's: only valid between commands.
store = 0x2042         ; pointer used to load and copy
store1 = 0x2043
name = 0x2044          ; pointer to the name of the file sought
name1 = 0x2045
limit = 0x2046         ; X when a loop ends
dry = 0x2047
node = 0x2048          ; directory entry, 51 bytes
base = 0x207b          ; page of the task being loaded, its size in pages and number
pages = 0x207c
number = 0x207d
used = 0x2080          ; one byte per block, not 0 if taken
; Stack page: a table of 4 tasks, 32 bytes of stack for each of 1 to 3, and the last
; 96 bytes for the console and its application, which is task 0.
state = 0x3f00         ; 0 free, 1 ready, 2 until a time, 3 until a character
wake0 = 0x3f04
wake1 = 0x3f08
stack = 0x3f0c         ; low byte of SP while it does not run
place = 0x3f10         ; first page of its memory
names = 0x3f14         ; 13 bytes each, from task 1, ending in 0
busy = 0x3f3f          ; not 0 while the console loads: the files must wait
fram_lo = 0xff08
fram_hi = 0xff09
; CRC-16/CCITT-FALSE of every byte that goes through fram_io, either way.
crc0 = 0xff0b
crc1 = 0xff0c
crc_data = 0xff0d       ; a byte written here only goes into the CRC
uart_last = 0xff0e      ; clocks per bit of the serial port, less one
fram_io = 0xff0a

; Tasks take turns: each runs until it calls yield, sleep or getc. Preserves X.
schedule:
  LDA tasks
  JZ schedule_done
  LDI 1
; Leave the running task in state A and go on with the next one that can.
block:
  STA temp
  TXA
  PUSH
  TSX
  TXA
  STA index
  LDA current
  TAX
  LDA index
  STAX stack
  LDA temp
  STAX state
pick:                  ; on the stack of a task that has been left, or has ended
  LDI 2                ; a tick from here on ends WFE, so none is missed
  STA 0xff07
  LDI 0
  STA mask
  LDI 4
  STA round
pick_next:
  LDA current
  ADD 1
  AND 3
  STA current
  TAX
  LDAX state
  JZ pick_skip
  CMP 2
  JNC resume
  JZ pick_timed
  LDA 0xff01
  AND 14
  JNZ resume
  LDI 1
  JMP pick_wait
pick_timed:            ; now - wake, whose sign tells
  LDAX wake0
  STA temp
  LDAX wake1
  XOR 255
  STA index
  LDA 0xff04
  SUBM temp
  LDA 0xff05
  ADCM index
  CMP 128
  JNC resume
  LDI 2
pick_wait:
  ORM mask
  STA mask
pick_skip:
  LDA round
  SUB 1
  STA round
  JNZ pick_next
  LDA mask
  STA 0xff06
  WFE
  JMP pick
resume:
  LDI 1
  STAX state
  LDAX stack
  TAX
  TXS
  POP
  TAX
schedule_done:
  RET
sleep:
  STA temp
  TXA
  STA index
  LDA current
  TAX
  LDA 0xff04
  ADDM temp
  STAX wake0
  LDA 0xff05
  ADC 0
  STAX wake1
  LDA index
  TAX
  LDI 2
  JMP block
task_end:              ; where the RET of a task goes
  LDA current
  TAX
  CALL task_free
  JMP pick
task_free:
  LDI 0
  STAX state
  LDA tasks
  SUB 1
  STA tasks
  RET

list_tasks:
  LDX 1
tasks_loop:
  TXA
  STA number
  LDAX state
  JZ tasks_next
  LDA number
  ADD 48
  CALL putc
  LDI 32
  CALL putc
  LDAX place
  CALL hexbyte
  LDI 0
  CALL hexbyte
  LDI 32
  CALL putc
  LDA number
  TAX
  LDAX name_offset
  TAX
tasks_name:
  LDAX names
  JZ tasks_line
  CALL putc
  INX
  JMP tasks_name
tasks_line:
  CALL newline
tasks_next:
  LDA number
  ADD 1
  TAX
  CMP 4
  JNZ tasks_loop
  LDX free_text - text1
  CALL print1
  CALL app_room
  LDA temp
  JMP list_free
kill_task:
  LDA 0x2005
  SUB 48
  JZ bad_command
  CMP 4
  JC bad_command
  TAX
  LDAX state
  JZ no_task
  CALL task_free
  JMP fs_ok
no_task:
  LDX err_task - text1
  JMP fs_print
no_memory:
  LDX err_memory - text1
  JMP fs_print

; Pages from 2100 to the lowest task, in temp. Clobbers A and X.
app_room:
  LDI 0x1e
  STA temp
  LDX 1
room_loop:
  LDAX state
  JZ room_next
  LDAX place
  SUB 0x21
  CMPM temp
  JC room_next
  STA temp
room_next:
  INX
  TXA
  CMP 4
  JNZ room_loop
  RET

; A task is a program made by tools/task.py: JMP, "N8", length without its last part,
; which lists the bytes to change if it is not at 2100. It goes below the other tasks.
start_task:
  CALL fs_open
  JNC fs_fail
  LDA node + 2
  CMP 80
  JNZ fs_type
  CALL fs_rewind
  LDX 0
start_header:
  CALL fs_read
  JNC fs_type
  STAX used
  INX
  TXA
  CMP 7
  JNZ start_header
  LDA used + 3
  CMP 78
  JNZ fs_type
  LDA used + 4
  CMP 56
  JNZ fs_type
  LDX 1
start_number:
  LDAX state
  JZ start_room
  INX
  TXA
  CMP 4
  JNZ start_number
  JMP fs_full
start_room:
  TXA
  STA number
  LDA used + 5
  STA left0
  ADD 255
  LDA used + 6
  STA left1
  ADC 0
  STA pages
  CALL app_room
  LDA temp
  SUBM pages
  JNC no_memory
  ADD 0x21
  STA base
  LDA app0             ; an application that reaches there is lost
  ADD 255
  LDA app1
  ADC 0x21
  STA temp
  LDA base
  CMPM temp
  JC start_load
  LDI 0
  STA 0x2023
start_load:
  CALL store_reset
  LDA base
  STA store1
  CALL fs_rewind
  LDX 0
start_loop:
  CALL fs_read
  JNC fs_broken
  STAPX store
  INX
  JNZ start_count
  CALL store_page
start_count:
  LDA left0
  JNZ start_low
  LDA left1
  SUB 1
  STA left1
start_low:
  LDA left0
  SUB 1
  STA left0
  ORM left1
  JNZ start_loop
start_moved:           ; the list: offsets of the high bytes of its own addresses
  CALL fs_read
  JNC start_check
  STA store
  CALL fs_read
  JNC fs_broken
  ADDM base
  STA store1
  LDAP store
  ADDM base
  SUB 0x21
  STAP store
  JMP start_moved
start_check:
  CALL fs_check
  JNZ fs_broken
  LDA number           ; its stack: X for `resume`, its start, and task_end
  TAX
  LDAX stack_tops
  TAX
  LDI 0
  STAX 0x3efc
  LDA base
  STAX 0x3efd
  LDA task_end_at
  STAX 0x3efe
  LDA task_end_at + 1
  STAX 0x3eff
  TXA
  SUB 5
  STA temp
  LDA number
  TAX
  LDA temp
  STAX stack
  LDA base
  STAX place
  LDI 1
  STAX state
  LDA tasks
  ADD 1
  STA tasks
  LDAX name_offset
  STA pages
  LDX 0
start_name:
  TXA
  STA index
  LDAX 0x2000
  STA temp
  LDA index
  ADDM pages
  TAX
  LDA temp
  STAX names
  LDA index
  TAX
  INX
  LDA temp
  JNZ start_name
  JMP fs_ok
task_end_at:
  .word task_end
stack_tops:            ; from task 1, and so is the next
  .byte 0, 0x60, 0x80, 0xa0
name_offset:
  .byte 0, 0, 13, 26

; NexoFS 1. FRAM in 128 blocks of 256 bytes; the first four hold 16 slots of 64:
;   0 marker: N valid, C valid but the slot it replaces is still there, else free
;   1 slot it replaces, 255 if none     2 type: T text, P program
;   3 name, 12 bytes filled with 0      15 length, low byte first
;   17 blocks, 30 bytes                 47 CRC of the data, high byte first
;   49 CRC of bytes 1 to 48, high byte first
; A change writes free blocks and a free slot, then one byte makes it valid: the old
; file is whole until then. Routines return C=1, or C=0 and in A what is wrong:
; 1 name, 2 no file, 3 type, 4 length, 5 full, 6 storage.

save_text:
  LDI 0
  JMP put_text
add_text:
  LDI 1
put_text:
  STA mode
  CALL fs_name
  JNC fs_fail
  LDA length
  SUBM text_at
  JNC bad_command
  JZ bad_command
  ADD 2                ; the text and CR LF
  STA left0
  LDI 0
  STA left1
  LDA length
  TAX
  LDI 13
  STAX 0x2000
  LDI 10
  STAX 0x2001
  LDA text_at
  STA store
  LDI 0x20
  STA store1
  LDI 84
  JMP put_file
store_app:
  LDI 0
  STA mode
  CALL fs_name
  JNC fs_fail
  CALL fs_alone
  JNC fs_fail
  LDA 0x2023
  JZ no_app
  LDA app0
  STA left0
  LDA app1
  STA left1
  CALL store_reset
  LDI 80
put_file:
  CALL fs_put
  JNC fs_fail
  JMP fs_ok

run_file:
  CALL fs_open
  JNC fs_fail
  LDA node + 2
  CMP 80
  JNZ fs_type
  CALL app_room
  LDA node + 16
  CMPM temp
  JNC run_fits
  JNZ no_memory
  LDA node + 15
  JNZ no_memory
run_fits:
  LDI 0
  STA 0x2023
  CALL store_reset
  CALL fs_load
  JNC fs_fail
  LDA node + 15
  STA app0
  LDA node + 16
  STA app1
  LDI 1
  STA 0x2023
  JMP do_run
cat_file:
  CALL fs_open
  JNC fs_fail
  LDA node + 2
  CMP 84
  JNZ fs_type
  CALL fs_rewind
cat_loop:
  CALL fs_read
  JNC cat_end
  CALL putc
  JMP cat_loop
cat_end:
  CALL fs_check
  JNZ fs_broken
  JMP prompt
del_file:
  CALL fs_open
  JNC fs_fail
  CALL fs_delete
  JNC fs_fail
fs_ok:
  LDX saved_text - text1
  CALL print1
  JMP prompt
list_files:
  LDI 1
  STA mode
  CALL fs_scan
  LDX free_text - text1
  CALL print1
  LDI 0
  STA temp
  LDX 4
list_count:
  LDAX used
  JNZ list_taken
  LDA temp
  ADD 1
  STA temp
list_taken:
  INX
  TXA
  CMP 128
  JNZ list_count
  LDA temp
list_free:
  CALL hexbyte
  LDI 0
  CALL hexbyte
  CALL newline
  JMP prompt

fs_type:
  LDI 3
  JMP fs_fail
fs_full:
  LDI 5
  JMP fs_fail
fs_broken:
  LDI 6
fs_fail:
  TAX
  LDAX fs_messages
  TAX
fs_print:
  CALL print1
  JMP prompt

fs_messages:           ; by number, from 1
  .byte 0, err_cmd - text1, err_file - text1, err_type - text1
  .byte err_load - text1, err_full - text1, storage_error - text1

; Files for programs. A = high byte, X = low byte of the address of the request:
;   0 name, 1 to 12 characters and a 0     13 type, T or P
;   14 address of the data                 16 length: to write, or the most to read
; Each call does everything, so nothing is left open. They return C=1, and file_read
; the length in A (high) and X (low); or C=0 and in A the number of the error.
file_read:
  CALL file_ask
  JNC ask_done
  CALL fs_find
  JNC ask_done
  LDA node + 2
  CMPM kind
  JNZ ask_type
  LDA node + 16
  CMPM left1
  JNC read_fits
  JNZ ask_length
  LDA left0
  CMPM node + 15
  JNC ask_length
read_fits:
  CALL fs_load
  JNC ask_done
  LDA node + 15
  TAX
  LDA node + 16
ask_good:
  CMP 0
  RET
file_append:
  CALL file_ask
  JNC ask_done
  LDI 1
  JMP file_put
file_write:
  CALL file_ask
  JNC ask_done
  LDI 0
file_put:
  STA mode
  LDA left0
  ORM left1
  JZ ask_length
  LDA kind
  JMP fs_put
file_delete:
  CALL ask_name
  JNC ask_done
  CALL fs_find
  JNC ask_done
fs_delete:             ; the file of node
  LDI 0
  CALL node_mark
  JZ ask_good
ask_broken:
  LDI 6
  JMP ask_error
ask_type:
  LDI 3
  JMP ask_error
ask_length:
  LDI 4
ask_error:
  CMP 255
ask_done:
  RET

; Take the request: its name for fs_find, the rest in kind, left0/1 and `store`.
file_ask:
  CALL ask_name
  JNC ask_done
  LDX 13
  LDAPX name
  STA kind
  CMP 84
  JZ ask_place
  CMP 80
  JNZ ask_type
ask_place:
  LDX 14
  LDAPX name
  STA store
  INX
  LDAPX name
  STA store1
  INX
  LDAPX name
  STA left0
  INX
  LDAPX name
  STA left1
  JMP ask_good
ask_name:
  PUSH
ask_wait:
  LDA busy
  JZ ask_free
  LDI 1
  CALL sleep
  JMP ask_wait
ask_free:
  POP
  CALL name_at
  LDX 0
ask_loop:
  LDAPX name
  JZ ask_named
  CMP 33
  JNC name_bad
  CMP 127
  JC name_bad
  INX
  TXA
  CMP 13
  JNZ ask_loop
  JMP name_bad
ask_named:
  TXA
  JZ name_bad
  JMP ask_good
name_at:               ; the name is at A * 256 + X
  STA name1
  TXA
  STA name
  RET

; Write the file: A = type, bytes left0/1 taken from `store`.
fs_put:
  STA kind
  LDA mode
  PUSH
  LDI 0
  STA mode
  CALL fs_scan
  POP
  STA mode
  LDA spare
  CMP 255
  JZ put_full
  LDA mode
  JZ put_new
  LDA found
  CMP 255
  JZ put_new
  STA here             ; append: go on from the entry there is
  CALL node_read
  JNC ask_broken
  LDA node + 2
  CMPM kind
  JNZ ask_type
  LDA node + 15
  STA fram_lo
  LDA node + 16
  TAX
  LDAX node + 17
  STA fram_hi
  JMP put_start
put_new:
  LDX 0
put_clear:
  LDI 0
  STAX node
  INX
  TXA
  CMP 51
  JNZ put_clear
  LDX 0
put_name:
  LDAPX name
  JZ put_named
  STAX node + 3
  INX
  JMP put_name
put_named:
  LDA kind
  STA node + 2
  LDI 255
  STA node + 47
  STA node + 48
put_start:
  LDA found
  STA node + 1
  LDA spare
  STA here
  LDA node + 47
  STA crc1
  LDA node + 48
  STA crc0
  LDX 0
put_loop:
  LDA node + 15
  JNZ put_room
  CALL fs_block        ; at the start of a block
  JNC put_full
put_room:              ; what goes now: the rest of the block or of the file. 0 is 256
  LDI 0
  SUBM node + 15
  STA limit
  LDA left1
  JNZ put_part
  LDA limit
  JZ put_rest
  LDA left0
  CMPM limit
  JC put_part
put_rest:
  LDA left0
  STA limit
put_part:
  LDA node + 15
  ADDM limit
  STA node + 15
  JNZ put_left
  LDA node + 16        ; the block is full
  ADD 1
  STA node + 16
put_left:
  LDA limit
  JZ put_page
  LDA left0
  SUBM limit
  STA left0
  JC put_end
put_page:
  LDA left1
  SUB 1
  STA left1
put_end:
  TXA
  ADDM limit
  STA limit            ; X when it ends
put_byte:
  LDAPX store
  STA fram_io
  INX
  JNZ put_next
  CALL store_page
put_next:
  TXA
  CMPM limit
  JNZ put_byte
  LDA left0
  ORM left1
  JNZ put_loop
  LDA crc1
  STA node + 47
  LDA crc0
  STA node + 48
  LDI 1                ; read it all back
  CALL fs_pass
  JNZ ask_broken
  LDI 0
  CALL node_mark
  JNZ ask_broken
  LDI 1
  CALL node_seek
  CALL crc_start
  LDX 1
put_node:
  LDAX node
  STA fram_io
  INX
  TXA
  CMP 49
  JNZ put_node
  LDA crc0
  STA node + 50
  LDA crc1
  STA node + 49
  STA fram_io
  LDA node + 50
  STA fram_io
  LDI 1
  CALL node_seek
  LDX 1
put_compare:
  LDAX node
  CMPM fram_io
  JNZ ask_broken
  INX
  TXA
  CMP 51
  JNZ put_compare
  LDI 67
  CALL node_mark       ; from this byte on, the new file is the good one
  JNZ put_undo
  CALL node_settle
  JNZ ask_broken
  JMP ask_good
put_full:
  LDI 5
  JMP ask_error
put_undo:
  LDI 0
  CALL node_mark
  JMP ask_broken

; Take a free block for the file and point the FRAM at it. Preserves X.
fs_block:
  LDA node + 16
  CMP 30
  JC block_none
  TXA
  STA index
  LDX 4
block_search:
  LDAX used
  JZ block_take
  INX
  TXA
  CMP 128
  JNZ block_search
block_none:
  LDI 0
  CMP 1
  RET
block_take:
  LDI 1
  STAX used
  TXA
  STA fram_hi
  STA temp
  LDA node + 16
  TAX
  LDA temp
  STAX node + 17
  LDA index
  TAX
  LDI 0
  STA fram_lo
  CMP 0
  RET

; The line is "command NAME rest". Leave "NAME", 0, "rest" at its start.
fs_name:
  LDA 0x2000
  STA temp
  LDX 0
name_shift:
  LDAX 0x2001
  STAX 0x2000
  INX
  TXA
  CMP 31
  JNZ name_shift
  LDA length
  SUB 1
  STA length
  LDA temp
  CMP 32
  JNZ fs_name
  LDX 0
name_end:
  LDAX 0x2000
  JZ name_found
  CMP 32
  JZ name_found
  INX
  JMP name_end
name_found:
  LDI 0
  STAX 0x2000
  TXA
  JZ name_bad
  CMP 13
  JC name_bad
  ADD 1
  STA text_at
  LDX 0
  LDI 0x20
  CALL name_at
  JMP ask_good
name_bad:
  LDI 1
  JMP ask_error
fs_alone:              ; nothing may follow the name
  LDA text_at
  SUB 1
  CMPM length
  JNZ name_bad
  CMP 0
  RET

; Read the entry of the file named in the line.
fs_open:
  CALL fs_name
  JNC open_done
  CALL fs_alone
  JNC open_done
fs_find:               ; the same, by the name at `name`
  LDI 0
  STA mode
  CALL fs_scan
  LDA found
  CMP 255
  JZ open_missing
  STA here
  CALL node_read
  JNC ask_broken
open_done:
  RET
open_missing:
  LDI 2
  JMP ask_error

; Visit every slot: which blocks are taken, a free slot, the file of the line.
fs_scan:
  LDI 255
  STA found
  STA spare
  LDX 0
scan_clear:
  LDI 0
  STAX used
  INX
  TXA
  CMP 128
  JNZ scan_clear
  LDI 0
scan_loop:
  STA here
  CALL node_read
  JC scan_valid
  LDA here
  STA spare
  JMP scan_next
scan_valid:
  LDX 0
scan_mark:
  TXA
  STA index
  LDAX node + 17
  JZ scan_marked
  TAX
  LDI 1
  STAX used
  LDA index
  TAX
  INX
  TXA
  CMP 30
  JNZ scan_mark
scan_marked:
  LDX 0
  LDA mode
  JNZ scan_print
scan_match:
  LDAX node + 3
  STA temp
  LDAPX name
  CMPM temp
  JNZ scan_next
  INX
  CMP 0
  JZ scan_found
  TXA
  CMP 12
  JNZ scan_match
scan_found:
  LDA here
  STA found
scan_next:
  CALL next_slot
  JNZ scan_loop
  RET
scan_print:
  LDAX node + 3
  JNZ scan_letter
  LDI 32
scan_letter:
  CALL putc
  INX
  TXA
  CMP 12
  JNZ scan_print
  LDI 32
  CALL putc
  LDA node + 2
  CALL putc
  LDI 32
  CALL putc
  LDA node + 16
  CALL hexbyte
  LDA node + 15
  CALL hexbyte
  CALL newline
  JMP scan_next
next_slot:             ; Z=1 after the last one
  LDA here
  ADD 64
  ADC 0
  CMP 4
  RET

; At boot: finish the replacement that a power cut may have left half done.
fs_mount:
  LDI 0
mount_loop:
  STA here
  LDI 0
  CALL node_seek
  LDA fram_io
  CMP 67
  JNZ mount_next
  CALL node_body
  JNC mount_next
  LDA here
  STA spare
  CALL node_settle
mount_next:
  CALL next_slot
  JNZ mount_loop
  RET
; The new entry is in `spare`: free the one it replaces, then mark it N. Z=1 if right.
node_settle:
  LDA node + 1
  CMP 255
  JZ settle_new
  STA here
  LDI 0
  CALL node_mark
settle_new:
  LDA spare
  STA here
  LDI 78
; Write the marker A of slot `here` and read it back: Z=1 if it is there.
node_mark:
  PUSH
  LDI 0
  CALL node_seek
  POP
  STA fram_io
  STA index
  LDI 0
  CALL node_seek
  LDA fram_io
  CMPM index
  RET
node_seek:             ; A = byte of slot `here`
  STA temp
  LDA here
  AND 3
  STA fram_hi
  LDA here
  AND 0xc0
  ORM temp
  STA fram_lo
  RET
node_read:             ; slot `here` to node: C=1 if it is valid
  LDI 0
  CALL node_seek
  LDA fram_io
  CMP 78
  JNZ node_bad
node_body:
  CALL crc_start
  LDX 1
node_loop:
  LDA fram_io
  STAX node
  INX
  TXA
  CMP 51
  JNZ node_loop
  LDA crc0             ; 0 after its own CRC
  ORM crc1
  JNZ node_bad
  CMP 0
  RET
node_bad:
  LDI 0
  CMP 1
  RET

; Read the file of node from its start.
fs_rewind:
  LDI 0
  STA at0
  STA at1
crc_start:
  LDI 255
  STA crc0
  STA crc1
  RET
fs_read:               ; A = next byte and C=1, or C=0 at the end. Preserves X
  LDA at0
  CMPM node + 15
  JNZ read_more
  LDA at1
  CMPM node + 16
  JZ node_bad
read_more:
  LDA at0
  JNZ read_byte
  STA fram_lo
  TXA
  STA index
  LDA at1
  TAX
  LDAX node + 17
  STA fram_hi
  LDA index
  TAX
read_byte:
  LDA at0
  ADD 1
  STA at0
  LDA at1
  ADC 0
  STA at1
  LDA fram_io
  CMP 0
  RET
fs_load:               ; the whole file of node to `store`
  LDI 0
  CALL fs_pass
  JNZ ask_broken
  JMP ask_good
; Read the whole file of node: Z=1 if its CRC is right. A = 0 also copies it to `store`.
; The same as fs_read, a block at a time.
fs_pass:
  STA dry
  CALL fs_rewind
pass_block:            ; X goes to 256, or to what is left in the last block
  LDA at1
  CMPM node + 16
  JZ pass_last
  LDI 0
  JMP pass_limit
pass_last:
  LDA node + 15
  JZ fs_check
pass_limit:
  STA limit
  LDA at1
  TAX
  LDAX node + 17
  STA fram_hi
  LDI 0
  STA fram_lo
  LDX 0
  LDA dry
  JNZ pass_dry
pass_byte:
  LDA fram_io
  STAPX store
  INX
  TXA
  CMPM limit
  JNZ pass_byte
pass_end:
  LDA limit
  JNZ fs_check         ; that was the last block
  CALL store_page
  LDA at1
  ADD 1
  STA at1
  JMP pass_block
pass_dry:
  LDA fram_io
  INX
  TXA
  CMPM limit
  JNZ pass_dry
  JMP pass_end
fs_check:              ; Z=1 if what was read has the CRC of node
  LDA crc1
  CMPM node + 47
  JNZ check_end
  LDA crc0
  CMPM node + 48
check_end:
  RET

; 16 text colours, low byte {green, blue} then red. 1 is the paper, 15 the ink.
colours:
  .byte 0,0,19,0,162,2,170,2,34,10,42,10,82,10,170,10
  .byte 85,5,95,5,245,5,255,5,85,15,95,15,245,15,255,15
; Generated by tools/font.py: characters 32 to 127.
font:
  .byte 0,0,0,0,0,0,0,0,16,16,16,16,16,0,16,0
  .byte 40,40,40,0,0,0,0,0,40,40,124,40,124,40,40,0
  .byte 16,60,80,56,20,120,16,0,96,100,8,16,32,76,12,0
  .byte 48,72,80,32,84,72,52,0,16,16,32,0,0,0,0,0
  .byte 8,16,32,32,32,16,8,0,32,16,8,8,8,16,32,0
  .byte 0,16,84,56,84,16,0,0,0,16,16,124,16,16,0,0
  .byte 0,0,0,0,48,16,32,0,0,0,0,124,0,0,0,0
  .byte 0,0,0,0,0,48,48,0,0,4,8,16,32,64,0,0
  .byte 56,68,76,84,100,68,56,0,16,48,16,16,16,16,56,0
  .byte 56,68,4,8,16,32,124,0,124,8,16,8,4,68,56,0
  .byte 8,24,40,72,124,8,8,0,124,64,120,4,4,68,56,0
  .byte 24,32,64,120,68,68,56,0,124,4,8,16,32,32,32,0
  .byte 56,68,68,56,68,68,56,0,56,68,68,60,4,8,48,0
  .byte 0,48,48,0,48,48,0,0,0,48,48,0,48,16,32,0
  .byte 8,16,32,64,32,16,8,0,0,0,124,0,124,0,0,0
  .byte 32,16,8,4,8,16,32,0,56,68,4,8,16,0,16,0
font1:
  .byte 56,68,4,52,84,84,56,0,56,68,68,124,68,68,68,0
  .byte 120,68,68,120,68,68,120,0,56,68,64,64,64,68,56,0
  .byte 120,68,68,68,68,68,120,0,124,64,64,120,64,64,124,0
  .byte 124,64,64,120,64,64,64,0,56,68,64,92,68,68,60,0
  .byte 68,68,68,124,68,68,68,0,56,16,16,16,16,16,56,0
  .byte 28,8,8,8,8,72,48,0,68,72,80,96,80,72,68,0
  .byte 64,64,64,64,64,64,124,0,68,108,84,84,68,68,68,0
  .byte 68,100,84,76,68,68,68,0,56,68,68,68,68,68,56,0
  .byte 120,68,68,120,64,64,64,0,56,68,68,68,84,72,52,0
  .byte 120,68,68,120,80,72,68,0,60,64,64,56,4,4,120,0
  .byte 124,16,16,16,16,16,16,0,68,68,68,68,68,68,56,0
  .byte 68,68,68,68,68,40,16,0,68,68,68,84,84,84,40,0
  .byte 68,68,40,16,40,68,68,0,68,68,40,16,16,16,16,0
  .byte 124,4,8,16,32,64,124,0,56,32,32,32,32,32,56,0
  .byte 0,64,32,16,8,4,0,0,56,8,8,8,8,8,56,0
  .byte 16,40,68,0,0,0,0,0,0,0,0,0,0,0,124,0
font2:
  .byte 32,16,8,0,0,0,0,0,0,0,56,4,60,68,60,0
  .byte 64,64,88,100,68,68,120,0,0,0,56,64,64,68,56,0
  .byte 4,4,52,76,68,68,60,0,0,0,56,68,124,64,56,0
  .byte 24,36,32,112,32,32,32,0,0,0,60,68,68,60,4,56
  .byte 64,64,88,100,68,68,68,0,16,0,48,16,16,16,56,0
  .byte 8,0,24,8,8,72,48,0,64,64,72,80,96,80,72,0
  .byte 48,16,16,16,16,16,56,0,0,0,104,84,84,68,68,0
  .byte 0,0,88,100,68,68,68,0,0,0,56,68,68,68,56,0
  .byte 0,0,120,68,68,120,64,64,0,0,60,68,68,60,4,4
  .byte 0,0,88,100,64,64,64,0,0,0,56,64,56,4,120,0
  .byte 32,32,112,32,32,36,24,0,0,0,68,68,68,76,52,0
  .byte 0,0,68,68,68,40,16,0,0,0,68,68,84,84,40,0
  .byte 0,0,68,40,16,40,68,0,0,0,68,68,68,60,4,56
  .byte 0,0,124,8,16,32,124,0,8,16,16,32,16,16,8,0
  .byte 16,16,16,16,16,16,16,0,32,16,16,8,16,16,32,0
  .byte 0,0,32,84,8,0,0,0,0,0,0,0,0,0,0,0
