"""The board schematic against the bitstream pins and the supply rules of the parts.

Reads hardware/pcb/netlist.txt, taken from KiCad's own netlist, not from the generator.
`python3 tests/test_pcb.py FILE.net` rewrites it (see `make pcb`).
"""
from pathlib import Path
import re, sys, unittest
ROOT = Path(__file__).resolve().parents[1]
SHORT = ROOT / "hardware/pcb/netlist.txt"

def convert(path):
    text = Path(path).read_text(); lines = []
    for net in re.split(r"\(net\s+\(code", text)[1:]:
        name = re.search(r'\(name "([^"]*)"', net)[1]
        nodes = re.findall(r'\(node\s+\(ref "([^"]+)"\)\s+\(pin "([^"]+)"', net)
        if not name.startswith("unconnected-"): lines.append(name + ": " + " ".join(sorted(f"{r}.{p}" for r, p in nodes)))
    values = re.findall(r'\(comp\s+\(ref "([^"]+)"\)\s+\(value "([^"]*)"', text)
    SHORT.write_text("\n".join(sorted(lines)) + "\n\n" + "\n".join(f"{r} = {v}" for r, v in sorted(values)) + "\n")

class BoardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        nets, values = SHORT.read_text().split("\n\n")
        cls.nets = {line.split(": ")[0]: set(line.split(": ")[1].split()) for line in nets.splitlines()}
        cls.values = dict(line.split(" = ") for line in values.splitlines())
        cls.at = {node: net for net, nodes in cls.nets.items() for node in nodes}
    def bridge(self, a, b, kind=""):
        """Values of the two-pin parts between nets a and b."""
        return sorted(v for r, v in self.values.items() if r.startswith(kind) and {self.at.get(f"{r}.1"), self.at.get(f"{r}.2")} == {a, b})
    def ohms(self, a, b):
        (value,) = self.bridge(a, b, "R"); value = value.split()[0]
        return float(value.rstrip("k")) * (1000 if value.endswith("k") else 1)

    def test_every_net_joins_two_pins(self):
        self.assertEqual([n for n, nodes in self.nets.items() if len(nodes) < 2], [])

    def test_bitstream_pins(self):
        """Follow each pin of pins.pcf to the pin of the chip it must reach."""
        # UART of the FT2232H channel B: 38 sends, 39 receives. TFP410 inputs: 36..63.
        reach = {"clk_12mhz": {"Y2.3"}, "btn_n": {"SW1.1"}, "uart_tx": {"U4.39"}, "uart_rx": {"U4.38"}, "led_r_n": {"D2.1"}, "led_g_n": {"D3.1"},
                 "fram_cs_n": {"U8.1"}, "fram_miso": {"U8.2"}, "fram_mosi": {"U8.5"}, "fram_sck": {"U8.6"},
                 "dvi_de": {"U9.2"}, "dvi_hsync": {"U9.4"}, "dvi_vsync": {"U9.5"}, "dvi_clk": {"R31.1"}}
        data = {n: 63 - n if n < 6 else 61 - n if n < 12 else 59 - n for n in range(24)}
        for colour, base in (("r", 16), ("g", 8), ("b", 0)):
            for bit in range(4): reach[f"dvi_{colour}[{bit}]"] = {f"U9.{data[base + bit]}", f"U9.{data[base + bit + 4]}"}
        seen = set()
        for line in (ROOT / "hardware/icebreaker/pins.pcf").read_text().splitlines():
            if not line.startswith("set_io"): continue
            *_, signal, pin = line.split(); seen.add(signal)
            with self.subTest(signal=signal): self.assertLessEqual(reach[signal], self.nets[self.at[f"U6.{pin}"]])
        self.assertEqual(seen, set(reach))
        self.assertEqual(self.at["U9.57"], self.at["R31.2"])

    def test_configuration_flash(self):
        # The FPGA is the master: pin 14 is its output, 17 its input. iceprog uses AD0..AD2, AD4, AD6, AD7.
        for fpga, flash, bridge in ((15, 6, 16), (14, 5, 17), (17, 2, 18), (16, 1, 21)):
            self.assertEqual(self.at[f"U6.{fpga}"], self.at[f"U7.{flash}"])
            self.assertGreaterEqual(self.ohms(self.at[f"U4.{bridge}"], self.at[f"U6.{fpga}"]), 330)
        self.assertEqual(self.ohms(self.at["U4.23"], self.at["U6.7"]), 1000)
        pull, series = self.ohms("+3V3", self.at["U6.8"]), self.ohms(self.at["U4.24"], self.at["U6.8"])
        self.assertLess(3.3 * series / (series + pull), 0.8)  # The bridge can hold the FPGA in reset
        self.assertLess(3.3 / series, 1e-3)                    # and never overloads the regulator's flag.

    def test_supplies(self):
        for regulator, rail, volts in (("U2", "+1V2", 1.2), ("U3", "+3V3", 3.3)):
            feedback = self.at[f"{regulator}.6"]
            made = 0.6 * (1 + self.ohms(rail, feedback) / self.ohms(feedback, "GND"))
            self.assertAlmostEqual(made, volts, delta=volts * 0.01)
            self.assertEqual(self.bridge(self.at[f"{regulator}.3"], rail), ["2.2u"])
            self.assertTrue(0.6 < volts / 0.9 < 10)  # Ramp in V/ms with the 0.9 ms soft start.
        self.assertEqual(self.at["U3.1"], self.at["U2.5"])  # 3.3 V waits for 1.2 V,
        self.assertEqual(self.at["U3.5"], self.at["U6.8"])  # and the FPGA waits for 3.3 V.
        self.assertEqual({self.at[f"U6.{p}"] for p in (5, 30)}, {"+1V2_FPGA"})
        self.assertEqual({self.at[f"U6.{p}"] for p in (1, 22, 33, 24)}, {"+3V3_FPGA"})
        # USB allows 10 uF at the connector before the board has started.
        load = [v for rail in ("VBUS", "+5V", "+5V_VIDEO") for v in self.bridge(rail, "GND") if v[-1] in "un"]
        self.assertLessEqual(sum(float(v[:-1]) * (1 if v[-1] == "u" else 1e-3) for v in load), 10)

    def test_video(self):
        for name, chip, socket in (("TMDS2", (31, 30), (1, 3)), ("TMDS1", (28, 27), (4, 6)), ("TMDS0", (25, 24), (7, 9)), ("TMDSC", (22, 21), (10, 12))):
            for sign, a, b in zip("PN", chip, socket): self.assertLessEqual({f"U9.{a}", f"J3.{b}"}, self.nets[f"{name}_{sign}"])
        # 24 bits, one edge, rising, high swing, no I2C, powered on, swing set to 510 ohm.
        self.assertEqual({p: self.at[f"U9.{p}"] for p in (15, 9, 3, 13, 10, 35, 34, 56)},
                         {15: "+3V3", 9: "+3V3", 3: "+3V3", 13: "GND", 10: "+3V3", 35: "GND", 34: "GND", 56: "GND"})
        self.assertEqual(self.ohms(self.at["U9.19"], self.at["U9.23"]), 510)

    def test_usb_c(self):
        for pin in ("A5", "B5"): self.assertEqual(self.ohms(self.at[f"J1.{pin}"], "GND"), 5100)
        self.assertNotEqual(self.at["J1.A5"], self.at["J1.B5"])
        for pins, bridge in ((("A6", "B6"), 8), (("A7", "B7"), 7)):
            for pin in pins: self.assertEqual(self.at[f"J1.{pin}"], self.at[f"U4.{bridge}"])

if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1].endswith(".net"): convert(sys.argv.pop())
    unittest.main()
