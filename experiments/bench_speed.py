"""Wall-clock cost of one test program under three flows, same knobs and seeds.

  rebuild : the original agent flow -- delete the build, run make (Verilator compile + sim)
  make    : make with an existing build (simulator relaunched per program)
  server  : the persistent server of this study
Writes $EXP_OUT/speed.json.
"""
import json, os, shutil, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments.simclient import SimServer, ROOT, RTL

OUT = Path(os.environ.get("EXP_OUT", "/home/claude/work/exp"))
K = {"test_scenario": "security_alerts", "pmp_config_mode": "m_only_secure", "test_length": 300,
     "interrupt_rate": 0.05, "illegal_insn_rate": 0.05}
N = int(sys.argv[1]) if len(sys.argv) > 1 else 5


def make_once(build, clean):
    if clean and Path(build).exists():
        shutil.rmtree(build)
    kf = "/tmp/bench_knobs.json"
    json.dump(K, open(kf, "w"))
    srcs = " ".join(str(ROOT / f) for f in RTL)
    env = dict(os.environ, SECVERIRL_KNOBS=kf, PYTHONPATH=str(ROOT), COCOTB_RESULTS_FILE="/tmp/bench.xml")
    t = time.time()
    subprocess.run(["make", "-s", "-f", "verification/Makefile", "SIM=verilator", f"SIM_BUILD={build}",
                    f"VERILOG_SOURCES={srcs}", "MODULE=verification.cocotb_env.tb_top", "TESTCASE=test_rl_driven",
                    "EXTRA_ARGS=-Wno-fatal --timing -O3"], cwd=ROOT, env=env, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return time.time() - t


res = {"rebuild": [make_once("/tmp/bench_rb", True) for _ in range(max(2, N // 2))]}
make_once("/tmp/bench_mk", False)  # warm build
res["make"] = [make_once("/tmp/bench_mk", False) for _ in range(N)]
s = SimServer(6700, "/tmp/bench_srv")
s.run(K, 0)
res["server"] = []
for i in range(N * 10):
    t = time.time(); s.run(K, i); res["server"].append(time.time() - t)
s.close()
json.dump(res, open(OUT / "speed.json", "w"), indent=1)
for k, v in res.items():
    print(k, len(v), round(sum(v) / len(v), 3))
