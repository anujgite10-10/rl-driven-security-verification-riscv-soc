"""Annotated chip plot from the OpenROAD DEF: every standard cell drawn at its placed
location and coloured by the RTL module it came from (hierarchy kept through synthesis)."""
import re, sys, collections
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
from matplotlib.patches import Rectangle

DEF, PDKREF = sys.argv[1], sys.argv[2]   # routed DEF, $PDK_ROOT/sky130A/libs.ref
OUT = sys.argv[3] if len(sys.argv) > 3 else "."
LEFS = [PDKREF + "/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef",
        PDKREF + "/sky130_sram_macros/lef/sky130_sram_2kbyte_1rw1r_32x512_8.lef"]
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 7, "pdf.fonttype": 42,
                     "savefig.bbox": "tight", "savefig.dpi": 400})

size = {}
for lef in LEFS:
    cur = None
    for l in open(lef):
        m = re.match(r"\s*MACRO\s+(\S+)", l)
        if m:
            cur = m.group(1)
        m = re.match(r"\s*SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", l)
        if m and cur:
            size[cur] = (float(m.group(1)), float(m.group(2)))

GROUPS = [  # (label, colour, test)
    ("ALU", "#4e9a06", lambda n: n.startswith("u_core/u_alu/")),
    ("Register file", "#8cc152", lambda n: n.startswith("u_core/u_regfile/")),
    ("Decoder", "#b5d99c", lambda n: n.startswith("u_core/u_decoder/")),
    ("LSU", "#76b041", lambda n: n.startswith("u_core/u_lsu/")),
    ("Control / CSR", "#2f5d8a", lambda n: n.startswith("u_core/u_control/")),
    ("Core FSM / datapath", "#6c9bc8", lambda n: n.startswith("u_core/")),
    ("PMP-I", "#c8102e", lambda n: n.startswith("u_pmp_imem/")),
    ("PMP-D", "#e7849a", lambda n: n.startswith("u_pmp_dmem/")),
    ("Security monitor", "#7b1fa2", lambda n: n.startswith("u_secmon/")),
    ("AXI4-Lite interconnect", "#b7791f", lambda n: n.startswith("u_interconnect/")),
    ("SRAM controller", "#e0a84f", lambda n: n.startswith("u_sram/")),
    ("UART", "#5a6472", lambda n: n.startswith("u_uart/")),
    ("GPIO", "#9aa1ab", lambda n: n.startswith("u_gpio/")),
    ("Clock tree", "#111111", lambda n: n.startswith(("clkbuf", "clkload", "cts"))),
    ("Top / repair buffers", "#c9ced6", lambda n: True),
]

dbu = 1000
comps, die = [], None
inside = False
import gzip
for l in (gzip.open(DEF, "rt") if DEF.endswith(".gz") else open(DEF)):
    if l.startswith("UNITS DISTANCE MICRONS"):
        dbu = int(l.split()[3])
    if l.startswith("DIEAREA"):
        v = list(map(int, re.findall(r"-?\d+", l)))
        die = (v[0] / dbu, v[1] / dbu, v[2] / dbu, v[3] / dbu)
    if l.startswith("COMPONENTS"):
        inside = True; continue
    if l.startswith("END COMPONENTS"):
        break
    if inside:
        m = re.match(r"\s*-\s+(\S+)\s+(\S+).*\+\s+(PLACED|FIXED|FIRM)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\S+)", l)
        if m:
            name = m.group(1).replace("\\", "")
            comps.append((name, m.group(2), int(m.group(4)) / dbu, int(m.group(5)) / dbu, m.group(6)))

polys = collections.defaultdict(list)
area = collections.Counter()
centre = collections.defaultdict(list)
macros = []
for name, master, x, y, orient in comps:
    w, h = size.get(master, (0.46, 2.72))
    if orient in ("E", "W", "FE", "FW"):
        w, h = h, w
    if "sram" in master:
        macros.append((name, x, y, w, h)); continue
    if master.startswith(("sky130_fd_sc_hd__tap", "sky130_fd_sc_hd__decap", "sky130_fd_sc_hd__fill", "sky130_ef_sc_hd__decap")):
        continue
    g = next(lbl for lbl, _, t in GROUPS if t(name))
    polys[g].append([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])
    area[g] += w * h
    centre[g].append((x + w / 2, y + h / 2, w * h))

