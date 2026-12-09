set P $::env(PDK_ROOT)/sky130A/libs.ref
read_lef $P/sky130_fd_sc_hd/techlef/sky130_fd_sc_hd__nom.tlef
read_lef $P/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef
read_lef $P/sky130_fd_sc_hd/lef/sky130_ef_sc_hd.lef
read_lef $P/sky130_sram_macros/lef/sky130_sram_2kbyte_1rw1r_32x512_8.lef
read_liberty $P/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
read_liberty $P/sky130_sram_macros/lib/sky130_sram_2kbyte_1rw1r_32x512_8_TT_1p8V_25C.lib
read_def routed_global.def
read_sdc constraint_pd.sdc
set_wire_rc -signal -layer met2
set_wire_rc -clock -layer met5
set_propagated_clock [all_clocks]
estimate_parasitics -placement
set_false_path -to [get_ports rvfi_*]
puts "=== FUNC"
report_worst_slack -max
report_worst_slack -min
report_tns
report_checks -path_delay max -digits 3 -group_count 1
report_design_area
report_power
set nstd 0; set nbuf 0
foreach i [[ord::get_db_block] getInsts] { set m [[$i getMaster] getName]; if {![string match *tap* $m] && ![string match *decap* $m]} {incr nstd} }
puts "INSTS $nstd"
