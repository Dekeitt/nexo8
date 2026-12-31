"""An 8 KiB SRAM block for the study of the whole chip: its outline, its pins and its timing.

It is not a block that can be made. The size is that of sky130_sram_8kbyte_1rw_64x1024_8,
from table I of "SRAM Design with OpenRAM in SkyWater 130nm" (ISCAS 2023), which was taped
out. The place of its pins is an assumption, and so is its timing: see TIMING.
"""
WIDTH, HEIGHT = 830.7, 541.7
# In ns: setup and hold, as simulated for a 1 KiB block in tables 6.1 to 6.3 of S. Crow's thesis
# (UC Santa Cruz, 2023), and data after the falling edge, a guess: three times that block's.
TIMING = {"slow": (1.32, 1.33, 12.6), "typical": (0.51, 0.53, 8.4), "fast": (0.57, 0.58, 5.4)}
BUSES = {"wmask0": (8, "input"), "addr0": (10, "input"), "din0": (64, "input"), "dout0": (64, "output")}

def pins():
    """Data on the lower side, address and control on the left one: (name, direction, layer, x, y)."""
    names = [f"{bus}[{i}]" for bus in ("wmask0",) for i in range(8)]
    for i in range(64): names += [f"din0[{i}]", f"dout0[{i}]"]
    pitch = 0.92 * int((WIDTH - 40) / len(names) / 0.92)
    for n, name in enumerate(names):
        yield name, "OUTPUT" if name.startswith("dout") else "INPUT", "met4", 20.24 + n * pitch, None
    for n, name in enumerate(["clk0", "csb0", "web0"] + [f"addr0[{i}]" for i in range(10)]):
        yield name, "INPUT", "met3", None, 200.6 + n * 10.2

def lef():
    out = [f"VERSION 5.7 ;\nBUSBITCHARS \"[]\" ;\nDIVIDERCHAR \"/\" ;\nMACRO nexo8_sram\n  CLASS BLOCK ;\n  ORIGIN 0 0 ;\n  SIZE {WIDTH} BY {HEIGHT} ;\n  SYMMETRY X Y ;"]
    def rect(layer, *box): return f"      LAYER {layer} ;\n        RECT {' '.join(f'{v:.3f}' for v in box)} ;"
    for name, direction, layer, x, y in pins():
        box = (x - 0.15, 0, x + 0.15, 2) if y is None else (0, y - 0.15, 2, y + 0.15)
        out.append(f"  PIN {name}\n    DIRECTION {direction} ;\n    USE {'CLOCK' if name == 'clk0' else 'SIGNAL'} ;\n    PORT\n{rect(layer, *box)}\n    END\n  END {name}")
    for name, use, at in (("VPWR", "POWER", 4), ("VGND", "GROUND", 7)):    # a ring each
        w, h = WIDTH - at, HEIGHT - at
        ring = [rect("met4", at, at, at + 2, h), rect("met4", w - 2, at, w, h), rect("met3", at, at, w, at + 2), rect("met3", at, h - 2, w, h)]
        out.append(f"  PIN {name}\n    DIRECTION INOUT ;\n    USE {use} ;\n    SHAPE RING ;\n    PORT\n" + "\n".join(ring) + f"\n    END\n  END {name}")
    # Nothing else may use the layers under met5.
    boxes = [rect(layer, 3, 3, WIDTH - 3, HEIGHT - 3) for layer in ("li1", "met1", "met2")] + [rect(layer, 10, 10, WIDTH - 10, HEIGHT - 10) for layer in ("met3", "met4")]
    return "\n".join(out + ["  OBS"] + boxes + ["  END", "END nexo8_sram", "END LIBRARY\n"])

