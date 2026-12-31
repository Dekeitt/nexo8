#!/usr/bin/env python3
"""Write the KiCad 9 schematic of the Nexo8 board, draft A. See README.md.

Every pin of every part is named here, connected or in `nc`; a pin left out is an error.
"""
import json, pathlib, re, uuid
HERE = pathlib.Path(__file__).resolve().parent
LIBRARY = pathlib.Path("/usr/share/kicad/symbols")
NAME, REVISION, DATE = "nexo8", "A (borrador)", "2026-12-31"
OUT = HERE
SPACE = uuid.UUID("6e65786f-3800-4000-8000-000000000000")
uid = lambda *key: str(uuid.uuid5(SPACE, "/".join(map(str, key))))
ROOT = uid("root")


# ---- Symbol libraries -------------------------------------------------------------------
def block(text, start):
    depth, quoted, i = 0, False, start
    while True:
        c = text[i]
        if quoted: i += c == "\\"; quoted = c != '"'
        elif c == '"': quoted = True
        elif c == "(": depth += 1
        elif c == ")":
            depth -= 1
            if not depth: return text[start:i + 1]
        i += 1

class Symbol:
    cache = {}
    def __new__(cls, name):
        if name not in cls.cache: cls.cache[name] = super().__new__(cls); cls.cache[name].load(name)
        return cls.cache[name]
    def load(self, name):
        library, short = name.split(":")
        path = HERE / "nexo8.kicad_sym" if library == "nexo8" else LIBRARY / f"{library}.kicad_sym"
        text = path.read_text()
        find = lambda n: block(text, text.index(f'(symbol "{n}"'))
        body = own = find(short)
        if parent := re.search(r'\(extends "([^"]+)"\)', own):  # A schematic stores it flattened.
            body = find(parent[1]).replace(f'(symbol "{parent[1]}', f'(symbol "{short}')
            for key in re.findall(r'\(property "([^"]+)"', own):
                old, new = self.property(body, key), self.property(own, key)
                if old and new: body = body.replace(old, new)
        self.text = body.replace(f'(symbol "{short}"', f'(symbol "{name}"', 1)
        self.pins, self.units = [], set()
        for match in re.finditer(r'\(symbol "[^"]*_(\d+)_(\d+)"', body):
            part, unit = block(body, match.start()), int(match[1])
            if int(match[2]) > 1: continue  # The De Morgan drawing.
            for pin in re.finditer(r"\(pin \w+ \w+", part):
                p = block(part, pin.start())
                x, y, angle = map(float, re.search(r"\(at ([-\d.]+) ([-\d.]+) ([-\d.]+)\)", p).groups())
                self.pins.append((unit, re.search(r'\(number "([^"]*)"', p)[1], x, y, int(angle)))
                self.units.add(unit)
        self.units = sorted(self.units - {0}) or [1]
        self.place = {}
        for key in ("Reference", "Value"):
            p = self.property(body, key)
            self.place[key] = tuple(map(float, re.search(r"\(at ([-\d.]+) ([-\d.]+)", p).groups())), "justify left" in p
    @staticmethod
    def property(text, key):
        at = text.find(f'(property "{key}"'); return block(text, at) if at >= 0 else ""


