"""Directed and random precise IRQ, real timer event loop and memory-mapped events."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import random
import tempfile
from soc_integration import BACKENDS,ROOT,SOURCES,run
from test_events import CPU_PROGRAM
from emulator.nexo8 import Bus,CPU
from tools.assemble import assemble
from tools.rom_image import rom_text


class SampledBus(Bus):
    """Shows the emulator the event line that the core sampled."""
    cpu=None
    line=False

    @property
    def event_pending(self):
        return self.cpu.sleeping or self.line # only an event ends WFE


def random_program(rng,compact):
    """Random main program and handler; the handler ends in IRET."""
    simple=["INX","TAX","TXA","TSX","NOP","LDI {i}","LDX {i}","ADD {i}","ADC {i}","SUB {i}","AND {i}",
            "OR {i}","XOR {i}","CMP {i}","LDA {m}","STA {m}","LDAX {m}","STAX {w}","ADDM {m}",
            "ADCM {m}","SUBM {m}","CMPM {m}","LDAP {p}","STAP {p}","LDAPX {p}","STAPX {p}","PUSH\n POP","CALL sub","EI"]
    def line(ops):
        return " "+rng.choice(ops).format(i=rng.randrange(256),m=hex(0x2000+rng.randrange(64)),w=hex(0x2100+rng.randrange(64)),p=hex(0x20f8+2*rng.randrange(4)))
    def block(prefix,count,ops):
        out=[]
        for n in range(count):
            if rng.random()<.15:
                out.append(f" {rng.choice(['JZ','JNZ','JC','JNC','JMP'])} {prefix}{n}\n"
                           f"{line(simple)}\n{prefix}{n}:")
            else: out.append(line(ops))
        return out
    text=[" JMP main"]+[" NOP"]*12+[".compact"]*compact+["irq:"]
    text+=block("h",rng.randrange(1,8),simple+["WFE"]*(rng.random()<.3))+[" IRET","sub:"]
    text+=block("s",rng.randrange(3),[op for op in simple if op!="CALL sub"])+[" RET","main:"]
    for n in range(4): text+=[f" LDI {64*n}",f" STA {0x20f8+2*n}"," LDI 0x22",f" STA {0x20f9+2*n}"]
    text+=[" EI","again:"]
    text+=block("m",40,simple+["EI","WFE","DI"])+[" JMP again"]
    return assemble("\n".join(text)+"\n")


def check_random(exe,rom,image,seed):
    lines=run(["vvp",str(exe),f"+ROM={rom}",f"+SEED={seed}"]).splitlines()
    cpu=CPU(SampledBus(image)); cpu.bus.cpu=cpu; entries=0
    traces=[line.split()[1:] for line in lines if line.startswith("R ")]
    for n,trace in enumerate(traces):
        cpu.bus.line=trace[-1]=="1"
        shadow=cpu.shadow
        cpu.step()
        entries+=cpu.shadow is not None and cpu.shadow is not shadow
        expected=(cpu.pc,cpu.sp,cpu.a,cpu.x,cpu.z,cpu.c,cpu.irq_enabled,cpu.irq_active)
        actual=tuple(int(v,16) for v in trace[:-1])
        assert actual==expected,(seed,n,actual,expected)
    ram=bytes(int(v,16) for line in lines if line.startswith("M ") for v in line.split()[1:])
    assert ram==bytes(cpu.bus.ram[:1024]),(seed,"RAM")
    return len(traces),entries


def random_interrupts(tmp,count=200):
    exe=tmp/"random.vvp"
    run(["iverilog","-g2012","-s","tb_cpu_irq","-o",str(exe),
         "rtl/alu.sv","rtl/cpu.sv","rtl/tb_cpu_irq.sv"])
    def one(seed):
        image=random_program(random.Random(seed),seed%2); rom=tmp/f"random{seed}.hex"
        rom.write_text(rom_text(image),encoding="ascii")
        return check_random(exe,rom,image,seed)
    with ThreadPoolExecutor(os.cpu_count()) as pool: results=list(pool.map(one,range(1,count+1)))
    retired,entries=map(sum,zip(*results))
    assert entries>10*count and retired>100*count,(retired,entries)
    print(f"PASS: {count} random programs, {entries} interrupts at random times, {retired} retirements equal to the emulator")


def main():
    with tempfile.TemporaryDirectory() as d:
        d=Path(d); random_interrupts(d); rom=d/"irq.hex"; exe=d/"event.vvp"
        rom.write_text(rom_text(assemble(CPU_PROGRAM)),encoding="ascii")
        run(["iverilog","-g2012","-s","tb_cpu_events","-o",str(exe),
             f'-Ptb_cpu_events.ROM_FILE="{rom}"',"rtl/alu.sv","rtl/cpu.sv","rtl/tb_cpu_events.sv"])
        print(run(["vvp",str(exe)]).strip())
        rom.write_text(rom_text(assemble((ROOT/"firmware/irq_timer.asm").read_text())),encoding="ascii")
        for spram in BACKENDS:
            run(["iverilog","-g2012","-s","tb_irq_timer","-o",str(exe),f'-Ptb_irq_timer.ROM_FILE="{rom}"',
                 f"-Ptb_irq_timer.USE_SPRAM={spram}",*SOURCES,"rtl/soc/tb_irq_timer.sv"])
            print(run(["vvp",str(exe)]).strip())

if __name__=="__main__": main()
