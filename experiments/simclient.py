"""Client for the persistent simulation server (verification/cocotb_env/sim_server.py)."""
import os
import subprocess
import time
from multiprocessing.connection import Client
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RTL = ["rtl/pkg/secverirl_pkg.sv", "rtl/core/rv32i_alu.sv", "rtl/core/rv32i_regfile.sv",
       "rtl/core/rv32i_decoder.sv", "rtl/core/rv32i_lsu.sv", "rtl/core/rv32i_control.sv",
       "rtl/core/rv32i_core.sv", "rtl/security/pmp_unit.sv", "rtl/security/security_monitor.sv",
       "rtl/peripherals/axi_lite_sram.sv", "rtl/peripherals/axi_lite_uart.sv",
       "rtl/peripherals/axi_lite_gpio.sv", "rtl/bus/axi_lite_interconnect.sv",
       "rtl/top/secverirl_soc_top.sv"]


class SimServer:
    """Starts one Verilator simulation that serves many programs."""

    def __init__(self, port, build_dir, rtl_dir=None, log=None):
        rtl_dir = Path(rtl_dir or ROOT)
        srcs = " ".join(str(rtl_dir / f) for f in RTL)
        env = dict(os.environ, SIM_PORT=str(port), PYTHONPATH=str(ROOT),
                   COCOTB_RESULTS_FILE=f"/tmp/results_{port}.xml")
        cmd = ["make", "-s", "-f", str(ROOT / "verification/Makefile"), "SIM=verilator",
               f"SIM_BUILD={build_dir}", f"VERILOG_SOURCES={srcs}",
               "MODULE=verification.cocotb_env.sim_server", "TESTCASE=serve",
               "EXTRA_ARGS=-Wno-fatal --timing -O3"]
        self.log = open(log or f"/tmp/sim_{port}.log", "w")
        self.proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env, stdout=self.log, stderr=subprocess.STDOUT)
        t0 = time.time()
        while True:
            try:
                self.conn = Client(("127.0.0.1", port), authkey=b"secverirl")
                break
            except (ConnectionRefusedError, FileNotFoundError):
                if self.proc.poll() is not None:
                    raise RuntimeError(f"simulator exited; see {self.log.name}")
                if time.time() - t0 > 1800:
                    raise TimeoutError("simulator did not start")
                time.sleep(1)

    def run(self, knobs, seed):
        self.conn.send({"knobs": knobs, "seed": int(seed)})
        return self.conn.recv()

    def close(self):
        try:
            self.conn.send("stop")
        except Exception:
            pass
        try:
            self.proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.log.close()