# ---- Sheets -----------------------------------------------------------------------------
num = lambda v: f"{round(v, 4):g}"
class Sheet:
    all = []
    def __init__(self, file, title, paper="A3"):
        self.file, self.title, self.paper, self.items, self.used = file, title, paper, [], {}
        self.uuid = uid("sheet", file); self.column = self.row = 0; Sheet.all.append(self)
    def text(self, x, y, text, size=2.0):
        self.items.append(f'(text "{text}" (exclude_from_sim no) (at {x} {y} 0) (effects (font (size {size} {size}) (bold yes)) (justify left)) (uuid "{uid(self.file, "text", x, y)}"))')
    def label(self, net, x, y, angle):
        # The pin angle looks into the body, and the label must look away from it.
        turn = {0: 180, 180: 0, 90: 270, 270: 90}[angle]
        side = "right" if turn in (180, 270) else "left"
        self.items.append(f'(global_label "{net}" (shape passive) (at {num(x)} {num(y)} {turn}) (effects (font (size 1.27 1.27)) (justify {side})) (uuid "{uid(self.file, net, x, y)}")'
            f' (property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {num(x)} {num(y)} 0) (effects (font (size 1.27 1.27)) (hide yes))))')
    def part(self, ref, symbol, value, footprint, nets, at, nc=(), mpn="", bom=True, dnp=False, beside=False):
        """Place a part. `nets` maps pin numbers, or "a b c", to a net name; `at` is one point per unit."""
        s = Symbol(symbol); self.used[symbol] = s
        nets = {pin: net for pins, net in nets.items() for pin in pins.split()}
        nc = set(nc.split() if isinstance(nc, str) else nc)
        known = {n for _, n, *_ in s.pins}
        if known != set(nets) | nc or set(nets) & nc:
            raise SystemExit(f"{ref}: pins not decided or unknown: {sorted(known ^ (set(nets) | nc))} {sorted(set(nets) & nc)}")
        if isinstance(at[0], (int, float)): at = [at]
        if not ref.startswith("#"): parts.append((ref, value, footprint, mpn, bom, dnp))
        for unit, (x, y) in zip(s.units, at, strict=True):
            key = uid(ref, unit)
            fields = [("Reference", ref, False), ("Value", value, ref.startswith("#FLG")), ("Footprint", footprint, True), ("Datasheet", "~", True), ("MPN", mpn, True)]
            out = [f'(symbol (lib_id "{symbol}") (at {num(x)} {num(y)} 0) (unit {unit}) (exclude_from_sim no) (in_bom {"yes" if bom else "no"}) (on_board yes) (dnp {"yes" if dnp else "no"}) (uuid "{key}")']
            for name, content, hide in fields:
                (dx, dy), left = s.place.get(name, ((0, 0), False))
                if beside and not hide: (dx, dy), left = (2.54, 1.27 if name == "Reference" else -1.27), True
                out.append(f'(property "{name}" "{content}" (at {num(x + dx)} {num(y - dy)} {0}) (effects (font (size 1.27 1.27)){" (justify left)" if left else ""}{" (hide yes)" if hide else ""}))')
            for u, n, *_ in s.pins:
                if u in (0, unit): out.append(f'(pin "{n}" (uuid "{uid(ref, unit, n)}"))')
            out.append(f'(instances (project "{NAME}" (path "/{ROOT}/{self.uuid}" (reference "{ref}") (unit {unit})))))')
            self.items.append(" ".join(out))
            done = {}
            for u, n, px, py, angle in s.pins:
                if u not in (0, unit): continue
                spot, net = (x + px, y - py), nets.get(n)
                if spot in done:
                    if done[spot] != net: raise SystemExit(f"{ref}: stacked pins with different nets at {n}")
                    continue
                done[spot] = net
                if net: self.label(net, *spot, angle)
                else: self.items.append(f'(no_connect (at {num(spot[0])} {num(spot[1])}) (uuid "{uid(ref, unit, n, "nc")}"))')
    def grid(self, x, y, columns, step=12.7, height=45.72):
        self.origin, self.columns, self.step, self.height, self.count = (x, y), columns, step, height, 0
    def two(self, ref, value, a, b, footprint=None, symbol=None, mpn="", **more):
        """A two-pin part at the next place of the grid; `a` goes to pin 1."""
        kind = re.match(r"[A-Z]+", ref)[0]
        symbol = symbol or {"R": "Device:R", "C": "Device:C", "L": "Device:L", "FB": "Device:FerriteBead", "F": "Device:Polyfuse", "D": "Device:LED"}[kind]
        size = "0402" if kind == "R" or value in ("100n", "6.8p", "27p") else "0805" if kind == "C" else "0603"
        footprint = footprint or {"R": "Resistor_SMD:R_{}_{}Metric", "C": "Capacitor_SMD:C_{}_{}Metric", "FB": "Inductor_SMD:L_{}_{}Metric", "D": "LED_SMD:LED_{}_{}Metric"}[kind].format(size, {"0402": "1005", "0603": "1608", "0805": "2012"}[size])
        if kind == "D": self.count += 1  # Drawn lying down: room on both sides.
        at = self.origin[0] + self.count % self.columns * self.step, self.origin[1] + self.count // self.columns * self.height
        self.count += 1 + (kind == "D"); self.part(ref, symbol, value, footprint, {"1": a, "2": b}, at, mpn=mpn, beside=kind != "D", **more)
    def write(self, page):
        lib = "\n".join(s.text for s in self.used.values())
        head = f'(kicad_sch (version 20250114) (generator "nexo8_generate") (generator_version "9.0") (uuid "{self.uuid}") (paper "{self.paper}")\n(title_block (title "{self.title}") (date "{DATE}") (rev "{REVISION}") (company "Nexo8") (comment 1 "Sin revisar por un ingeniero ni fabricar"))\n'
        (OUT / self.file).write_text(head + f"(lib_symbols\n{lib})\n" + "\n".join(self.items) + "\n(embedded_fonts no))\n")

