; NexoOS 0.5, original bare-metal ROM monitor. Keep the ABI entries fixed.
  JMP boot
  JMP putc       ; 0003: A byte, returns A/X unchanged
  JMP getc       ; 0006: byte in A, C=1 success, C=0 RX error; preserves X
  JMP ticklo     ; 0009: snapshot milliseconds, A low
  JMP tickhi     ; 000c: A high from snapshot
  JMP unexpected_irq ; 000f: ROM IRQ vector (monitor runs with IE=0)
  JMP schedule    ; 0012: cooperative yield; preserves X, clobbers A/flags
  JMP cls         ; 0015: restore the text screen and clear it; clobbers A/X/flags
.compact           ; the vectors above are 3 bytes each, the rest may take short forms
boot:
  CALL cls
  LDX banner - text1
  CALL print1
prompt:
  DI
  LDI 0
  STA 0xfe0f       ; an application may have left video events on
  LDA jobmask
  JZ prompt_rx
  LDI 3
  JMP prompt_mask
prompt_rx:
  LDI 1
prompt_mask:
  STA 0xff06     ; RX always wakes; timer only with enabled jobs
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
  .byte 3
  .ascii "run"
  .byte 0
  .word do_run
  .byte 4
  .ascii "halt"
  .byte 0
  .word do_halt
  .byte 4
  .ascii "jobs"
  .byte 0
  .word jobs_show
  .byte 6
  .ascii "jobs "
  .byte 0
  .word jobs_set
  .byte 255
  .ascii "save "
  .byte 0
  .word save_parse
  .byte 5
  .ascii "cat "
  .byte 0
  .word cat_parse
  .byte 5
  .ascii "del "
  .byte 0
  .word del_parse
  .byte 2
  .ascii "ls"
  .byte 0
  .word fs_ls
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
  LDX help_text - text0
  CALL print0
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
  LDA left1
  CMP 0x1e
  JNC load_copier
  JNZ bad_load
  LDA 0x2021
  JNZ bad_load
load_copier:          ; there are no pointers: the store is a routine in RAM whose
  LDX 0               ; page is patched
load_copy:
  LDAX copier
  STAX store
  INX
  TXA
  CMP 7
  JNZ load_copy
  LDX 0
load_loop:
  CALL getc
  JNC rx_error
  CALL store          ; exact RAM readback for host verification
  CALL putc
  INX
  JNZ load_count
  LDA store + 2
  ADD 1
  STA store + 2
  STA store + 5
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
  LDI 1
  STA 0x2023
  LDX loaded_text - text1
  CALL print1
  JMP prompt
copier:
  STAX 0x2100
  LDAX 0x2100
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
  STA 0xfe1c        ; the block mover writes the cell: it takes a 16-bit address,
  LDI 0x1f          ; and this CPU has no pointers
  STA 0xfe1d
  LDA vcur
  STA 0xfe16
  LDA vcur1
  STA 0xfe17
  LDI 1
  STA 0xfe18
  STA 0xfe19
  STA 0xfe1e
  LDA vcur
  ADD 2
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
getc_wait:
  WFE              ; mask is RX, level sensitive: no check/sleep lost wakeup
getc:
  CALL schedule     ; bounded cooperative service, preserves X
  LDA 0xff01
  AND 14            ; RX available or either sticky error; ignore TX-ready
  JZ getc_wait
  CMP 2             ; data available with no error
  JNZ getc_error
  LDA 0xff02
  CMP 0             ; carry set for any received byte
  RET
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

; Messages, printed by offset. X only reaches 256 bytes, hence two tables.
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
text0:
help_text:
  .ascii "help info mem time load loadw run halt\r\njobs [0-3] | save 0/1 text | cat 0/1\r\ndel 0/1 | ls | cls\r\n"
  .byte 0
info_text:
  .ascii "Nexo8 8-bit CPU; ROM 8KiB; RAM 8KiB\r\nVIDEO 32KiB\r\n"
  .byte 0
mem_text:
  .ascii "SYS 64B VARS 192B APP 7680B STACK 256B\r\n"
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
missing_text:
  .ascii "ERR empty\r\n"
  .byte 0
err_cmd:
  .ascii "ERR command\r\n"
  .byte 0
