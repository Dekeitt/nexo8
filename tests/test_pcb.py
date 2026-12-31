"""The board schematic against the bitstream pins and the supply rules of the parts, and the
copper of the board against the schematic.

Reads hardware/pcb/netlist.txt, taken from KiCad's own netlist, not from the generator, and the
text of nexo8.kicad_pcb: it needs no KiCad.
`python3 tests/test_pcb.py FILE.net` rewrites it (see `make pcb`).
"""
from pathlib import Path
import math, re, sys, unittest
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

    def test_serial_eeprom(self):
        # FT2232H data sheet 2.6, table 3.4: data in straight, data out through 2.2k with 10k up.
        self.assertEqual(self.at["U5.3"], self.at["U4.61"]); self.assertEqual(self.ohms(self.at["U5.1"], self.at["U4.61"]), 2200)
        for pin in ("U5.1", "U5.5", "U5.4"): self.assertEqual(self.ohms("+3V3", self.at[pin]), 10000)

    def test_regulators_see_the_capacitance_they_take(self):
        # TLV62569 data sheet, table 4: 10 to 47 uF, ferrites and bridges included.
        for rail, more in (("+1V2", ["+1V2_FPGA"]), ("+3V3", ["+3V3_FPGA", "+3V3_PHY", "+3V3_PLL", "+3V3_TMDS", "+3V3_VPLL", "+3V3_DVDD"])):
            total = sum(float(v[:-1]) * (1 if v[-1] == "u" else 1e-3) for net in [rail, *more] for v in self.bridge(net, "GND", "C"))
            self.assertTrue(10 <= total <= 47, f"{rail}: {total} uF")

    def test_usb_c(self):
        for pin in ("A5", "B5"): self.assertEqual(self.ohms(self.at[f"J1.{pin}"], "GND"), 5100)
        self.assertNotEqual(self.at["J1.A5"], self.at["J1.B5"])
        for pins, bridge in ((("A6", "B6"), 8), (("A7", "B7"), 7)):
            for pin in pins: self.assertEqual(self.at[f"J1.{pin}"], self.at[f"U4.{bridge}"])

