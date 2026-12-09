<p align="center">
  <img src="docs/chip/chip_floorplan.png" width="420"/>
</p>

<h1 align="center">SecVeriRL: Mutation-Driven Oracle Closure for Security Verification of a PMP-Enabled RISC-V SoC</h1>

<p align="center">
  <em>Reinforcement-learning test selection · cycle-level security oracles · mutation-driven verification closure · SkyWater 130 nm implementation</em>
</p>

<div align="center">

| Core | Security | Verification | Node | License |
|:---:|:---:|:---:|:---:|:---:|
| RISC-V RV32I, M/U modes | 2 × 4-entry PMP + security monitor | PPO / UCB1 / random + 6 oracles | SkyWater 130 nm (OpenROAD) | MIT |

</div>

---

## Abstract

Physical Memory Protection (PMP) and the Machine/User privilege split are the isolation backbone of embedded RISC-V processors, and their failures are directly exploitable by software. **SecVeriRL** couples reinforcement-learning (RL) test selection with **six cycle-level reference oracles** derived from the RISC-V privileged specification, and closes the verification loop with **mutation analysis**: faults that survive a campaign are traced to the missing stimulus or check, which is then added. The oracles observe micro-architectural security responses (PMP decisions on both checkers, privilege transitions, post-trap privilege, CSR privilege, bus gating after a deny, and lock enforcement) that instruction-set differential testing cannot see. A persistent Verilator simulation server makes each test **64× cheaper** than a per-test build.

Applied to the open RV32I SoC in this repository, the methodology uncovered **four previously unknown security defects**, all fixed here. A Proximal Policy Optimisation (PPO) agent closes the 25-bin security coverage model **3.4× faster** than random selection, and one round of mutation-driven closure raises the mutation score from **75% to 100%** of non-equivalent security faults, with **zero false alarms** on the corrected design. The corrected SoC is implemented with OpenROAD on SkyWater 130 nm and closes register-to-register timing at 50 MHz.

### Key results

| Result | Value |
|---|---|
| New security defects found and fixed | **4** (monitor alerts 0x02 / 0x04, PMP lock not enforced, fetch required R) |
| Mutation score (16 non-equivalent security mutants) | **75% → 100%** after one closure round |
| False alarms on the corrected design | **0** in 3,600 control programs |
| Programs to close the 25-bin security coverage model (knob-only) | **PPO 73** · UCB1 106 · Random 246 (p = 0.016) |
| Simulation cost per test | **0.29 s** vs 18.9 s per-test build (**64×**) |
| SKY130 implementation | 1.5 × 1.5 mm · 16.5 k cells · 4 × OpenRAM 2 KiB · reg-to-reg **+1.60 ns @ 50 MHz** · 24.4 mW |

---

## Table of Contents

