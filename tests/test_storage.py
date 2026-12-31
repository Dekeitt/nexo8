"""M3.3: execute the real ROM, including reboot and cuts at every byte."""
from pathlib import Path
import binascii
import random
import unittest
from emulator.nexo8 import CPU
from emulator.nexo8_os import MonitorBus, drive, FRAM_SIZE
from tools.assemble import assemble
from tools.play import load_command

ROOT = Path(__file__).resolve().parents[1]
ROM = assemble((ROOT / "os/nexoos.asm").read_text())

def crc16(data):
    return binascii.crc_hqx(data, 0xFFFF)

def crc16_byte(value):
    return binascii.crc_hqx(bytes([value]), 0)

def files(fram):
    """The disk read by its specification: {name: (type, data)}, checking its structure."""
    found, taken = {}, set()
    for at in range(0, 1024, 64):
        entry = bytes(fram[at:at + 51])
        if entry[0] != 0x4E or crc16(entry[1:]):
            continue
        name, size = entry[3:15].rstrip(b"\0").decode(), entry[15] | entry[16] << 8
        blocks = [b for b in entry[17:47] if b]
        assert len(blocks) == -(-size // 256) and all(4 <= b < 128 for b in blocks), name
        assert name not in found and taken.isdisjoint(blocks), name
        taken.update(blocks)
        data = b"".join(fram[b * 256:b * 256 + 256] for b in blocks)[:size]
        assert crc16(data + entry[47:49]) == 0, name
        found[name] = chr(entry[2]), data
    return found

def disk(contents):
    """A disk written by its specification."""
    fram, block = bytearray(b"\xff" * FRAM_SIZE), 4
    for slot, (name, (kind, data)) in enumerate(contents.items()):
        blocks = bytes(range(block, block + -(-len(data) // 256)))
        fram[block * 256:block * 256 + len(data)] = data
        block += len(blocks)
        entry = (b"\xff" + kind.encode() + name.encode().ljust(12, b"\0") + len(data).to_bytes(2, "little") +
                 blocks.ljust(30, b"\0") + crc16(data).to_bytes(2, "big"))
        fram[slot * 64:slot * 64 + 51] = b"N" + entry + crc16(entry).to_bytes(2, "big")
    assert files(fram) == contents
    return fram

def listing(contents):
    """What `ls` shows, in any order."""
    free = 124 - sum(-(-len(data) // 256) for _, data in contents.values())
    return sorted(f"{name:12} {kind} {len(data):04X}" for name, (kind, data) in contents.items()), f"FREE {free:02X}00"

def session(script, fram=None, bus_cls=MonitorBus):
    cpu = CPU(bus_cls(ROM, script, fram))
    peak = drive(cpu, budget=5_000_000)
    assert cpu.halted and cpu.sp == 0x4000 and peak <= 256
    return cpu, bytes(cpu.bus.output), peak

class RecordingBus(MonitorBus):
    """Keeps the disk before the first write and after each one: what a power cut leaves."""
    def __init__(self, *args):
        super().__init__(*args)
        self.states = [bytes(self.fram)]
    def write(self, address, value):
        super().write(address, value)
        if address == 0xff0a:
            self.states.append(bytes(self.fram))

class MissingBus(MonitorBus):
    def write(self, address, value):
        if address == 0xff0a:  # no attached device: MISO pulled high
            self.fram_address = (self.fram_address + 1) & 0x7fff
            self.writes += 1
        else:
            super().write(address, value)

class StorageTests(unittest.TestCase):
    def test_text_files(self):
        cpu, out, peak = session(b"save notes one\radd notes two 2\rsave b x\rls\rcat notes\rhalt\r")
        want = {"notes": ("T", b"one\r\ntwo 2\r\n"), "b": ("T", b"x\r\n")}
        self.assertEqual(files(cpu.bus.fram), want)
        self.assertIn(b"cat notes\r\none\r\ntwo 2\r\nnexo>", out)
        self.assertLessEqual(peak, 32)
        # Another boot, with the same disk.
        cpu, out, _ = session(b"ls\rdel notes\rcat notes\rcat b\rhalt\r", cpu.bus.fram)
        self.assertIn(b"cat notes\r\nERR no file\r\n", out)
        self.assertIn(b"cat b\r\nx\r\nnexo>", out)
        self.assertEqual(files(cpu.bus.fram), {"b": want["b"]})

    def test_names_and_arguments(self):
        for line in (b"save ", b"save a", b"save a ", b"save  a", b"save abcdefghijklm x", b"add a", b"cat ", b"cat  a",
                     b"cat a b", b"cat a ", b"del ", b"run ", b"store ", b"store a b"):
            cpu, out, _ = session(b"save a x\r" + line + b"\rhalt\r")
            self.assertIn(line + b"\r\nERR command\r\n", out)
            self.assertEqual(files(cpu.bus.fram), {"a": ("T", b"x\r\n")})
        # A short line does not see the end of a longer one before it.
        _, out, _ = session(b"save a x\rsa\rca\rhalt\r")
        self.assertEqual(out.count(b"ERR command"), 2)
        cpu, out, _ = session(b"save abcdefghijkl x\rsave abcdefghijk y\rcat abcdefghijkl\rhalt\r")
        self.assertEqual(set(files(cpu.bus.fram)), {"abcdefghijkl", "abcdefghijk"})
        self.assertIn(b"cat abcdefghijkl\r\nx\r\n", out)
        longest = b"save a " + b"z" * 24
        cpu, _, _ = session(longest + b"\rhalt\r")
        self.assertEqual(files(cpu.bus.fram), {"a": ("T", b"z" * 24 + b"\r\n")})

    def test_programs(self):
        for size in (1, 255, 256, 257, 512, 7680):
            image = b"\x36" + bytes((n * 7 + n // 256) & 255 for n in range(1, size))
            cpu, out, _ = session(b"store p\r" + load_command(image) + b"store p\rhalt\r")
            self.assertIn(b"store p\r\nERR no app\r\n", out)
            self.assertEqual(files(cpu.bus.fram), {"p": ("P", image)}, size)
            cpu, out, _ = session(b"run p\rstore q\rcat p\radd p x\rhalt\r", cpu.bus.fram)
            self.assertIn(b"run p\r\nnexo> store q\r\nOK\r\nnexo> cat p\r\nERR type\r\nnexo> add p x\r\nERR type", out)
            self.assertEqual(cpu.bus.ram[0x100:0x100 + size], image)
            self.assertFalse(any(cpu.bus.ram[0x100 + size:0x1F00]))
            self.assertEqual(files(cpu.bus.fram), {"p": ("P", image), "q": ("P", image)})
        hello = assemble((ROOT / "os/apps/hello.asm").read_text(), origin=0x2100, max_size=255)
        _, out, _ = session(load_command(hello) + b"store hello\rsave t x\rrun t\rrun hello\rrun\rhalt\r")
        self.assertIn(b"run t\r\nERR type\r\n", out)
        self.assertEqual(out.count(b"\r\nHELLO APP\r\n"), 2)

    def test_full_disk_keeps_every_file(self):
        image = bytes(7680)  # 4 x 30 blocks and 4 left
        fram = disk({f"p{n}": ("P", image) for n in range(4)})
        script = load_command(bytes(1025)) + b"store q\rsave p0 text\rls\rhalt\r"
        cpu, out, _ = session(script, fram)
        self.assertEqual(out.count(b"ERR full"), 1)
        contents = {"p0": ("T", b"text\r\n"), **{f"p{n}": ("P", image) for n in (1, 2, 3)}}
        self.assertEqual(files(cpu.bus.fram), contents)
        self.assertIn(b"FREE 2100", out)
        cpu, out, _ = session(b"".join(b"save f%d x\r" % n for n in range(17)) + b"save f3 y\rdel f9\rsave f3 y\rhalt\r")
        self.assertEqual(out.count(b"ERR full"), 2)  # 16 slots; replacing needs a free one
        self.assertEqual(files(cpu.bus.fram), {f"f{n}": ("T", b"y\r\n" if n == 3 else b"x\r\n") for n in range(16) if n != 9})

    def test_text_grows_to_the_limit(self):
        # Up to the middle of a block, up to its end, and up to the largest file.
        for size, line, fits in ((250, b"abc", True), (250, b"abcd", True), (250, b"abcde", True), (256, b"a", True),
                                 (7670, b"12345678", True), (7670, b"123456789", False), (7680, b"a", False)):
            old = bytes(33 + n * n % 90 for n in range(size))
            cpu, out, _ = session(b"add t " + line + b"\rhalt\r", disk({"t": ("T", old), "u": ("T", b"u")}))
            self.assertIn(b"OK\r\n" if fits else b"ERR full\r\n", out)
            self.assertEqual(files(cpu.bus.fram), {"t": ("T", old + (line + b"\r\n") * fits), "u": ("T", b"u")})

    def test_every_interrupted_write(self):
        cpu, _, _ = session(load_command(b"\x36" * 257) + b"store p\rsave a old\rsave b keep\rhalt\r")
        before = bytes(cpu.bus.fram)
        old, repairs = files(before), 0
        for command in (b"save a newer", b"save c first", b"add a more", b"del a", b"run p\rstore a"):
            cpu, _, _ = session(command + b"\rhalt\r", bytearray(before), RecordingBus)
            new, seen, booted = files(cpu.bus.fram), [], None
            for cut, state in enumerate(cpu.bus.states):
                with self.subTest(command=command, cut=cut):
                    states = [state]
                    # Boot finishes a replacement left half done, and may be cut as well.
                    if 0x43 in state[0:1024:64]:
                        boot, _, _ = session(b"halt\r", bytearray(state), RecordingBus)
                        states = boot.bus.states
                        repairs += len(states) > 1
                    for state in states:
                        if state[:1024] != booted:  # else the same directory and answers
                            cpu, out, _ = session(b"ls\rcat b\rhalt\r", bytearray(state))
                            booted, repaired = state[:1024], cpu.bus.fram[:1024]
                        now = files(repaired + state[1024:])
                        self.assertIn(now, (old, new))
                        self.assertIn(b"cat b\r\nkeep\r\n", out)
                        lines = out.decode().split("ls\r\n")[1].split("nexo>")[0].splitlines()
                        self.assertEqual((sorted(lines[:-1]), lines[-1]), listing(now))
                        seen.append(now == new)
            # Old up to one write, and new from it on.
            self.assertEqual(seen, sorted(seen))
            self.assertEqual({*seen}, {False, True})
        self.assertGreater(repairs, 4)

    def test_random_sessions_against_a_model(self):
        for seed in range(4):
            rng, model, fram = random.Random(seed), {}, None
            for _ in range(2):
                script, answers, app = b"", [], None
                for _ in range(30):
                    name = f"f{rng.randrange(19)}"
                    text = bytes(rng.randrange(33, 127) for _ in range(rng.randrange(1, 20)))
                    action = rng.choice(("save", "add", "add", "del", "cat", "load", "store", "run", "ls"))
                    if action == "load":
                        app = b"\x36" + rng.randbytes(rng.choice((0, 255, 256, 600, 1500)))
                        script += load_command(app)
                        answers.append(None)
                        continue
                    line = action if action == "ls" else f"{action} {name}"
                    kind, data = model.get(name, (None, b""))
                    if action in ("save", "add"):
                        line += " " + text.decode()
                        new = "T", (data if action == "add" else b"") + text + b"\r\n"
                    elif action == "store":
                        new = "P", app
                    if action == "store" and app is None:
                        answer = "ERR no app"
                    elif action == "ls":
                        answer = listing(model)
                    elif action in ("save", "add", "store"):
                        used = sum(-(-len(d) // 256) for _, d in model.values())
                        # An append shares the blocks it does not change.
                        need = -(-len(new[1]) // 256) - (-(-len(data) // 256) if action == "add" else 0)
                        if len(model) == 16:
                            answer = "ERR full"
                        elif action == "add" and kind == "P":
                            answer = "ERR type"
                        elif used + need > 124:
                            answer = "ERR full"
                        else:
                            answer, model[name] = "OK", new
                    elif kind is None:
                        answer = "ERR no file"
                    elif action == "del":
                        answer = "OK"
                        del model[name]
                    elif action == "cat":
                        answer = data.decode().rstrip("\r\n") if kind == "T" else "ERR type"
                    else:
                        answer = "" if kind == "P" else "ERR type"
                        app = data if kind == "P" else app
                    script += line.encode() + b"\r"
                    answers.append((line, answer))
                cpu, out, _ = session(script + b"halt\r", fram)
                fram = cpu.bus.fram
                self.assertEqual(files(fram), model)
                place = 0
                for expected in filter(None, answers):
                    head = b"nexo> " + expected[0].encode() + b"\r\n"
                    place = out.index(head, place) + len(head)
                    got = out[place:out.index(b"nexo> ", place)].decode().rstrip("\r\n")
                    if expected[0] == "ls":
                        lines = got.split("\r\n")
                        got = sorted(lines[:-1]), lines[-1]
                    self.assertEqual(got, expected[1], (seed, expected[0]))

    def test_damage_is_noticed(self):
        image = b"\x36" + bytes(range(255)) * 2
        cpu, _, _ = session(load_command(image) + b"store p\rsave t text\rhalt\r")
        good = bytes(cpu.bus.fram)
        slots = {good[at + 3]: at for at in range(0, 1024, 64) if good[at] == 0x4E}
        for name, command in ((b"p", b"run p"), (b"t", b"cat t")):
            at = slots[name[0]]
            fram = bytearray(good)
            fram[fram[at + 17] * 256 + 2] ^= 4
            _, out, _ = session(command + b"\rrun\rhalt\r", fram)
            self.assertIn(b"ERR storage\r\n", out)
            self.assertIn(b"run\r\nERR no app\r\n", out)
            for byte in range(1, 51):
                fram = bytearray(good)
                fram[at + byte] ^= 32
                _, out, _ = session(command + b"\rhalt\r", fram)
                self.assertIn(b"ERR no file\r\n", out)

    def test_no_device_and_noise(self):
        _, out, _ = session(b"save a no device\rcat a\rls\rhalt\r", bus_cls=MissingBus)
        self.assertIn(b"ERR storage", out)
        self.assertNotIn(b"\r\nOK\r\n", out)
        self.assertIn(b"ls\r\nFREE 7C00", out)
        # Any earlier contents, even with both markers everywhere, are an empty disk.
        fram = bytearray(random.Random(1).randbytes(FRAM_SIZE))
        for at in range(0, 1024, 64):
            fram[at] = b"NC"[at // 64 % 2]
        cpu, out, _ = session(b"ls\rsave a x\rcat a\rhalt\r", fram)
        self.assertIn(b"ls\r\nFREE 7C00", out)
        self.assertEqual(files(cpu.bus.fram), {"a": ("T", b"x\r\n")})

    def test_crc_table(self):
        self.assertIn(b"".join(bytes(crc16_byte(n) >> shift & 255 for n in range(256)) for shift in (8, 0)), ROM)

    def test_fram_mmio_autoincrement_and_wrap(self):
        bus=MonitorBus(ROM)
        bus.write(0xff08,255); bus.write(0xff09,255)
        bus.write(0xff0a,0x52); bus.write(0xff0a,0x85)
        self.assertEqual((bus.fram[-1],bus.fram[0]),(0x52,0x85))
        self.assertEqual((bus.read(0xff09),bus.read(0xff08)),(0,1))
        bus.write(0xff08,255); bus.write(0xff09,127)
        self.assertEqual([bus.read(0xff0a),bus.read(0xff0a)],[0x52,0x85])

class SchedulerTests(unittest.TestCase):
    def settle(self,cpu):
        for _ in range(2000):
            cpu.step()
            if cpu.sleeping and not cpu.bus.event_pending:
                return
        self.fail("did not return to sleep")
    def test_timer_wake_bounded_fair_and_disabled(self):
        bus=MonitorBus(ROM,b"jobs 3\r")
        cpu=CPU(bus)
        drive(cpu,prompt=True); drive(cpu,prompt=True)
        self.settle(cpu)
        self.assertEqual(bus.event_mask,3)
        for tick in range(1,11):
            a,b=bus.ram[0x25:0x27]
            before=cpu.retired
            bus.update_ticks(bus.ticks+1)
            self.settle(cpu)
            self.assertEqual(tuple(bus.ram[0x25:0x27]),((a+1)&255,(b+1)&255))
            self.assertLess(cpu.retired-before,50)
            self.assertFalse(cpu.irq_enabled)
        bus.incoming.extend(b"jobs 1\r")
        drive(cpu,prompt=True); self.settle(cpu)
        a,b=bus.ram[0x25:0x27]
        bus.update_ticks(bus.ticks+1); self.settle(cpu)
        self.assertEqual(tuple(bus.ram[0x25:0x27]),((a+1)&255,b))
        bus.incoming.extend(b"jobs 0\r")
        drive(cpu,prompt=True); self.settle(cpu)
        r=cpu.retired; bus.update_ticks(bus.ticks+1)
        for _ in range(100): cpu.step()
        self.assertEqual(cpu.retired,r)
        self.assertEqual(bus.event_mask,1)

if __name__=="__main__":
    unittest.main()