storage_error:
  .ascii "ERR storage\r\n"
  .byte 0
banner:
  .ascii "NexoOS 0.5\r\n"
  .byte 0
err_load:
  .ascii "ERR length\r\n"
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
saved_text:
  .ascii "OK\r\n"
  .byte 0

; M3.3: all state remains in the existing 64-byte system reserve.
jobmask = 0x2024
job0 = 0x2025
job1 = 0x2026
slot = 0x2027
active = 0x2028
agen = 0x2029
alen = 0x202a
candidate = 0x202b
cgen = 0x202c
clen = 0x202d
crc = 0x202e
crc_bits = 0x202f
target = 0x2031
newgen = 0x2032
newlen = 0x2033
newcrc = 0x2034
; Text screen: next cell, row on screen, scroll, character in putc.
vcur = 0x2035
vcur1 = 0x2036
vrow = 0x2037
vscrolly = 0x2038
vchar = 0x2039
; Command search: line length, position in line and table, character sought.
length = 0x203a
line_at = 0x203b
table_at = 0x203c
wanted = 0x203d
; Loader: high byte of the remaining length, and its routine in RAM (7 bytes).
left1 = 0x203e
store = 0x2040
fram_lo = 0xff08
fram_hi = 0xff09
fram_io = 0xff0a

; Fixed two-job cooperative dispatcher. One invocation of each enabled
; handler per acknowledged (possibly coalesced) timer event. No private stacks,
; IRQ enable or preemption. Handlers return quickly and preserve X.
schedule:
  LDA jobmask
  JZ schedule_done
  LDA 0xff07
  AND 2
  JZ schedule_done
  STA 0xff07
  LDA jobmask
  AND 1
  JZ schedule_second
  CALL task0
schedule_second:
  LDA jobmask
  AND 2
  JZ schedule_done
  CALL task1
schedule_done:
  RET
task0:
  LDA job0
  ADD 1
  STA job0
  RET
task1:
  LDA job1
  ADD 1
  STA job1
  RET

jobs_set:
  LDA 0x2005
  SUB 48
  CMP 4
  JC bad_command
  STA jobmask
  LDI 2
  STA 0xff07           ; discard stale timer notification on reconfiguration
jobs_show:
  LDA jobmask
  CALL hexbyte
  LDI 58
  CALL putc
  LDA job0
  CALL hexbyte
  LDI 58
  CALL putc
  LDA job1
  CALL hexbyte
  CALL newline
  JMP prompt

; Files 0 and 1 occupy 64 bytes each. Two 32-byte banks per file.
; Bank: A5 commit marker, generation, length (0=tombstone, 1..24),
; ASCII payload, CRC-8/ATM over generation + length + payload.
; Scan both banks for each operation; no RAM cache or format required.
save_parse:
  LDA 0x2006
  CMP 32
  JNZ bad_command
  LDA length
  SUB 7
  JNC bad_command
  JZ bad_command
  STA newlen
  LDA 0x2005
  CALL fs_slot
  JNC bad_command
  JMP fs_write
cat_parse:
  LDA 0x2004
  CALL fs_slot
  JNC bad_command
  CALL fs_find
  LDA alen
  JZ fs_missing
  LDA active
  ADD 3
  CALL fs_seek
  LDX 0
fs_cat_loop:
  LDA fram_io
  CALL putc
  INX
  TXA
  CMPM alen
  JNC fs_cat_loop
  CALL newline
  JMP prompt
del_parse:
  LDA 0x2004
  CALL fs_slot
  JNC bad_command
  LDI 0
  STA newlen
  JMP fs_write
fs_missing:
  LDX missing_text - text1
  CALL print1
  JMP prompt

fs_slot:
  CMP 48
  JZ fs_slot0
  CMP 49
  JNZ fs_badslot
  LDI 64
  JMP fs_slot_ok
fs_slot0:
  LDI 0
fs_slot_ok:
  STA slot
  CMP 0
  RET
fs_badslot:
  LDI 0
  CMP 1
  RET

fs_ls:
  LDI 0
  STA slot
  CALL fs_find
  LDI 48
  CALL putc
  LDI 58
  CALL putc
  LDA alen
  CALL hexbyte
  LDI 32
  CALL putc
  LDI 64
  STA slot
  CALL fs_find
  LDI 49
  CALL putc
  LDI 58
  CALL putc
  LDA alen
  CALL hexbyte
  CALL newline
  JMP prompt

