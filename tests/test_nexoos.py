from pathlib import Path
from collections import deque
import random
import unittest
from emulator.nexo8 import CPU
from emulator.nexo8_os import MonitorBus, drive, PROMPT
from tools.assemble import assemble
from tools.font import source as font_source
from tools.upload_app import read_until, upload

ROOT = Path(__file__).resolve().parents[1]
ROM = assemble((ROOT/"os/nexoos.asm").read_text())
APP = assemble((ROOT/"os/apps/hello.asm").read_text(), origin=0x2100, max_size=255)


class MonitorTests(unittest.TestCase):
    def execute(self, script):
        cpu = CPU(MonitorBus(ROM, script))
        peak = drive(cpu)
        self.assertTrue(cpu.halted)
        self.assertEqual(cpu.sp, 0x4000)
        self.assertLessEqual(peak, 256)
        return cpu, bytes(cpu.bus.output)

    def test_budget_and_abi(self):
        self.assertLess(len(ROM), 5120)
        self.assertEqual(ROM[0:24:3], bytes([0x30])*8)
        cpu = CPU(MonitorBus(ROM))
        peak = drive(cpu, prompt=True)
        self.assertEqual(cpu.bus.output, b"NexoOS 0.6\r\nnexo> ")
        self.assertLessEqual(peak, 256)

    def test_command_console(self):
        _,out = self.execute(b"run\rhelp\rinfo\r\nmem\rtime\rhelx\x08p\rhelpX\r" + b"x"*32 + b"\rhalt\r")
        self.assertIn(b"ERR no app\r\n",out)
        self.assertEqual(out.count(b"help info mem time cls halt jobs [0-3]\r\n"),2)
        self.assertIn(b"Nexo8 8-bit CPU; ROM 8KiB; RAM 8KiB",out)
        self.assertIn(b"APP 7680B",out)
        self.assertRegex(out,rb"[0-9A-F]{4} ms \(hex, mod 65536\)")
        self.assertIn(b"ERR command\r\n",out)
        self.assertIn(b"ERR line too long\r\n",out)
        self.assertTrue(out.endswith(b"HALT\r\n"))

    def test_load_and_run(self):
        cpu,out=self.execute(b"load\r\x00load\r"+bytes([len(APP)])+APP+b"run\rhalt\r")
        self.assertIn(b"ERR length\r\n",out)
        self.assertIn(b"READY\r\n"+bytes([len(APP)])+APP+b"\r\nLOADED\r\n",out)
        self.assertIn(b"HELLO APP\r\n",out)
        self.assertEqual(cpu.bus.ram[0x100:0x100+len(APP)],APP)

    def test_maximum_load_and_invalidation(self):
        image = b"\x36" + bytes(range(254))  # RET followed by arbitrary unused bytes
        cpu,out = self.execute(b"load\r"+bytes([255])+image+b"run\rload\r\x00run\rhalt\r")
        self.assertIn(b"READY\r\n\xff"+image+b"\r\nLOADED\r\n",out)
        self.assertIn(b"ERR length\r\nnexo> run\r\nERR no app\r\n",out)
        self.assertEqual(cpu.bus.ram[0x100:0x1ff],image)
        self.assertEqual(cpu.bus.ram[0x1ff],0)

    def test_origin(self):
        self.assertEqual(assemble("JMP label\nlabel: RET",origin=0x2100,max_size=255),b"\x30\x03\x21\x36")
        with self.assertRaises(ValueError):
            assemble(".byte 1,2",origin=0x2100,max_size=1)


def screen(cpu):
    """The 30 rows of the text screen, as displayed."""
    vram, scroll = cpu.bus.gpu.vram, cpu.bus.gpu.reg[8] // 8
    return [bytes(vram[(row + scroll) % 32 * 128:][:80:2]).decode("ascii").rstrip()
            for row in range(30)]


