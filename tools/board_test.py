"""First run on a real board: build the test ROM, drive it and write a report.

    python3 tools/board_test.py -o build/board_test.asm      the ROM, see `make fpga-test`
    python3 tools/board_test.py --port /dev/ttyUSB1          the tests, with questions
    python3 tools/board_test.py --port /dev/ttyUSB1 --minutes 60 --power

Needs pyserial to talk to a board. The FRAM keeps its contents, unless the board loses
power or is reset in the middle of its test. See docs/board-test.md.
"""
from datetime import datetime
from pathlib import Path
import argparse
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))
from tools.assemble import assemble, assemble_with_labels
from tools.font import font

CODE = 0x3F20
BANNER, PROMPT = b"NEXO8 TEST 1", b"\r\n> "
TEXTS = {"hello": "\r\nNEXO8 TEST 1", "ready": "\r\n> ", "good": "\r\nOK", "wrong": "\r\nBAD ",
         "help": "\r\nm v f t e b o g x"}
LABELS = [(1, 11, "NEXO8 BOARD TEST"), (4, 1, "GRAY"), (6, 1, "RED"), (8, 1, "GREEN"), (10, 1, "BLUE"),
          (18, 4, "PIXELS"), (18, 16, "COLUMNS"), (18, 30, "LINES")]


def pattern(colour):
    return bytes(colour(x, y) * 16 | colour(x + 1, y) for y in range(8) for x in range(0, 8, 2))


