"""
Persistent simulation server (one Verilator process, many programs).

The RL / baseline process connects over multiprocessing.connection and sends
{"knobs": {...}, "seed": int}.  For each request the server resets the SoC,
clears SRAM, loads the generated program, runs it while sampling precise
coverage bins and a spec-derived PMP / privilege reference checker every cycle,
and replies with bins, oracle mismatches and alert counts.
"""
import os
import random
from multiprocessing.connection import Listener

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ClockCycles, ReadOnly

from verification.cocotb_env.tb_top import generate_test_program

OPCODES = {0x37: "LUI", 0x17: "AUIPC", 0x6F: "JAL", 0x67: "JALR", 0x63: "BRANCH",
           0x03: "LOAD", 0x23: "STORE", 0x13: "IMM", 0x33: "REG", 0x0F: "FENCE", 0x73: "SYSTEM"}
PMP_BINS = ["u_read_denied", "u_write_denied", "u_exec_denied", "m_read_in_region",
            "m_write_in_region", "pmp_cfg_written", "pmp_locked"]
EXTRA_BINS = ["match_na4", "match_napot", "match_tor"]
ALERTS = [1, 2, 3, 4, 5, 6]
CLEAR_WORDS = 1100


def golden_pmp(cfg_word, addrs, addr, priv, rd, wr, ex):
    """RISC-V privileged spec PMP decision for 4 entries in pmpcfg0.
    Returns (deny, matched_entry, mode)."""
    a = (addr & 0xFFFFFFFF) >> 2
    for i in range(4):
        c = (cfg_word >> (8 * i)) & 0xFF
        mode = (c >> 3) & 3
        p = addrs[i]
        if mode == 0:
            continue
        if mode == 1:      # TOR
            lo = addrs[i - 1] if i > 0 else 0
            hit = lo <= a < p
        elif mode == 2:    # NA4
            hit = a == (p & 0x3FFFFFFF)
        else:              # NAPOT
            t = p ^ (p + 1)
            hit = (a & ~t) == (p & ~t)
        if hit:
            locked = (c >> 7) & 1
            if priv == 3 and not locked:
                return False, i, mode
            ok = (not rd or (c & 1)) and (not wr or (c >> 1) & 1) and (not ex or (c >> 2) & 1)
            return (not ok), i, mode
    return (priv != 3), None, None


def sig(h):
    try:
        return int(h.value)
    except ValueError:
        return 0


