from pathlib import Path
import random
import unittest
from emulator.nexo8 import CPU
from emulator.nexo8_os import MonitorBus, drive, PROMPT
from tools.assemble import assemble
from tools.font import source as font_source
from tools.upload_app import fast_baud, load_command, read_until, upload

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
        self.assertEqual(ROM[0:39:3], bytes([0x30])*13)
        cpu = CPU(MonitorBus(ROM))
        peak = drive(cpu, prompt=True)
        self.assertEqual(cpu.bus.output, b"NexoOS 0.8\r\nnexo> ")
        self.assertLessEqual(peak, 256)

    def test_command_console(self):
        _,out = self.execute(b"run\rhelp\rinfo\r\nmem\rtime\rhelx\x08p\rhelpX\r" + b"x"*32 + b"\rhalt\r")
        self.assertIn(b"ERR no app\r\n",out)
        self.assertEqual(out.count(b"help info mem time cls fast slow halt\r\n"),2)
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


class MonitorSerial:
    """The real monitor at the other end of the cable, which changes `damage` on the way."""
    def __init__(self, damage=lambda data: data, pll=66):
        self.cpu, self.seen, self.damage = CPU(MonitorBus(ROM)), 0, damage
        self.cpu.bus.uart_last, self.pll, self.baudrate, self.used = round(187_500 * (pll + 1) / 115_200) - 1, pll, 115200, set()
        self.steps = 0
    def read(self, n):
        bus = self.cpu.bus
        for _ in range(100_000):
            if len(bus.output) >= self.seen + n:
                break
            self.cpu.step()
            self.steps += 1
            bus.update_ticks(self.steps // 100)
        data = bytes(bus.output[self.seen:self.seen + n])
        self.seen += len(data)
        return data if self.agreed() else bytes(len(data))
    def agreed(self):
        rate = 187_500 * (self.pll + 1) / (self.cpu.bus.uart_last + 1)
        return abs(self.baudrate / rate - 1) < 0.02
    def write(self, data):
        self.used.add(self.baudrate)
        self.cpu.bus.incoming.extend(self.damage(data) if self.agreed() else bytes(len(data)))
    def reset_input_buffer(self):
        while self.read(1):
            pass


class ProtocolTests(unittest.TestCase):
    def test_upload_and_store(self):
        rng = random.Random(7)
        for image in (APP, APP + rng.randbytes(300), APP + rng.randbytes(7680 - len(APP))):
            for pll, baud in ((66, None), (66, fast_baud()), (87, fast_baud(87))):
                port = MonitorSerial(pll=pll)
                self.assertEqual(upload(port, image, "hello", baud), len(image))
                self.assertEqual(port.cpu.bus.ram[0x100:0x100 + len(image)], image)
                self.assertEqual(port.used, {115200, baud or 115200})
                self.assertEqual(port.baudrate, 115200)
                port.write(b"run hello\r")
                self.assertIn(b"\r\nHELLO APP\r\n", read_until(port, PROMPT))
        for name in ("", "a b", "x" * 13, "\u00f1"):
            with self.assertRaises(ValueError):
                upload(MonitorSerial(), APP, name)

    def test_sizes(self):
        for size in (1, 255, 256, 257, 511, 512, 513, 7679):
            image, port = bytes((n * 7 + n // 256 + 1) & 255 for n in range(size)), MonitorSerial()
            upload(port, image)
            self.assertEqual(port.cpu.bus.ram[0x100:0x1f00], image + bytes(0x1e00 - size))

    def test_damage_is_refused(self):
        """Any byte changed, lost or repeated, and a cable that goes: back to the prompt, and nothing to run."""
        image = APP + bytes(300)
        whole = len(load_command(image)) - len(b"loadc\r")
        for at in (0, 1, 2, 3, 30, 257, 258, whole - 3, whole - 2, whole - 1):
            for change in (lambda d: d[:at] + bytes([d[at] ^ 1]) + d[at + 1:], lambda d: d[:at] + d[at + 1:],
                           lambda d: d[:at] + d[at:at + 1] + d[at:], lambda d: d[:at]):
                port = MonitorSerial()
                repeated_end = len(change(bytes(whole))) > whole and at == whole - 1
                if repeated_end or change(load_command(image)[6:]) == load_command(image)[6:]:
                    continue  # one byte too many after the end is a key for the console
                upload(port, APP)  # which a failed load must not leave there to run
                port.damage = lambda data: change(data) if len(data) > 100 else data
                port.write(b"\r")
                with self.assertRaises(IOError):
                    upload(port, image)
                port.write(b"run\r")
                self.assertIn(b"ERR no app\r\n", read_until(port, PROMPT))
                self.assertEqual(upload_again(port, image), len(image))

    def test_time(self):
        """A long load at 115200 is right, and a pause in it is not."""
        image = APP + bytes(3000)
        for pause, answer in ((0, b"LOADED\r\n"), (150, b"LOADED\r\n"), (260, b"ERR RX; retry\r\n")):
            port = MonitorSerial()
            read_until(port, PROMPT)
            port.write(b"loadc\r")
            read_until(port, b"READY\r\n")
            bus, time = port.cpu.bus, port.steps // 100
            def wait(milliseconds):
                nonlocal time
                for _ in range(milliseconds):
                    time += 1
                    bus.update_ticks(time)
                    port.cpu.step()
                    for _ in range(2000):
                        if port.cpu.sleeping or len(bus.output) > port.seen:
                            break
                        port.cpu.step()
                    else:
                        self.fail("it does not sleep while it waits")
            for n, value in enumerate(load_command(image)[6:]):
                if n % 11 == 0:
                    wait(1)
                if n == 1000:
                    wait(pause)
                bus.incoming.append(value)
            port.steps = time * 100
            self.assertIn(answer, read_until(port, PROMPT))

    def test_length_that_does_not_fit(self):
        for size in (0, 7681, 65535):
            port = MonitorSerial()
            read_until(port, PROMPT)
            port.write(load_command(bytes(size)))
            self.assertIn(b"ERR length\r\n", read_until(port, PROMPT))
            port.write(b"run\r")
            self.assertEqual(read_until(port, PROMPT), b"run\r\nERR no app\r\n" + PROMPT)

    def test_wrong_speed_is_noticed(self):
        with self.assertRaises(IOError):
            upload(MonitorSerial(pll=87), APP, baud=fast_baud(66))

    def test_bounds(self):
        for size in (0, 7681):
            with self.assertRaises(ValueError):
                upload(MonitorSerial(), bytes(size))


def upload_again(port, image):
    port.damage = lambda data: data
    port.write(b"\r")
    return upload(port, image)