fs_seek:               ; A = byte offset in first 128B of FRAM
  STA fram_lo
  LDI 0
  STA fram_hi
  RET

fs_find:
  LDI 255
  STA active
  LDI 0
  STA alen
  STA agen
  LDA slot
  STA candidate
  CALL fs_consider
  LDA slot
  ADD 32
  STA candidate
  CALL fs_consider
  RET
fs_consider:
  CALL fs_validate
  JNC fs_consider_done
  LDA active
  CMP 255
  JZ fs_choose
  LDA cgen
  SUBM agen
  JZ fs_consider_done
  CMP 128
  JC fs_consider_done
fs_choose:
  LDA candidate
  STA active
  LDA cgen
  STA agen
  LDA clen
  STA alen
fs_consider_done:
  RET

fs_validate:
  LDA candidate
  CALL fs_seek
  LDA fram_io
  CMP 0xa5
  JNZ fs_invalid
fs_body:               ; pointer at generation, even for an uncommitted bank
  LDI 0
  STA crc
  LDA fram_io
  STA cgen
  CALL crc_add
  LDA fram_io
  STA clen
  CMP 25
  JC fs_invalid
  LDA clen
  CALL crc_add
  LDX 0
fs_read_loop:
  TXA
  CMPM clen
  JC fs_read_crc
  LDA fram_io
  CALL crc_add
  INX
  JMP fs_read_loop
fs_read_crc:
  LDA fram_io
  CMPM crc
  JNZ fs_invalid
  CMP 0
  RET
fs_invalid:
  LDI 0
  CMP 1
  RET

crc_add:               ; CRC-8/ATM (poly 07, init 00, no reflection)
  XORM crc
  STA crc
  LDI 8
  STA crc_bits
crc_loop:
  LDA crc
  ADDM crc
  JNC crc_store
  XOR 7
crc_store:
  STA crc
  LDA crc_bits
  SUB 1
  STA crc_bits
  JNZ crc_loop
  RET

fs_write:
  CALL fs_find
  LDA active
  CMP 255
  JNZ fs_has_active
  LDA slot
  STA target
  LDI 0
  JMP fs_next_gen
fs_has_active:
  XOR 32
  STA target
  LDA agen
  ADD 1
fs_next_gen:
  STA newgen
  LDA target
  CALL fs_seek
  LDI 0
  STA fram_io          ; invalidate target first, leave active untouched
  LDA target
  CALL fs_seek
  LDA fram_io
  CMP 0
  JNZ fs_io_error
  LDI 0
  STA crc
  LDA newgen
  STA fram_io
  CALL crc_add
  LDA newlen
  STA fram_io
  CALL crc_add
  LDX 0
fs_write_loop:
  TXA
  CMPM newlen
  JC fs_write_crc
  LDAX 0x2007
  STA fram_io
  CALL crc_add
  INX
  JMP fs_write_loop
fs_write_crc:
  LDA crc
  STA newcrc
  STA fram_io
  LDA target
  ADD 1
  CALL fs_seek
  CALL fs_body         ; read-back before commit
  JNC fs_io_error
  CALL fs_compare
  JNC fs_io_error
  LDA target
  ADD 3
  CALL fs_seek
  LDX 0
fs_exact_loop:
  TXA
  CMPM newlen
  JC fs_commit
  LDAX 0x2007
  CMPM fram_io
  JNZ fs_io_error
  INX
  JMP fs_exact_loop
fs_commit:
  LDA target
  CALL fs_seek
  LDI 0xa5
  STA fram_io          ; single commit byte, written last
  LDA target
  STA candidate
  CALL fs_validate
  JNC fs_io_error
  CALL fs_compare
  JNC fs_io_error
  LDX saved_text - text1
  CALL print1
  JMP prompt
fs_compare:
  LDA cgen
  CMPM newgen
  JNZ fs_invalid
  LDA clen
  CMPM newlen
  JNZ fs_invalid
  LDA crc
  CMPM newcrc
  JNZ fs_invalid
  CMP 0
  RET
fs_io_error:
  LDX storage_error - text1
  CALL print1
  JMP prompt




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
