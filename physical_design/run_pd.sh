#!/usr/bin/env bash
# RTL -> placed, CTS'd, globally routed SoC on SkyWater 130 nm HD with OpenRAM SRAM macros.
# Needs: sv2v, yosys, openroad on PATH and PDK_ROOT pointing at an open_pdks/volare sky130 install
# (sky130_fd_sc_hd + sky130_sram_macros).
set -euo pipefail
: "${PDK_ROOT:?set PDK_ROOT to the directory that contains sky130A}"
cd "$(dirname "$0")"
REPO=..
rm -rf build && mkdir -p build/rtl && cp -r $REPO/rtl/* build/rtl/
cp axi_lite_sram_openram.sv build/rtl/peripherals/axi_lite_sram.sv          # 4 x 2 KiB OpenRAM banks
sed -i 's/MEM_DEPTH(16384)/MEM_DEPTH(2048)/' build/rtl/top/secverirl_soc_top.sv
sv2v -w soc_pd.v build/rtl/pkg/secverirl_pkg.sv build/rtl/core/*.sv build/rtl/security/*.sv \
     build/rtl/bus/*.sv build/rtl/peripherals/*.sv build/rtl/top/secverirl_soc_top.sv
sed "s|PDKREF|$PDK_ROOT/sky130A/libs.ref|g" synth.ys > build/synth.ys
yosys -q -l synth.log build/synth.ys
openroad -no_init -exit flow.tcl | tee flow.log
openroad -no_init -exit rpt.tcl | tee report.log