class ScreenTests(unittest.TestCase):
    def run_app(self, source, after=b""):
        app = assemble(source, origin=0x2100, max_size=255)
        cpu = CPU(MonitorBus(ROM, b"load\r" + bytes([len(app)]) + app + b"run\r" + after + b"halt\r"))
        drive(cpu)
        return cpu

    def test_font_is_the_generated_one(self):
        self.assertTrue((ROOT/"os/nexoos.asm").read_text().endswith(
            "font2:\n" + "".join(font_source().splitlines(True)[32:])))

    def test_long_line_wraps_and_backspace_stops_at_the_margin(self):
        cpu = self.run_app(" CALL 0x0015\n LDX 0\nk: TXA\n ADD 48\n CALL 0x0003\n INX\n TXA\n"
                           " CMP 45\n JNZ k\n LDX 0\nb: LDI 8\n CALL 0x0003\n INX\n TXA\n"
                           " CMP 9\n JNZ b\n LDI 33\n CALL 0x0003\n RET\n")
        digits = "".join(chr(48 + n) for n in range(45))
        self.assertEqual(screen(cpu)[:3], [digits[:40], "!nexo> halt", "HALT"])

    def test_scroll_keeps_the_last_rows(self):
        cpu = CPU(MonitorBus(ROM, b"mem\r" * 50 + b"cat 0\rhalt\r"))
        drive(cpu)
        text = bytes(cpu.bus.output).decode().replace("\r", "").split("\n")
        self.assertEqual(screen(cpu), text[-30:])
        self.assertNotEqual(cpu.bus.gpu.reg[8], 0)

    def test_cls_recovers_from_any_video_state(self):
        rng = random.Random(4)
        wreck = "".join(f" LDI {rng.randrange(256)}\n STA {0xfe00 + r}\n"
                        for r in (*range(0, 13), 15, 16, 17, 18, 22, 23, 24, 26, 27, 28, 29))
        # Damages the font and the map too, with a fill.
        wreck += " LDI 0\n STA 0xfe19\n LDI 1\n STA 0xfe1e\n RET\n"
        cpu = self.run_app(wreck, b"cls\rinfo\r")
        clean = CPU(MonitorBus(ROM, b"cls\rinfo\rhalt\r"))
        drive(clean)
        self.assertEqual(screen(cpu), screen(clean))
        self.assertEqual(screen(cpu)[0], "nexo> info")
        self.assertEqual(cpu.bus.gpu.render(), clean.bus.gpu.render())
        self.assertFalse(cpu.bus.gpu.event_pending)


class FakeSerial:
    def __init__(self, image, corrupt=False):
        self.image=image
        self.response=deque(PROMPT)
        self.writes=[]
        self.corrupt=corrupt
    def read(self,n):
        return bytes(self.response.popleft() for _ in range(min(n,len(self.response))))
    def write(self,data):
        self.writes.append(data)
        if data in (b"load\r",b"loadw\r"):
            self.response.extend(data+b"\nREADY\r\n")
        else:
            self.response.extend(bytes([data[0]^1]) if self.corrupt else data)
            if len(self.writes)==len(self.image)+(2 if len(self.image)<256 else 3):
                self.response.extend(b"\r\nLOADED\r\n"+PROMPT)


class MonitorSerial:
    """The real monitor at the other end of the cable."""
    def __init__(self):
        self.cpu, self.seen = CPU(MonitorBus(ROM)), 0
    def read(self, n):
        output = self.cpu.bus.output
        for _ in range(100_000):
            if len(output) >= self.seen + n:
                break
            self.cpu.step()
        data = bytes(output[self.seen:self.seen + n])
        self.seen += len(data)
        return data
    def write(self, data):
        self.cpu.bus.incoming.extend(data)


class ProtocolTests(unittest.TestCase):
    def test_upload_and_store_in_the_monitor(self):
        for image in (APP, APP + bytes(300)):
            port = MonitorSerial()
            upload(port, image, "hello")
            port.write(b"run hello\r")
            self.assertIn(b"\r\nHELLO APP\r\n", read_until(port, PROMPT))
        for name in ("", "a b", "x" * 13, "\u00f1"):
            with self.assertRaises(ValueError):
                upload(MonitorSerial(), APP, name)
    def test_upload(self):
        port=FakeSerial(APP)
        self.assertEqual(upload(port,APP),len(APP))
        self.assertEqual(b"".join(port.writes[1:]),bytes([len(APP)])+APP)
    def test_long_upload(self):
        image=bytes(n%251 for n in range(1000)); port=FakeSerial(image)
        self.assertEqual(upload(port,image),1000)
        self.assertEqual(b"".join(port.writes),b"loadw\r"+bytes([0xe8,3])+image)
    def test_mismatch_refused(self):
        with self.assertRaises(IOError):
            upload(FakeSerial(APP,True),APP)
    def test_bounds(self):
        for size in (0,7681):
            with self.assertRaises(ValueError):
                upload(FakeSerial(b""),bytes(size))
