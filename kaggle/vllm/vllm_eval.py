"""Kaggle kernel: serve the fine-tuned SA Tax model with vLLM (one OpenAI-compatible server per T4 GPU), put a LiteLLM
Router in front of the two servers, and run the frozen 338-question test through the same tool-using agent loop.

Writes qwen35-4b-sa-tax-ft-vllm__tools.jsonl (answers, scored later by the same code as the transformers run) and
serving__vllm.json (wall time, tokens per second, per-call latency, which serving path worked).
"""
CONFIG = {}
import glob, json, os, statistics, subprocess, sys, threading, time, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = CONFIG.get("model", "Qwen/Qwen3.5-4B")
ADAPTER = CONFIG.get("adapter", "EmperiusG/sa-tax-assistant-lora")
USE_ADAPTER = bool(CONFIG.get("use_adapter", True)) and bool(ADAPTER)
TAG = CONFIG.get("tag", "qwen35-4b-sa-tax-ft-vllm" if USE_ADAPTER else "qwen35-4b-base-vllm")
LIMIT = CONFIG.get("limit")
PAR = CONFIG.get("parallel", 16)
MAX_LEN = int(CONFIG.get("max_model_len", 16384))
MAX_SEQS = int(CONFIG.get("max_num_seqs", 8))
OUT = Path("/kaggle/working")
LOG = []


def note(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.append(s)


def pip(*pkgs):
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", *pkgs], capture_output=True, text=True)
    note("pip", *pkgs, "->", r.returncode, r.stderr[-600:])


def find_bundle() -> Path:
    for d in glob.glob("/kaggle/input/**/harness", recursive=True):
        return Path(d).parent
    for z in glob.glob("/kaggle/input/**/*.zip", recursive=True):
        dest = OUT / "bundle"
        zipfile.ZipFile(z).extractall(dest)
        for d in glob.glob(str(dest / "**/harness"), recursive=True):
            return Path(d).parent
    raise SystemExit("bundle not found")


t_install = time.time()
pip("vllm", "litellm", "rank_bm25", "peft")
import torch  # noqa: E402
note("torch", torch.__version__, "gpus", torch.cuda.device_count(), [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())])
import vllm  # noqa: E402
note("vllm", vllm.__version__, "install s", round(time.time() - t_install))

B = find_bundle()
sys.path.insert(0, str(B))
from harness import agent  # noqa: E402
from harness.retrieval import Search  # noqa: E402

COMMON = ["--dtype", "half", "--max-model-len", str(MAX_LEN), "--gpu-memory-utilization", "0.90", "--language-model-only",
          "--max-num-seqs", str(MAX_SEQS), "--disable-log-requests"]


def start(gpu, port, args):
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu)}
    log = open(OUT / f"vllm_gpu{gpu}.log", "w")
    return subprocess.Popen([sys.executable, "-m", "vllm.entrypoints.openai.api_server", "--port", str(port), *args, *COMMON],
                            env=env, stdout=log, stderr=subprocess.STDOUT)


def wait(port, proc, limit=1500):
    t = time.time()
    while time.time() - t < limit:
        if proc.poll() is not None:
            return False
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5)
            return True
        except Exception:
            time.sleep(10)
    return False


def tail(gpu, n=40):
    try:
        return "\n".join((OUT / f"vllm_gpu{gpu}.log").read_text().splitlines()[-n:])
    except Exception:
        return ""


gpus = list(range(max(1, torch.cuda.device_count())))[:2]
ports = [8000 + g for g in gpus]
path, served = None, None
if not USE_ADAPTER:
    base_args = ["--model", BASE, "--served-model-name", "base"]
    procs = [start(g, p, base_args) for g, p in zip(gpus, ports)]
    if all(wait(p, pr) for p, pr in zip(ports, procs)):
        path, served = "vllm base model (no LoRA adapter)", "base"
    else:
        note("base model serving failed:\n" + tail(gpus[0]))
        json.dump({"ok": False, "log": LOG}, open(OUT / "serving__vllm.json", "w"), indent=1)
        raise SystemExit(1)
