#!/usr/bin/env python3
"""Place and route the Nexo8 board, draft A: python3 hardware/pcb/layout.py NETLIST.net

The big parts, the video pairs and the USB pair are placed here by hand; the small parts go
as near as they fit to the pin they serve, and route.cpp draws the rest. See README.md.
"""
import math, re, subprocess, sys, tempfile
from pathlib import Path
import pcbnew
HERE = Path(__file__).resolve().parent
FOOTPRINTS = "/usr/share/kicad/footprints"
WIDTH, HEIGHT, ORIGIN, STEP = 90.0, 60.0, (100.0, 60.0), 0.1
F, B = pcbnew.F_Cu, pcbnew.B_Cu
CLEARANCE, VIA, DRILL = 0.125, 0.45, 0.25
# Width in mm: 99.5 ohm for the video pairs and 90 for USB, on 0.21 mm of FR-4 over the ground plane.
VIDEO, USB = 0.25, 0.28
WIDE = {n: 0.5 for n in "VBUS +5V +5V_VIDEO SW_1V2 SW_3V3 +1V2".split()} | {n: 0.3 for n in "+1V2_FPGA +3V3_FPGA +3V3_TMDS +3V3_VPLL +3V3_DVDD +3V3_PHY +3V3_PLL +1V8_USB VCC_PLL".split()}
TOP = ("SW_", "XTAL_", "FB_")  # Nets that switch or listen hard: they stay on the face of their parts.
FEED = 0.9  # Depth of the row of holes that takes 3.3 V from its regulator to the plane.
PLANES = {"GND": pcbnew.In1_Cu, "+3V3": pcbnew.In2_Cu}

STACKUP = "(stackup " + " ".join([*(f'(layer "{n}" (type "{t}"))' for n, t in (("F.SilkS", "Top Silk Screen"), ("F.Paste", "Top Solder Paste"))), '(layer "F.Mask" (type "Top Solder Mask") (thickness 0.02))',
    *(f'(layer "{n}" (type "copper") (thickness {c}))' + (f' (layer "dielectric {i}" (type "{k}") (thickness {d}) (material "FR4") (epsilon_r 4.4) (loss_tangent 0.02))' if d else "")
      for i, (n, c, k, d) in enumerate((("F.Cu", 0.035, "prepreg", 0.21), ("In1.Cu", 0.015, "core", 1.065), ("In2.Cu", 0.015, "prepreg", 0.21), ("B.Cu", 0.035, "", 0)), 1)),
    '(layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.02))', *(f'(layer "{n}" (type "{t}"))' for n, t in (("B.Paste", "Bottom Solder Paste"), ("B.SilkS", "Bottom Silk Screen")))]) + ' (copper_finish "None") (dielectric_constraints no))'

mm = pcbnew.FromMM
at = lambda x, y: pcbnew.VECTOR2I(mm(ORIGIN[0] + x), mm(ORIGIN[1] + y))
back = lambda p: (p.x / 1e6 - ORIGIN[0], p.y / 1e6 - ORIGIN[1])

# x, y and rotation. Pins half a millimetre apart fall on the grid of the router.
PLACE = {"J1": (3.67, 22, -90), "U1": (12.5, 22, 180), "U4": (25.05, 22.55, 0), "Y1": (14.8, 15.9, 0), "U5": (25, 10.5, 0),
    "U6": (45.05, 27.05, 0), "U7": (43.5, 41.5, 0), "U8": (55.6, 41.5, 0), "Y2": (53.2, 16.5, 0), "U9": (64.05, 29.05, 90),
    "U10": (75.6, 26.8, 0), "U11": (73, 29.8, 0), "J3": (WIDTH - 7.03, 30.05, 0), "J2": (45, 56.5, 90), "SW1": (68, 55.5, 0), "SW2": (76, 55.5, 0),
    "F1": (9.5, 32, 90), "U2": (12, 43, 180), "L1": (18.4, 42, 0), "U3": (25, 43, 180), "L2": (31.4, 42, 0), "F2": (74, 41.5, 0),
    "D1": (36, 4, 0), "D2": (41, 4, 0), "D3": (46, 4, 0), "H1": (4, 4, 0), "H2": (WIDTH - 4, 4, 0), "H3": (4, HEIGHT - 4, 0), "H4": (WIDTH - 4, HEIGHT - 4, 0)}
