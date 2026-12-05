"""Push a Kaggle kernel from a folder, wait for it, download its output and print the log.
Usage: python kaggle/run_kernel.py <folder> [timeout_minutes]"""
import json, os, subprocess, sys, time
from pathlib import Path

folder = Path(sys.argv[1]); timeout = int(sys.argv[2]) if len(sys.argv) > 2 else 60
meta = json.loads((folder / "kernel-metadata.json").read_text())
suffix = os.environ.get("KERNEL_SUFFIX", "").strip()
if suffix:                       # run the same kernel code under its own slug (parallel runs)
    meta["id"] += "-" + suffix
    meta["title"] += "-" + suffix
    (folder / "kernel-metadata.json").write_text(json.dumps(meta))
kid = meta["id"]
# Kaggle uploads only the code file, so per-run settings are written into it (CONFIG = {...} line).
import os
cfg = os.environ.get("KERNEL_CONFIG", "").strip()
if cfg:
    code = folder / meta["code_file"]
    code.write_text(code.read_text().replace("CONFIG = {}", "CONFIG = " + repr(json.loads(cfg)), 1))
def sh(args, timeout=120):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return "TIMEOUT " + " ".join(args)


acc = os.environ.get("KAGGLE_ACCELERATOR", "NvidiaTeslaT4")
if os.environ.get("KERNEL_ATTACH", "").lower() in ("1", "true", "yes"):
    print("attach mode: not pushing; waiting for the kernel already running as", kid, flush=True)
else:
    print(sh(["kaggle", "kernels", "push", "-p", str(folder), "--accelerator", acc], 300), flush=True)
t0 = time.time()
status = ""
while time.time() - t0 < timeout * 60:
    time.sleep(30)
    out = sh(["kaggle", "kernels", "status", kid])
    status = out.strip().split()[-1].strip('"').lower() if out.strip() else ""
    print(f"{int(time.time() - t0)}s {out.strip()}", flush=True)
    if any(s in out.lower() for s in ("complete", "error", "cancel")):
        break
outdir = Path("kernel_output") / kid.split("/")[1]
outdir.mkdir(parents=True, exist_ok=True)
print(sh(["kaggle", "kernels", "output", kid, "-p", str(outdir)], 900), flush=True)
for f in sorted(outdir.rglob("*")):
    print("OUTPUT FILE", f, f.stat().st_size if f.is_file() else "")
for log in outdir.glob("*.log"):
    try:
        for entry in json.loads(log.read_text()):
            print(entry.get("data", ""), end="")
    except Exception:
        print(log.read_text()[-20000:])
if "error" in status:
    sys.exit(1)
