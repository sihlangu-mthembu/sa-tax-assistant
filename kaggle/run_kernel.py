"""Push a Kaggle kernel from a folder, wait for it, download its output and print the log.
Usage: python kaggle/run_kernel.py <folder> [timeout_minutes]"""
import json, subprocess, sys, time
from pathlib import Path

folder = Path(sys.argv[1]); timeout = int(sys.argv[2]) if len(sys.argv) > 2 else 60
meta = json.loads((folder / "kernel-metadata.json").read_text())
kid = meta["id"]
print(subprocess.run(["kaggle", "kernels", "push", "-p", str(folder)], capture_output=True, text=True).stdout)
t0 = time.time()
status = ""
while time.time() - t0 < timeout * 60:
    time.sleep(30)
    out = subprocess.run(["kaggle", "kernels", "status", kid], capture_output=True, text=True).stdout
    status = out.strip().split()[-1].strip('"').lower() if out.strip() else ""
    print(f"{int(time.time() - t0)}s {out.strip()}", flush=True)
    if any(s in out.lower() for s in ("complete", "error", "cancel")):
        break
outdir = Path("kernel_output") / kid.split("/")[1]
outdir.mkdir(parents=True, exist_ok=True)
subprocess.run(["kaggle", "kernels", "output", kid, "-p", str(outdir)], capture_output=True, text=True)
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
