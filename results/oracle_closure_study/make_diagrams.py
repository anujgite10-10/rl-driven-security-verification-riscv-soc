"""Architectural diagrams as Inkscape SVG (layers, editable text), exported to PDF by Inkscape.

Visual language: charcoal block headers, light fills, one green accent for the learning
loop and one red accent for security/fault paths; buses drawn as thick slate lines.
"""
import json, pathlib, subprocess, sys

OUT = pathlib.Path(__file__).parent
TRACE = pathlib.Path("/home/claude/work")

INK, FILL, LINE, MUTED = "#1f2329", "#f4f5f7", "#9aa1ab", "#6b7280"
GREEN, RED, BLUE, AMBER = "#4e9a06", "#c8102e", "#2f5d8a", "#b7791f"
FONT = "font-family:'Liberation Sans',Arial,Helvetica,sans-serif"


class Svg:
    def __init__(self, w, h):
        self.w, self.h, self.layers = w, h, {}

    def L(self, name):
        return self.layers.setdefault(name, [])

    def rect(self, layer, x, y, w, h, fill=FILL, stroke=INK, sw=0.8, rx=2, dash=None, op=1):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.L(layer).append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" '
                             f'fill="{fill}" fill-opacity="{op}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def text(self, layer, x, y, s, size=7, weight="normal", fill=INK, anchor="middle", italic=False):
        st = f"{FONT};font-size:{size}px;font-weight:{weight};fill:{fill}" + (";font-style:italic" if italic else "")
        s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.L(layer).append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" style="{st}">{s}</text>')

    def block(self, layer, x, y, w, h, title, lines=(), head=INK, size=6.4, fill="#ffffff"):
        self.rect(layer, x, y, w, h, fill=fill, stroke=head, sw=0.9)
        self.L(layer).append(f'<path d="M{x},{y + 2} a2,2 0 0 1 2,-2 h{w - 4} a2,2 0 0 1 2,2 v9 h{-w} z" fill="{head}"/>')
        self.text(layer, x + w / 2, y + 7.8, title, 6.8, "bold", "#ffffff")
        for i, ln in enumerate(lines):
            self.text(layer, x + w / 2, y + 19 + i * (size + 2.2), ln, size, fill=INK)

    def arrow(self, layer, pts, color=INK, sw=0.9, dash=None, head=True):
        d = "M" + " L".join(f"{x},{y}" for x, y in pts)
        mk = f' marker-end="url(#ah{color[1:]})"' if head else ""
        da = f' stroke-dasharray="{dash}"' if dash else ""
        self.L(layer).append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"{da}{mk}/>')
        self._markers = getattr(self, "_markers", set()) | ({color} if head else set())

    def save(self, name):
        mk = "".join(
            f'<marker id="ah{c[1:]}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="5" markerHeight="5" '
            f'orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="{c}"/></marker>' for c in getattr(self, "_markers", ()))
        body = "".join(f'<g inkscape:groupmode="layer" inkscape:label="{n}" id="layer_{n}">{"".join(v)}</g>'
                       for n, v in self.layers.items())
        svg = (f'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" '
               f'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
               f'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" '
               f'width="{self.w}pt" height="{self.h}pt" viewBox="0 0 {self.w} {self.h}">'
               f'<sodipodi:namedview pagecolor="#ffffff" inkscape:document-units="pt"/>'
               f'<defs>{mk}</defs>{body}</svg>')
        p = OUT / f"{name}.svg"
        p.write_text(svg)
        subprocess.run(["inkscape", str(p), "--export-type=pdf", "--export-text-to-path",
                        f"--export-filename={OUT / (name + '.pdf')}"], check=True, capture_output=True)
        subprocess.run(["inkscape", str(p), "--export-type=png", "--export-dpi=200",
                        f"--export-filename={OUT / (name + '.png')}"], check=True, capture_output=True)
        print("wrote", name)


