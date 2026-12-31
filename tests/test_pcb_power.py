"""The board feeds and cools its parts with the worst currents of hardware/pcb/power.py."""
from pathlib import Path
import sys, unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hardware/pcb"))
import power

class PowerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.result = power.study()

    def test_the_port_gives_enough(self): self.assertLess(self.result["usb"], 0.5)

    def test_every_part_gets_its_voltage(self):
        # Reference of the regulator at its lowest, 0.588 V, and its 1 % resistors on the bad side.
        lost = self.result["lost"]; made = lambda ratio: 0.588 * (1 + ratio * 0.99 / 1.01)
        for net, volts in lost.items():
            if net.startswith("+3V3"): self.assertGreater(made(4.53) - volts, 3.0, net)       # TFP410, FT2232H
        self.assertGreater(made(1) - lost["+1V2_FPGA"], 1.14)
        self.assertGreater(4.4 - lost["VBUS"] - lost["+5V"], 3.8)                            # A weak port, and room to regulate.

    def test_parts_stay_cool(self):
        for ref, rise in self.result["chips"].items(): self.assertLess(40 + rise, 100, ref)  # In air at 40 C; the lowest limit is 100 C.

    def test_the_solver_agrees_with_a_track_worked_by_hand(self):
        track = lambda a, b, w: dict(a=a, b=b, w=w, faces={"F.Cu"}, hole=False); pad = lambda name, x: dict(name=name, net="T", faces={"F.Cu"}, x=x, y=0, size=[0.1, 0.1], turn=0, hole=False)
        kept = power.Board.pads, power.Board.copper
        try:  # 10 mm to B, then two equal tracks side by side for 10 mm more to C.
            power.Board.pads = [pad("A.1", 0), pad("B.1", 10), pad("C.1", 20)]
            power.Board.copper = {"T": [track([0, 0], [10, 0], 0.5), track([10, 0], [20, 0], 0.5), track([10, 0], [10, 5], 0.5), track([10, 5], [20, 5], 0.5), track([20, 5], [20, 0], 0.5)]}
            volts = power.drops("T", "A.1", {"B.1": 1.0, "C.1": 1.0}); square = power.RHO / power.FILM
        finally: power.Board.pads, power.Board.copper = kept
        self.assertAlmostEqual(volts["B.1"], 2 * 20 * square); self.assertAlmostEqual(volts["C.1"], 40 * square + square / (1 / 20 + 1 / 40))

if __name__ == "__main__": unittest.main()
