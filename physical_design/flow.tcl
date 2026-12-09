# OpenROAD flow for secverirl_soc_top on SKY130 HD (typical corner, 50 MHz)
set P $::env(PDK_ROOT)/sky130A/libs.ref
set SC $P/sky130_fd_sc_hd
set SR $P/sky130_sram_macros
read_lef $SC/techlef/sky130_fd_sc_hd__nom.tlef
read_lef $SC/lef/sky130_fd_sc_hd.lef
read_lef $SC/lef/sky130_ef_sc_hd.lef
read_lef $SR/lef/sky130_sram_2kbyte_1rw1r_32x512_8.lef
read_liberty $SC/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
read_liberty $SR/lib/sky130_sram_2kbyte_1rw1r_32x512_8_TT_1p8V_25C.lib
read_verilog netlist.v
link_design secverirl_soc_top
read_sdc constraint_pd.sdc
set_wire_rc -signal -layer met2
set_wire_rc -clock -layer met5

initialize_floorplan -die_area "0 0 1500 1500" -core_area "20 20 1480 1480" -site unithd
make_tracks
place_pins -hor_layers met3 -ver_layers met2

# SRAM macros in the four corners of the core, pins facing the centre
proc pm {name x y o} {
  set inst "NULL"
  foreach i [[ord::get_db_block] getInsts] {
    if {[string map {"\\" ""} [$i getName]] eq $name} { set inst $i }
  }
  if {$inst == "NULL"} { puts "missing $name"; exit 1 }
  puts "placing [$inst getName]"
  $inst setOrient $o
  $inst setLocation [expr int($x*1000)] [expr int($y*1000)]
  $inst setPlacementStatus FIRM
}
pm {u_sram/g_bank[0].u_sram} 40 40 R0
pm {u_sram/g_bank[1].u_sram} 777 40 MY
pm {u_sram/g_bank[2].u_sram} 40 1043 MX
pm {u_sram/g_bank[3].u_sram} 777 1043 R180


tapcell -halo_width_x 20 -halo_width_y 20 -distance 14 -tapcell_master sky130_fd_sc_hd__tapvpwrvgnd_1 -endcap_master sky130_fd_sc_hd__decap_3
report_design_area

global_placement -density 0.60 -pad_left 1 -pad_right 1
place_pins -hor_layers met3 -ver_layers met2
estimate_parasitics -placement
repair_design
detailed_placement
check_placement -verbose
write_def placed.def

clock_tree_synthesis -root_buf sky130_fd_sc_hd__clkbuf_16 -buf_list {sky130_fd_sc_hd__clkbuf_4 sky130_fd_sc_hd__clkbuf_8}
set_propagated_clock [all_clocks]
estimate_parasitics -placement
repair_design
repair_timing -setup -slack_margin 0.3
repair_timing -hold -slack_margin 0.05
detailed_placement
write_def cts.def

set_routing_layers -signal met1-met5 -clock met1-met5
global_route -congestion_iterations 30 -allow_congestion
estimate_parasitics -global_routing
write_def routed_global.def
report_design_area
puts "=== REG2REG SETUP"
report_checks -path_delay max -from [all_registers] -to [all_registers] -digits 3
puts "=== REG2REG HOLD"
report_checks -path_delay min -from [all_registers] -to [all_registers] -digits 3
puts "=== ALL SETUP"
report_checks -path_delay max -digits 3
puts "=== ALL HOLD"
report_checks -path_delay min -digits 3
report_worst_slack -max
report_worst_slack -min
report_tns
report_power

puts "CELLS [llength [get_cells *]]"