else:
    # 1) vLLM's own LoRA support: base weights + adapter applied per request
    lora_args = ["--model", BASE, "--enable-lora", "--max-lora-rank", "16", "--lora-modules", f"sa-tax={ADAPTER}",
                 "--served-model-name", "base"]
    procs = [start(g, p, lora_args) for g, p in zip(gpus, ports)]
    if all(wait(p, pr) for p, pr in zip(ports, procs)):
        path, served = "vllm LoRA (adapter applied at serving time)", "sa-tax"
    else:
        note("LoRA serving failed:\n" + tail(gpus[0]))
        for pr in procs:
            pr.kill()
        time.sleep(15)
        # 2) merge the adapter into the base weights with PEFT, then serve the merged model
        from peft import PeftModel  # noqa: E402
        from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402
        m = AutoModelForCausalLM.from_pretrained(BASE, dtype=torch.float16, device_map={"": "cpu"})
        m = PeftModel.from_pretrained(m, ADAPTER).merge_and_unload()
        m.save_pretrained(OUT / "merged", safe_serialization=True)
        AutoTokenizer.from_pretrained(BASE).save_pretrained(OUT / "merged")
        del m
        procs = [start(g, p, ["--model", str(OUT / "merged"), "--served-model-name", "sa-tax"]) for g, p in zip(gpus, ports)]
        if all(wait(p, pr) for p, pr in zip(ports, procs)):
            path, served = "merged weights (adapter merged with PEFT, served by vLLM)", "sa-tax"
        else:
            note("merged serving failed:\n" + tail(gpus[0]))
            json.dump({"ok": False, "log": LOG}, open(OUT / "serving__vllm.json", "w"), indent=1)
            raise SystemExit(1)
note("serving path:", path)

# LiteLLM Router: one logical model, one deployment per GPU server, least-busy routing, retries
import litellm  # noqa: E402
from litellm import Router  # noqa: E402

litellm.telemetry = False
router = Router(model_list=[{"model_name": "sa-tax", "litellm_params": {"model": f"hosted_vllm/{served}",
                                                                       "api_base": f"http://127.0.0.1:{p}/v1"}}
                            for p in ports], routing_strategy="least-busy", num_retries=2)
CALLS, LOCK = [], threading.Lock()


def one(msgs):
    t = time.time()
    r = router.completion(model="sa-tax", messages=msgs, temperature=0, max_tokens=700, stop=["</tool>", "</answer>"],
                          extra_body={"include_stop_str_in_output": True,
                                      "chat_template_kwargs": {"enable_thinking": False}})
    u = r.usage
    with LOCK:
        CALLS.append({"s": time.time() - t, "in": u.prompt_tokens, "out": u.completion_tokens,
                      "api_base": (r._hidden_params or {}).get("api_base")})
    return (r.choices[0].message.content or "").strip()


def generate_batch(convs):
    with ThreadPoolExecutor(PAR) as ex:
        return list(ex.map(one, convs))


tests = [json.loads(l) for l in (B / "eval" / "testset_v1.jsonl").read_text().splitlines() if l.strip()]
if LIMIT:
    tests = tests[:LIMIT]
search = Search()
one([{"role": "user", "content": "Hello"}])  # warm-up
CALLS.clear()
t0 = time.time()
res = agent.run_batch([x["question"] for x in tests], generate_batch, search, with_tools=True)
wall = time.time() - t0
with (OUT / f"{TAG}__tools.jsonl").open("w") as f:
    for x, r in zip(tests, res):
        f.write(json.dumps({"id": x["id"], "answer": r["answer"], "tool_calls": r["tool_calls"]}) + "\n")
lat = sorted(c["s"] for c in CALLS)
out_tok = sum(c["in"] for c in CALLS), sum(c["out"] for c in CALLS)
by_server = {}
for c in CALLS:
    by_server[c["api_base"]] = by_server.get(c["api_base"], 0) + 1
empty_answers = sum(1 for r in res if not (r.get("answer") or "").strip())
summary = {"ok": True, "serving_path": path, "tag": TAG, "use_adapter": USE_ADAPTER, "vllm": vllm.__version__,
           "gpus": [torch.cuda.get_device_name(i) for i in gpus],
           "questions": len(tests), "empty_answers": empty_answers, "wall_seconds": round(wall), "model_calls": len(CALLS),
           "input_tokens": out_tok[0], "output_tokens": out_tok[1],
           "output_tokens_per_second": round(out_tok[1] / wall, 1),
           "call_latency_s": {"p50": round(statistics.median(lat), 2), "p95": round(lat[int(0.95 * (len(lat) - 1))], 2)},
           "calls_per_server": by_server, "router": "LiteLLM Router, least-busy, 2 retries", "parallel_requests": PAR,
           "log": LOG[-20:]}
json.dump(summary, open(OUT / "serving__vllm.json", "w"), indent=1)
note(json.dumps({k: v for k, v in summary.items() if k != "log"}))
for pr in procs:
    pr.terminate()
