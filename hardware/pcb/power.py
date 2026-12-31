#!/usr/bin/env python3
"""Current, voltage lost in the copper and heat of the board, worst case: python3 hardware/pcb/power.py

Reads the tracks of nexo8.kicad_pcb. The currents are the maxima of the data sheets where they
give one; the rest are marked as assumed. It is an estimate to size the board, not a measurement.
"""
import math, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_pcb import CopperTests as Board

# mA from 3.3 V: part, pins that share it, and whether the figure is assumed.
LOADS = {"TFP410": (("U9.1 U9.12 U9.33", 120, True), ("U9.23 U9.29", 80, True), ("U9.18", 50, True)),     # 250 in all, data sheet; the split is assumed
    "FT2232H": (("U4.50", 70, False), ("U4.4 U4.9", 60, False), ("U4.20 U4.31 U4.42 U4.56", 10, True)),
    "FPGA, E/S": (("U6.1 U6.22 U6.24 U6.33", 10, True),), "Flash": (("U7.8", 25, False),), "FRAM, EEPROM, reloj y luces": (("U8.8", 3, False), ("U5.6", 2, True), ("Y2.4", 10, True), ("R10.1 R29.1 R30.1", 5, True))}
CORE, MONITOR = 20, 55                   # mA of the FPGA at 1.2 V (assumed) and of the monitor at 5 V.
GOOD = {"3V3": 0.88, "1V2": 0.75}        # Efficiency of the regulators, assumed below the curves of the data sheet.
FERRITE, FUSE = 0.4, 0.3                 # Ohm, assumed.
RHO, FILM, CORE_FILM, BARREL = 1.72e-8 * 1.2, 35e-6, 15e-6, 20e-6  # Copper at 75 C; thickness of faces, planes and holes in m.
AIR = 8                                  # W/m2K of each face in still air, with radiation. Low on purpose.
JUNCTION = {"U9": 11.3, "U4": 37.7, "U3": 31.2, "U2": 31.2}  # C/W to the board; of U4 the data sheet gives only the one to air: too high, on the safe side.

def drops(net, source, loads):
    """Volts lost from pin `source` to each load (pin: ampere) of a net, over its tracks and holes."""
    pads = [p for p in Board.pads if p["net"] == net]; copper = Board.copper[net]; plane = net in Board.planes.values(); parent = {}
    def find(a):
        while parent.setdefault(a, a) != a: a = parent[a]
        return a
    spots = [(tuple(t[e]), f) for t in copper for e in "ab" for f in t["faces"]]; spots = list(dict.fromkeys(spots)); links = []
    for p in pads:
        for q in spots:
            if q[1] in p["faces"] and Board.on(p, q[0]): parent[find(q)] = find(p["name"])
        if p["hole"] and plane: parent[find(p["name"])] = find("plane")
    for name, zone in Board.poured:
        if name != net: continue
        xs, ys = zip(*zone); inside = lambda x, y: min(xs) < x < max(xs) and min(ys) < y < max(ys)
        for p in pads:
            if "F.Cu" in p["faces"] and inside(p["x"], p["y"]): parent[find(p["name"])] = find("pour")
        for q in spots:
            if q[1] == "F.Cu" and inside(*q[0]): parent[find(q)] = find("pour")
    for t in copper:
        if t["hole"]:
            hole = lambda length: RHO * length / (math.pi * 0.25e-3 * BARREL)
            links += [((tuple(t["a"]), "F.Cu"), "plane", hole(1.3e-3)), ((tuple(t["a"]), "B.Cu"), "plane", hole(0.3e-3))] if plane else [((tuple(t["a"]), "F.Cu"), (tuple(t["a"]), "B.Cu"), hole(1.6e-3))]
            continue
        face, = t["faces"]; on = sorted((math.dist(q[0], t["a"]), q) for q in spots if q[1] == face and Board.gap(t, q[0]) < -t["w"] / 2 + 1e-3)
        links += [(a, b, RHO * (e - d) * 1e-3 / (t["w"] * 1e-3 * FILM)) for (d, a), (e, b) in zip(on, on[1:])]
    web = {}
    for a, b, ohm in links:
        a, b = find(a), find(b)
        if a != b:
            for u, v in ((a, b), (b, a)): web.setdefault(u, {})[v] = web.setdefault(u, {}).get(v, 0) + 1 / max(ohm, 1e-9)
    root = find(source); current = {n: 0.0 for n in web}
    for pin, ampere in loads.items(): current[find(pin)] = current.get(find(pin), 0.0) + ampere
    seen, todo = {root}, [root]
    while todo:
        for v in web.get(todo.pop(), {}):
            if v not in seen: seen.add(v); todo.append(v)
    order = []; rest = {n: dict(web[n]) for n in seen}
    while len(rest) > 1:  # Fold the nodes one by one into their neighbours, the least joined first.
        n = min((n for n in rest if n != root), key=lambda n: len(rest[n])); arms = rest.pop(n); total = sum(arms.values()); order.append((n, arms, total, current[n]))
        for u, g in arms.items():
            del rest[u][n]; current[u] += current[n] * g / total
            for v, h in arms.items():
                if u != v: rest[u][v] = rest[u].get(v, 0) + g * h / total
    volt = {root: 0.0}
    for n, arms, total, ampere in reversed(order): volt[n] = (sum(g * volt[u] for u, g in arms.items()) + ampere) / total
    return {pin: volt[find(pin)] for pin in loads}