# ---------------------------------------------------------------- Fig. 1: framework
def framework():
    s = Svg(510, 214)
    s.text("frame", 8, 10, "LEARNING LOOP", 6, "bold", GREEN, "start")
    s.text("frame", 196, 10, "SIMULATION (one persistent Verilator process)", 6, "bold", BLUE, "start")
    s.text("frame", 420, 10, "CHECKING", 6, "bold", RED, "start")
    s.rect("frame", 4, 14, 180, 186, fill="#f3f8ec", stroke=GREEN, sw=0.6, dash="3,2")
    s.rect("frame", 192, 14, 222, 186, fill="#eef3f8", stroke=BLUE, sw=0.6, dash="3,2")
    s.rect("frame", 418, 14, 88, 186, fill="#fbeff1", stroke=RED, sw=0.6, dash="3,2")
    # agents
    s.block("blocks", 12, 22, 164, 58, "Test-selection policy", [
        "PPO  (MLP 64-64, n_steps 32, lr 3e-4)", "UCB1 bandit  (36 scenario x preset arms)",
        "Uniform random  (baseline)"], head=GREEN)
    s.block("blocks", 12, 92, 164, 44, "Action decoder", [
        "a in [-1,1]^7  ->  scenario, PMP preset,", "length, IRQ / illegal-insn rates"], head=INK)
    s.block("blocks", 12, 148, 164, 44, "Reward", [
        "r = |new bins| / |bins|  (PPO)", "min(new/5, 1)  (UCB)"], head=GREEN)
    s.arrow("wires", [(94, 80), (94, 92)])
    s.arrow("wires", [(176, 114), (200, 114)])
    s.arrow("wires", [(94, 148), (94, 136)], color=GREEN)
    # simulation
    s.block("blocks", 200, 22, 98, 44, "Program generator", ["seeded, directed +", "random RV32I sequences"])
    s.block("blocks", 306, 22, 100, 44, "Sim server", ["load SRAM, reset,", "run 10 x len cycles"])
    s.block("blocks", 200, 78, 206, 70, "DUT: RV32I + PMP SoC", [
        "multi-cycle core, M/U modes, CSR file", "PMP-I / PMP-D (4 entries: TOR, NA4, NAPOT)",
        "AXI-Lite bus, SRAM, UART, GPIO", "security monitor (6 alert codes)"], head=BLUE)
    s.block("blocks", 200, 158, 206, 34, "Mutation engine", ["17 single-fault RTL variants + control (PMP, priv, CSR, lock, bus)"],
            head=AMBER)
    s.arrow("wires", [(249, 66), (249, 78)])
    s.arrow("wires", [(298, 44), (306, 44)])
    s.arrow("wires", [(356, 66), (356, 78)])
    s.arrow("wires", [(303, 158), (303, 148)], color=AMBER, dash="2,1.5")
    s.arrow("wires", [(462, 192), (462, 196), (196, 196), (196, 30), (200, 30)], color=AMBER, sw=0.8, dash="3,1.5")
    s.text("wires", 330, 202.8, "mutation-driven closure: survivors -> new probes and checks", 5.6, "bold", AMBER)
    # checking
    s.block("blocks", 424, 22, 76, 84, "Reference oracles (6)", [
        "golden PMP (I + D)", "priv. transitions", "post-trap priv.", "CSR privilege", "write-despite-deny", "PMP lock"], head=RED, size=5.6)
    s.block("blocks", 424, 114, 76, 44, "Coverage", ["28 bins sampled", "after ReadOnly"], head=INK, size=6)
    s.block("blocks", 424, 166, 76, 26, "Detections", ["defects / killed mutants"], head=RED, size=5.6)
    s.arrow("wires", [(406, 100), (424, 63)], color=RED)
    s.arrow("wires", [(406, 125), (424, 136)])
    s.arrow("wires", [(462, 104), (462, 166)], color=RED)
    s.arrow("wires", [(424, 150), (414, 150), (414, 207), (8, 207), (8, 170), (12, 170)], color=GREEN, sw=0.8)
    s.text("wires", 100, 212.5, "per-program coverage delta (reward)", 5.6, fill=GREEN, italic=True)
    s.save("fig_framework")


