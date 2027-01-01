from itertools import product
from pathlib import Path
import unittest

from emulator.nexo8 import CPU, Bus, Fault, RAM_BASE, RAM_END
from benchmarks.v01 import lower
from tools.assemble import assemble, assemble_with_labels

ROOT = Path(__file__).resolve().parents[1]


def run(source):
    cpu = CPU(Bus(assemble(source)))
    cpu.run()
    return cpu


class ReferenceTests(unittest.TestCase):
    def test_boot(self):
        cpu = run((ROOT / "firmware/hello.asm").read_text())
        self.assertEqual(cpu.bus.output, b"NEXO8 BOOT\n")
        self.assertTrue(cpu.halted)
        self.assertGreater(cpu.retired, 0)

    def test_add_wrap_carry_zero(self):
        cpu = run("LDI 255\nADD 1\nHLT")
        self.assertEqual((cpu.a, cpu.z, cpu.c), (0, True, True))

    def test_adc(self):
        cpu = run("LDI 255\nADD 1\nADC 5\nHLT")
        self.assertEqual((cpu.a, cpu.z, cpu.c), (6, False, False))

    def test_sub_and_cmp(self):
        cpu = run("LDI 0\nSUB 1\nHLT")
        self.assertEqual((cpu.a, cpu.z, cpu.c), (255, False, False))
        cpu = run("LDI 17\nCMP 17\nHLT")
        self.assertEqual((cpu.a, cpu.z, cpu.c), (17, True, True))

    def test_logic_preserves_carry(self):
        cpu = run("LDI 255\nADD 1\nOR 7\nAND 3\nXOR 3\nHLT")
        self.assertEqual((cpu.a, cpu.z, cpu.c), (0, True, True))

    def test_memory_operand_equals_immediate(self):
        values = (0, 1, 2, 0x55, 0x7F, 0x80, 0xAA, 0xFE, 0xFF)
        for op in ("ADD", "SUB", "AND", "OR", "XOR", "CMP", "ADC"):
            immediate = assemble(f"{op} 0\nHLT")
            memory = assemble(f"{op}M 0x2100\nHLT")
            for a, b, z, c in product(values, values, (False, True), (False, True)):
                states = []
                for image in (bytes([immediate[0], b, 1]), memory):
                    cpu = CPU(Bus(image), a=a, x=9, z=z, c=c)
                    cpu.bus.ram[0x100] = b
                    cpu.run()
                    states.append((cpu.a, cpu.x, cpu.z, cpu.c, cpu.sp, cpu.bus.ram[0x100]))
                self.assertEqual(*states, (op, a, b, z, c))

    def test_indexed(self):
        cpu = run("LDX 5\nLDI 42\nSTAX 0x2000\nLDI 0\nLDAX 0x2000\nHLT")
        self.assertEqual(cpu.a, 42)
        self.assertEqual(cpu.bus.ram[5], 42)

    def test_loop_and_transfers(self):
        cpu = run("LDI 3\nTAX\nloop: TXA\nSUB 1\nTAX\nJNZ loop\nHLT")
        self.assertEqual((cpu.a, cpu.x), (0, 0))

    def test_nested_call_and_stack(self):
        cpu = run("LDI 9\nCALL first\nHLT\nfirst: PUSH\nLDI 2\nCALL second\nPOP\nRET\nsecond: ADD 1\nRET")
        self.assertEqual((cpu.sp, cpu.a), (RAM_END, 9))

    def test_branch_carry(self):
        cpu = run("LDI 1\nCMP 2\nJC fail\nJNC ok\nfail: LDI 99\nok: HLT")
        self.assertEqual(cpu.a, 1)

    def test_bus_permissions_and_status(self):
        cpu = run("LDA 0xff01\nSTA 0x2000\nHLT")
        self.assertEqual(cpu.bus.ram[0], 1)
        for source in ("STA 0", "LDA 0x4000", "LDA 0xff00"):
            with self.subTest(source=source), self.assertRaises(Fault):
                run(source)

    def test_bad_opcode_and_empty_stack(self):
        with self.assertRaises(Fault):
            CPU(Bus(b"\xff")).step()
        for op in ("RET", "POP"):
            with self.assertRaises(Fault):
                run(op)

    def test_full_stack_fault(self):
        cpu = CPU(Bus(assemble("CALL 0")))
        cpu.sp = RAM_BASE + 1
        with self.assertRaises(Fault):
            cpu.step()
        self.assertEqual(cpu.sp, RAM_BASE + 1)

    def test_budget(self):
        with self.assertRaises(Fault):
            CPU(Bus(assemble("JMP 0"))).run(5)

    def test_bus_counters(self):
        cpu = run("LDI 7\nSTA 0x2000\nLDA 0x2000\nHLT")
        self.assertEqual((cpu.retired, cpu.bus.reads, cpu.bus.writes), (4, 10, 1))

    def test_assembly(self):
        self.assertEqual(assemble('JMP end\n.ascii "a;b" ; comment\nend: HLT'),
                         b"\x30\x06\x00a;b\x01")
        for source in ("LDI 256", "JMP missing", "HLT 0", "x: NOP\nx: HLT"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                assemble(source)

    def test_equates(self):
        self.assertEqual(assemble("PORT = 0x2010 ; name\nCOUNT = 3\nLDI COUNT\nSTA port"),
                         b"\x10\x03\x12\x10\x20")
        for source in ("A = 1\nA = 2", "A = 1\nA: HLT", "N = 256\nLDI N", "N = 0xzz"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                assemble(source)


class AtomTests(unittest.TestCase):
    """firmware/atom.asm. OUTPUT is what AtomOS H01's own ROM (commit c30ddf2)
    prints under py65 for the same keys, with and without a saved note."""

    NOTE = b"9+.0-.7.+."
    SESSION = (b"\r\n>e r s x ?\r\n>\r\n9+.0-.8\x08 \x087.+.\r\n>+\r\n>\r\n0AFF0708"
               b"\r\n>\r\n9+.0-.7.+.\r\n>\r\n48+!A0-.\r\n>\r\n48+!A0-.\r\n>+"
               b"\r\n>\r\n\tFF\r\n>")

    def boot(self, records=bytes(128), keys=None):
        image, labels = assemble_with_labels((ROOT / "firmware/atom.asm").read_text())
        if keys is not None:
            image = image[:labels["script"]] + keys + b"\0"
        cpu = CPU(Bus(image))
        cpu.bus.ram[0x100:0x180] = records
        cpu.run()
        return cpu

    def test_session_matches_original(self):
        self.assertEqual(self.boot().bus.output, self.SESSION)

    def test_v01_translation_behaves_the_same(self):
        cpu = CPU(Bus(assemble(lower((ROOT / "firmware/atom.asm").read_text())[0])))
        cpu.run()
        self.assertEqual(cpu.bus.output, self.SESSION)
        self.assertEqual((cpu.retired, cpu.bus.reads + cpu.bus.writes), (2256, 6537))

    def test_saved_note_survives_restart(self):
        records = bytes(self.boot(keys=b"e" + self.NOTE + b"\rs").bus.ram[0x100:0x180])
        for damage in (None, 0, 1, 2, 3, 4, 13):
            with self.subTest(damage=damage):
                image = bytearray(records)
                if damage is not None:
                    image[damage] ^= 1
                output = self.boot(image, b"r").bus.output
                self.assertEqual(self.NOTE in output, damage is None)

    def test_newest_of_two_records_wins(self):
        records = bytes(self.boot(keys=b"e1\rse2\rs").bus.ram[0x100:0x180])
        self.assertEqual((records[0], records[64]), (0xA5, 0xA5))
        self.assertIn(b"\r\n2\r\n", self.boot(records, b"r").bus.output)
        torn = bytearray(records)
        torn[64] = 0  # power lost before the second record was published
        self.assertIn(b"\r\n1\r\n", self.boot(torn, b"r").bus.output)


class CompactTests(unittest.TestCase):
    def test_only_what_is_in_reach_is_shortened(self):
        self.assertEqual(assemble(".compact\nLDA 0x20ff\nSTA 0x2100\nLDAX 0x2000\nCALL 0\nJMP 1"),
                         bytes([0x51, 0xFF, 0x12, 0, 0x21, 0x15, 0, 0x20, 0x35, 0, 0, 0x70, 1]))
        self.assertEqual(assemble("LDA 0x20ff\n.compact\nLDA 0x20ff"), bytes([0x11, 0xFF, 0x20, 0x51, 0xFF]))

    def test_page_of_a_jump_is_that_of_its_operand(self):
        for origin, short in ((0x10FD, True), (0x10FE, True), (0x10FF, False)):
            code = assemble(".compact\nJMP 0x1000", origin=origin)
            self.assertEqual(code, b"\x70\x00" if short else b"\x30\x00\x10", hex(origin))
        with self.assertRaisesRegex(ValueError, "line 1: .* out of the page"):
            assemble("JMP.S 0x1000", origin=0x10FF)
        with self.assertRaisesRegex(ValueError, "line 1: .* out of the page"):
            assemble("LDA.S 0x2100")

    def test_labels_move_with_the_code_they_follow(self):
        # Shortening pulls the target back; lengthening one jump can push another away.
        for size in range(230, 262):
            source = ".compact\nstart: JMP end\nJZ end\n" + "NOP\n" * size + "end: JMP start\nHLT"
            for extra in range(3):
                cpu = CPU(Bus(assemble("NOP\n" * extra + source.replace("end: JMP start", "end: LDI 7"))))
                cpu.run()
                self.assertEqual(cpu.a, 7)

    def test_expressions_and_words(self):
        self.assertEqual(assemble("a: .byte 1,2\nb: .word a + 1, b, 0x1234\nLDX b - a"),
                         bytes([1, 2, 1, 0, 2, 0, 0x34, 0x12, 0x13, 2]))
        with self.assertRaisesRegex(ValueError, "line 2: unknown label nowhere"):
            assemble(".compact\nJMP nowhere")

    def test_pointers(self):
        code = assemble("LDAP 0x2040\nSTAP 0x20fe\nLDAPX p\nSTAPX p\np = 0x2042")
        self.assertEqual(code, bytes([0x59, 0x40, 0x5A, 0xFE, 0x5D, 0x42, 0x5E, 0x42]))
        for bad in ("LDAP 0x2041", "STAPX 0x2141", "LDAPX 0x3040", "STAP 0x40", "LDAP"):
            with self.subTest(bad=bad), self.assertRaises(ValueError): assemble(bad)
        # A page copied, and one byte of the next, without code that changes itself.
        cpu = CPU(Bus(assemble("""
            LDI 0x40
            STA 0x2010
            LDI 0x21
            STA 0x2011
            LDX 0
        loop: LDAX 0x0000
            STAPX 0x2010
            INX
            JNZ loop
            LDA 0x2011
            ADD 1
            STA 0x2011
            LDAP 0x2010
            JZ last
        last: LDI 7
            STAP 0x2010
            HLT""")))
        cpu.run()
        self.assertEqual(bytes(cpu.bus.ram[0x140:0x240]), cpu.bus.rom[:256])
        self.assertEqual(cpu.bus.ram[0x240], 7)


if __name__ == "__main__":
    unittest.main()
