; NexoOS 0.2, original bare-metal ROM monitor. Keep the four ABI entries fixed.
  JMP boot
  JMP putc       ; 0003: A byte, returns A/X unchanged
  JMP getc       ; 0006: byte in A, C=1 success, C=0 RX error; preserves X
  JMP ticklo     ; 0009: snapshot milliseconds, A low
  JMP tickhi     ; 000c: A high from snapshot
  JMP unexpected_irq ; 000f: ROM IRQ vector (monitor runs with IE=0)
boot:
  CALL banner
prompt:
  DI
  LDI 1
  STA 0xff06     ; RX data/errors can wake WFE without IRQ
  CALL prompt_text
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
  CALL err_long
  JMP prompt
rx_error:
  LDI 3              ; clear sticky RX errors and flush FIFO
  STA 0xff03
  CALL err_rx
  JMP prompt

; Exact-length command dispatch.
dispatch:
check_help:
  TXA
  CMP 4
  JNZ next_help
  LDA 0x2000
  CMP 104
  JNZ next_help
  LDA 0x2001
  CMP 101
  JNZ next_help
  LDA 0x2002
  CMP 108
  JNZ next_help
  LDA 0x2003
  CMP 112
  JNZ next_help
  JMP do_help
next_help:
check_info:
  TXA
  CMP 4
  JNZ next_info
  LDA 0x2000
  CMP 105
  JNZ next_info
  LDA 0x2001
  CMP 110
  JNZ next_info
  LDA 0x2002
  CMP 102
  JNZ next_info
  LDA 0x2003
  CMP 111
  JNZ next_info
  JMP do_info
next_info:
check_mem:
  TXA
  CMP 3
  JNZ next_mem
  LDA 0x2000
  CMP 109
  JNZ next_mem
  LDA 0x2001
  CMP 101
  JNZ next_mem
  LDA 0x2002
  CMP 109
  JNZ next_mem
  JMP do_mem
next_mem:
check_time:
  TXA
  CMP 4
  JNZ next_time
  LDA 0x2000
  CMP 116
  JNZ next_time
  LDA 0x2001
  CMP 105
  JNZ next_time
  LDA 0x2002
  CMP 109
  JNZ next_time
  LDA 0x2003
  CMP 101
  JNZ next_time
  JMP do_time
next_time:
check_load:
  TXA
  CMP 4
  JNZ next_load
  LDA 0x2000
  CMP 108
  JNZ next_load
  LDA 0x2001
  CMP 111
  JNZ next_load
  LDA 0x2002
  CMP 97
  JNZ next_load
  LDA 0x2003
  CMP 100
  JNZ next_load
  JMP do_load
next_load:
check_run:
  TXA
  CMP 3
  JNZ next_run
  LDA 0x2000
  CMP 114
  JNZ next_run
  LDA 0x2001
  CMP 117
  JNZ next_run
  LDA 0x2002
  CMP 110
  JNZ next_run
  JMP do_run
next_run:
check_halt:
  TXA
  CMP 4
  JNZ next_halt
  LDA 0x2000
  CMP 104
  JNZ next_halt
  LDA 0x2001
  CMP 97
  JNZ next_halt
  LDA 0x2002
  CMP 108
  JNZ next_halt
  LDA 0x2003
  CMP 116
  JNZ next_halt
  JMP do_halt
next_halt:
  CALL err_cmd
  JMP prompt

do_help:
  CALL help_text
  JMP prompt
do_info:
  CALL info_text
  JMP prompt
do_mem:
  CALL mem_text
  JMP prompt
do_time:
  CALL ticklo
  STA 0x2022
  CALL tickhi
  CALL hexbyte
  LDA 0x2022
  CALL hexbyte
  CALL ms_text
  JMP prompt
do_load:
  LDI 0
  STA 0x2023          ; invalidate previous application
  CALL ready_text
  CALL getc
  JNC rx_error
  CMP 0
  JZ bad_load
  STA 0x2021          ; remaining bytes, 1..255
  CALL putc           ; echo length
  LDX 0
load_loop:
  CALL getc
  JNC rx_error
  STAX 0x2100
  LDAX 0x2100         ; exact RAM readback for host verification
  CALL putc
  INX
  LDA 0x2021
  SUB 1
  STA 0x2021
  JNZ load_loop
  LDI 1
  STA 0x2023
  CALL loaded_text
  JMP prompt
bad_load:
  CALL err_load
  JMP prompt
