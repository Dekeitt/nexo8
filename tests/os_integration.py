"""Pin-level RX/TX OS transcript and stacks, with both RAM implementations."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import re
import tempfile
from soc_integration import ROOT, SOURCES, run, compile_tb
from emulator.nexo8 import CPU
from emulator.nexo8_os import MonitorBus, drive
from tools.assemble import assemble
from tools.rom_image import rom_text


def normalize(data):
    data = re.sub(rb"[0-9A-F]{4} ms \(hex, mod 65536\)", b"XXXX ms (hex, mod 65536)", data)
    return re.sub(rb"(?m)^(0[03]):[0-9A-F]{2}:[0-9A-F]{2}\r$", rb"\1:XX:XX\r", data)


def screen(cells, scroll):
    """The 30 visible rows of text, checking the colour of every cell."""
    rows = [cells[(row + scroll // 8) % 32 * 64:][:40] for row in range(30)]
    assert {cell >> 8 for row in rows for cell in row} == {0x1F}
    text = "\n".join("".join(chr(cell & 255) for cell in row).rstrip() for row in rows)
    return re.sub(r"(?m)^(0[03]):[0-9A-F]{2}:[0-9A-F]{2}$", r"\1:XX:XX", text)


def session(app):
    """What is typed: every command, its errors, and a program loaded and run."""
    return (b"run\rhelp\rinfo\r\nmem\rtime\rhelx\x08p\rhelpX\r" + b"x"*32 +
              b"\rload\r\x00load\r" + bytes([len(app)]) + app + b"run\rls\rsave 0 persistent\radd 0 text\rstore hello\rcat 0\rcat hello\rls\r"
            b"del 0\rcat 0\rrun hello\rls\rjobs 3\rjobs 0\rhalt\r")


def main():
    source=(ROOT/"os/nexoos.asm").read_text()
    image = assemble(source)
    # One-byte change only: all addresses/firmware logic are otherwise identical.
    assert source.count("  WFE ")==1
    poll=assemble(source.replace("  WFE ","  NOP "))
    assert len(poll)==len(image) and sum(a!=b for a,b in zip(poll,image))==1
    app = assemble((ROOT/"os/apps/hello.asm").read_text(), origin=0x2100, max_size=255)
    script = session(app)
    cpu = CPU(MonitorBus(image,script))
    peak = drive(cpu)
    expected = normalize(bytes(cpu.bus.output))
    assert cpu.halted and cpu.sp == 0x4000
    vram = cpu.bus.gpu.vram
    picture = screen([vram[n] | vram[n + 1] << 8 for n in range(0, 4096, 2)], cpu.bus.gpu.reg[8])
    # What a person reads is the end of the serial transcript.
    assert picture.rstrip().endswith("nexo> halt\nHALT") and "nexo> jobs 0\n00:XX:XX" in picture
    with tempfile.TemporaryDirectory() as d:
        d=Path(d); exe=d/"unit.vvp"; app_file=d/"app.hex"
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
                 *SOURCES,"rtl/soc/tb_os.sv"])
            return run(["vvp",str(program)],timeout=170).splitlines()
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            jobs=[(spram,mode,pool.submit(simulate,spram,mode,rom_image))
                  for spram in (0,1) for mode,rom_image in (("WFE",image),("POLL",poll))]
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
    print(f"PASS: NexoOS {len(image)}B ROM, app {len(app)}B, exact transcript, screen and FRAM except independently clocked timer and job counters")


if __name__=="__main__":
    main()