# The pin each capacitor serves, in the order they take their place.
NEAR = dict(x.split(":") for x in """C28:U6.5 C29:U6.30 C31:U6.1 C32:U6.22 C33:U6.24 C34:U6.33 C26:U6.29 C1:U2.4 C2:U3.4 C3:U2.6 C6:U3.6 C4:L1.2 C7:L2.2 C5:C4.1 C8:C7.1
    C12:U4.4 C14:U4.9 C16:U4.12 C17:U4.37 C18:U4.64 C15:U4.49 C20:U4.20 C21:U4.31 C22:U4.42 C23:U4.56 C24:U4.50 C9:Y1.1 C10:Y1.3 C40:U9.23 C41:U9.29 C43:U9.18 C48:U9.18 C49:U9.18 C45:U9.1 C46:U9.12 C47:U9.33
    C38:J3.18 C35:U7.8 C36:U8.8 C37:Y2.4 C39:C40.1 C42:C43.1 C44:C45.1 FB5:C44.1 C11:C12.1 C13:C14.1 C19:U5.6 C25:C26.1 C27:C28.1 C30:C31.1 R31:U6.38 R11:U4.6 R32:U9.19 R28:C25.1""".split())

def overlap(a, b, gap=0.0): return a[0] < b[2] + gap and b[0] < a[2] + gap and a[1] < b[3] + gap and b[1] < a[3] + gap

def read(path):
    """Parts with their identity in the schematic, and the net of each pin, from KiCad's netlist."""
    text = Path(path).read_text(); parts, nets = {}, {}
    for c in re.split(r"\(comp\s+\(ref ", text)[1:]:
        ref = c[1:c.index('"', 1)]; one = lambda k: re.search(rf'\({k} "([^"]*)"', c)[1]
        sheet = re.search(r'\(sheetpath\s+\(names "([^"]*)"\)\s+\(tstamps "([^"]*)"', c)
        parts[ref] = dict(value=one("value"), footprint=one("footprint"), path=sheet[2] + re.search(r'\(tstamps "([^"]+)"', c[sheet.end():])[1], sheet=sheet[1])
    for n in re.split(r"\(net\s+\(code", text)[1:]:
        name = re.search(r'\(name "([^"]*)"', n)[1]
        for ref, pin in re.findall(r'\(node\s+\(ref "([^"]+)"\)\s+\(pin "([^"]+)"', n): nets[ref, pin] = name
    return parts, nets

