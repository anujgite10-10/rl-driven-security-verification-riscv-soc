"""Coverage-closure and mutation campaigns over the persistent simulation server.

usage:
  python experiments/campaign.py coverage --port P --configs random:1:0,ppo:0:3 ...
      config = strategy:seed_block(0/1):run_seed
  python experiments/campaign.py mutation --port P --mutants M1,M2 --strategies random,ucb,ppo
"""
import argparse
import csv
import json
import math
import os
import random
import sys
import time
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from experiments.simclient import SimServer  # noqa: E402
from ai_engine.agent.secverirl_agent import VerificationEnv  # noqa: E402

OUT = Path(os.environ.get("EXP_OUT", "/home/claude/work/exp"))
OPS = ["LUI", "AUIPC", "JAL", "JALR", "BRANCH", "LOAD", "STORE", "IMM", "REG", "FENCE", "SYSTEM"]
OPCODE_KEYS = ["55", "23", "111", "103", "99", "3", "35", "19", "51", "15", "115"]
PMP7 = ["u_read_denied", "u_write_denied", "u_exec_denied", "m_read_in_region",
        "m_write_in_region", "pmp_cfg_written", "pmp_locked"]
ORIG_PMP = ["u_read_m_region", "u_write_m_region", "u_exec_m_region", "m_read_all",
            "m_write_all", "pmp_cfg_written", "pmp_locked"]
CORE_BINS = [f"op_{o}" for o in OPS] + ["priv_M", "priv_U"] + \
    [f"alert_{c:02x}" for c in (1, 3, 4, 5, 6)] + PMP7          # 25 coverage targets
EXTRA = ["match_na4", "match_napot", "match_tor"]
SCEN = VerificationEnv.SCENARIOS
PRESETS = VerificationEnv.PMP_MODES
_dec = VerificationEnv.__new__(VerificationEnv)


def decode(action):
    return VerificationEnv._decode_action(_dec, np.asarray(action, dtype=np.float32))


def prog_seed(*parts):
    return zlib.crc32("|".join(map(str, parts)).encode())


class Logger:
    """Tracks union coverage over a run and writes one CSV row per program."""

    def __init__(self, path):
        self.f = open(path, "w", newline="")
        self.w = csv.writer(self.f)
        self.w.writerow(["idx", "scenario", "preset", "test_length", "new_core", "union_core",
                         "union_opcode", "union_alert", "union_pmp", "union_priv", "union_extra",
                         "alert02", "pmp_mismatch", "priv_illegal", "csr_unchecked",
                         "write_despite_deny", "hits"])
        self.union = set()
        self.n = 0

    def log(self, knobs, r):
        hits = {k for k, v in r["bins"].items() if v}
        new = len((hits - self.union) & set(CORE_BINS))
        self.union |= hits
        u = self.union
        o = r["oracle"]
        self.w.writerow([self.n, knobs["test_scenario"], knobs["pmp_config_mode"], knobs["test_length"],
                         new, len(u & set(CORE_BINS)),
                         sum(f"op_{x}" in u for x in OPS),
                         sum(f"alert_{c:02x}" in u for c in (1, 3, 4, 5, 6)),
                         sum(b in u for b in PMP7), sum(b in u for b in ("priv_M", "priv_U")),
                         sum(b in u for b in EXTRA), r["alerts"].get(2, 0) if isinstance(r["alerts"], dict) else 0,
                         o["pmp_mismatch"], o["priv_illegal"], o["csr_unchecked"], o["write_despite_deny"],
                         ";".join(sorted(hits))])
        self.n += 1
        return new

    def close(self):
        self.f.close()


def detected(r):
    o = r["oracle"]
    a2 = r["alerts"].get(2, 0) if isinstance(r["alerts"], dict) else 0
    return (o["pmp_mismatch"] + o["priv_illegal"] + o["csr_unchecked"] + o["write_despite_deny"] + o.get("lock_bypass", 0) + o.get("trap_not_m", 0) + a2) > 0


# ----------------------------------------------------------------------------- strategies
class RandomStrategy:
    def __init__(self, rng):
        self.rng = rng

    def act(self):
        return decode(self.rng.uniform(-1, 1, 7))

    def feedback(self, knobs, new):
        pass


class UCBStrategy:
    """UCB1 over the 36 scenario x preset arms; other knobs uniform."""

    def __init__(self, rng):
        self.rng = rng
        self.arms = [(s, p) for s in SCEN for p in PRESETS]
        self.n = np.zeros(len(self.arms))
        self.v = np.zeros(len(self.arms))
        self.t = 0
        self.last = None

    def act(self):
        self.t += 1
        if (self.n == 0).any():
            i = int(self.rng.choice(np.flatnonzero(self.n == 0)))
        else:
            ucb = self.v / self.n + math.sqrt(2) * np.sqrt(np.log(self.t) / self.n)
            i = int(self.rng.choice(np.flatnonzero(ucb == ucb.max())))
        self.last = i
        k = decode(self.rng.uniform(-1, 1, 7))
        k["test_scenario"], k["pmp_config_mode"] = self.arms[i]
        return k

    def feedback(self, knobs, new):
        self.n[self.last] += 1
        self.v[self.last] += min(new / 5.0, 1.0)


