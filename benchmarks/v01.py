"""Rewrite v0.2 assembly for ISA v0.1, which cannot operate A with memory.

Used only to measure v0.2: both versions come from the same source. `OPM VAR`
becomes a call to a two-instruction routine in RAM, `OP #imm / RET`, whose
immediate byte is the variable itself. It is the cheapest v0.1 equivalent known
here that preserves X and the flags, but it needs code that modifies itself.
"""
import re

from emulator.nexo8 import ISA

STUBS = 0x2060
INSTRUCTION = re.compile(r"(\s*)(\w+)(M)\s+(\w+)")
EQUATE = re.compile(r"(\w+)\s*=\s*0x[0-9a-f]+")


def v02(source: str) -> str:
    """The same program without the short forms of v0.3."""
    return re.sub(r"(?m)^\.compact\b.*\n", "", source)


def lower(source: str) -> tuple[str, int]:
    """Return v0.1 source and the number of bytes of RAM routines."""
    lines, stubs = v02(source).splitlines(), {}  # variable -> operation
    for line in lines:
        match = INSTRUCTION.match(line)
        if match and match[2] + "M" in ISA:
            if stubs.setdefault(match[4], match[2]) != match[2]:
                raise ValueError(f"{match[4]} is the operand of two operations")
    place = {name: STUBS + 3 * i for i, name in enumerate(stubs)}
    result, started = [], False
    for line in lines:
        match, equate = INSTRUCTION.match(line), EQUATE.match(line)
        if equate and equate[1] in place:
            line = f"{equate[1]} = {place[equate[1]] + 1:#x}"
        elif match and match[4] in place:
            line = f"{match[1]}CALL {place[match[4]]:#x}"
        if not started and line.startswith("    "):
            started = True
            result += ["    LDX 0", "v01_copy:", "    LDAX v01_image", f"    STAX {STUBS:#x}",
                       "    INX", "    TXA", f"    CMP {3 * len(stubs)}", "    JNZ v01_copy"]
        result.append(line)
    image = [f"{ISA[op][0]},0,{ISA['RET'][0]}" for op in stubs.values()]
    at = result.index("code_end:") + 1
    result[at:at] = ["v01_image:", "    .byte " + ",".join(image)]
    return "\n".join(result), 3 * len(stubs)