class Layout:
    def __init__(self, netlist):
        self.parts, self.nets = read(netlist); self.board = pcbnew.NewBoard(str(HERE / "nexo8.kicad_pcb")); self.board.SetCopperLayerCount(4)
        for name in sorted(set(self.nets.values())): self.board.Add(pcbnew.NETINFO_ITEM(self.board, name))
        self.net = lambda name: self.board.FindNet(name)
        self.foot, self.box, self.poured = {}, {}, []
        for ref, part in self.parts.items():
            library, name = part["footprint"].split(":")
            foot = pcbnew.FootprintLoad(f"{FOOTPRINTS}/{library}.pretty", name); foot.SetFPIDAsString(part["footprint"])
            foot.SetReference(ref); foot.SetValue(part["value"]); foot.SetPath(pcbnew.KIID_PATH(part["path"])); foot.SetSheetname(part["sheet"])
            for pad in foot.Pads():
                if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:  # As in the library, without the inner layers.
                    layers = pcbnew.LSET()
                    for layer in (F, B, pcbnew.F_Mask, pcbnew.B_Mask): layers.AddLayer(layer)
                    pad.SetLayerSet(layers)
                if ref == "U9" and pad.GetDrillSize().x: pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)  # They carry its heat.
                if (ref, pad.GetNumber()) in self.nets: pad.SetNet(self.net(self.nets[ref, pad.GetNumber()]))
            self.foot[ref] = foot; self.board.Add(foot)

    def put(self, ref, x, y, turn):
        foot = self.foot[ref]; foot.SetOrientationDegrees(turn); foot.SetPosition(at(x, y)); foot.BuildCourtyardCaches()
        b = foot.GetCourtyard(F).BBox(); self.box[ref] = (*back(b.GetPosition()), *back(b.GetEnd()))
    def pads(self, ref, number=None): return [p for p in self.foot[ref].Pads() if number is None or p.GetNumber() == number]
    def where(self, pin):
        ref, number = pin.split("."); return back(self.pads(ref, number)[0].GetPosition())

    def place(self):
        for ref, spot in PLACE.items(): self.put(ref, *spot)
        # The pairs need their way free, and the crowded chips a ring to get out of.
        free = [(70.5, 24.5, 80, 32.5), (7, 20, 19, 24), (31, self.box["L2"][3], 38, self.box["L2"][3] + FEED)] + [(b[0] - 0.4, b[1] - 0.4, b[2] + 0.4, b[3] + 0.4) for b in (self.box[r] for r in ("U4", "U6", "U9"))]
        rest = [r for r in self.foot if r not in self.box and r not in NEAR]
        rest.sort(key=lambda r: (r[0] == "T", r))
        for ref in [*NEAR, *rest]:
            anchors = {}
            for pad in self.pads(ref):
                net = pad.GetNetname()
                if ref in NEAR and not anchors: anchors[pad.GetNumber()] = [self.where(NEAR[ref])]
                elif net not in PLANES: anchors[pad.GetNumber()] = [back(p.GetPosition()) for r in self.box for p in self.pads(r) if p.GetNetname() == net]
            anchors = {k: v for k, v in anchors.items() if v} or {"1": [(60, 10)]}
            best = None; first = next(iter(anchors.values()))[0]
            turns = (0,) if ref[0] == "T" else (0, 90, 180, 270)
            for turn in turns:
                self.put(ref, 0, 0, turn); base = self.box.pop(ref)
                pins = {n: back(self.pads(ref, n)[0].GetPosition()) for n in anchors}
                for i in range(-100, 101):
                    for j in range(-100, 101):
                        x, y = round(first[0]) + i * 0.2, round(first[1]) + j * 0.2
                        cost = sum(min(math.hypot(x + pins[n][0] - a[0], y + pins[n][1] - a[1]) for a in spots) for n, spots in anchors.items())
                        if best and cost >= best[0]: continue
                        b = (base[0] + x, base[1] + y, base[2] + x, base[3] + y)
                        if b[0] < 0.6 or b[1] < 0.6 or b[2] > WIDTH - 0.6 or b[3] > HEIGHT - 0.6: continue
                        if any(overlap(b, o, 0.1) for o in self.box.values()) or any(overlap(b, o) for o in free): continue
                        best = cost, x, y, turn
            if not best: raise SystemExit(f"{ref}: no room")
            self.put(ref, *best[1:])

    def track(self, net, width, *points, layer=F):
        for a, b in zip(points, points[1:]):
            t = pcbnew.PCB_TRACK(self.board); t.SetStart(at(*a)); t.SetEnd(at(*b)); t.SetWidth(mm(width)); t.SetLayer(layer); t.SetNet(self.net(net)); self.board.Add(t)
    def via(self, net, x, y):
        v = pcbnew.PCB_VIA(self.board); v.SetPosition(at(x, y)); v.SetWidth(mm(VIA)); v.SetDrill(mm(DRILL)); v.SetNet(self.net(net)); self.board.Add(v)

    def pour(self, net, *pins):
        """Solid copper over the pads named, with a row of holes under them for the current."""
        boxes = [p.GetBoundingBox() for pin in pins for p in self.pads(*pin.split("."))]
        x0, y0 = back(pcbnew.VECTOR2I(min(b.GetX() for b in boxes), min(b.GetY() for b in boxes))); x1, y1 = back(pcbnew.VECTOR2I(max(b.GetRight() for b in boxes), max(b.GetBottom() for b in boxes)))
        y1 += FEED
        z = pcbnew.ZONE(self.board); z.SetLayer(F); z.SetNet(self.net(net)); z.SetAssignedPriority(1); z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL); z.SetMinThickness(mm(0.2)); z.SetLocalClearance(mm(0.2))
        z.Outline().NewOutline()
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)): z.Outline().Append(at(x, y))
        self.board.Add(z); self.poured.append((net, (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0))
        for i in range(int((x1 - x0 - 0.6) / 0.7) + 1): self.via(net, x0 + 0.3 + 0.7 * i, y1 - 0.35)

    def pairs(self):
        """Video straight from chip to socket through its protection, and USB."""
        for chip, (p, n), name, socket in (("U10", (31, 30), "TMDS2", (1, 3)), ("U10", (28, 27), "TMDS1", (4, 6)), ("U11", (25, 24), "TMDS0", (7, 9)), ("U11", (22, 21), "TMDSC", (10, 12))):
            for pin, end, sign in ((p, socket[0], "P"), (n, socket[1], "N")):
                a, b = self.where(f"U9.{pin}"), self.where(f"J3.{end}")
                turn = b[0] - 1.9  # Here the pair opens to the pins of the socket, a ground pin apart.
                self.track(f"{name}_{sign}", VIDEO, a, (turn - abs(b[1] - a[1]), a[1]), (turn, b[1]), b)
        for chip in ("U10", "U11"):
            (xa, y), (xb, _) = self.where(f"{chip}.3"), self.where(f"{chip}.8")
            self.track("GND", 0.2, (xa, y), (xb, y)); self.via("GND", (xa + xb) / 2, y)
        for pin in (2, 5, 8, 11):
            x, y = self.where(f"J3.{pin}"); self.track("GND", 0.2, (x, y), (x - 1.65, y)); self.via("GND", x - 1.65, y)
        # Heat and ground of the FPGA, between the squares of paste of its footprint.
        x, y = PLACE["U6"][:2]
        for i in range(9): self.via("GND", x + 1.4 * (i % 3 - 1), y + 1.4 * (i // 3 - 1))
        # USB: each side of the socket has both wires, joined behind and in front of its pins.
        x, y = PLACE["J1"][:2]; pin = x + 3.68; left, right = PLACE["U1"][0] - 1.14, PLACE["U1"][0] + 1.14
        dn, dp = self.where("U4.7"), self.where("U4.8")
        self.track("USB_DP", 0.2, (pin, y - 0.25), (pin - 1, y - 0.25), (pin - 1, y + 0.75), (pin, y + 0.75))
        self.track("USB_DN", 0.2, (pin, y + 0.25), (pin + 1, y + 0.25), (pin + 1, y - 0.75), (pin, y - 0.75))
        self.track("USB_DN", USB, (pin + 1, y - 0.75), (left - 0.8, y - 0.75), (left - 0.6, y - 0.95), (right, y - 0.95))
        self.track("USB_DP", USB, (pin, y + 0.75), (left - 0.8, y + 0.75), (left - 0.6, y + 0.95), (right, y + 0.95))
        mid = dn[1] - y, dp[1] - y
        self.track("USB_DN", USB, (right, y - 0.95), (right + 1.4, y - 0.95), (right + 1.4 + abs(mid[0] + 0.95), dn[1]), dn)
        self.track("USB_DP", USB, (right, y + 0.95), (right + 1.4, y + 0.95), (right + 1.4 + abs(mid[1] - 0.95), dp[1]), dp)

    def route(self):
        """Hand every pad, hole and drawn track to the router and take its tracks and vias."""
        code = {name: i for i, name in enumerate(sorted(set(self.nets.values())))}; lines = []
        for ref, foot in self.foot.items():
            for pad in foot.Pads():
                x, y = back(pad.GetPosition()); w, h = pad.GetSize().x / 1e6, pad.GetSize().y / 1e6
                if round(pad.GetOrientation().AsDegrees()) % 180: w, h = h, w
                sides = 3 if pad.GetDrillSize().x and pad.GetNumber() else 1 if pad.IsOnLayer(F) else 2 if pad.IsOnLayer(B) else 0
                if pad.GetDrillSize().x and not pad.GetNumber():  # A hole with no copper.
                    lines.append(f"P -1 3 {x:.4f} {y:.4f} {w + 0.2:.4f} {h + 0.2:.4f} 1"); continue
                net = pad.GetNetname()
                if sides and (pad.GetNumber() or pad.IsOnCopperLayer()):
                    lines.append(f"P {code.get(net, -1)} {sides} {x:.4f} {y:.4f} {w:.4f} {h:.4f} {int(pad.GetShape() in (pcbnew.PAD_SHAPE_CIRCLE, pcbnew.PAD_SHAPE_OVAL))}")
        for net, *box in self.poured: lines.append(f"P {code[net]} 1 {' '.join(f'{v:.4f}' for v in box)} 0")
        for t in self.board.GetTracks():
            a, b = back(t.GetStart()), back(t.GetEnd()); via = t.GetClass() == "PCB_VIA"
            lines.append(f"T {code[t.GetNetname()]} {3 if via else 1} {a[0]:.4f} {a[1]:.4f} {b[0]:.4f} {b[1]:.4f} {(VIA if via else t.GetWidth() / 1e6):.4f}")
        for name, i in code.items():
            done = name.startswith(("TMDS", "USB_D")); lines.append(f"N {i} {WIDE.get(name, 0.15)} {int(name in PLANES)} {int(done)} {int(name.startswith(TOP))}")
        lines.append(f"G {code['GND']}")
        with tempfile.TemporaryDirectory() as folder:
            tool = f"{folder}/route"; subprocess.run(["g++", "-O3", "-march=native", "-o", tool, str(HERE / "route.cpp")], check=True)
            head = f"B {WIDTH} {HEIGHT} {STEP} {CLEARANCE + 0.01} {VIA}\n"
            done = subprocess.run([tool], input=head + "\n".join(lines) + "\n", text=True, stdout=subprocess.PIPE)
        names = {i: n for n, i in code.items()}
        for line in done.stdout.splitlines():
            k, net, *v = line.split(); net = names[int(net)]
            if k == "V": self.via(net, *map(float, v))
            else: self.track(net, float(v[5]), tuple(map(float, v[:2])), tuple(map(float, v[2:4])), layer=(F, B)[int(v[4])])
        return done.returncode

    def finish(self, path):
        board = self.board
        def line(a, b, layer=pcbnew.Edge_Cuts):
            s = pcbnew.PCB_SHAPE(board); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetStart(at(*a)); s.SetEnd(at(*b)); s.SetLayer(layer); s.SetWidth(mm(0.1)); board.Add(s)
        corners = [(0, 0), (WIDTH, 0), (WIDTH, HEIGHT), (0, HEIGHT)]
        for a, b in zip(corners, corners[1:] + corners[:1]): line(a, b)
        for net, layer in [*PLANES.items(), ("GND", F), ("GND", B)]:
            z = pcbnew.ZONE(board); z.SetLayer(layer); z.SetNet(self.net(net)); z.SetLocalClearance(mm(0.2)); z.SetMinThickness(mm(0.2))
            z.SetThermalReliefGap(mm(0.2)); z.SetThermalReliefSpokeWidth(mm(0.25)); z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
            o = z.Outline(); o.NewOutline()
            for x, y in ((0.4, 0.4), (WIDTH - 0.4, 0.4), (WIDTH - 0.4, HEIGHT - 0.4), (0.4, HEIGHT - 0.4)): o.Append(at(x, y))
            board.Add(z)
        for x0, y0, x1, y1 in ((69.5, 24.9, 81, 31.7), (8.6, 20.5, 18.6, 23.6)):  # No ground beside the pairs: it would lower their impedance.
            z = pcbnew.ZONE(board); z.SetIsRuleArea(True); z.SetLayer(F); z.SetDoNotAllowTracks(False); z.SetDoNotAllowVias(False); z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
            (z.SetDoNotAllowZoneFills if hasattr(z, "SetDoNotAllowZoneFills") else z.SetDoNotAllowCopperPour)(True); z.Outline().NewOutline()
            for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)): z.Outline().Append(at(x, y))
            board.Add(z)
        def text(s, x, y, size=1.0, layer=pcbnew.F_SilkS):
            t = pcbnew.PCB_TEXT(board); t.SetText(s); t.SetPosition(at(x, y)); t.SetLayer(layer); t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size))); t.SetTextThickness(mm(size * 0.15)); board.Add(t)
        text("Nexo8  rev A, borrador", 66, 5, 1.5); taken = [*self.box.values(), (52, 3.5, 80, 6.5)]
        for i, name in enumerate(("26", "23", "20", "18", "GND", "3V3")):
            x, y = self.where(f"J2.{i + 1}"); text(name, x, y - 2.6, 0.8); taken.append((x - 1.2, y - 3.2, x + 1.2, y - 2))
        for ref, foot in self.foot.items():  # The small parts keep their names off the ink: there is no room.
            foot.Reference().SetLayer(pcbnew.F_Fab); foot.Value().SetLayer(pcbnew.F_Fab)
            name = ref if ref[0] in "UJY" else self.parts[ref]["value"] if ref[:2] in ("TP", "SW") else {"D1": "3V3", "D2": "ROJO", "D3": "VERDE"}.get(ref)
            if not name: continue
            b = self.box[ref]; w, h = 0.4 * len(name) + 0.1, 0.55; x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            for d in range(3, 60):  # The nearest place around the part with nothing on it.
                gap = d * 0.1; spots = [(x, b[1] - h - gap), (x, b[3] + h + gap), (b[0] - w - gap, y), (b[2] + w + gap, y), (b[0] + w, b[1] - h - gap), (b[2] - w, b[1] - h - gap), (b[0] + w, b[3] + h + gap), (b[2] - w, b[3] + h + gap)]
                fit = [s for s in spots if s[0] - w > 0.5 and s[0] + w < WIDTH - 0.5 and s[1] - h > 0.5 and s[1] + h < HEIGHT - 0.5 and not any(overlap((s[0] - w, s[1] - h, s[0] + w, s[1] + h), t) for t in taken)]
                if fit: text(name, *fit[0], 0.8); taken.append((fit[0][0] - w, fit[0][1] - h, fit[0][0] + w, fit[0][1] + h)); break
        s = board.GetDesignSettings(); s.m_TrackMinWidth = mm(0.15); s.m_MinClearance = mm(CLEARANCE); s.m_ViasMinSize = mm(VIA); s.m_MinThroughDrill = mm(0.2)  # The heat holes of the TFP410.
        s.m_CopperEdgeClearance = mm(0.3); s.m_HoleClearance = mm(0.2); s.m_HoleToHoleMin = mm(0.25); s.m_MinResolvedSpokes = 1
        s.m_NetSettings.GetDefaultNetclass().SetClearance(mm(CLEARANCE)); s.m_NetSettings.GetDefaultNetclass().SetTrackWidth(mm(0.15))
        s.m_NetSettings.GetDefaultNetclass().SetViaDiameter(mm(VIA)); s.m_NetSettings.GetDefaultNetclass().SetViaDrill(mm(DRILL))
        pcbnew.SaveBoard(str(path), board); board = pcbnew.LoadBoard(str(path))  # Read again: the filler overlooks new holes.
        pcbnew.ZONE_FILLER(board).Fill(board.Zones()); pcbnew.SaveBoard(str(path), board)
        text = path.read_text()
        path.write_text(text.replace("(setup\n", "(setup\n\t\t" + STACKUP + "\n", 1))

def main():
    pcbnew.KIID.SeedGenerator(8)  # The same names each time, so that a new board shows only what changed.
    layout = Layout(sys.argv[1]); layout.place(); layout.pairs(); layout.pour("+3V3", "L2.2", "C7.1")
    left = 0 if "--unrouted" in sys.argv else layout.route()
    layout.finish(HERE / "nexo8.kicad_pcb"); print("not routed:", left)

if __name__ == "__main__": main()