fig = plt.figure(figsize=(7.16, 3.6))
ax = fig.add_axes([0.0, 0.0, 0.66, 1.0])
ax.add_patch(Rectangle((die[0], die[1]), die[2] - die[0], die[3] - die[1], fc="#0e1116", ec="#5a6472", lw=0.8))
for lbl, col, _ in GROUPS:
    if polys[lbl]:
        ax.add_collection(PolyCollection(polys[lbl], facecolors=col, edgecolors="none", alpha=0.95))
for k, (name, x, y, w, h) in enumerate(sorted(macros)):
    ax.add_patch(Rectangle((x, y), w, h, fc="#2a2f37", ec="#e0a84f", lw=1.0, hatch="////"))
    b = re.search(r"\[(\d)\]", name).group(1)
    ax.text(x + w / 2, y + h / 2, f"SRAM bank {b}\n2 KiB OpenRAM macro\n32 x 512", ha="center", va="center",
            color="#f5d9a8", fontsize=5.6, fontweight="bold")
# module labels in two columns outside the die, with leader lines to each module's centroid
pts = []
for lbl, col, _ in GROUPS:
    if not centre[lbl] or lbl in ("Top / repair buffers", "Clock tree"):
        continue
    c = np.array(centre[lbl])
    pts.append((lbl, col, np.average(c[:, 0], weights=c[:, 2]), np.average(c[:, 1], weights=c[:, 2])))
W = die[2] - die[0]; H = die[3] - die[1]
bx = sorted(pts, key=lambda p: p[2])
left = sorted(bx[:len(bx) // 2], key=lambda p: -p[3])
right = sorted(bx[len(bx) // 2:], key=lambda p: -p[3])
for side, items in (("L", left), ("R", right)):
    n = len(items)
    for k, (lbl, col, cx, cy) in enumerate(items):
        ty = die[3] - (k + 1) * H / (n + 1)
        tx = die[0] - 0.06 * W if side == "L" else die[2] + 0.06 * W
        ax.annotate(lbl, (cx, cy), xytext=(tx, ty), ha="right" if side == "L" else "left", va="center",
                    fontsize=5.8, fontweight="bold", color="white",
                    bbox=dict(boxstyle="round,pad=0.25", fc=col, ec="none"),
                    arrowprops=dict(arrowstyle="-", color=col, lw=0.8, shrinkA=0, shrinkB=0))
        ax.plot(cx, cy, "o", ms=3, mfc=col, mec="white", mew=0.6, zorder=5)
ax.set_xlim(die[0] - 0.40 * (die[2]-die[0]), die[2] + 0.62 * (die[2]-die[0])); ax.set_ylim(die[1] - 70, die[3] + 60)
ax.set_aspect("equal"); ax.set_axis_off()
ax.text(die[0], die[3] + 25, f"secverirl_soc_top  |  SKY130 HD  |  {die[2]-die[0]:.0f} x {die[3]-die[1]:.0f} um die",
        fontsize=7, fontweight="bold", va="bottom")
ax.plot([die[0], die[0] + 500], [die[1] - 25, die[1] - 25], color="black", lw=1.5)
ax.text(die[0] + 250, die[1] - 35, "500 um", ha="center", va="top", fontsize=6)

ax2 = fig.add_axes([0.84, 0.12, 0.15, 0.78])
labs = [l for l, _, _ in GROUPS if area[l] > 0][::-1]
tot = sum(area.values())
ax2.barh(range(len(labs)), [area[l] / 1e3 for l in labs], color=[dict((a, b) for a, b, _ in GROUPS)[l] for l in labs])
for i, l in enumerate(labs):
    ax2.text(area[l] / 1e3 + 1, i, f"{100 * area[l] / tot:.1f}%", va="center", fontsize=5.5)
ax2.set_yticks(range(len(labs)), labs, fontsize=6)
ax2.set_xlabel("standard-cell area (10$^3$ um$^2$)", fontsize=6.5)
ax2.spines[["top", "right"]].set_visible(False); ax2.tick_params(labelsize=6)
ax2.set_title("cell area by RTL module", loc="left", fontsize=7, fontweight="bold")
fig.savefig(f"{OUT}/fig_layout.pdf"); fig.savefig(f"{OUT}/fig_layout.png", dpi=220)
print({l: round(area[l]) for l in labs}, "total", round(tot), "macros", len(macros))
