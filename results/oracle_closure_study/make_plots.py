"""Regenerate every data figure and table of the paper from the campaign logs.

usage: python make_plots.py [EXP_DIR] [OUT_DIR]
EXP_DIR holds cov_<strategy>_s<seedblock>_r<run>.csv and mutation_results.jsonl.
"""
import glob, json, os, re, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

EXP = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
OUT = sys.argv[2] if len(sys.argv) > 2 else "plots"
FULL = 25
GREEN_ = "#4e9a06"
COL = {"ppo": "#4e9a06", "ucb": "#2f5d8a", "random": "#6b7280"}
NAME = {"ppo": "PPO", "ucb": "UCB1", "random": "Random"}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.labelsize": 8, "axes.titlesize": 8,
                     "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7, "axes.spines.top": False,
                     "axes.spines.right": False, "legend.frameon": False, "pdf.fonttype": 42,
                     "savefig.bbox": "tight", "savefig.dpi": 400, "axes.linewidth": 0.6,
                     "xtick.major.width": 0.6, "ytick.major.width": 0.6})


def load_cov():
    runs = {}
    for f in sorted(glob.glob(f"{EXP}/cov_*.csv")):
        m = re.match(r"cov_(\w+?)_s(\d)_r(\d+)\.csv", os.path.basename(f))
        rows = [l.rstrip("\n").split(",") for l in open(f)]
        hdr, rows = rows[0], rows[1:]
        if len(rows) < 1000:
            continue  # unfinished run
        d = {h: [r[i] for r in rows] for i, h in enumerate(hdr) if h not in ("scenario", "preset", "hits")}
        d = {h: np.array(v, dtype=float) for h, v in d.items()}
        d["hits"] = [r[-1].split(";") if r[-1] else [] for r in rows]
        runs[(m.group(1), int(m.group(2)), int(m.group(3)))] = d
    return runs


def ttf(d, col="union_core", full=FULL):
    i = np.nonzero(d[col] >= full)[0]
    return int(i[0]) + 1 if len(i) else None