# ---------------------------------------------------------------- Fig. 2: SoC microarchitecture
def soc():
    s = Svg(510, 232)
    s.rect("frame", 4, 4, 502, 224, fill="#fafafa", stroke=LINE, sw=0.6)
    s.text("frame", 10, 13, "secverirl_soc_top", 6.5, "bold", MUTED, "start")
    # core
    s.rect("blocks", 12, 20, 240, 132, fill="#ffffff", stroke=INK, sw=1.0)
    s.L("blocks").append(f'<path d="M12,22 a2,2 0 0 1 2,-2 h236 a2,2 0 0 1 2,2 v9 h-240 z" fill="{INK}"/>')
    s.text("blocks", 132, 28, "RV32I core  (5-state FSM)", 6.8, "bold", "#ffffff")
    st = ["FETCH", "DECODE", "EXECUTE", "MEMORY", "WB"]
    for i, n in enumerate(st):
        x = 20 + i * 46
        s.rect("blocks", x, 38, 40, 16, fill="#e8ebef", stroke=INK, sw=0.6)
        s.text("blocks", x + 20, 48.5, n, 5.8, "bold")
        if i < 4:
            s.arrow("wires", [(x + 40, 46), (x + 46, 46)], sw=0.7)
    for i, (n, x, w) in enumerate([("Decoder", 20, 52), ("Regfile 32x32", 78, 60), ("ALU", 144, 40), ("LSU", 190, 54)]):
        s.rect("blocks", x, 62, w, 18, fill=FILL, stroke=INK, sw=0.6)
        s.text("blocks", x + w / 2, 73.5, n, 6)
    s.block("blocks", 20, 88, 224, 56, "Control / CSR unit", [
        "priv_mode {M,U}  mstatus.MPP  mtvec  mepc  mcause",
        "pmpcfg0 (4 x 8b: L A X W R)   pmpaddr0..3",
        "trap / MRET sequencing, CSR privilege check"], head="#3b4250", size=6)
    # PMP units
    s.block("blocks", 268, 20, 104, 58, "PMP-I", ["fetch address, X check", "priority: lowest match", "no match: M allow / U deny"],
            head=RED, size=5.8)
    s.block("blocks", 268, 88, 104, 58, "PMP-D", ["load/store address, R/W", "deny -> access fault", "(raised in DECODE)"],
            head=RED, size=5.8)
    s.arrow("wires", [(252, 49), (268, 49)])
    s.arrow("wires", [(252, 117), (268, 117)])
    s.arrow("wires", [(244, 130), (258, 130), (258, 70), (268, 70)], color=MUTED, sw=0.6, dash="2,1.5")
    s.text("wires", 262, 160, "cfg/addr", 5.2, fill=MUTED)
    # monitor
    s.block("blocks", 388, 20, 110, 126, "Security monitor", [
        "0x01  PMP violation (U)", "0x02  U->M without trap", "0x03  illegal CSR access",
        "0x04  illegal instruction (U)", "0x05  secure-ROM access (U)", "0x06  >= 8 traps in window",
        "", "event log (16 entries)"], head=RED, size=5.8)
    s.arrow("wires", [(372, 49), (388, 49)], color=RED, sw=0.7)
    s.arrow("wires", [(372, 117), (388, 117)], color=RED, sw=0.7)
    # bus
    s.rect("bus", 12, 168, 486, 7, fill=BLUE, stroke=BLUE, rx=1)
    s.text("bus", 255, 173.6, "AXI4-Lite interconnect  (dmem reads prioritised over fetch)", 5.8, "bold", "#ffffff")
    s.arrow("wires", [(372, 66), (380, 66), (380, 168)], color=BLUE, sw=1.1)
    s.arrow("wires", [(320, 146), (320, 168)], color=BLUE, sw=1.1)
    s.text("wires", 346, 160, "allow-gated", 5.2, fill=BLUE)
    for x, n, sub in [(20, "SRAM 64 KiB", "0x0000_0000"), (140, "UART", "0x4000_0000"),
                      (260, "GPIO", "0x4000_1000"), (380, "Secure ROM 16 KiB", "0x8000_0000")]:
        s.arrow("wires", [(x + 55, 175), (x + 55, 186)], color=BLUE, sw=1.1)
        s.block("blocks", x, 186, 110, 32, n, [sub], head="#5a6472", size=6)
    s.save("fig_soc")