def source(ram_end=0x3F, video_end=0xC0):
    """The program; a simulation of the circuit asks for less memory, to end sooner."""
    code, places = assemble_with_labels((ROOT / "firmware/board_test_ram.asm").read_text(), origin=CODE)
    assert len(code) <= 0x60
    texts, starts = b"", {}
    for name, text in TEXTS.items():
        starts[name] = len(texts)
        texts += text.encode() + b"\0"
    on = lambda yes: 15 if yes else 0
    tiles = b"".join([pattern(lambda x, y, c=c: c) for c in range(16)] + [
        pattern(lambda x, y: on(y == 0)), pattern(lambda x, y: on(x == 0)), pattern(lambda x, y: on(x == 0 or y == 0)),
        pattern(lambda x, y: on((x + y) % 2)), pattern(lambda x, y: on(x % 2)), pattern(lambda x, y: on(y % 2))]).ljust(768, b"\0")
    at = lambda row, column, page=0x50: (page << 8) + 128 * row + 2 * column
    across, down = 0x10, 0x20    # mirrored
    rectangles = [(at(0, 0, 0x40), 64, 32, 0, 0), (at(0, 0), 64, 32, 0, 1), (at(0, 0), 40, 1, 16, 1), (at(29, 0), 40, 1, 16, 1 | down),
                  (at(0, 0), 1, 30, 17, 1), (at(0, 39), 1, 30, 17, 1 | across), (at(0, 0), 1, 1, 18, 1), (at(0, 39), 1, 1, 18, 1 | across),
                  (at(29, 0), 1, 1, 18, 1 | down), (at(29, 39), 1, 1, 18, 1 | down | across),
                  (at(13, 2), 11, 5, 19, 1), (at(13, 14), 11, 5, 20, 1), (at(13, 27), 11, 5, 21, 1)]
    ramps = b"".join(bytes([at(row, 7) >> 8, at(row, 7) & 255, 1 + (row - 4) // 2]) for row in range(4, 12))
    colours = [0] * 15 + [0xFFF] + [n * unit for unit in (0x111, 0x100, 0x010, 0x001) for n in range(16)]
    labels = b"".join(bytes([at(row, column, 0x40) >> 8, at(row, column, 0x40) & 255]) + text.encode() + b"\0" for row, column, text in LABELS)
    letters, wires = font(), [0] + [1 << n for n in range(15)]
    data = {"ram_code": code.ljust(0x60, b"\0"), "texts": texts, "palette": b"".join(c.to_bytes(2, "little") for c in colours),
            "font": letters[:256], "font1": letters[256:512], "font2": letters[512:], "tiles": tiles[:256], "tiles1": tiles[256:512], "tiles2": tiles[512:],
            "rectangles": b"".join(bytes([a & 255, a >> 8, *rest]) for a, *rest in rectangles), "rectangles_end": bytes([6 * len(rectangles)]),
            "ramps": ramps + b"\0", "labels": labels + b"\0", "fram_low": bytes(w & 255 for w in wires), "fram_high": bytes(w >> 8 for w in wires),
            "fram_marks": bytes(n * 17 for n in range(16))}
    assert all(len(block) <= 256 for block in data.values())
    return ("".join(f"{name} = {value}\n" for name, value in {**places, **starts, 'ram_end': ram_end, 'video_end': video_end}.items()) + (ROOT / "firmware/board_test.asm").read_text()
            + "".join(f"{name}: .byte {','.join(map(str, block))}\n" for name, block in data.items()))


def build(**ends):
    return assemble(source(**ends))


class Board:
    """The test ROM at the other end of a serial port."""
    def __init__(self, port, now=time.monotonic):
        self.port, self.now = port, now

    def until(self, marker, seconds):
        data, end = b"", self.now() + seconds
        while not data.endswith(marker):
            data += self.port.read(1)
            if self.now() > end:
                raise TimeoutError(f"expected {marker!r}, got {data[-60:]!r}")
        return data

    def ask(self, letter, seconds=10):
        """Send a command and return its answer without the prompt."""
        self.port.write(letter.encode())
        return self.until(PROMPT, seconds)[:-len(PROMPT)].decode("ascii", "replace").strip()

    def memory(self, letter):
        answer = self.ask(letter)
        if answer == "OK":
            return True, "correcta"
        fields = answer.split()
        if len(fields) != 3 or fields[0] != "BAD":
            return False, f"respuesta inesperada: {answer!r}"
        return False, f"dirección {fields[1]}, bits que fallan {int(fields[2], 16):08b}"

    def echo(self):
        sent = bytes(range(256))
        self.port.write(b"e" + sent)
        back, end = b"", self.now() + 5
        while len(back) < 256 and self.now() < end:
            back += self.port.read(1)
        wrong = sum(a ^ 255 != b for a, b in zip(sent, back)) + 256 - len(back)
        if wrong:
            return False, f"{wrong} de 256 bytes mal"
        answer = self.until(PROMPT, 5)
        return b"OK" in answer, "256 bytes de ida y vuelta" if b"OK" in answer else "la placa detectó errores de trama"

    def clock(self, seconds=20):
        """Error of the board clock against this computer, from its millisecond counter."""
        def sample():
            begin = self.now()
            ticks = int(self.ask("t"), 16)
            return begin, ticks
        begin, first = sample()
        time.sleep(seconds)
        end, last = sample()
        error = ((last - first) % 65536 / 1000 / (end - begin) - 1) * 100
        return abs(error) < 0.5, f"{error:+.2f} % en {end - begin:.0f} s"


def session(board, question, minutes=0, power=False, seconds=20):
    """Run everything. `question` shows a text and returns what the person types."""
    rows = []
    def note(name, result):
        good, detail = result
        rows.append((name, good, detail))
        print(f"{'BIEN' if good else 'MAL ':4}  {name}: {detail}", flush=True)
        return good
    def attempt(name, action):
        try:
            return note(name, action())
        except TimeoutError as error:
            return note(name, (False, f"sin respuesta ({error})"))
    def look(name, text):
        answer = question(text + " [s/n] ").strip()
        note(name, (answer.lower().startswith("s"), "visto" if answer.lower().startswith("s") else f"respuesta: {answer or 'nada'}"))
    def restart(text):
        while board.port.read(1):
            pass    # what came before does not count
        question(text + " Después pulsa Intro aquí. ")
        board.until(BANNER, 5)
        board.until(PROMPT, 5)
        return True, "la placa ha arrancado de nuevo"
    if not attempt("Botón y arranque", lambda: restart("Pulsa el botón de la placa y suéltalo.")):
        return rows
    attempt("Puerto serie", board.echo)
    attempt("Memoria principal, 7.936 bytes", lambda: board.memory("m"))
    attempt("Memoria de vídeo, 32.768 bytes", lambda: board.memory("v"))
    attempt("FRAM, 16 posiciones", lambda: board.memory("f"))
    attempt("Reloj", lambda: board.clock(seconds))
    look("Imagen", "¿Se ve la carta quieta, con un marco blanco fino completo en los cuatro bordes?")
    look("Colores", "¿Cada una de las cuatro franjas (gris, rojo, verde, azul) tiene 16 escalones distintos y en orden?")
    look("Detalle", "¿Los tres recuadros se ven limpios: puntos, columnas y líneas, sin parpadeos?")
    if power:
        for name, letter, text in (("en reposo", None, ""), ("trabajando", "b", ""), ("en reposo y sin vídeo", "o", "")):
            if letter:
                board.port.write(letter.encode())
            answer = question(f"Consumo {name}, con su unidad: ")
            rows.append((f"Consumo {name}", True, answer.strip() or "sin medir"))
            if letter:
                attempt(f"Vuelta tras medir {name}", lambda: (board.ask(" ") is not None, "responde"))
    if minutes:
        end, rounds, failures = board.now() + 60 * minutes, 0, 0
        while board.now() < end:
            rounds += 1
            for letter in "mvf":
                try:
                    good, detail = board.memory(letter)
                except TimeoutError as error:
                    good, detail = False, str(error)
                if not good:
                    failures += 1
                    print(f"MAL   vuelta {rounds}, prueba {letter}: {detail}", flush=True)
                if "expected" in detail:
                    end = 0
                    break
        note(f"Resistencia, {minutes:g} minutos", (not failures, f"{rounds} vueltas, {failures} fallos"))
    board.port.write(b"g")
    look("Luz verde", "¿Está encendida la luz verde y apagada la roja?")
    if attempt("Botón tras parar", lambda: restart("Pulsa el botón otra vez.")):
        board.port.write(b"x")
        look("Luz roja", "¿Está encendida la luz roja?")
        attempt("Botón tras un fallo", lambda: restart("Pulsa el botón otra vez."))
    return rows


def report(rows, port):
    version = subprocess.run(["git", "describe", "--always", "--dirty"], cwd=ROOT, text=True, capture_output=True).stdout.strip()
    good = sum(ok for _, ok, _ in rows)
    return "\n".join([f"# Prueba en placa, {datetime.now():%Y-%m-%d %H:%M}", "", f"{good} de {len(rows)} bien. Versión del código: {version or 'desconocida'}. Puerto: {port}.", "",
                      "| Prueba | Resultado | Detalle |", "|---|---|---|", *(f"| {name} | {'bien' if ok else '**mal**'} | {detail.replace('|', '/')} |" for name, ok, detail in rows)]) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-o", "--output", type=Path, help="write the complete assembly source")
    parser.add_argument("--port", help="second serial port of the board")
    parser.add_argument("--minutes", type=float, default=0, help="repeat the memory tests this long")
    parser.add_argument("--power", action="store_true", help="ask for three readings of a meter")
    parser.add_argument("--report", type=Path, default=Path("build/board-report.md"))
    args = parser.parse_args()
    if args.output:
        args.output.write_text(source())
        print(f"{len(build())} B ROM")
    if not args.port:
        return
    try:
        import serial
    except ImportError:
        parser.error("install pyserial to talk to a board")
    with serial.Serial(args.port, 115200, timeout=0.1) as port:
        rows = session(Board(port), input, args.minutes, args.power)
    args.report.parent.mkdir(exist_ok=True)
    args.report.write_text(report(rows, args.port))
    print(f"Informe: {args.report}")
    raise SystemExit(not all(ok for _, ok, _ in rows))


if __name__ == "__main__":
    main()