parts = []
def flag(sheet, *nets):
    """Tell the rule check that these nets are fed through a passive part."""
    for i, net in enumerate(nets):
        sheet.part(f"#FLG{len(flag.done) + 1:02}", "power:PWR_FLAG", "PWR_FLAG", "", {"1": net}, (sheet.flags[0] + 12.7 * i, sheet.flags[1]), bom=False); flag.done.append(net)
flag.done = []


# ---- Power ------------------------------------------------------------------------------
p = Sheet("power.kicad_sch", "Alimentación"); p.flags = (30.48, 256.54)
p.text(20, 20, "USB-C de 5 V, 1,2 V primero y 3,3 V cuando 1,2 V es bueno; rampas de 0,9 ms (el iCE40 pide 0,6 a 10 V/ms)")
p.part("J1", "Connector:USB_C_Receptacle_USB2.0_16P", "USB-C", "Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal",
    {"A1 A12 B1 B12 S1": "GND", "A4 A9 B4 B9": "VBUS", "A5": "CC1", "B5": "CC2", "A7 B7": "USB_DN", "A6 B6": "USB_DP"}, (53.34, 68.58), nc="A8 B8", mpn="USB4105-GF-A")
p.part("U1", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6",
    {"1 6": "USB_DP", "3 4": "USB_DN", "5": "VBUS", "2": "GND"}, (124.46, 68.58), mpn="USBLC6-2SC6")
for ref, x, enable, switch, feedback, good in (("U2", 195.58, "+5V", "SW_1V2", "FB_1V2", "PG_1V2"), ("U3", 276.86, "PG_1V2", "SW_3V3", "FB_3V3", "CRESET_N")):
    p.part(ref, "Regulator_Switching:TLV62569DDC", "TLV62569PDDC", "Package_TO_SOT_SMD:SOT-23-6",
        {"4": "+5V", "1": enable, "2": "GND", "3": switch, "6": feedback, "5": good}, (x, 68.58), mpn="TLV62569PDDCR")
p.grid(30.48, 134.62, 30)
p.two("F1", "0.75A", "VBUS", "+5V", "Fuse:Fuse_1206_3216Metric")
p.two("R1", "5.1k", "CC1", "GND"); p.two("R2", "5.1k", "CC2", "GND")
p.two("C1", "4.7u", "+5V", "GND"); p.two("C2", "4.7u", "+5V", "GND")
for n, rail, top, bottom in ((1, "1V2", "100k 1%", "100k 1%"), (2, "3V3", "453k 1%", "100k 1%")):
    p.two(f"L{n}", "2.2u", f"SW_{rail}", f"+{rail}", "Inductor_SMD:L_1210_3225Metric")
    p.two(f"R{2 * n + 1}", top, f"+{rail}", f"FB_{rail}"); p.two(f"R{2 * n + 2}", bottom, f"FB_{rail}", "GND")
    p.two(f"C{3 * n}", "6.8p", f"+{rail}", f"FB_{rail}")
    p.two(f"C{3 * n + 1}", {"1V2": "22u", "3V3": "10u"}[rail], f"+{rail}", "GND")  # The regulator takes 10 to 47 uF on its whole rail.
    p.two(f"C{3 * n + 2}", "100n", f"+{rail}", "GND")