# ---------------------------------------------------------------- Fig. 3: PMP datapath + oracle
def pmp():
    s = Svg(252, 214)
    s.text("frame", 126, 10, "per entry i = 0..3 (combinational)", 6, "bold", MUTED)
    s.rect("blocks", 6, 18, 36, 104, fill=FILL, stroke=INK, sw=0.7)
    s.text("blocks", 24, 64, "addr", 6.2, "bold")
    s.text("blocks", 24, 73, "priv", 6.2, "bold")
    s.text("blocks", 24, 82, "r/w/x", 6.2, "bold")
    for j, (n, f) in enumerate([("TOR", "lo <= a < hi"), ("NA4", "a[31:2] == p"), ("NAPOT", "(a & ~t) == (p & ~t)")]):
        y = 18 + j * 36
        s.block("blocks", 54, y, 84, 30, n, [f], head="#3b4250", size=6)
        s.arrow("wires", [(42, y + 15), (54, y + 15)], sw=0.6)
        s.arrow("wires", [(138, y + 15), (150, 70)], sw=0.6)
    s.block("blocks", 150, 50, 44, 40, "A mux", ["match[i]"], head=INK, size=6)
    s.block("blocks", 202, 50, 44, 40, "Perm", ["L, R, W, X"], head=INK, size=6)
    s.arrow("wires", [(194, 70), (202, 70)], sw=0.6)
    s.block("blocks", 54, 132, 192, 30, "Priority encoder: lowest i with match[i] wins",
            ["no match:  M allow,  U deny"], head=RED, size=6)
    s.arrow("wires", [(224, 90), (224, 132)], sw=0.7)
    s.arrow("wires", [(150, 162), (150, 174)], color=RED)
    s.block("blocks", 54, 174, 92, 34, "RTL deny", ["-> fault / bus gate"], head=RED, size=6)
    s.block("blocks", 154, 174, 92, 34, "Golden model", ["Python, spec 3.7"], head=GREEN, size=6)
    s.text("wires", 150, 213, "compared every cycle  ->  pmp_mismatch", 5.8, "bold", RED)
    s.save("fig_pmp")


# ---------------------------------------------------------------- Fig. 4: monitor timing bug (from trace)
def timing():
    orig = json.loads((TRACE / "monitor_trace_orig.json").read_text())["ecall_in_U"]["window"]
    fix = json.loads((TRACE / "monitor_trace_fixed.json").read_text())["ecall_in_U"]["window"]
    win = [w for w in orig if 106 <= w["cyc"] <= 111]
    fwin = {w["cyc"]: w for w in fix}
    s = Svg(252, 150)
    x0, dx = 62, 30
    rows = [("clk", None), ("trap_taken", "trap"), ("priv_mode", "priv"), ("prev_priv", "prev_priv"),
            ("alert code (orig)", "code"), ("alert code (fixed)", "fcode")]
    for k, w in enumerate(win):
        s.text("grid", x0 + k * dx + dx / 2, 12, str(w["cyc"]), 5.6, fill=MUTED)
        s.L("grid").append(f'<line x1="{x0 + k * dx}" y1="16" x2="{x0 + k * dx}" y2="140" stroke="#d6d9de" stroke-width="0.4"/>')
    for r, (lab, key) in enumerate(rows):
        y = 26 + r * 20
        s.text("labels", x0 - 4, y + 4, lab, 6, "bold" if "alert" in lab else "normal", anchor="end")
        if key is None:
            pts = []
            for k in range(len(win)):
                xa = x0 + k * dx
                pts += [(xa, y + 6), (xa, y - 4), (xa + dx / 2, y - 4), (xa + dx / 2, y + 6), (xa + dx, y + 6)]
            s.arrow("waves", pts, color=MUTED, sw=0.6, head=False)
            continue
        for k, w in enumerate(win):
            v = fwin[w["cyc"]]["code"] if key == "fcode" else w[key]
            xa = x0 + k * dx
            if key == "trap":
                yy = y - 4 if v else y + 6
                s.arrow("waves", [(xa, yy), (xa + dx, yy)], color=INK, sw=0.9, head=False)
                if k and win[k - 1]["trap"] != v:
                    s.arrow("waves", [(xa, y - 4), (xa, y + 6)], color=INK, sw=0.9, head=False)
            else:
                txt = {0: "U", 3: "M"}.get(v, str(v)) if key in ("priv", "prev_priv") else (f"0x{v:02x}" if v else "-")
                bad = key == "code" and v
                s.rect("waves", xa + 1, y - 5, dx - 2, 12, fill="#fde8eb" if bad else "#ffffff",
                       stroke=RED if bad else LINE, sw=0.6, rx=1)
                s.text("waves", xa + dx / 2, y + 3, txt, 6, "bold" if bad else "normal", RED if bad else INK)
    s.save("fig_timing")


if __name__ == "__main__":
    for f in sys.argv[1:] or ["framework", "soc", "pmp", "timing"]:
        globals()[f]()