def tree(text):
    """The lists of a KiCad file."""
    stack = [[]]
    for word in re.findall(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+', text):
        if word == "(": stack.append([])
        elif word == ")": last = stack.pop(); stack[-1].append(last)
        else: stack[-1].append(word.strip('"'))
    return stack[0][0]

def get(item, *names):
    for name in names: item = next((i for i in item if isinstance(i, list) and i[:1] == [name]), [])
    return [float(v) if re.fullmatch(r"-?[\d.]+", v) else v for v in item[1:] if isinstance(v, str)]

class CopperTests(unittest.TestCase):
    """Follows the copper itself, without KiCad's own check of what is joined."""
    @classmethod
    def setUpClass(cls):
        board = tree((ROOT / "hardware/pcb/nexo8.kicad_pcb").read_text()); kind = lambda k: [i for i in board if i[:1] == [k]]
        names = {n[1]: n[2] for n in kind("net")}
        cls.pads, cls.copper, cls.values = [], {}, {}
        for foot in kind("footprint"):
            x, y, *turn = get(foot, "at"); turn = math.radians(turn[0] if turn else 0)
            ref, value = (next(p[2] for p in foot if p[:1] == ["property"] and p[1] == k) for k in ("Reference", "Value")); cls.values[ref] = value
            for pad in (i for i in foot if i[:1] == ["pad"]):
                px, py, *angle = get(pad, "at"); layers = next(i for i in pad if i[:1] == ["layers"])
                if not any("Cu" in name for name in layers): continue
                faces = {f for f in ("F.Cu", "B.Cu") if f in layers or "*.Cu" in layers or "F&B.Cu" in layers}
                cls.pads.append(dict(name=f"{ref}.{pad[1]}", net=(get(pad, "net") + ["", ""])[1], faces=faces, x=x + px * math.cos(turn) + py * math.sin(turn), y=y - px * math.sin(turn) + py * math.cos(turn),
                    size=get(pad, "size"), turn=math.radians(angle[0] if angle else 0), hole="thru" in pad[2]))
        for t in kind("segment"): cls.copper.setdefault(names[str(int(get(t, "net")[0]))], []).append(dict(a=get(t, "start"), b=get(t, "end"), w=get(t, "width")[0], faces={get(t, "layer")[0]}, hole=False))
        for v in kind("via"): cls.copper.setdefault(names[str(int(get(v, "net")[0]))], []).append(dict(a=get(v, "at"), b=get(v, "at"), w=get(v, "size")[0], faces={"F.Cu", "B.Cu"}, hole=True))
        cls.poured = [(get(z, "net_name")[0], [[float(v) for v in p[1:]] for p in next(i for i in z if i[:1] == ["polygon"])[1][1:]]) for z in kind("zone") if get(z, "priority")]
        cls.planes = {get(z, "layer")[0]: get(z, "net_name")[0] for z in kind("zone") if not get(z, "priority") and get(z, "net_name") and "In" in str(get(z, "layer"))}

    @staticmethod
    def on(pad, point):
        dx, dy = point[0] - pad["x"], point[1] - pad["y"]; c, s = math.cos(pad["turn"]), math.sin(pad["turn"])
        return abs(dx * c - dy * s) <= pad["size"][0] / 2 and abs(dx * s + dy * c) <= pad["size"][1] / 2
    @staticmethod
    def gap(t, p):
        (x, y), (u, v) = t["a"], t["b"]; dx, dy = u - x, v - y; l = dx * dx + dy * dy
        k = max(0, min(1, ((p[0] - x) * dx + (p[1] - y) * dy) / l)) if l else 0
        return math.hypot(p[0] - x - k * dx, p[1] - y - k * dy) - t["w"] / 2

    def test_pads_carry_the_nets_of_the_schematic(self):
        nets, values = SHORT.read_text().split("\n\n")
        drawn = {f"{line.split(': ')[0]}": set(line.split(": ")[1].split()) for line in nets.splitlines()}; made = {}
        for pad in self.pads:
            if pad["net"] and not pad["net"].startswith("unconnected-"): made.setdefault(pad["net"], set()).add(pad["name"])
        self.assertEqual(made, drawn); self.assertEqual(self.values, dict(line.split(" = ") for line in values.splitlines()))

    def test_every_net_is_one_piece_of_copper(self):
        self.assertEqual(self.planes, {"In1.Cu": "GND", "In2.Cu": "+3V3"})
        for net in {p["net"] for p in self.pads if p["net"] and not p["net"].startswith("unconnected-")}:
            pads = [p for p in self.pads if p["net"] == net]; copper = self.copper.get(net, []); pours = [z for n, z in self.poured if n == net]
            group = list(range(len(pads) + len(copper) + len(pours) + 1)); plane = len(group) - 1
            def find(i):
                while group[i] != i: i = group[i]
                return i
            def join(i, j): group[find(i)] = find(j)
            for i, p in enumerate(pads):
                for j, q in enumerate(pads):
                    if p["hole"] and p["faces"] & q["faces"] and self.on(q, (p["x"], p["y"])): join(i, j)
            for i, t in enumerate(copper, len(pads)):
                for j, p in enumerate(pads):
                    if t["faces"] & p["faces"] and (self.on(p, t["a"]) or self.on(p, t["b"]) or self.gap(t, (p["x"], p["y"])) < 0): join(i, j)
                for j, o in enumerate(copper[:i - len(pads)], len(pads)):
                    if t["faces"] & o["faces"] and min(self.gap(o, t["a"]), self.gap(o, t["b"]), self.gap(t, o["a"]), self.gap(t, o["b"])) < 0: join(i, j)
            for k, zone in enumerate(pours, len(pads) + len(copper)):
                xs, ys = zip(*zone); inside = lambda x, y: min(xs) < x < max(xs) and min(ys) < y < max(ys)
                for j, p in enumerate(pads):
                    if "F.Cu" in p["faces"] and inside(p["x"], p["y"]): join(j, k)
                for j, t in enumerate(copper, len(pads)):
                    if "F.Cu" in t["faces"] and inside(*t["a"]): join(j, k)
            if net in self.planes.values():
                for j, item in enumerate(pads + copper):
                    if item["hole"]: join(j, plane)
            with self.subTest(net=net): self.assertEqual(len({find(i) for i in range(len(pads))}), 1)

    def test_pairs_are_straight_equal_and_on_one_face(self):
        length = lambda net: sum(math.dist(t["a"], t["b"]) for t in self.copper[net])
        for pair, skew in (("TMDS0", 0.01), ("TMDS1", 0.01), ("TMDS2", 0.01), ("TMDSC", 0.01)):
            for sign in "PN": self.assertEqual({(t["w"], *t["faces"]) for t in self.copper[f"{pair}_{sign}"]}, {(0.25, "F.Cu")})
            self.assertLess(abs(length(pair + "_P") - length(pair + "_N")), skew)
        for net in ("USB_DP", "USB_DN", "SW_1V2", "SW_3V3", "XTAL_IN", "XTAL_OUT"): self.assertEqual({f for t in self.copper[net] for f in t["faces"]}, {"F.Cu"})
        self.assertLess(abs(length("USB_DP") - length("USB_DN")), 2)

if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1].endswith(".net"): convert(sys.argv.pop())
    unittest.main()