def liberty(corner):
    setup, hold, access = TIMING[corner]
    volts, celsius = {"slow": (1.6, 100), "typical": (1.8, 25), "fast": (1.95, -40)}[corner]
    flat = lambda kind, value: f'{kind} (scalar) {{ values("{value}"); }}'
    check = f"""timing() {{ related_pin : "clk0"; timing_type : setup_rising; {flat("rise_constraint", setup)} {flat("fall_constraint", setup)} }}
      timing() {{ related_pin : "clk0"; timing_type : hold_rising; {flat("rise_constraint", hold)} {flat("fall_constraint", hold)} }}"""
    # The array is read while the clock is low.
    answer = f"""timing() {{ related_pin : "clk0"; timing_type : falling_edge; {flat("cell_rise", access)} {flat("cell_fall", access)} {flat("rise_transition", 0.3)} {flat("fall_transition", 0.3)} }}"""
    types = "".join(f"  type (b{n}) {{ base_type : array; data_type : bit; bit_width : {n}; bit_from : {n - 1}; bit_to : 0; downto : true; }}\n" for n in (8, 10, 64))
    ports = "".join(f"""    bus({name}) {{ bus_type : b{n}; direction : {way}; {"capacitance : 0.007;" if way == "input" else "max_capacitance : 0.3;"}
      {check if way == "input" else answer} }}\n""" for name, (n, way) in BUSES.items())
    ports += "    pin(clk0) { direction : input; clock : true; capacitance : 0.02; }\n"
    ports += "".join(f"    pin({name}) {{ direction : input; capacitance : 0.007;\n      {check} }}\n" for name in ("csb0", "web0"))
    return f"""library (nexo8_sram_{corner}) {{
  delay_model : table_lookup; time_unit : "1ns"; voltage_unit : "1V"; current_unit : "1mA"; leakage_power_unit : "1nW"; pulling_resistance_unit : "1kohm"; capacitive_load_unit(1, pf);
  nom_process : 1; nom_voltage : {volts}; nom_temperature : {celsius}; default_max_transition : 1.5;
  input_threshold_pct_rise : 50; input_threshold_pct_fall : 50; output_threshold_pct_rise : 50; output_threshold_pct_fall : 50;
  slew_lower_threshold_pct_rise : 20; slew_lower_threshold_pct_fall : 20; slew_upper_threshold_pct_rise : 80; slew_upper_threshold_pct_fall : 80;
{types}  cell (nexo8_sram) {{
    area : {WIDTH * HEIGHT:.0f}; dont_touch : true; interface_timing : true;
{ports}  }}
}}
"""

def write(folder):
    (folder / "sram.lef").write_text(lef())
    for corner in TIMING: (folder / f"sram_{corner}.lib").write_text(liberty(corner))

# Two columns and three rows. The sixth place is for the logic, which also fills the channels.
CHANNEL, GAP, MARGIN = 280, 90, 20
DIE = (2 * WIDTH + CHANNEL + 2 * MARGIN, 3 * HEIGHT + 2 * GAP + 2 * MARGIN)
def gaps():
    """The passages between blocks, for the wires of their pins: only buffers may stand there."""
    left, right, up = MARGIN, MARGIN + WIDTH + CHANNEL, HEIGHT + GAP
    return [(x, MARGIN + n * up - GAP, x + WIDTH, MARGIN + n * up) for x, n in ((left, 1), (right, 1), (left, 2))]
def places():
    """Where each block goes and how it is turned, so that its pins look at the logic."""
    x = (MARGIN, MARGIN + WIDTH + CHANNEL); y = [MARGIN + n * (HEIGHT + GAP) for n in range(3)]
    return {"gpu.vram.bank.g_block[0].block": (x[0], y[0], "R180"), "gpu.vram.bank.g_block[1].block": (x[1], y[0], "MX"),
            "gpu.vram.bank.g_block[2].block": (x[0], y[1], "MY"), "gpu.vram.bank.g_block[3].block": (x[1], y[1], "R0"),
            "fabric.ram.bank.g_block[0].block": (x[0], y[2], "MY")}
