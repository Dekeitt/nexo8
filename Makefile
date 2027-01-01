PYTHON ?= python3
FIRMWARE ?= firmware/hello.asm
# Explicit global clock buffer in board RTL; reserve other buffers.
NEXTPNR_GLOBALS ?= --no-promote-globals
# 66 is 12.5625 MHz; the machine runs at 12 MHz x (PLL + 1) / 64.
PLL ?= 66
MHZ = $(shell $(PYTHON) -c 'import math; print(math.ceil(1200 * ($(PLL) + 1) / 64) / 100)')
BUILD := build
SOC_RTL := rtl/alu.sv rtl/cpu.sv rtl/soc/uart_tx.sv rtl/soc/uart_rx.sv rtl/soc/timer.sv rtl/soc/memory.sv rtl/soc/bus.sv rtl/gpu/vram.sv rtl/gpu/gpu.sv rtl/soc/soc.sv
BOARD_RTL := hardware/icebreaker/top.sv

.PHONY: pcb test test-soc test-os test-gpu rom fpga fpga-os fpga-gpu fpga-test clean
test:
	$(PYTHON) -m unittest discover -s tests -v
	$(PYTHON) tests/rtl_equivalence.py
	$(PYTHON) tests/soc_integration.py
	$(PYTHON) tests/board_integration.py
	$(PYTHON) tests/os_integration.py
	$(PYTHON) tests/apps_integration.py
	$(PYTHON) tests/events_integration.py
	$(PYTHON) tests/gpu_integration.py

test-soc:
	$(PYTHON) tests/soc_integration.py

test-os:
	$(PYTHON) tests/os_integration.py
	$(PYTHON) tests/apps_integration.py
	$(PYTHON) tests/events_integration.py

test-gpu:
	$(PYTHON) tests/gpu_integration.py

fpga-os:
	$(MAKE) fpga FIRMWARE=os/nexoos.asm

# The graphics demo, whose ROM is built by a script.
fpga-gpu:
	mkdir -p $(BUILD)
	$(PYTHON) tools/gpu_demo.py -o $(BUILD)/gpu_demo.asm
	$(MAKE) fpga FIRMWARE=$(BUILD)/gpu_demo.asm

# The test program for the first run on a board: docs/board-test.md.
fpga-test:
	mkdir -p $(BUILD)
	$(PYTHON) tools/board_test.py -o $(BUILD)/board_test.asm
	$(MAKE) fpga FIRMWARE=$(BUILD)/board_test.asm

rom:
	$(PYTHON) tools/rom_image.py $(FIRMWARE) -o $(BUILD)/boot.hex

# No timing-allow-fail or unconstrained pins.
fpga: rom
	mkdir -p $(BUILD)
	yosys -l $(BUILD)/synthesis.log -p 'read_verilog -sv $(SOC_RTL) $(BOARD_RTL); chparam -set PLL $(PLL) nexo8_icebreaker; synth_ice40 -top nexo8_icebreaker -json $(BUILD)/icebreaker.json; check -assert; stat'
	nextpnr-ice40 --up5k --package sg48 --json $(BUILD)/icebreaker.json --pcf hardware/icebreaker/pins.pcf --freq $(MHZ) --seed 1 $(NEXTPNR_GLOBALS) --asc $(BUILD)/icebreaker.asc --report $(BUILD)/icebreaker-report.json -l $(BUILD)/place-route.log
	icepack $(BUILD)/icebreaker.asc $(BUILD)/nexo8-icebreaker.bin

clean:
	rm -rf $(BUILD)

# KiCad 9 or later. Rewrites the schematic, fails on any rule violation, and updates
# the netlist that tests/test_pcb.py reads.
pcb:
	$(PYTHON) hardware/pcb/generate.py
	kicad-cli sch erc --severity-all --exit-code-violations -o $(BUILD)/pcb-erc.rpt hardware/pcb/nexo8.kicad_sch
	kicad-cli sch export netlist -o $(BUILD)/nexo8.net hardware/pcb/nexo8.kicad_sch
	$(PYTHON) hardware/pcb/layout.py $(BUILD)/nexo8.net
	kicad-cli pcb drc --schematic-parity --severity-error --exit-code-violations -o $(BUILD)/pcb-drc.rpt hardware/pcb/nexo8.kicad_pcb
	$(PYTHON) tests/test_pcb.py $(BUILD)/nexo8.net
	$(PYTHON) hardware/pcb/power.py
	$(PYTHON) tests/test_pcb_power.py
	kicad-cli sch export pdf -o hardware/pcb/nexo8.pdf hardware/pcb/nexo8.kicad_sch