p.two("R7", "100k", "+5V", "PG_1V2")
p.two("R8", "0", "+1V2", "+1V2_FPGA", "Resistor_SMD:R_0805_2012Metric"); p.two("R9", "0", "+3V3", "+3V3_FPGA", "Resistor_SMD:R_0805_2012Metric")
p.two("R10", "1k", "+3V3", "LED_PWR"); p.two("D1", "verde", "GND", "LED_PWR")
p.text(20, 190, "R8 y R9: puentes para intercalar un amperímetro en el núcleo y en las E/S de la FPGA")
for i, net in enumerate(("VBUS", "+5V", "+1V2", "+1V2_FPGA", "+3V3", "+3V3_FPGA", "GND", "CRESET_N", "CDONE", "CLK_12M", "DVI_SENSE", "PG_1V2")):
    p.part(f"TP{i + 1}", "Connector:TestPoint", net, "TestPoint:TestPoint_Pad_D1.5mm", {"1": net}, (30.48 + 15.24 * i, 215.9), bom=False)
for i in range(4): p.part(f"H{i + 1}", "Mechanical:MountingHole_Pad", "M3", "MountingHole:MountingHole_3.2mm_M3_Pad", {"1": "GND"}, (236.22 + 15.24 * i, 215.9), bom=False)
flag(p, "VBUS", "+5V", "+1V2", "+3V3", "+1V2_FPGA", "+3V3_FPGA", "GND")


# ---- USB bridge -------------------------------------------------------------------------
u = Sheet("usb.kicad_sch", "USB, programación y consola"); u.flags = (30.48, 256.54)
u.text(20, 20, "Canal A: graba la flash (mismo reparto que usa iceprog). Canal B: consola de NexoOS. 470 ohm: la FPGA gana si el puente arranca con salidas activas")
spare = "24 26 27 28 29 30 32 33 34 40 41 43 44 45 46 48 52 53 54 55 57 58 59 60 36 19 22".replace("24 ", "")
u.part("U4", "Interface_USB:FT2232HL", "FT2232HL", "Package_QFP:LQFP-64_10x10mm_P0.5mm",
    {"50 20 31 42 56": "+3V3", "49 12 37 64": "+1V8_USB", "7": "USB_DN", "8": "USB_DP", "6": "USB_REF", "14": "USB_RESET_N", "63": "EE_CS", "62": "EE_CLK", "61": "EE_DATA",
     "2": "XTAL_IN", "3": "XTAL_OUT", "13 10 1 5 11 15 25 35 47 51": "GND", "4": "+3V3_PHY", "9": "+3V3_PLL",
     "16": "FT_SCK", "17": "FT_MOSI", "18": "FT_MISO", "21": "FT_CS_N", "23": "FT_CDONE", "24": "FT_CRESET_N", "38": "UART_RX", "39": "UART_TX"},
    (127, 114.3), nc=spare, mpn="FT2232HL-REEL")
u.part("U5", "Memory_EEPROM:93LCxxBxxOT", "93LC56B", "Package_TO_SOT_SMD:SOT-23-6",
    {"5": "EE_CS", "4": "EE_CLK", "3": "EE_DATA", "1": "EE_DO", "6": "+3V3", "2": "GND"}, (254, 60.96), mpn="93LC56BT-I/OT")
