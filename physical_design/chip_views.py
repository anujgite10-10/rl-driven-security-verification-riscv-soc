"""Extra chip views from the OpenROAD DEF: clock tree, cell density, I/O pins and macros."""
import gzip, re, sys, collections
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from matplotlib.collections import LineCollection, PolyCollection

DEF, LEFDIR, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 7, "savefig.bbox": "tight", "savefig.dpi": 300})
size = {}
for lef in (f"{LEFDIR}/sky130_fd_sc_hd/lef/sky130_fd_sc_hd.lef",
            f"{LEFDIR}/sky130_sram_macros/lef/sky130_sram_2kbyte_1rw1r_32x512_8.lef"):
    cur = None
    for l in open(lef):
        m = re.match(r"\s*MACRO\s+(\S+)", l); cur = m.group(1) if m else cur
        m = re.match(r"\s*SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", l)
        if m and cur: size[cur] = (float(m.group(1)), float(m.group(2)))

txt = (gzip.open if DEF.endswith(".gz") else open)(DEF, "rt").read()
dbu = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", txt).group(1))
v = list(map(int, re.findall(r"-?\d+", re.search(r"DIEAREA[^;]*;", txt).group(0))))
die = (v[0] / dbu, v[1] / dbu, v[2] / dbu, v[3] / dbu)
comp = {}
for m in re.finditer(r"^\s*-\s+(\S+)\s+(\S+)[^;]*?\+\s+(?:PLACED|FIXED|FIRM)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\S+)",
                     txt.split("END COMPONENTS")[0].split("COMPONENTS", 1)[1], re.M):
    n, mst, x, y, o = m.groups()
    w, h = size.get(mst, (0.46, 2.72))
    comp[n.replace("\\", "")] = (mst, int(x) / dbu, int(y) / dbu, w, h)
pins = []
for m in re.finditer(r"-\s+(\S+)\s+\+\s+NET.*?DIRECTION\s+(\w+).*?PLACED\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)",
                     txt.split("END PINS")[0].split("\nPINS", 1)[1], re.S):
    pins.append((m.group(1), m.group(2), int(m.group(3)) / dbu, int(m.group(4)) / dbu))
nets = txt.split("END NETS")[0].split("\nNETS", 1)[1]

def frame(ax, title):
    ax.add_patch(Rectangle((die[0], die[1]), die[2] - die[0], die[3] - die[1], fc="#0e1116", ec="#5a6472", lw=0.8))
    for n, (mst, x, y, w, h) in comp.items():
        if "sram" in mst:
            ax.add_patch(Rectangle((x, y), w, h, fc="#2a2f37", ec="#e0a84f", lw=0.8, hatch="////"))
    ax.set_xlim(die[0] - 30, die[2] + 30); ax.set_ylim(die[1] - 30, die[3] + 30)
    ax.set_aspect("equal"); ax.set_axis_off(); ax.set_title(title, loc="left", fontweight="bold", fontsize=8)

def is_filler(m): return m.startswith(("sky130_fd_sc_hd__tap", "sky130_fd_sc_hd__decap", "sky130_fd_sc_hd__fill", "sky130_ef_sc_hd__decap"))

# ---------- 1. clock tree
fig, ax = plt.subplots(figsize=(4.2, 4.4))
frame(ax, "Clock tree (CTS)")
std = [[(x, y), (x + w, y), (x + w, y + h), (x, y + h)] for n, (m, x, y, w, h) in comp.items() if "sram" not in m and not is_filler(m)]
ax.add_collection(PolyCollection(std, facecolors="#3a404a", edgecolors="none"))
segs, lvl = [], []
treepos = {(x + w / 2, y + h / 2) for n, (m, x, y, w, h) in comp.items() if n.split('/')[-1].startswith('clkbuf')}
seg_is_tree = lambda c: c in treepos
for blk in re.finditer(r"^\s*-\s+(\S+)(.*?);", nets, re.M | re.S):
    conns = re.findall(r"\(\s*(\S+)\s+(\S+)\s*\)", blk.group(2))
    drv = [c for c, p in conns if c.replace("\\", "") in comp and c.replace("\\", "").split("/")[-1].startswith("clkbuf") and p == "X"]
    if not drv and blk.group(1) != "clk":
        continue
    pts = [comp[c.replace("\\", "")] for c, p in conns if c.replace("\\", "") in comp]
    if not drv:
        src = next(((x, y) for n, d, x, y in pins if n == "clk"), None)
    else:
        mst, x, y, w, h = comp[drv[0].replace("\\", "")]; src = (x + w / 2, y + h / 2)
    if src is None:
        continue
    for mst, x, y, w, h in pts:
        c = (x + w / 2, y + h / 2)
        if c != src:
            segs.append([src, c]); lvl.append(mst.startswith("sky130_fd_sc_hd__clkbuf") and seg_is_tree(c))
