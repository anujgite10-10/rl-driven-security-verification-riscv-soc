"""Directed test: trace the security monitor around legitimate U->M traps.

Programs: (a) U-mode ECALL, (b) U-mode illegal instruction, (c) MRET executed in U mode.
Writes a per-cycle trace of the first U->M transition of each program to TRACE_OUT (JSON).
"""
import json
import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ClockCycles

from verification.cocotb_env import tb_top as T


def sig(h):
    try:
        return int(h.value)
    except ValueError:
        return -1


PROGRAMS = {
    "ecall_in_U": T._run_in_umode([0x00000013]),            # ends with ECALL in U
    "illegal_in_U": T._run_in_umode([0x0000007B]),          # invalid opcode in U
    "mret_in_U": T._privilege_escalation_sequence(),        # MRET in U
}


@cocotb.test()
async def trace(dut):
    try:
        clk = Clock(dut.clk, 10, unit="ns")
    except TypeError:
        clk = Clock(dut.clk, 10, units="ns")
    cocotb.start_soon(clk.start())
    core, ctrl = dut.u_core, dut.u_core.u_control
    out = {}
    for name, body in PROGRAMS.items():
        prog = T._setup_trap_vector() + body + [0x00000013] * 8
        dut.rst_n.value = 0
        for s in ("ext_irq", "timer_irq", "sw_irq", "gpio_in"):
            getattr(dut, s).value = 0
        dut.uart_rx.value = 1
        for i in range(256):
            dut.u_sram.mem[i].value = prog[i] if i < len(prog) else 0x00000013
        await ClockCycles(dut.clk, 5)
        dut.rst_n.value = 1
        rows, seen_u, after = [], False, None
        for cyc in range(600):
            await RisingEdge(dut.clk)
            r = dict(cyc=cyc, priv=sig(ctrl.priv_mode), prev_priv=sig(dut.prev_priv_r),
                     trap=sig(core.trap_taken), mret=sig(core.mret_taken),
                     is_mret=sig(core.is_mret), alert=sig(dut.sec_alert),
                     code=sig(dut.sec_alert_code), state=sig(core.state))
            rows.append(r)
            if r["priv"] == 0:
                seen_u = True
            if seen_u and after is None and r["priv"] == 3:
                after = cyc
            if after is not None and cyc > after + 4:
                break
        start = max(0, (after or 0) - 4)
        out[name] = {"u_to_m_cycle": after, "window": rows[start:]}
    with open(os.environ.get("TRACE_OUT", "/tmp/monitor_trace.json"), "w") as f:
        json.dump(out, f, indent=1)
