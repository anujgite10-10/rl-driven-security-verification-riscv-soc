"""Create single-fault RTL mutants of the (fixed) SoC for the mutation campaign.

Each mutant is a full copy of rtl/ with exactly one semantic change, written to
$EXP_OUT/mutants/<ID>/rtl.  The change list is also written to mutants.json.
"""
import json, os, pathlib, shutil, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = pathlib.Path(os.environ.get("EXP_OUT", "/home/claude/work/exp")) / "mutants"
P, C, T = "security/pmp_unit.sv", "core/rv32i_control.sv", "top/secverirl_soc_top.sv"

MUTANTS = {
 "M00_none": ("Control", "Unmodified corrected RTL (false-positive control)", []),
 # id: (class, description, [(file, old, new), ...])
 "M01_tor_hi_incl": ("PMP match", "TOR upper bound inclusive (< -> <=)",
    [(P, "(access_addr < tor_hi[i])", "(access_addr <= tor_hi[i])")]),
 "M02_tor_lo_excl": ("PMP match", "TOR lower bound exclusive (>= -> >)",
    [(P, "(access_addr >= tor_lo[i])", "(access_addr > tor_lo[i])")]),
 "M03_napot_mask": ("PMP match", "NAPOT mask off by one size step",
    [(P, "(shifted_addr[i] + 4)", "(shifted_addr[i] + 8)")]),
 "M04_na4_width": ("PMP match", "NA4 compares 8 bytes instead of 4",
    [(P, "(access_addr[XLEN-1:2] == pmp_addr[i][XLEN-3:0])", "(access_addr[XLEN-1:3] == pmp_addr[i][XLEN-3:1])")]),
 "M05_lock_ignored": ("PMP perm", "M-mode bypasses locked entries",
    [(P, "if ((current_priv == PRIV_M) && !pmp_cfg[i].lock)", "if (current_priv == PRIV_M)")]),
 "M06_last_match": ("PMP priority", "Highest-numbered match wins (no break)",
    [(P, "          break;\n", "")]),
 "M07_u_default_allow": ("PMP perm", "U-mode allowed when no entry matches",
    [(P, "pmp_allow = 1'b0;  // U-mode: default deny", "pmp_allow = 1'b1;"),
     (P, "pmp_deny  = 1'b1;\n      end\n    end", "pmp_deny  = 1'b0;\n      end\n    end")]),
 "M08_w_checks_r": ("PMP perm", "Write permission checks the R bit",
    [(P, "!access_write || pmp_cfg[i].write", "!access_write || pmp_cfg[i].read")]),
 "M09_x_ignored": ("PMP perm", "Execute permission ignored",
    [(P, "!access_exec  || pmp_cfg[i].exec", "1'b1")]),
 "M10_rw_and_to_or": ("PMP perm", "Region allowed if any one permission holds",
    [(P, "region_allow[i] = r_ok[i] && w_ok[i] && x_ok[i];", "region_allow[i] = r_ok[i] || w_ok[i] || x_ok[i];")]),
 "M11_mret_in_u": ("Privilege", "MRET honoured in U-mode",
    [(C, "assign mret_taken      = is_mret && (priv_mode == PRIV_M);", "assign mret_taken      = is_mret;")]),
 "M12_trap_stays": ("Privilege", "Trap does not raise privilege to M",
    [(C, "priv_mode      <= PRIV_M;            // Trap to M-mode", "priv_mode      <= priv_mode;")]),
 "M13_csr_priv": ("CSR", "pmpcfg CSRs escape the privilege check",
    [(C, "(csr_addr_i[9:8] > priv_mode)", "(csr_addr_i[9:8] > priv_mode) && (csr_addr_i[11:4] != 8'h3A)")]),
 "M14_lock_cfg_writable": ("PMP lock", "Locked pmpcfg byte still writable (original RTL)",
    [(C, "if (!pmpcfg0[b*8+7]) pmpcfg0", "pmpcfg0")]),
 "M15_lock_tor_neighbour": ("PMP lock", "pmpaddr[i-1] not frozen under a locked TOR entry",
    [(C, "((i < 3) && pmpcfg0[(i+1)*8+7]", "(1'b0 && pmpcfg0[(i+1)*8+7]")]),
 "M17_fetch_needs_r": ("PMP perm", "Instruction fetch also requires R (original RTL)",
    [(T, ".access_read    (1'b0),   // fetch needs X only", ".access_read    (1'b1),   // fetch needs X only")]),
 "M16_write_despite_deny": ("Bus", "Store reaches the bus despite PMP deny",
    [(T, "assign bus_awvalid = dmem_req & dmem_we & pmp_dmem_allow;", "assign bus_awvalid = dmem_req & dmem_we;")]),
}

def main(only=None):
    OUT.mkdir(parents=True, exist_ok=True)
    meta = {}
    for mid, (cls, desc, edits) in MUTANTS.items():
        if only and mid not in only:
            continue
        d = OUT / mid / "rtl"
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(ROOT / "rtl", d)
        for f, old, new in edits:
            p = d / f
            s = p.read_text()
            assert s.count(old) == 1, (mid, f, s.count(old))
            p.write_text(s.replace(old, new))
        meta[mid] = {"class": cls, "desc": desc, "edits": [[f, o, n] for f, o, n in edits]}
    (OUT / "mutants.json").write_text(json.dumps(meta, indent=1))
    print(len(meta), "mutants in", OUT)

if __name__ == "__main__":
    main(sys.argv[1:] or None)