def coverage(runs):
    cfgs = sorted({(s, b) for s, b, _ in runs}, key=lambda c: (-c[1], ["random", "ucb", "ppo"].index(c[0])))
    lines = ["config,runs,reach25,ttf_median,ttf_min,ttf_max,cov@10,cov@50,cov@100,oracle_hits"]
    stats = {}
    for s, b in cfgs:
        rs = [d for (s2, b2, _), d in runs.items() if (s2, b2) == (s, b)]
        t = [ttf(d) for d in rs]
        ok = [x for x in t if x]
        at = {n: np.mean([d["union_core"][n - 1] for d in rs]) for n in (10, 50, 100)}
        orc = int(sum(d[k].sum() for d in rs for k in ("alert02", "pmp_mismatch", "priv_illegal",
                                                      "csr_unchecked", "write_despite_deny")))
        stats[(s, b)] = dict(t=t, at=at)
        lines.append(f"{NAME[s]}{'' if b else ' (no seed block)'},{len(rs)},{len(ok)},"
                     f"{np.median(ok) if ok else 'nan'},{min(ok) if ok else 'nan'},{max(ok) if ok else 'nan'},"
                     f"{at[10]:.2f},{at[50]:.2f},{at[100]:.2f},{orc}")
    open(f"{OUT}/table_coverage.csv", "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))

    fig, axs = plt.subplots(1, 2, figsize=(7.16, 2.3), gridspec_kw=dict(wspace=0.28))
    for ax, b in zip(axs, (1, 0)):
        for s in ("random", "ucb", "ppo"):
            rs = [d["union_core"] for (s2, b2, _), d in runs.items() if (s2, b2) == (s, b)]
            if not rs:
                continue
            a = np.vstack(rs)
            x = np.arange(1, a.shape[1] + 1)
            ax.fill_between(x, a.min(0), a.max(0), color=COL[s], alpha=0.15, lw=0)
            ax.plot(x, np.median(a, 0), color=COL[s], lw=1.2, label=f"{NAME[s]} (n={len(rs)})")
        ax.set_xscale("log"); ax.set_xlim(1, 1000); ax.set_ylim(8, 25.8)
        ax.axhline(FULL, color="#9aa1ab", lw=0.5, ls=":")
        ax.set_xlabel("programs simulated")
        ax.set_title(("a  " if b else "b  ") + ("with directed seed block" if b else "random knobs only (no seed block)"),
                     loc="left", fontweight="bold")
        ax.legend(loc="lower right")
    axs[0].set_ylabel(f"core bins covered (of {FULL})")
    fig.savefig(f"{OUT}/fig_coverage.pdf"); fig.savefig(f"{OUT}/fig_coverage.png", dpi=200); plt.close(fig)
    return stats


def bins_first_hit(runs):
    first = {}
    for (s, b, r), d in runs.items():
        for i, hs in enumerate(d["hits"]):
            for h in hs:
                first.setdefault((s, b, h), {}).setdefault(r, i + 1)
    names = sorted({h for (_, _, h) in first})
    lines = ["bin," + ",".join(f"{NAME[s]}_s{b}" for s in ("random", "ucb", "ppo") for b in (1, 0))]
    for h in names:
        row = []
        for s in ("random", "ucb", "ppo"):
            for b in (1, 0):
                v = list(first.get((s, b, h), {}).values())
                n = len({r for (s2, b2, r) in runs if (s2, b2) == (s, b)})
                row.append("" if not n else (f"{int(np.median(v))}" if len(v) == n else f"{len(v)}/{n} runs"))
        lines.append(h + "," + ",".join(row))
    open(f"{OUT}/table_first_hit.csv", "w").write("\n".join(lines) + "\n")


def _recs(path):
    return [json.loads(l) for l in open(path)] if os.path.exists(path) else []


def mutation():
    meta = json.load(open(f"{EXP}/mutants.json" if os.path.exists(f"{EXP}/mutants.json") else f"{EXP}/mutants/mutants.json"))
    muts = sorted(meta)
    strat = ["random", "ucb", "ppo"]
    v1 = _recs(f"{EXP}/mutation_results_v1.jsonl")
    v3 = _recs(f"{EXP}/mutation_results.jsonl")
    seen, tmp = set(), []
    for r in v3:
        k = (r["mutant"], r["strategy"], r["run_seed"])
        if k not in seen:
            seen.add(k); tmp.append(r)
    v3 = tmp
    budget = 200
    lines = ["mutant,class,description," + ",".join(f"{NAME[s]}_base,{NAME[s]}_full,{NAME[s]}_median_full" for s in strat) + ",oracle_full"]
    M = np.full((len(muts), 3), np.nan); K = np.zeros((len(muts), 3), int); N = np.zeros((len(muts), 3), int)
    for i, m in enumerate(muts):
        row, orc = [], set()
        for j, s in enumerate(strat):
            a = [r for r in v1 if r["mutant"] == m and r["strategy"] == s]
            b = [r for r in v3 if r["mutant"] == m and r["strategy"] == s]
            db = [r["detected_at"] for r in b if r["detected_at"]]
            for r in b:
                if r["info"]:
                    orc |= {k for k, v in r["info"]["oracle"].items() if v}
            N[i, j], K[i, j] = len(b), len(db)
            if db:
                M[i, j] = np.median(db)
            row.append(f"{sum(1 for r in a if r['detected_at'])}/{len(a)},{len(db)}/{len(b)},{np.median(db) if db else '-'}")
        lines.append(f"{m},{meta[m]['class']},{meta[m]['desc']}," + ",".join(row) + "," + "+".join(sorted(orc)))
    open(f"{OUT}/table_mutation.csv", "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))

    fig, axs = plt.subplots(1, 2, figsize=(7.16, 2.7), gridspec_kw=dict(width_ratios=[1.15, 1], wspace=0.38))
    ax = axs[0]
    show = np.where(np.isnan(M), budget * 1.5, M)
    im = ax.imshow(np.log10(show), cmap="Greens_r", aspect="auto", vmin=0, vmax=np.log10(budget * 1.5))
    for i in range(len(muts)):
        for j in range(3):
            t = "-" if np.isnan(M[i, j]) else f"{M[i, j]:g}"
            if 0 < K[i, j] < N[i, j]:
                t += "*"
            ax.text(j, i, t, ha="center", va="center", fontsize=6,
                    color="white" if not np.isnan(M[i, j]) and M[i, j] < 8 else "black")
    ax.set_xticks(range(3), [NAME[s] for s in strat])
    ax.set_yticks(range(len(muts)), [("M00 control" if m.startswith("M00") else m[:3] + "  " + meta[m]["class"] + ("  (equiv.)" if m.startswith("M11") else "")) for m in muts], fontsize=6)
    ax.set_title("a  programs to first detection (median)", loc="left", fontweight="bold")
    ax.tick_params(length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax = axs[1]
    x = np.arange(1, budget + 1)
    for recs, ls, tag in ((v1, (0, (2, 1.5)), "baseline"), (v3, "-", "full")):
        for s in strat:
            real = [r for r in recs if r["strategy"] == s and r["mutant"] != "M00_none"]
            if not real:
                continue
            det = sorted(r["detected_at"] for r in real if r["detected_at"])
            y = [np.searchsorted(det, v, side="right") / len(real) for v in x]
            ax.step(x, y, where="post", color=COL[s], lw=1.3 if tag == "full" else 0.9, ls=ls,
                    label=f"{NAME[s]}" if tag == "full" else None)
    ax.set_xscale("log"); ax.set_xlim(1, budget); ax.set_ylim(0, 1.02)
    ax.set_xlabel("programs simulated"); ax.set_ylabel("mutant-runs detected (fraction)")
    ax.set_title("b  cumulative detection", loc="left", fontweight="bold")
    from matplotlib.lines import Line2D
    h, l = ax.get_legend_handles_labels()
    h += [Line2D([], [], color="k", lw=1.3), Line2D([], [], color="k", lw=0.9, ls=(0, (2, 1.5)))]
    l += ["probes + post-trap oracle", "base generator"]
    ax.legend(h, l, loc="upper left", fontsize=6)
    fig.savefig(f"{OUT}/fig_mutation.pdf"); fig.savefig(f"{OUT}/fig_mutation.png", dpi=200); plt.close(fig)


def speed():
    p = f"{EXP}/speed.json"
    if not os.path.exists(p):
        return
    d = json.load(open(p))
    keys = [("rebuild", "per-test rebuild\n(original flow)"), ("make", "per-test relaunch"), ("server", "persistent server\n(this work)")]
    v = [np.mean(d[k]) for k, _ in keys]
    fig, ax = plt.subplots(figsize=(3.5, 1.7))
    ax.barh(range(3), v, color=["#9aa1ab", "#9aa1ab", GREEN_], height=0.6)
    for i, x in enumerate(v):
        ax.text(x * 1.1, i, f"{x:.2f} s" + ("" if i == 2 else f"  ({x / v[2]:.0f}x)"), va="center", fontsize=7)
    ax.set_yticks(range(3), [n for _, n in keys], fontsize=7); ax.invert_yaxis()
    ax.set_xscale("log"); ax.set_xlim(0.1, max(v) * 8)
    ax.set_xlabel("wall-clock time per test program (s, log scale)")
    fig.savefig(f"{OUT}/fig_speed.pdf"); fig.savefig(f"{OUT}/fig_speed.png", dpi=200); plt.close(fig)


# ---------------------------------------------------------------- additional figures
def load_scen():
    out = {}
    for f in sorted(glob.glob(f"{EXP}/cov_*.csv")):
        m = re.match(r"cov_(\w+?)_s(\d)_r(\d+)\.csv", os.path.basename(f))
        rows = [l.rstrip("\n").split(",") for l in open(f)][1:1001]
        if len(rows) < 1000:
            continue
        out[(m.group(1), int(m.group(2)), int(m.group(3)))] = [(r[1], r[2]) for r in rows]
    return out


def ttf_strip(runs):
    cfg = [("random", 1), ("ucb", 1), ("ppo", 1), ("random", 0), ("ucb", 0), ("ppo", 0)]
    fig, ax = plt.subplots(figsize=(3.5, 2.3))
    rng = np.random.default_rng(0)
    for k, (s, b) in enumerate(cfg):
        t = [ttf(d) for (s2, b2, _), d in runs.items() if (s2, b2) == (s, b)]
        if not t:
            continue
        x = k + (0.6 if b == 0 else 0) + rng.uniform(-0.12, 0.12, len(t))
        ax.scatter(x, t, s=12, color=COL[s], alpha=0.8, lw=0, zorder=3)
        ax.plot([x.mean() - 0.25, x.mean() + 0.25], [np.median(t)] * 2, color="black", lw=1.4, zorder=4)
    ax.set_yscale("log"); ax.set_ylim(5, 1000)
    ax.set_xticks([k + (0.6 if b == 0 else 0) for k, (s, b) in enumerate(cfg)], [NAME[s] for s, b in cfg])
    ax.text(1, 900, "with seed block", ha="center", va="top", fontsize=7, color="#6b7280")
    ax.text(4.6, 900, "without seed block", ha="center", va="top", fontsize=7, color="#6b7280")
    ax.axvline(2.8, color="#d6d9de", lw=0.6)
    ax.set_ylabel("programs to close 25 bins")
    fig.savefig(f"{OUT}/fig_ttf.pdf"); fig.savefig(f"{OUT}/fig_ttf.png", dpi=200); plt.close(fig)


SCEN = ['random_alu', 'memory_stress', 'pmp_violation', 'privilege_switch', 'interrupt_storm',
        'csr_access', 'bus_protocol', 'security_alerts', 'mixed']
SCOL = ["#c9ced6", "#9aa1ab", "#c8102e", "#2f5d8a", "#b7791f", "#6a3d9a", "#5a6472", "#e7849a", "#4e9a06"]


def policy_mix(sc):
    fig, axs = plt.subplots(1, 3, figsize=(7.16, 2.2), sharey=True, gridspec_kw=dict(wspace=0.08))
    W = 50
    for ax, (s, b, ttl) in zip(axs, [("random", 0, "a  Random"), ("ucb", 0, "b  UCB1"), ("ppo", 0, "c  PPO")]):
        rs = [v for (s2, b2, _), v in sc.items() if (s2, b2) == (s, b)]
        if not rs:
            ax.set_axis_off(); continue
        nwin = 1000 // W
        frac = np.zeros((len(SCEN), nwin))
        for v in rs:
            for i, (scn, _) in enumerate(v):
                frac[SCEN.index(scn), i // W] += 1
        frac /= frac.sum(0, keepdims=True)
        x = (np.arange(nwin) + 0.5) * W
        ax.stackplot(x, frac, colors=SCOL, lw=0)
        ax.set_xlim(0, 1000); ax.set_ylim(0, 1)
        ax.set_title(ttl + f"  (n={len(rs)})", loc="left", fontweight="bold")
        ax.set_xlabel("program index")
    axs[0].set_ylabel("share of programs")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in SCOL]
    fig.legend(handles, [n.replace("_", " ") for n in SCEN], loc="lower center", ncol=9, fontsize=6,
               bbox_to_anchor=(0.5, -0.12), handlelength=1, columnspacing=0.8)
    fig.savefig(f"{OUT}/fig_policy.pdf"); fig.savefig(f"{OUT}/fig_policy.png", dpi=200); plt.close(fig)


def d4_scatter(runs):
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    mk = {1: "o", 0: "s"}
    for (s, b, r), d in runs.items():
        if (s, b) == ("ucb", 0):
            continue  # run on RTL with D4 already fixed
        n = 1000
        pm = ttf(d, "union_pmp", 7)
        idx = np.nonzero(d["pmp_mismatch"][:n] > 0)[0]
        y = idx[0] + 1 if len(idx) else 1400
        ax.scatter(pm, y, s=16, marker=mk[b], facecolor=COL[s] if len(idx) else "none", edgecolor=COL[s], lw=0.8)
    ax.plot([5, 1000], [5, 1000], color="#9aa1ab", lw=0.5, ls=":")
    ax.axhline(1000, color="#d6d9de", lw=0.6)
    ax.set_xscale("log"); ax.set_yscale("log"); ax.set_xlim(5, 1000); ax.set_ylim(3, 2000)
    ax.set_yticks([10, 100, 1000, 1400], ["10", "100", "1000", "missed"])
    ax.set_xlabel("programs until all 7 PMP bins hit"); ax.set_ylabel("programs until D4 detected")
    from matplotlib.lines import Line2D
    h = [Line2D([], [], marker="o", ls="", color=COL[s], label=NAME[s]) for s in ("random", "ucb", "ppo")]
    h += [Line2D([], [], marker="o", ls="", mfc="none", color="k", label="seed block"),
          Line2D([], [], marker="s", ls="", mfc="none", color="k", label="no seed block")]
    ax.legend(handles=h, loc="lower right", fontsize=6, ncol=2)
    fig.savefig(f"{OUT}/fig_d4.pdf"); fig.savefig(f"{OUT}/fig_d4.png", dpi=200); plt.close(fig)


def first_hit_heat(runs):
    cfg = [("random", 1), ("ucb", 1), ("ppo", 1), ("random", 0), ("ucb", 0), ("ppo", 0)]
    order = ["op_IMM", "op_REG", "op_LOAD", "op_STORE", "op_BRANCH", "op_JAL", "op_JALR", "op_LUI", "op_AUIPC",
             "op_FENCE", "op_SYSTEM", "priv_M", "priv_U", "alert_01", "alert_03", "alert_04", "alert_05", "alert_06",
             "u_read_denied", "u_write_denied", "u_exec_denied", "m_read_in_region", "m_write_in_region",
             "pmp_cfg_written", "pmp_locked"]
    M = np.full((len(order), len(cfg)), np.nan)
    for j, (s, b) in enumerate(cfg):
        rs = [d for (s2, b2, _), d in runs.items() if (s2, b2) == (s, b)]
        if not rs:
            continue
        for i, h in enumerate(order):
            v = []
            for d in rs:
                k = next((n + 1 for n, hs in enumerate(d["hits"]) if h in hs), 1000)
                v.append(k)
            M[i, j] = np.median(v)
    fig, ax = plt.subplots(figsize=(3.5, 4.6))
    im = ax.imshow(np.log10(M), cmap="Greys", vmin=0, vmax=3, aspect="auto")
    for i in range(len(order)):
        for j in range(len(cfg)):
            if not np.isnan(M[i, j]):
                ax.text(j, i, f"{M[i, j]:g}", ha="center", va="center", fontsize=5.5,
                        color="white" if M[i, j] > 30 else "black")
    ax.set_xticks(range(len(cfg)), [f"{NAME[s]}\n{'seed' if b else 'none'}" for s, b in cfg], fontsize=6)
    ax.set_yticks(range(len(order)), [o.replace("_", " ") for o in order], fontsize=6)
    ax.tick_params(length=0)
    for sp in ax.spines.values():
        sp.set_visible(False)
    for y in (10.5, 12.5, 17.5):
        ax.axhline(y, color="white", lw=1.5)
    cb = fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02, ticks=[0, 1, 2, 3])
    cb.ax.set_yticklabels(["1", "10", "100", "1000"], fontsize=6); cb.set_label("median first-hit program", fontsize=6)
    fig.savefig(f"{OUT}/fig_firsthit.pdf"); fig.savefig(f"{OUT}/fig_firsthit.png", dpi=200); plt.close(fig)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    runs = load_cov()
    print(len(runs), "finished coverage runs")
    coverage(runs)
    bins_first_hit(runs)
    mutation(); speed()
    ttf_strip(runs); policy_mix(load_scen()); d4_scatter(runs); first_hit_heat(runs)