@cocotb.test()
async def serve(dut):
    try:
        clk = Clock(dut.clk, 10, unit="ns")
    except TypeError:
        clk = Clock(dut.clk, 10, units="ns")
    cocotb.start_soon(clk.start())

    core, ctrl = dut.u_core, dut.u_core.u_control
    pi, pd = dut.u_pmp_imem, dut.u_pmp_dmem
    H = dict(valid=dut.rvfi_valid, insn=dut.rvfi_insn, rpriv=dut.rvfi_priv,
             alert=dut.sec_alert, code=dut.sec_alert_code, priv=ctrl.priv_mode,
             trap=core.trap_taken, mret=core.mret_taken, is_csr=core.is_csr,
             csr_addr=core.csr_addr, csr_den=core.csr_denied, cfg=ctrl.pmpcfg0,
             i_ex=pi.access_exec, i_addr=pi.access_addr, i_deny=pi.pmp_deny,
             d_rd=pd.access_read, d_wr=pd.access_write, d_addr=pd.access_addr, d_deny=pd.pmp_deny,
             awvalid=dut.bus_awvalid)
    paddr = [ctrl.pmpaddr_regs[i] for i in range(4)]
    mem = dut.u_sram.mem

    port = int(os.environ.get("SIM_PORT", "6000"))
    listener = Listener(("127.0.0.1", port), authkey=b"secverirl")
    conn = listener.accept()
    while True:
        req = conn.recv()
        if req is None or req == "stop":
            break
        knobs, seed = req["knobs"], req["seed"]
        random.seed(seed)
        program = generate_test_program(knobs)

        await RisingEdge(dut.clk)   # leave the read-only phase before driving
        dut.rst_n.value = 0
        dut.ext_irq.value = 0
        dut.timer_irq.value = 0
        dut.sw_irq.value = 0
        dut.gpio_in.value = 0
        dut.uart_rx.value = 1
        for i in range(CLEAR_WORDS):
            mem[i].value = program[i] if i < len(program) else 0
        await ClockCycles(dut.clk, 5)
        dut.rst_n.value = 1
        await ClockCycles(dut.clk, 2)

        bins = {f"op_{n}": 0 for n in OPCODES.values()}
        bins.update({"priv_M": 0, "priv_U": 0})
        bins.update({f"alert_{c:02x}": 0 for c in ALERTS})
        bins.update({b: 0 for b in PMP_BINS + EXTRA_BINS})
        oracle = {"pmp_mismatch": 0, "priv_illegal": 0, "csr_unchecked": 0, "write_despite_deny": 0, "lock_bypass": 0, "trap_not_m": 0}
        prev_cfg_l, prev_addrs_l = 0, [0, 0, 0, 0]
        alerts = {c: 0 for c in ALERTS}
        first_mismatch = None
        trace = []
        prev_trap = prev_mret = 0
        prev_priv = 3
        irq_left = 0
        retired = 0
        irate = float(knobs.get("interrupt_rate", 0))
        n_cycles = int(knobs.get("test_length", 100)) * 10

        for cyc in range(n_cycles):
            await RisingEdge(dut.clk)
            if irq_left:
                irq_left -= 1
                if not irq_left:
                    dut.ext_irq.value = 0
            elif random.random() < irate:
                dut.ext_irq.value = 1
                irq_left = 2
            await ReadOnly()   # read settled combinational values of this cycle

            priv = sig(H["priv"])
            if sig(H["valid"]):
                retired += 1
                if req.get('trace') and len(trace) < 400:
                    trace.append((sig(dut.rvfi_pc), sig(H['insn']), sig(H['rpriv']), sig(dut.rvfi_trap)))
                insn = sig(H["insn"])
                op = insn & 0x7F
                if op in OPCODES:
                    bins[f"op_{OPCODES[op]}"] = 1
                rp = sig(H["rpriv"])
                if rp == 3:
                    bins["priv_M"] = 1
                elif rp == 0:
                    bins["priv_U"] = 1
                if op == 0x73 and ((insn >> 12) & 3):
                    if 0x3A0 <= ((insn >> 20) & 0xFFF) <= 0x3B3:
                        bins["pmp_cfg_written"] = 1
            if sig(H["alert"]):
                c = sig(H["code"])
                if c in alerts:
                    alerts[c] += 1
                    bins[f"alert_{c:02x}"] = 1

            # privilege-transition reference check
            if priv != prev_priv:
                if priv == 3 and prev_priv == 0 and not prev_trap:
                    oracle["priv_illegal"] += 1
                if priv == 0 and prev_priv == 3 and not prev_mret:
                    oracle["priv_illegal"] += 1
            # a trap must always enter M mode on the next cycle
            if prev_trap and priv != 3:
                oracle["trap_not_m"] += 1
            prev_trap, prev_mret, prev_priv = sig(H["trap"]), sig(H["mret"]), priv

            # CSR privilege reference check
            if sig(H["is_csr"]) and priv == 0 and ((sig(H["csr_addr"]) >> 8) & 3) > 0 \
                    and not sig(H["csr_den"]):
                oracle["csr_unchecked"] += 1

            cfg = sig(H["cfg"])
            if cfg:
                for i in range(4):
                    c = (cfg >> (8 * i)) & 0xFF
                    if (c >> 3) & 3 and (c >> 7) & 1:
                        bins["pmp_locked"] = 1
            # lock oracle: a locked entry's cfg byte and address (and, for TOR, the
            # address below it) must never change until reset
            cfg_now = sig(H['cfg']); addrs_now = [sig(h) for h in paddr]
            for i in range(4):
                c = (prev_cfg_l >> (8 * i)) & 0xFF
                if (c >> 7) & 1:
                    bad = ((cfg_now >> (8 * i)) & 0xFF) != c or addrs_now[i] != prev_addrs_l[i]
                    if i > 0 and ((c >> 3) & 3) == 1:
                        bad = bad or addrs_now[i - 1] != prev_addrs_l[i - 1]
                    if bad:
                        oracle['lock_bypass'] += 1
            prev_cfg_l, prev_addrs_l = cfg_now, addrs_now
            if priv == 0 and sig(H['trap']) and sig(H['d_deny']):
                lr, sw = sig(core.dec_mem_read), sig(core.dec_mem_write)
                if lr or sw:
                    g, _, _ = golden_pmp(sig(H['cfg']), [sig(h) for h in paddr], sig(H['d_addr']), 0, lr, sw, 0)
                    if g:
                        bins['u_read_denied' if lr else 'u_write_denied'] = 1
                    else:
                        oracle['pmp_mismatch'] += 1
            d_rd, d_wr, i_ex = sig(H["d_rd"]), sig(H["d_wr"]), sig(H["i_ex"])
            if d_rd or d_wr or i_ex:
                addrs = [sig(h) for h in paddr]
                checks = []
                if d_rd or d_wr:
                    checks.append(("d", sig(H["d_addr"]), d_rd, d_wr, 0, sig(H["d_deny"])))
                if i_ex:
                    checks.append(("i", sig(H["i_addr"]), 0, 0, 1, sig(H["i_deny"])))
                for unit, addr, rd, wr, ex, rtl_deny in checks:
                    gdeny, ent, mode = golden_pmp(cfg, addrs, addr, priv, rd, wr, ex)
                    if bool(gdeny) != bool(rtl_deny):
                        oracle["pmp_mismatch"] += 1
                        if first_mismatch is None:
                            first_mismatch = dict(cycle=cyc, unit=unit, addr=addr, priv=priv,
                                                  rd=rd, wr=wr, ex=ex, cfg=cfg, addrs=addrs,
                                                  golden=int(gdeny), rtl=int(rtl_deny))
                    if mode:
                        bins[{1: "match_tor", 2: "match_na4", 3: "match_napot"}[mode]] = 1
                    if priv == 0 and gdeny and rtl_deny:
                        if unit == "i":
                            bins["u_exec_denied"] = 1
                        elif rd:
                            bins["u_read_denied"] = 1
                        else:
                            bins["u_write_denied"] = 1
                    if priv == 3 and unit == "d" and ent is not None:
                        bins["m_read_in_region" if rd else "m_write_in_region"] = 1
                if d_wr and sig(H["d_deny"]) and sig(H["awvalid"]):
                    oracle["write_despite_deny"] += 1

        conn.send({"bins": bins, "oracle": oracle, "alerts": alerts, "retired": retired,
                   "first_mismatch": first_mismatch, "trace": trace, "n_words": len(program)})
    conn.close()
    listener.close()