lvl = np.array(lvl)
segs = np.array(segs, dtype=object)
ax.add_collection(LineCollection([s for s, b in zip(segs, lvl) if not b], colors="#ffd166", lw=0.15, alpha=0.6))
ax.add_collection(LineCollection([s for s, b in zip(segs, lvl) if b], colors="#ef476f", lw=0.6))
bx = [(x + w / 2, y + h / 2) for n, (m, x, y, w, h) in comp.items() if n.split("/")[-1].startswith("clkbuf")]
ax.scatter(*zip(*bx), s=2, c="#ef476f", zorder=3)
ax.text(die[0], die[1] - 25, f"{len(bx)} clock buffers (red) driving flip-flops and SRAM clocks (yellow)", fontsize=6, va="top")
fig.savefig(f"{OUT}/chip_clock_tree.png"); plt.close(fig)

# ---------- 2. cell density
fig, ax = plt.subplots(figsize=(4.6, 4.4))
frame(ax, "Standard-cell density")
B = 30.0
nx, ny = int((die[2] - die[0]) / B), int((die[3] - die[1]) / B)
D = np.zeros((ny, nx))
for n, (m, x, y, w, h) in comp.items():
    if "sram" in m or is_filler(m):
        continue
    i, j = int((y - die[1]) / B), int((x - die[0]) / B)
    if 0 <= i < ny and 0 <= j < nx:
        D[i, j] += w * h / (B * B)
D = np.ma.masked_less_equal(D, 0)
im = ax.imshow(D, origin="lower", extent=(die[0], die[0] + nx * B, die[1], die[1] + ny * B), cmap="inferno", vmin=0, vmax=0.8, zorder=2)
cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02); cb.set_label("local utilisation (30 x 30 um bins)", fontsize=6)
fig.savefig(f"{OUT}/chip_density.png"); plt.close(fig)

# ---------- 3. floorplan: macros, rows of logic, I/O pins
fig, ax = plt.subplots(figsize=(4.4, 4.4))
frame(ax, "Floorplan and I/O pins")
ax.add_collection(PolyCollection(std, facecolors="#7d8794", edgecolors="none"))
for k, (n, (m, x, y, w, h)) in enumerate(sorted((n, c) for n, c in comp.items() if "sram" in c[0])):
    b = re.search(r"\[(\d)\]", n).group(1)
    ax.text(x + w / 2, y + h / 2, f"SRAM bank {b}\n{w:.0f} x {h:.0f} um", ha="center", va="center", color="#f5d9a8", fontsize=6, fontweight="bold")
col = {"INPUT": "#06d6a0", "OUTPUT": "#118ab2", "INOUT": "#ffd166"}
for n, d, x, y in pins:
    ax.plot(x, y, "s", ms=1.6, color=col.get(d, "white"))
for d, c in col.items():
    ax.plot([], [], "s", color=c, label=d.lower())
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=3, frameon=False, fontsize=6)
ax.text(die[0], die[3] + 12, f"{len(pins)} I/O pins  |  {sum(1 for c in comp.values() if 'sram' not in c[0] and not is_filler(c[0]))} standard cells  |  4 SRAM macros", fontsize=6)
fig.savefig(f"{OUT}/chip_floorplan.png"); plt.close(fig)
print("pins", len(pins), "clkbuf", len(bx), "segs", len(segs))