1. [Design Under Test](#1-design-under-test)
2. [Verification Framework](#2-verification-framework)
3. [Security Defects Found and Fixed](#3-security-defects-found-and-fixed)
4. [Results](#4-results)
5. [Physical Implementation](#5-physical-implementation)
6. [Repository Structure](#6-repository-structure)
7. [Getting Started](#7-getting-started)
8. [Citation](#8-citation)

---

## 1. Design Under Test

### 1.1 Core architecture

| Component | Description |
|-----------|-------------|
| **CPU core** | Five-state FSM (Fetch, Decode, Execute, Memory, Write-back) RV32I with RISC-V Formal Interface (RVFI) |
| **Decoder** | All RV32I formats (R/I/S/B/U/J), illegal-instruction detection (`illegal_o` to the monitor) |
| **ALU** | ADD/SUB/SLL/SLT/SLTU/XOR/SRL/SRA/OR/AND |
| **Register file** | 32 × 32-bit, x0 hard-wired to zero |
| **Load-store unit** | Byte / half-word / word with sign and zero extension |
| **Control + CSR** | M/U privilege, `mstatus`, `mtvec`, `mepc`, `mcause`, traps, `mret`, `pmpcfg0`, `pmpaddr0–3` with lock enforcement |

### 1.2 Security extensions

| Module | Function | Instances |
|--------|----------|-----------|
| **PMP unit** | 4 entries, TOR / NA4 / NAPOT matching, per-entry R/W/X, lock bit, lowest-index priority; no match → M allowed, U denied | 2 (fetch + data) |
| **Security monitor** | Six alert classes, 16-entry event log | 1 |

| Code | Alert | Condition |
|------|-------|-----------|
| `0x01` | PMP violation | PMP deny in U mode |
| `0x02` | Privilege escalation | U → M without a trap in the previous cycle |
| `0x03` | Illegal CSR access | CSR privilege check failed |
| `0x04` | Illegal instruction | Decoded illegal instruction in U mode |
| `0x05` | Secure-region access | U-mode access to the secure ROM |
| `0x06` | Rapid traps | ≥ 8 traps within the monitoring window |

### 1.3 Memory map

| Region | Base | Size |
|--------|------|------|
| SRAM | `0x0000_0000` | 64 KiB (simulation) · 8 KiB OpenRAM in the SKY130 implementation |
| UART | `0x4000_0000` | 4 KiB |
| GPIO | `0x4000_1000` | 4 KiB |
| Secure ROM | `0x8000_0000` | 16 KiB |

### 1.4 SoC block diagram

```mermaid
flowchart TD
    classDef default fill:#fff,stroke:#000,stroke-width:1.5px,color:#000
    classDef bus fill:#333,stroke:#000,stroke-width:1px,color:#fff,font-weight:bold
    classDef sec fill:#fff5f5,stroke:#c8102e,stroke-width:1.5px,color:#000
    classDef subsystem fill:#fcfcfc,stroke:#666,stroke-width:1.5px,stroke-dasharray: 5 5

    subgraph Master ["RV32I Core (M / U modes)"]
        direction TB
        subgraph CPU ["5-state FSM: Fetch → Decode → Execute → Memory → Write-back"]
            direction LR
            Fetch["Instruction<br>Fetch"]
            Decode["Decoder<br>(illegal_o)"]
            Regs[("Register File<br>32 x 32b")]
            ALU["ALU"]
            LSU["Load-Store<br>Unit"]
            Fetch -->|instr| Decode
            Decode -->|alu_op| ALU
            ALU <-->|rs1, rs2 / rd| Regs
            ALU -->|addr / data| LSU
        end
        CSR["Control / CSR Unit<br>priv_mode · mstatus · mtvec · mepc · mcause<br>pmpcfg0 · pmpaddr0-3 (lock-enforced)"]
        RVFI["RVFI Trace Port"]
        Decode --> CSR
        CPU -.->|retired state| RVFI
    end

    subgraph Security ["Security & Access Control"]
        direction LR
        PMPI["PMP-I<br>fetch: X check"]:::sec
        PMPD["PMP-D<br>load/store: R/W check"]:::sec
        SecMon["Security Monitor<br>6 alert classes · event log"]:::sec
        PMPI -->|deny| SecMon
        PMPD -->|deny| SecMon
    end

    AXI["AXI4-Lite Interconnect"]:::bus

    subgraph Slaves ["Memory & Peripherals"]
        direction LR
        SRAM[/"SRAM<br>0x0000_0000"/]
        UART[/"UART<br>0x4000_0000"/]
        GPIO[/"GPIO<br>0x4000_1000"/]
        ROM[/"Secure ROM<br>0x8000_0000"/]
    end

    Fetch -->|fetch addr| PMPI
    LSU -->|data addr| PMPD
    CSR -.->|cfg / addr| PMPI
    CSR -.->|cfg / addr| PMPD
    CSR -->|trap · priv · illegal| SecMon
    PMPI -->|allowed fetch| AXI
    PMPD -->|allow-gated request| AXI
    AXI <--> SRAM
    AXI <--> UART
    AXI <--> GPIO
    AXI <--> ROM
    SecMon -->|sec_alert · alert_code| Alerts((System<br>Alerts))

    class Master,Security,Slaves subsystem
```
<p align="center"><em>Fig. 1: SoC architecture: RV32I core with fetch- and data-side PMP checkers, security monitor and AXI4-Lite peripherals.</em></p>

---

## 2. Verification Framework

### 2.1 Overview

```mermaid
flowchart LR
    classDef default fill:#fff,stroke:#000,stroke-width:1.5px,color:#000
    classDef learn fill:#f3f8ec,stroke:#4e9a06,stroke-width:1.5px,color:#000
    classDef sim fill:#eef3f8,stroke:#2f5d8a,stroke-width:1.5px,color:#000
    classDef check fill:#fbeff1,stroke:#c8102e,stroke-width:1.5px,color:#000
    classDef mut fill:#fdf6e9,stroke:#b7791f,stroke-width:1.5px,color:#000

    subgraph L ["Learning loop"]
        direction TB
        Policy["Test-selection policy<br>PPO · UCB1 · Random"]:::learn
        Dec["Action decoder<br>a ∈ [-1,1]^7 → knobs"]:::learn
        Rew["Reward<br>new coverage bins"]:::learn
    end

    subgraph S ["Simulation: one persistent Verilator process"]
        direction TB
        Gen["Program generator<br>9 scenarios · PMP presets<br>boundary probes"]:::sim
        Srv["Sim server (cocotb)<br>load SRAM · reset · run"]:::sim
        DUT["DUT: RV32I + PMP SoC<br>or one of 17 mutants"]:::sim
    end

    subgraph C ["Checking (every cycle, after ReadOnly)"]
        direction TB
        Orc["6 reference oracles"]:::check
        Cov["Coverage collector<br>25 core + 3 match-mode bins"]:::check
        Det["Detections<br>defects · killed mutants"]:::check
    end

    Mut["Mutation-driven closure<br>survivors → new probes and checks"]:::mut

    Policy --> Dec --> Gen --> Srv --> DUT
    DUT --> Orc --> Det
    DUT --> Cov --> Rew --> Policy
    Det --> Mut
    Mut -.-> Gen
    Mut -.-> Orc
```
<p align="center"><em>Fig. 2: Verification framework with the mutation-driven closure loop.</em></p>

### 2.2 Persistent simulation server

`verification/cocotb_env/sim_server.py` keeps one Verilator process alive and accepts `(knobs, seed)` requests over a local socket (`experiments/simclient.py`). Each request regenerates the program, writes it into SRAM, resets the SoC and runs it, sampling coverage and oracles each cycle in the read-only phase. One program takes **0.29 s**, against 18.9 s for a rebuild-per-test flow and 3.8 s for relaunching a prebuilt simulator.

### 2.3 Test-selection policies

| Policy | Description |
|--------|-------------|
| **PPO** | Stable-Baselines3, MLP 64-64, `n_steps` 32, batch 16, 4 epochs, lr 3e-4, 50-program episodes; observes the coverage vector, outputs `a ∈ [-1,1]^7` |
| **UCB1** | Bandit over 36 (scenario × PMP preset) arms, reward `min(new_bins / 5, 1)` |
| **Random** | Uniform actions, same decoder |

Knobs: test scenario (9), PMP preset (all-open, M-only secure, mixed permissions, locked regions), privilege bias, memory pattern, interrupt rate, illegal-instruction rate, program length (50–500).

### 2.4 Reference oracles

| Oracle | Check |
|--------|-------|
| **Golden PMP** | A model written from the privileged spec (TOR / NA4 / NAPOT, lowest match wins, lock, default deny in U) must agree with both RTL checkers on every access |
| **Privilege transitions** | U → M only one cycle after a trap; M → U only one cycle after `mret` |
| **Post-trap privilege** | The cycle after any trap must be in M mode |
| **CSR privilege** | U-mode access to a CSR with `addr[9:8] > 0` must be denied |
| **Write-despite-deny** | The bus write must never start while PMP-D denies the store |
| **PMP lock** | A locked entry's `pmpcfg` byte and `pmpaddr` (and the TOR neighbour) must not change until reset |

### 2.5 Coverage model

25 core bins: 11 opcode classes, 2 privilege modes, 5 alert classes (0x01, 0x03–0x06), and 7 PMP bins evaluated against the golden model (U read / write / execute denied, M read / write inside a region, `pmpcfg0` written, locked entry). Three further bins record which match mode (TOR, NA4, NAPOT) decided an access.

### 2.6 Mutation-driven closure

`experiments/make_mutants.py` creates 17 single-fault RTL mutants plus an unmodified control:

| Class | Mutants |
|-------|---------|
| PMP match | TOR upper bound inclusive · TOR lower bound exclusive · NAPOT mask off by one · NA4 compares 8 bytes |
| PMP permissions | M ignores lock · U allowed on no match · W checks R · X ignored · any of R/W/X suffices · fetch requires R |
| PMP priority | highest-numbered match wins |
| Privilege | `mret` honoured in U · trap does not raise privilege |
| CSR | PMP CSRs escape the privilege check |
| PMP lock | locked `pmpcfg` writable · `pmpaddr[i-1]` writable under locked TOR |
| Bus | store reaches the bus despite deny |

Mutants that survive a campaign are traced to the missing stimulus or check. The first closure round added four PMP boundary probes (NA4 neighbour word, overlapping entries, both TOR bounds, write below a locked TOR entry) and the post-trap privilege oracle.

---

## 3. Security Defects Found and Fixed

| ID | File | Defect | Found by |
|----|------|--------|----------|
| D1 | `rtl/security/security_monitor.sv` | Alert 0x02 compared the registered privilege with the same-cycle `trap_taken`, so every legal trap from U mode (including `ecall`) raised a false "privilege escalation" | Privilege-transition oracle |
| D2 | `rtl/top/secverirl_soc_top.sv` | The monitor's illegal-instruction input was wired to `rvfi_trap`, so every U-mode trap raised 0x04; fixed with a new core output `illegal_o` | Directed trace |
| D3 | `rtl/core/rv32i_control.sv` | Locked PMP entries could still be rewritten from M mode (`pmpcfg0`, `pmpaddr`, TOR neighbour) | PMP-lock oracle |
| D4 | `rtl/top/secverirl_soc_top.sv` | The fetch-side PMP checker also required R, so execute-only regions denied instruction fetch | Golden-PMP oracle, found autonomously by the RL campaigns |

---

## 4. Results

All logs are in [`results/oracle_closure_study/`](results/oracle_closure_study/); `make_plots.py` regenerates every table from them.

### 4.1 Coverage closure (29 campaigns × 1,000 programs)

| Seed block | Strategy | Runs | Median programs to 25/25 | Range |
|------------|----------|-----:|------:|------|
| yes | Random | 5 | 25 | 10–40 |
| yes | UCB1 | 5 | 26 | 22–62 |
| yes | PPO | 5 | **22** | 8–166 |
| no | Random | 5 | 246 | 92–591 |
| no | UCB1 | 4 | 106 | 39–158 |
| no | **PPO** | 5 | **73** | 28–139 |

With knob-driven stimulus only, PPO closes the model 3.4× faster than random selection (one-sided Mann–Whitney p = 0.016) and learns to concentrate on the *mixed* scenario (31% of programs vs ~11% for random and UCB1).

### 4.2 Mutation-driven closure

| | Random | UCB1 | PPO |
|---|:---:|:---:|:---:|
| Mutants killed, base campaign (of 16) | 11 | 11 | 10 |
| Mutants killed, after closure (of 16) | **16** | **16** | 14 |
| Mutant-runs detected, base (of 51) | 27 | 27 | 25 |
| Mutant-runs detected, after closure (of 51) | **42** | **43** | **39** |

Across strategies, all 16 non-equivalent mutants are detected after one closure round (75% → **100%**); the `mret`-in-U mutant is equivalent on this design. The unmodified control raised no detection in 3,600 programs.

### 4.3 Defect D4 found by the campaigns

The golden-PMP oracle reported D4 in 16 of 25 campaigns on the pre-fix RTL; in 11 of them all seven PMP coverage bins had already been hit, which shows the oracle finding what coverage alone does not.

---

## 5. Physical Implementation

The corrected RTL is synthesised with Yosys (hierarchy preserved) and implemented with OpenROAD on the SkyWater 130 nm high-density library, with the SRAM mapped to four OpenRAM `sky130_sram_2kbyte_1rw1r_32x512_8` macros in the die corners.

| Parameter | Value |
|-----------|-------|
| Die / core | 1.5 × 1.5 mm / 1.46 × 1.46 mm |
| SRAM | 4 × OpenRAM 2 KiB (32 × 512) |
| Standard cells | 16,542 (incl. 783 clock buffers) |
| Standard-cell area | 0.170 mm² · core utilisation 62% incl. macros |
| Clock | 50 MHz, 2,005 sinks |
| Register-to-register setup / hold slack | +1.60 ns / +0.09 ns |
| Total power (default activity) | 24.4 mW |
| Flow stage | placement · CTS · timing repair · global routing |

Standard-cell area by module: register file 28.5%, ALU 15.0%, control/CSR 12.8%, security monitor 9.7%, PMP-I 2.6%, PMP-D 2.6%.

### 5.1 Chip layout

<p align="center">
  <img src="docs/chip/chip_layout_annotated.png" width="900"/>
</p>
<p align="center"><em>Fig. 3: Placed and routed SoC on SkyWater 130 nm. Every standard cell is drawn at its placed location and coloured by the RTL module it was synthesised from; the four 2 KiB OpenRAM SRAM macros sit in the corners. Right: standard-cell area by module.</em></p>

| Floorplan and I/O pins | Clock tree (CTS) | Standard-cell density |
|:---:|:---:|:---:|
| <img src="docs/chip/chip_floorplan.png" width="290"/> | <img src="docs/chip/chip_clock_tree.png" width="290"/> | <img src="docs/chip/chip_density.png" width="320"/> |
| 4 SRAM macros (683 × 417 µm each), logic in the central channel, 233 I/O pins | 783 clock buffers (red) fanning out to 2,005 flip-flop and SRAM clock pins (yellow) | Local utilisation in 30 × 30 µm bins; the register file, ALU and control form the dense core |

Regenerate the chip views from the routed DEF:

```bash
python physical_design/chip_layout.py physical_design/secverirl_soc_top_routed_global.def.gz $PDK_ROOT/sky130A/libs.ref docs/chip
python physical_design/chip_views.py  physical_design/secverirl_soc_top_routed_global.def.gz $PDK_ROOT/sky130A/libs.ref docs/chip
```

```bash
export PDK_ROOT=/path/to/pdks          # contains sky130A (volare / open_pdks)
cd physical_design && ./run_pd.sh       # sv2v → yosys → openroad
```

---

## 6. Repository Structure

```
rl-driven-security-verification-riscv-soc/
├── rtl/
│   ├── pkg/            secverirl_pkg.sv (memory map, CSR and PMP types)
│   ├── core/           rv32i_core, decoder, ALU, register file, LSU, control/CSR
│   ├── security/       pmp_unit.sv, security_monitor.sv
│   ├── bus/            AXI4-Lite interconnect
│   ├── peripherals/    SRAM, UART, GPIO
│   └── top/            secverirl_soc_top.sv
├── verification/
│   ├── cocotb_env/     tb_top.py (generator, directed tests), sim_server.py (server, oracles, coverage),
│   │                   monitor_trace.py
│   ├── formal/         formal property files
│   ├── cadence/        Cadence Incisive testbench and scripts
│   └── Makefile
├── ai_engine/          PPO environment and agent (secverirl_agent.py), formal feedback
├── experiments/        simclient.py, campaign.py (coverage + mutation), make_mutants.py, bench_speed.py
├── scripts/            train_agent.py, run_secverirl.py, analyze_coverage.py, run_synthesis.py
├── results/
│   ├── oracle_closure_study/  campaign logs, mutation results, tables, plotting scripts
│   └── training/              PPO / A2C live training logs
├── physical_design/    run_pd.sh, synth.ys, flow.tcl, rpt.tcl, constraints, OpenRAM SRAM wrapper,
│                       flow log, routed DEF, chip_layout.py / chip_views.py
├── docs/chip/          chip layout images
├── config/             project and DUT profiles
└── requirements.txt
```

---

## 7. Getting Started

### Prerequisites

- Python ≥ 3.10, Verilator ≥ 5.0, GNU Make
- For physical design: sv2v, Yosys, OpenROAD and the sky130 PDK with `sky130_fd_sc_hd` and `sky130_sram_macros`

### Installation

```bash
git clone https://github.com/anujgite10-10/rl-driven-security-verification-riscv-soc.git
cd rl-driven-security-verification-riscv-soc
pip install -r requirements.txt
```

### Run verification

```bash
# directed cocotb testbench
make -f verification/Makefile SIM=verilator

# coverage campaigns: strategy:seed_block:run_seed
python experiments/campaign.py coverage --port 6401 --configs ppo:0:0,ucb:0:0,random:0:0 --budget 1000

# mutation campaign
python experiments/make_mutants.py
python experiments/campaign.py mutation --port 6501 --mutants M01_tor_hi_incl,M12_trap_stays --budget 200 \
       --ppo-model <EXP_OUT>/ppo_model_ppo_s0_r0.zip

# speed benchmark and result tables
python experiments/bench_speed.py 4
python results/oracle_closure_study/make_plots.py results/oracle_closure_study ./plots
```

Campaign outputs go to `$EXP_OUT` (default `./exp_out`).

---

## 8. Citation

```bibtex
@misc{secverirl2026,
  title  = {Mutation-Driven Oracle Closure for Security Verification of a
            {PMP}-Enabled {RISC-V} {SoC} with Reinforcement-Learning Test Selection},
  author = {Anuj Gite and Vedanth Dhagay and Bhavik Somvanshi and Moksh Maru and
            Ishaan Gawde and Prashant V. Kasambe},
  year   = {2026}
}
```

---

<p align="center">
  <strong>Built with open-source tools</strong><br/>
  Verilator · cocotb · Stable-Baselines3 · Yosys · OpenROAD · SkyWater 130 nm PDK · OpenRAM
</p>