def heat(watts, width=90, height=60, step=2):
    """Rise in C of each square of the board over the air, with the parts as sources."""
    nx, ny = width // step, height // step; sheet = 390 * (2 * CORE_FILM * 0.9 + FILM * (0.5 + 0.85)) + 0.3 * 1.5e-3; loss = 2 * AIR * (step * 1e-3) ** 2
    source = [[0.0] * nx for _ in range(ny)]
    for ref, watt in watts.items():
        pads = [p for p in Board.pads if p["name"].split(".")[0] == ref]; xs, ys = [p["x"] - 100 for p in pads], [p["y"] - 60 for p in pads]
        cells = [(j, i) for j in range(ny) for i in range(nx) if min(xs) - step / 2 <= (i + 0.5) * step <= max(xs) + step / 2 and min(ys) - step / 2 <= (j + 0.5) * step <= max(ys) + step / 2]
        for j, i in cells: source[j][i] += watt / len(cells)
    rise = [[sum(watts.values()) / (loss * nx * ny)] * nx for _ in range(ny)]
    for _ in range(3000):
        most = 0
        for j in range(ny):
            for i in range(nx):
                near = [rise[b][a] for a, b in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)) if 0 <= a < nx and 0 <= b < ny]
                new = rise[j][i] + 1.85 * ((source[j][i] + sheet * sum(near)) / (loss + sheet * len(near)) - rise[j][i]); most = max(most, abs(new - rise[j][i])); rise[j][i] = new
        if most < 1e-5: break
    kept = sum(map(sum, rise)) * loss
    assert abs(kept - sum(watts.values())) < 1e-2 * kept  # What goes in must go out to the air.
    at = lambda ref: max(rise[min(ny - 1, max(0, int((p["y"] - 60) / step)))][min(nx - 1, max(0, int((p["x"] - 100) / step)))] for p in Board.pads if p["name"].split(".")[0] == ref)
    return rise, at

def study():
    Board.setUpClass(); out = {}
    parts = {name: sum(ma for _, ma, _ in rows) for name, rows in LOADS.items()}; rail = sum(parts.values()) / 1000
    core = CORE / 1000; monitor = MONITOR / 1000
    into3, into1 = rail * 3.3 / GOOD["3V3"] / 5, core * 1.2 / GOOD["1V2"] / 5; usb = into3 + into1 + monitor
    out["parts"], out["rail"], out["usb"] = parts, rail, usb
    pins = {pin: ma / 1000 / len(p.split()) for rows in LOADS.values() for p, ma, _ in rows for pin in p.split()}; pick = lambda net: {p: a for p, a in pins.items() if p in {q["name"] for q in Board.pads if q["net"] == net}}
    lost = {}
    lost["VBUS"] = max(drops("VBUS", "J1.A4", {"F1.1": usb}).values()) + usb * FUSE
    five = drops("+5V", "F1.2", {"U3.4": into3, "U2.4": into1, "F2.1": monitor}); lost["+5V"] = max(five.values())
    main = pick("+3V3"); bridges = {"FB1.1": "+3V3_PHY", "FB2.1": "+3V3_PLL", "FB3.1": "+3V3_TMDS", "FB4.1": "+3V3_VPLL", "FB5.1": "+3V3_DVDD", "R9.1": "+3V3_FPGA"}
    for pin, net in bridges.items(): main[pin] = sum(pick(net).values())
    first = drops("+3V3", "L2.2", main); lost["+3V3"] = max(first.values())
    for pin, net in bridges.items(): lost[net] = first[pin] + main[pin] * (0.02 if pin == "R9.1" else FERRITE) + max(drops(net, pin.replace(".1", ".2"), pick(net)).values())
    lost["+1V2_FPGA"] = drops("+1V2", "L1.2", {"R8.1": core})["R8.1"] + core * 0.02 + max(drops("+1V2_FPGA", "R8.2", {"U6.5": core / 2, "U6.30": core / 2}).values())
    out["lost"] = lost
    watts = {"U9": parts["TFP410"] / 1000 * 3.3 + 0.12, "U4": parts["FT2232H"] / 1000 * 3.3, "U6": 0.01 * 3.3 + core * 1.2, "U7": 0.025 * 3.3, "Y2": 0.033, "F1": usb ** 2 * FUSE,
        "U3": rail * 3.3 * (1 / GOOD["3V3"] - 1), "U2": core * 1.2 * (1 / GOOD["1V2"] - 1)}  # 0.12 W come in from the monitor.
    rise, at = heat(watts); out["watts"] = watts; out["board"] = max(map(max, rise)); out["chips"] = {ref: at(ref) + watts[ref] * JUNCTION[ref] for ref in JUNCTION}
    return out

if __name__ == "__main__":
    r = study()
    for name, ma in r["parts"].items(): print(f"{name:28} {ma:4} mA de 3,3 V")
    print(f"3,3 V: {r['rail'] * 1000:.0f} mA; USB: {r['usb'] * 1000:.0f} mA de 5 V")
    for net, volt in r["lost"].items(): print(f"caida {net:10} {volt * 1000:6.1f} mV")
    print(f"calor: {sum(r['watts'].values()):.2f} W; la placa sube {r['board']:.0f} C sobre el aire")
    for ref, c in r["chips"].items(): print(f"union de {ref}: +{c:.0f} C con {r['watts'][ref]:.2f} W")
