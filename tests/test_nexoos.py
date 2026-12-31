from pathlib import Path
from collections import deque
import unittest
from emulator.nexo8 import CPU
from emulator.nexo8_os import MonitorBus, drive, PROMPT
from tools.assemble import assemble
from tools.upload_app import upload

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
        self.assertLess(len(ROM), 3072)
        self.assertEqual(ROM[0:21:3], bytes([0x30])*7)
        cpu = CPU(MonitorBus(ROM))
        peak = drive(cpu, prompt=True)
        self.assertEqual(cpu.bus.output, b"NexoOS 0.3\r\nnexo> ")
        self.assertLessEqual(peak, 256)

    def test_command_console(self):
        _,out = self.execute(b"run\rhelp\rinfo\r\nmem\rtime\rhelx\x08p\rhelpX\r" + b"x"*32 + b"\rhalt\r")
        self.assertIn(b"ERR no app\r\n",out)
        self.assertEqual(out.count(b"help info mem time load run halt\r\n"),2)
        self.assertIn(b"Nexo8 8-bit CPU; ROM 8KiB; RAM 8KiB",out)
        self.assertIn(b"FREE 7616B",out)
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
        if data==b"load\r":
            self.response.extend(b"load\r\nREADY\r\n")
        else:
            self.response.extend(bytes([data[0]^1]) if self.corrupt else data)
            if len(self.writes)==len(self.image)+2:
                self.response.extend(b"\r\nLOADED\r\n"+PROMPT)


class ProtocolTests(unittest.TestCase):
    def test_upload(self):
        port=FakeSerial(APP)
        self.assertEqual(upload(port,APP),len(APP))
        self.assertEqual(b"".join(port.writes[1:]),bytes([len(APP)])+APP)
    def test_mismatch_refused(self):
        with self.assertRaises(IOError):
            upload(FakeSerial(APP,True),APP)
    def test_bounds(self):
        for size in (0,256):
            with self.assertRaises(ValueError):
                upload(FakeSerial(b""),bytes(size))