do_run:
  LDA 0x2023
  JZ no_app
  CALL 0x2100         ; trusted program, must RET
  JMP prompt
no_app:
  CALL err_app
  JMP prompt
do_halt:
  CALL halt_text
  HLT

putc:
  STA 0xff00
  RET
getc_wait:
  WFE              ; mask is RX, level sensitive: no check/sleep lost wakeup
getc:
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

banner:
  LDX 0
banner_loop:
  LDAX banner_data
  JZ banner_done
  STA 0xff00
  INX
  JMP banner_loop
banner_done:
  RET
banner_data:
  .ascii "NexoOS 0.2\r\n"
  .byte 0

prompt_text:
  LDX 0
prompt_text_loop:
  LDAX prompt_text_data
  JZ prompt_text_done
  STA 0xff00
  INX
  JMP prompt_text_loop
prompt_text_done:
  RET
prompt_text_data:
  .ascii "nexo> "
  .byte 0

help_text:
  LDX 0
help_text_loop:
  LDAX help_text_data
  JZ help_text_done
  STA 0xff00
  INX
  JMP help_text_loop
help_text_done:
  RET
help_text_data:
  .ascii "help info mem time load run halt\r\n"
  .byte 0

info_text:
  LDX 0
info_text_loop:
  LDAX info_text_data
  JZ info_text_done
  STA 0xff00
  INX
  JMP info_text_loop
info_text_done:
  RET
info_text_data:
  .ascii "Nexo8 8-bit CPU; ROM 8KiB; RAM 8KiB\r\n"
  .byte 0

mem_text:
  LDX 0
mem_text_loop:
  LDAX mem_text_data
  JZ mem_text_done
  STA 0xff00
  INX
  JMP mem_text_loop
mem_text_done:
  RET
mem_text_data:
  .ascii "SYS 64B APP 256B STACK 256B FREE 7616B\r\n"
  .byte 0

ms_text:
  LDX 0
ms_text_loop:
  LDAX ms_text_data
  JZ ms_text_done
  STA 0xff00
  INX
  JMP ms_text_loop
ms_text_done:
  RET
ms_text_data:
  .ascii " ms (hex, mod 65536)\r\n"
  .byte 0

ready_text:
  LDX 0
ready_text_loop:
  LDAX ready_text_data
  JZ ready_text_done
  STA 0xff00
  INX
  JMP ready_text_loop
ready_text_done:
  RET
ready_text_data:
  .ascii "READY\r\n"
  .byte 0

loaded_text:
  LDX 0
loaded_text_loop:
  LDAX loaded_text_data
  JZ loaded_text_done
  STA 0xff00
  INX
  JMP loaded_text_loop
loaded_text_done:
  RET
loaded_text_data:
  .ascii "\r\nLOADED\r\n"
  .byte 0

halt_text:
  LDX 0
halt_text_loop:
  LDAX halt_text_data
  JZ halt_text_done
  STA 0xff00
  INX
  JMP halt_text_loop
halt_text_done:
  RET
halt_text_data:
  .ascii "HALT\r\n"
  .byte 0

err_long:
  LDX 0
err_long_loop:
  LDAX err_long_data
  JZ err_long_done
  STA 0xff00
  INX
  JMP err_long_loop
err_long_done:
  RET
err_long_data:
  .ascii "ERR line too long\r\n"
  .byte 0

err_rx:
  LDX 0
err_rx_loop:
  LDAX err_rx_data
  JZ err_rx_done
  STA 0xff00
  INX
  JMP err_rx_loop
err_rx_done:
  RET
err_rx_data:
  .ascii "ERR RX; retry\r\n"
  .byte 0

err_cmd:
  LDX 0
err_cmd_loop:
  LDAX err_cmd_data
  JZ err_cmd_done
  STA 0xff00
  INX
  JMP err_cmd_loop
err_cmd_done:
  RET
err_cmd_data:
  .ascii "ERR command\r\n"
  .byte 0

err_load:
  LDX 0
err_load_loop:
  LDAX err_load_data
  JZ err_load_done
  STA 0xff00
  INX
  JMP err_load_loop
err_load_done:
  RET
err_load_data:
  .ascii "ERR length\r\n"
  .byte 0

err_app:
  LDX 0
err_app_loop:
  LDAX err_app_data
  JZ err_app_done
  STA 0xff00
  INX
  JMP err_app_loop
err_app_done:
  RET
err_app_data:
  .ascii "ERR no app\r\n"
  .byte 0
