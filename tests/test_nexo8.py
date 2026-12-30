from pathlib import Path
import unittest

from emulator.nexo8 import CPU, Bus, Fault, RAM_BASE, RAM_END
from tools.assemble import assemble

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


if __name__ == "__main__":
    unittest.main()
