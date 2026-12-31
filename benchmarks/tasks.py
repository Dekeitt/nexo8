"""What tasks cost, in cycles with ideal memory: one per transfer of the bus.

    python3 benchmarks/tasks.py
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_tasks import CLOCK, SLEEP, YIELD, Machine

SPIN = f"loop: LDA count\n ADD 1\n STA count\n {YIELD}\n JMP loop\ncount: .byte 0\n"
REST = f"loop: LDI 1\n {SLEEP}\n JMP loop\n"


def work(m):
    return m.bus.reads + m.bus.writes


def main():
    for tasks in (1, 2, 3):
        m = Machine({"t": SPIN})
        m.bus.incoming.extend(b"bg t\r" * tasks)
        for _ in range(100_000 * tasks):
            m.cpu.step()
        assert m.bus.ram[0x24] == tasks and not m.bus.incoming
        turns, start = 0, None
        while turns <= 300:  # a task goes on
            m.cpu.step()
            if m.cpu.pc & 0xFF == 7 and m.cpu.pc >= 0x3000:
                start = start or work(m)
                turns += 1
        print(f"{tasks} tasks that never rest and the console waiting: {(work(m) - start) / (turns - 1):.0f} cycles a turn")
    for name, source, count in (("one resting 1 ms at a time", REST, 1), ("three", REST, 3), ("the clock", CLOCK, 1)):
        m = Machine({"t": source})
        for _ in range(count):
            m.type(b"bg t")
        m.tick(1000)
        start = work(m)
        m.tick(2000)
        share = (work(m) - start) / 2000 / 12562.5
        print(f"{name}: {(work(m) - start) / 2000:.0f} cycles a millisecond, {share:.1%} of the CPU")


if __name__ == "__main__":
    main()