class ServerEnv(VerificationEnv):
    """The repository's environment, with simulations served by the persistent server."""

    def __init__(self, server, logger, seed_block, run_tag, max_steps=50):
        super().__init__(project_root="/tmp/secverirl_env")
        self.server, self.logger, self.seed_block, self.run_tag = server, logger, seed_block, run_tag
        self.max_steps = max_steps
        self.budget_left = None
        self.last_result = None

    def _run_simulation(self, knobs):
        knobs = dict(knobs, seed_block=self.seed_block)
        r = self.server.run(knobs, prog_seed(self.run_tag, self.logger.n))
        self.logger.log(knobs, r)
        self.last_result = r
        b = r["bins"]
        details = {
            "insn_types": {k: bool(b[f"op_{o}"]) for k, o in zip(OPCODE_KEYS, OPS)},
            "priv_modes": {"0": bool(b["priv_U"]), "1": False, "3": bool(b["priv_M"])},
            "security_alerts": {str(c): bool(b[f"alert_{c:02x}"]) for c in range(1, 7)},
            "pmp_scenarios": {o: bool(b[n]) for o, n in zip(ORIG_PMP, PMP7)},
        }
        return {"functional_coverage": sum(b[f"op_{o}"] for o in OPS) / 11,
                "security_coverage": sum(b[f"alert_{c:02x}"] for c in range(1, 7)) / 6,
                "pmp_coverage": sum(b[n] for n in PMP7) / 7, "details": details}


def run_coverage(server, strategy, seed_block, run_seed, budget):
    tag = f"{strategy}_s{int(seed_block)}_r{run_seed}"
    OUT.mkdir(parents=True, exist_ok=True)
    lg = Logger(OUT / f"cov_{tag}.csv")
    t0 = time.time()
    if strategy == "ppo":
        import torch
        from stable_baselines3 import PPO
        torch.set_num_threads(1)
        env = ServerEnv(server, lg, seed_block, tag)
        model = PPO("MlpPolicy", env, verbose=0, learning_rate=3e-4, n_steps=32, batch_size=16,
                    n_epochs=4, gamma=0.99, gae_lambda=0.95, clip_range=0.2, seed=run_seed)
        model.learn(total_timesteps=budget)
        model.save(str(OUT / f"ppo_model_{tag}"))
    else:
        rng = np.random.default_rng(run_seed)
        st = RandomStrategy(rng) if strategy == "random" else UCBStrategy(rng)
        for _ in range(budget):
            k = dict(st.act(), seed_block=seed_block)
            r = server.run(k, prog_seed(tag, lg.n))
            st.feedback(k, lg.log(k, r))
    lg.close()
    print(f"{tag}: union_core={len(lg.union & set(CORE_BINS))}/25 programs={lg.n} "
          f"{time.time()-t0:.0f}s", flush=True)


def run_mutation(server, mutant, strategy, run_seed, budget, ppo_model):
    tag = f"mut_{mutant}_{strategy}_r{run_seed}"
    rng = np.random.default_rng(run_seed)
    if strategy == "ppo":
        from stable_baselines3 import PPO
        import torch
        torch.set_num_threads(1)
        model = PPO.load(ppo_model)
        obs_env = VerificationEnv.__new__(VerificationEnv)
        obs_env.cov_dim = 30
    st = RandomStrategy(rng) if strategy == "random" else UCBStrategy(rng) if strategy == "ucb" else None
    cov = np.zeros(30, dtype=np.float32)
    first = None
    info = None
    for i in range(budget):
        if strategy == "ppo":
            if i % 50 == 0:
                cov[:] = 0
            a, _ = model.predict(cov, deterministic=False)
            k = decode(a)
        else:
            k = st.act()
        k = dict(k, seed_block=True)
        r = server.run(k, prog_seed(tag, i))
        if strategy == "ppo":
            b = r["bins"]
            vec = [b[f"op_{o}"] for o in OPS] + [b["priv_U"], 0, b["priv_M"]] + \
                  [b[f"alert_{c:02x}"] for c in range(1, 7)] + [b[n] for n in PMP7]
            cov[:27] = np.maximum(cov[:27], np.array(vec, dtype=np.float32))
        elif st is not None:
            st.feedback(k, sum(v for v in r["bins"].values()))
        if detected(r):
            first, info = i + 1, {"scenario": k["test_scenario"], "preset": k["pmp_config_mode"],
                                  "oracle": r["oracle"], "alert02": r["alerts"].get(2, 0),
                                  "first_mismatch": r["first_mismatch"]}
            break
    rec = {"mutant": mutant, "strategy": strategy, "run_seed": run_seed, "budget": budget,
           "detected_at": first, "info": info}
    with open(OUT / "mutation_results.jsonl", "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(tag, "->", first, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["coverage", "mutation"])
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--configs", default="")
    ap.add_argument("--budget", type=int, default=1000)
    ap.add_argument("--mutants", default="")
    ap.add_argument("--strategies", default="random,ucb,ppo")
    ap.add_argument("--seeds", default="0,1,2")
    ap.add_argument("--ppo-model", default="")
    a = ap.parse_args()
    if a.mode == "coverage":
        srv = SimServer(a.port, f"/tmp/sb_fixed_{a.port}")
        try:
            for c in a.configs.split(","):
                s, sb, rs = c.split(":")
                run_coverage(srv, s, bool(int(sb)), int(rs), a.budget)
        finally:
            srv.close()
    else:
        for m in a.mutants.split(","):
            srv = SimServer(a.port, f"/tmp/sb_mut_{m}", rtl_dir=OUT / "mutants" / m)
            try:
                for s in a.strategies.split(","):
                    for rs in map(int, a.seeds.split(",")):
                        run_mutation(srv, m, s, rs, a.budget, a.ppo_model)
            finally:
                srv.close()


if __name__ == "__main__":
    main()
