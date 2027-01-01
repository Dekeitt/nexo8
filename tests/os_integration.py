"""Pin-level RX/TX OS transcript and stacks, with both RAM implementations."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import re
import tempfile
from soc_integration import BACKENDS, ROOT, SOURCES, run, compile_tb
from emulator.nexo8 import CPU
from emulator.nexo8_os import MonitorBus, drive
from tools.assemble import assemble
from tools.rom_image import rom_text
from tools.task import build
from test_storage import disk as written_disk


def normalize(data):
    return re.sub(rb"[0-9A-F]{4} ms \(hex, mod 65536\)", b"XXXX ms (hex, mod 65536)", data)


def screen(cells, scroll):
    """The 30 visible rows of text, checking the colour of every cell."""
    rows = [cells[(row + scroll // 8) % 32 * 64:][:40] for row in range(30)]
    assert {cell >> 8 for row in rows for cell in row} == {0x1F}
    return "\n".join("".join(chr(cell & 255) for cell in row).rstrip() for row in rows)


def session(app):
    """What is typed: every command, its errors, and a program loaded and run."""
    return (b"run\rhelp\rinfo\r\nmem\rtime\rhelx\x08p\rhelpX\r" + b"x"*32 +
              b"\rload\r\x00load\r" + bytes([len(app)]) + app + b"run\rls\rsave 0 persistent\radd 0 text\rstore hello\rcat 0\rcat hello\rls\r"
            b"del 0\rcat 0\rrun hello\rls\r"
            b"bg count\rbg count\rps\rkill 1\rkill 2\rps\rhalt\r")


# Counts milliseconds, without ever using more than its turn.
COUNT = "loop: LDI 1\n CALL 0x0018\n LDA count\n ADD 1\n STA count\n JMP loop\ncount: .byte 0\n"


def main():
    source=(ROOT/"os/nexoos.asm").read_text()
    image = assemble(source)
    # Only the opcode of each WFE changes: all addresses/firmware logic are otherwise identical.
    waits=source.count("  WFE")  # with and without background tasks, and two in `loadc`
    assert waits==4
    poll=assemble(source.replace("  WFE","  NOP"))
    assert len(poll)==len(image) and sum(a!=b for a,b in zip(poll,image))==waits
    app = assemble((ROOT/"os/apps/hello.asm").read_text(), origin=0x2100, max_size=255)
    script = session(app)
    count = build(COUNT)
    media = written_disk({"count": ("P", count)})
    cpu = CPU(MonitorBus(image,script,bytearray(media)))
    peak = drive(cpu)
    expected = normalize(bytes(cpu.bus.output))
    assert cpu.halted and cpu.sp == 0x4000
    vram = cpu.bus.gpu.vram
    picture = screen([vram[n] | vram[n + 1] << 8 for n in range(0, 4096, 2)], cpu.bus.gpu.reg[8])
    # What a person reads is the end of the serial transcript.
    assert picture.rstrip().endswith("nexo> ps\nFREE 1E00\nnexo> halt\nHALT")
    assert "1 3E00 count\n2 3D00 count\nFREE 1C00\n" in picture
    with tempfile.TemporaryDirectory() as d:
        d=Path(d); exe=d/"unit.vvp"; app_file=d/"app.hex"; disk_file=d/"disk.hex"
        disk_file.write_text("\n".join(f"{b:02x}" for b in media)+"\n",encoding="ascii")
        app_file.write_text("\n".join(f"{b:02x}" for b in app)+"\n",encoding="ascii")
        for unit in ("tb_uart_rx","tb_timer"):
            compile_tb(unit,exe)
            print(run(["vvp",str(exe)]).strip())
        def simulate(spram,mode,rom_image):
            rom_file,program=d/f"{mode}{spram}.hex",d/f"{mode}{spram}.vvp"
            rom_file.write_text(rom_text(rom_image),encoding="ascii")
            run(["iverilog","-g2012","-s","tb_os","-o",str(program),
                 f'-Ptb_os.ROM_FILE="{rom_file}"',f'-Ptb_os.APP_FILE="{app_file}"',
                 f"-Ptb_os.APP_LEN={len(app)}",f"-Ptb_os.USE_SPRAM={spram}",
                 f'-Ptb_os.DISK_FILE="{disk_file}"',f"-Ptb_os.COUNTER={(count[5]|count[6]<<8)-1}",
                 *SOURCES,"rtl/soc/tb_os.sv"])
            return run(["vvp",str(program)],timeout=170).splitlines()
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            jobs=[(spram,mode,pool.submit(simulate,spram,mode,rom_image))
                  for spram in BACKENDS for mode,rom_image in (("WFE",image),("POLL",poll))]
            for spram,mode,job in jobs:
                lines=job.result()
                actual=bytes(int(line.split()[1],16) for line in lines if line.startswith("RX "))
                assert normalize(actual)==expected,(spram,mode,actual,expected)
                cells=[int(line[2:],16) for line in lines if line.startswith("V ")]
                scroll=next(int(line.split()[1]) for line in lines if line.startswith("SCROLL "))
                assert screen(cells,scroll)==picture,(spram,mode,screen(cells,scroll),picture)
                disk=bytes(int(line[2:],16) for line in lines if line.startswith("F "))
                assert disk==cpu.bus.fram,(spram,mode,"FRAM contents")
                done=[line for line in lines if line.startswith("DONE ")]
                idle=[line for line in lines if line.startswith("IDLE ")]
                assert len(done)==len(idle)==1
                bc,br,cycles,retired,stack,count=map(int,done[0].split()[1:])
                window,sleep,ir,ops,wake=map(int,idle[0].split()[1:])
                assert count==len(actual) and stack==peak and window==12000
                if mode=="WFE": assert (sleep,ir,ops)==(12000,0,0)
                else: assert sleep==0 and ir>0 and ops>0
                assert 0<=wake<100, wake
                print(f"PASS OS {mode} SPRAM={spram}: {count} pin-level UART bytes, boot={bc} cycles, retired_at_prompt={br}, total_cycles={cycles}, retired={retired}, peak_stack={stack}B")
                print(f"BENCH {mode} SPRAM={spram}: idle_window={window}, sleeping={sleep}, retired={ir}, bus_transactions={ops}, rx_to_pop_cycles={wake}")
    print(f"PASS: NexoOS {len(image)}B ROM, app {len(app)}B, exact transcript, screen and FRAM except independently clocked timer")


if __name__=="__main__":
    main()