u.part("Y1", "Device:Crystal_GND24", "12MHz", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", {"1": "XTAL_IN", "3": "XTAL_OUT", "2 4": "GND"}, (330.2, 60.96))
u.grid(218.44, 116.84, 13)
u.two("R11", "12k 1%", "USB_REF", "GND"); u.two("R12", "10k", "+3V3", "USB_RESET_N"); u.two("R13", "10k", "+3V3", "EE_DO"); u.two("R14", "2.2k", "EE_DO", "EE_DATA")
u.two("R35", "10k", "+3V3", "EE_CS"); u.two("R36", "10k", "+3V3", "EE_CLK")
u.two("C9", "27p", "XTAL_IN", "GND"); u.two("C10", "27p", "XTAL_OUT", "GND")
for i, (a, b, value) in enumerate((("FT_SCK", "FLASH_SCK", "470"), ("FT_MOSI", "FLASH_IO0", "470"), ("FT_MISO", "FLASH_IO1", "470"), ("FT_CS_N", "FLASH_CS_N", "470"), ("FT_CDONE", "CDONE", "1k"), ("FT_CRESET_N", "CRESET_N", "4.7k"))):
    u.two(f"R{15 + i}", value, a, b)
u.two("FB1", "600R", "+3V3", "+3V3_PHY"); u.two("FB2", "600R", "+3V3", "+3V3_PLL")
for i, (value, net) in enumerate((("4.7u", "+3V3_PHY"), ("100n", "+3V3_PHY"), ("4.7u", "+3V3_PLL"), ("100n", "+3V3_PLL"), ("3.3u", "+1V8_USB"), ("100n", "+1V8_USB"), ("100n", "+1V8_USB"), ("100n", "+1V8_USB"),
        ("4.7u", "+3V3"), ("100n", "+3V3"), ("100n", "+3V3"), ("100n", "+3V3"), ("100n", "+3V3"), ("100n", "+3V3"))): u.two(f"C{11 + i}", value, net, "GND")
flag(u, "+3V3_PHY", "+3V3_PLL")


# ---- FPGA and memories ------------------------------------------------------------------
f = Sheet("fpga.kicad_sch", "FPGA y memorias", "A2"); f.flags = (30.48, 375.92)
f.text(20, 20, "Los pines son los de hardware/icebreaker/pins.pcf: el mismo bitstream sirve aquí y en la iCEBreaker")
dvi = {f"DVI_{name}": pin for name, pin in dict(R3=4, R2=3, R1=2, R0=48, G3=47, G2=46, G1=45, G0=44, B3=43, B2=42, B1=36, B0=34, CLK=38, HSYNC=31, VSYNC=28, DE=32).items()}
fpga = {str(pin): net for net, pin in dvi.items()} | {
    "35": "CLK_12M", "10": "BUTTON_N", "6": "UART_RX", "9": "UART_TX", "11": "LED_R_N", "37": "LED_G_N", "27": "FRAM_CS_N", "25": "FRAM_MOSI", "21": "FRAM_MISO", "19": "FRAM_SCK",
    "26": "EXP1", "23": "EXP2", "20": "EXP3", "18": "EXP4", "14": "FLASH_IO0", "17": "FLASH_IO1", "12": "FLASH_IO2", "13": "FLASH_IO3", "15": "FLASH_SCK", "16": "FLASH_CS_N",
    "8": "CRESET_N", "7": "CDONE", "33 22 1 24": "+3V3_FPGA", "5 30": "+1V2_FPGA", "29": "VCC_PLL", "49": "GND"}
f.part("U6", "FPGA_Lattice:ICE40UP5K-SG48ITR", "iCE40UP5K-SG48", "Package_DFN_QFN:QFN-48-1EP_7x7mm_P0.5mm_EP5.6x5.6mm", fpga,
    [(88.9, 88.9), (203.2, 88.9), (317.5, 88.9), (431.8, 88.9)], nc="39 40 41", mpn="ICE40UP5K-SG48I")
f.part("U7", "Memory_Flash:W25Q32JVSS", "W25Q32JV", "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm",
    {"1": "FLASH_CS_N", "6": "FLASH_SCK", "5": "FLASH_IO0", "2": "FLASH_IO1", "3": "FLASH_IO2", "7": "FLASH_IO3", "8": "+3V3", "4": "GND"}, (88.9, 177.8), mpn="W25Q32JVSSIQ")
f.part("U8", "Memory_NVRAM:MB85RS256B", "FM25V02A", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
    {"1": "FRAM_CS_N", "2": "FRAM_MISO", "3 7 8": "+3V3", "4": "GND", "5": "FRAM_MOSI", "6": "FRAM_SCK"}, (177.8, 177.8), mpn="FM25V02A-G")
f.part("Y2", "Oscillator:ASE-xxxMHz", "12MHz", "Oscillator:Oscillator_SMD_Abracon_ASE-4Pin_3.2x2.5mm", {"1 4": "+3V3", "2": "GND", "3": "CLK_12M"}, (266.7, 177.8), mpn="ASE-12.000MHZ-LC-T")
f.part("SW1", "Switch:SW_Push", "RESET", "Button_Switch_SMD:SW_SPST_B3U-1000P", {"1": "BUTTON_N", "2": "GND"}, (350.52, 170.18), mpn="B3U-1000P")
f.part("SW2", "Switch:SW_Push", "RECARGA", "Button_Switch_SMD:SW_SPST_B3U-1000P", {"1": "CRESET_N", "2": "GND"}, (350.52, 187.96), mpn="B3U-1000P")
f.part("J2", "Connector:Conn_01x06_Pin", "Expansión", "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical",
    {"1": "EXP1", "2": "EXP2", "3": "EXP3", "4": "EXP4", "5": "GND", "6": "+3V3"}, (431.8, 177.8))
f.grid(45.72, 248.92, 42)
f.two("R21", "47k", "+3V3", "CRESET_N"); f.two("R22", "10k", "+3V3", "CDONE"); f.two("R23", "10k", "+3V3", "FLASH_CS_N"); f.two("R24", "10k", "+3V3", "FLASH_IO2"); f.two("R25", "10k", "+3V3", "FLASH_IO3")
f.two("R26", "10k", "+3V3", "FRAM_CS_N"); f.two("R27", "10k", "+3V3", "BUTTON_N"); f.two("R28", "100", "+1V2_FPGA", "VCC_PLL")
f.two("R29", "1k", "+3V3", "LED_R_A"); f.two("D2", "rojo", "LED_R_N", "LED_R_A"); f.two("R30", "1k", "+3V3", "LED_G_A"); f.two("D3", "verde", "LED_G_N", "LED_G_A")
for i, (value, net) in enumerate((("10u", "VCC_PLL"), ("100n", "VCC_PLL"), ("10u", "+1V2_FPGA"), ("100n", "+1V2_FPGA"), ("100n", "+1V2_FPGA"), ("4.7u", "+3V3_FPGA"), ("100n", "+3V3_FPGA"), ("100n", "+3V3_FPGA"), ("100n", "+3V3_FPGA"), ("100n", "+3V3_FPGA"),
        ("100n", "+3V3"), ("100n", "+3V3"), ("100n", "+3V3"))): f.two(f"C{25 + i}", value, net, "GND")


# ---- Video ------------------------------------------------------------------------------
v = Sheet("video.kicad_sch", "Salida de vídeo digital"); v.flags = (30.48, 256.54)
v.text(20, 20, "Señal DVI de 640 x 480 por un conector tipo A. 4 bits por color, repetidos para llegar a 8. Dato capturado en el flanco de subida")
data = {}
for base, colour in ((16, "R"), (8, "G"), (0, "B")):
    for bit in range(8): data[base + bit] = f"DVI_{colour}{bit % 4}"
pin_of = lambda d: 63 - d if d < 6 else 61 - d if d < 12 else 59 - d
v.part("U9", "nexo8:TFP410", "TFP410PAP", "Package_QFP:Texas_TQFP-64-1EP_10x10mm_P0.5mm_EP8x8mm_Mask5x5mm_ThermalVias",
    {str(pin_of(d)): net for d, net in data.items()} | {"57": "DVI_CLK_S", "56": "GND", "2": "DVI_DE", "4": "DVI_HSYNC", "5": "DVI_VSYNC",
     "1 12 33": "+3V3_DVDD", "3 9 10 15 49": "+3V3", "13 14 35 34 6 7 8 16 48 64 17 20 26 32 65": "GND", "18": "+3V3_VPLL", "23 29": "+3V3_TMDS", "19": "DVI_SWING", "11": "DVI_SENSE",
     "31": "TMDS2_P", "30": "TMDS2_N", "28": "TMDS1_P", "27": "TMDS1_N", "25": "TMDS0_P", "24": "TMDS0_N", "22": "TMDSC_P", "21": "TMDSC_N"}, (114.3, 111.76), mpn="TFP410PAP")
v.part("J3", "Connector:HDMI_A", "Vídeo", "Connector_Video:HDMI_A_Molex_208658-1001_Horizontal",
    {"1": "TMDS2_P", "3": "TMDS2_N", "4": "TMDS1_P", "6": "TMDS1_N", "7": "TMDS0_P", "9": "TMDS0_N", "10": "TMDSC_P", "12": "TMDSC_N", "2 5 8 11 17 SH": "GND", "18": "+5V_VIDEO", "19": "VIDEO_HPD"},
    (236.22, 88.9), nc="13 14 15 16", mpn="2086581001")
for ref, y, a, b in (("U10", 60.96, "TMDS2", "TMDS1"), ("U11", 116.84, "TMDS0", "TMDSC")):
    v.part(ref, "Power_Protection:TPD4E02B04DQA", "TPD4E02B04", "Package_SON:USON-10_2.5x1.0mm_P0.5mm",
        {"1 10": a + "_P", "2 9": a + "_N", "4 7": b + "_P", "5 6": b + "_N", "3 8": "GND"}, (327.66, y),  # The pairs go straight through its unused pins.
        mpn="TPD4E02B04DQAR")
v.grid(190.5, 175.26, 16)
v.two("R31", "33", "DVI_CLK", "DVI_CLK_S"); v.two("R32", "510 1%", "+3V3_TMDS", "DVI_SWING"); v.two("R33", "4.7k", "+3V3", "DVI_SENSE"); v.two("R34", "100k", "VIDEO_HPD", "GND")
v.two("F2", "0.2A", "+5V", "+5V_VIDEO", "Fuse:Fuse_1206_3216Metric"); v.two("FB3", "600R", "+3V3", "+3V3_TMDS"); v.two("FB4", "600R", "+3V3", "+3V3_VPLL"); v.two("FB5", "600R", "+3V3", "+3V3_DVDD")
for i, (value, net) in enumerate((("100n", "+5V_VIDEO"), ("4.7u", "+3V3_TMDS"), ("100n", "+3V3_TMDS"), ("100n", "+3V3_TMDS"), ("4.7u", "+3V3_VPLL"), ("100n", "+3V3_VPLL"), ("4.7u", "+3V3_DVDD"), ("100n", "+3V3_DVDD"), ("100n", "+3V3_DVDD"), ("100n", "+3V3_DVDD"), ("100n", "+3V3_VPLL"), ("100n", "+3V3_VPLL"))): v.two(f"C{38 + i}", value, net, "GND")
flag(v, "+3V3_TMDS", "+3V3_VPLL", "+3V3_DVDD", "+5V_VIDEO")


# ---- Files ------------------------------------------------------------------------------
def main():
    refs = [r for r, *_ in parts]
    if len(set(refs)) != len(refs): raise SystemExit("repeated reference")
    boxes = []
    for i, s in enumerate(Sheet.all):
        s.write(i + 2)
        x, y = 40 + i % 2 * 110, 50 + i // 2 * 50
        boxes.append(f'(sheet (at {x} {y}) (size 80 25) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (stroke (width 0.15) (type solid)) (fill (color 0 0 0 0)) (uuid "{s.uuid}")'
            f' (property "Sheetname" "{s.title}" (at {x} {y - 1} 0) (effects (font (size 2 2)) (justify left bottom))) (property "Sheetfile" "{s.file}" (at {x} {y + 26} 0) (effects (font (size 1.27 1.27)) (justify left top)))'
            f' (instances (project "{NAME}" (path "/{ROOT}" (page "{i + 2}")))))')
    (OUT / f"{NAME}.kicad_sch").write_text(f'(kicad_sch (version 20250114) (generator "nexo8_generate") (generator_version "9.0") (uuid "{ROOT}") (paper "A4")\n'
        f'(title_block (title "Nexo8: placa propia") (date "{DATE}") (rev "{REVISION}") (company "Nexo8") (comment 1 "Sin revisar por un ingeniero ni fabricar"))\n(lib_symbols)\n'
        + "\n".join(boxes) + '\n(sheet_instances (path "/" (page "1")))\n(embedded_fonts no))\n')
    (OUT / "sym-lib-table").write_text('(sym_lib_table\n  (version 7)\n  (lib (name "nexo8")(type "KiCad")(uri "${KIPRJMOD}/nexo8.kicad_sym")(options "")(descr ""))\n)\n')
    if not (OUT / f"{NAME}.kicad_pro").exists():
        (OUT / f"{NAME}.kicad_pro").write_text(json.dumps({"meta": {"filename": f"{NAME}.kicad_pro", "version": 3}}, indent=2) + "\n")
    groups = {}
    for ref, value, footprint, mpn, bom, dnp in parts:
        if bom: groups.setdefault((value, footprint, mpn), []).append(ref)
    key = lambda r: (re.match(r"[A-Z]+", r)[0], int(re.search(r"\d+", r)[0]))
    rows = sorted((sorted(refs, key=key), *k) for k, refs in groups.items()); rows.sort(key=lambda r: key(r[0][0]))
    lines = ["Referencias,Cantidad,Valor,Huella,Fabricante (MPN)"] + [f'"{" ".join(r)}",{len(r)},{v},{fp},{m}' for r, v, fp, m in rows]
    (OUT / "bom.csv").write_text("\n".join(lines) + "\n")
    print(f"{len(refs)} parts, {sum(len(r[0]) for r in rows)} to buy in {len(rows)} lines")

if __name__ == "__main__": main()
