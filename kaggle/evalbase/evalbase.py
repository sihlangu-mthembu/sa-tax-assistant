"""Kaggle kernel: run a Hugging Face chat model on the frozen test set, alone and with the tools.
Writes /kaggle/working/<tag>.jsonl (one generation per question) for scoring on GitHub Actions."""
CONFIG = {}
import glob, json, os, subprocess, sys, time, zipfile
from pathlib import Path

MODEL = CONFIG.get("model", "Qwen/Qwen3-4B-Instruct-2507")
MODES = CONFIG.get("modes", ["plain", "tools"])
LIMIT = CONFIG.get("limit")
ADAPTER = CONFIG.get("adapter")          # path to a LoRA adapter (fine-tuned run)
TAG = CONFIG.get("tag", MODEL.split("/")[-1])
OUT = Path("/kaggle/working")


def find_bundle() -> Path:
    for root in glob.glob("/kaggle/input/**/harness", recursive=True):
        return Path(root).parent
    dest = Path("/kaggle/working/bundle")
    for z in glob.glob("/kaggle/input/**/*.zip", recursive=True):
        with zipfile.ZipFile(z) as f:
            f.extractall(dest / Path(z).stem)
    for root in glob.glob(str(dest) + "/**/harness", recursive=True):
        return Path(root).parent
    # zipped one directory per archive: rebuild layout
    for d in dest.iterdir():
        print("bundle part", d)
    raise SystemExit("bundle not found: " + str(glob.glob("/kaggle/input/**", recursive=True)[:50]))


def pip(*pkgs):
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", *pkgs], check=False)


pip("rank_bm25", "transformers>=4.56", "accelerate", "peft")
# Kaggle ships torchao 0.10, which recent PEFT refuses to load next to LoRA; we don't use it.
subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "-q", "torchao"], check=False)
B = find_bundle()
sys.path.insert(0, str(B))
print("bundle", B, os.listdir(B))
from harness import agent  # noqa: E402
from harness.retrieval import Search  # noqa: E402
import torch  # noqa: E402
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402

tests = [json.loads(l) for l in (B / "eval" / "testset_v1.jsonl").read_text().splitlines() if l.strip()]
if LIMIT:
    tests = tests[:LIMIT]
search = Search()
tok = AutoTokenizer.from_pretrained(MODEL)
tok.padding_side = "left"
if tok.pad_token is None:
    tok.pad_token = tok.eos_token
model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float16, device_map="auto" if CONFIG.get("device_map_auto") else {"": 0})
if ADAPTER:
    from peft import PeftModel
    model = PeftModel.from_pretrained(model, ADAPTER).merge_and_unload()  # merged: same speed as the base model
model.eval()
print("loaded", MODEL, "adapter", ADAPTER, torch.cuda.memory_allocated() / 1e9, "GB")


def render(msgs):
    try:
        return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, enable_thinking=False)
    except Exception:
        # templates without a system role: fold it into the first user turn
        m2 = [dict(m) for m in msgs if m["role"] != "system"]
        m2[0]["content"] = msgs[0]["content"] + "\n\n" + m2[0]["content"]
        return tok.apply_chat_template(m2, tokenize=False, add_generation_prompt=True)


# ---- one model copy per GPU; batches are shared out across them in parallel threads
from concurrent.futures import ThreadPoolExecutor  # noqa: E402
MODELS = [model]
if torch.cuda.device_count() > 1 and CONFIG.get("two_gpus", True) and not CONFIG.get("device_map_auto"):
    m2 = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float16, device_map={"": 1})
    if ADAPTER:
        from peft import PeftModel
        m2 = PeftModel.from_pretrained(m2, ADAPTER)
    MODELS.append(m2.eval())
print("model copies", len(MODELS))
# warm up each copy once, one at a time (lazy kernels must not initialise concurrently)
for _m in MODELS:
    _e = tok(["Hello"], return_tensors="pt").to(_m.device)
    with torch.no_grad():
        _m.generate(**_e, max_new_tokens=4, do_sample=False, pad_token_id=tok.pad_token_id)
print("warm-up done")


def _gen_chunk(args):
    """Generate for a chunk; on CUDA out-of-memory, split the chunk in half and retry."""
    mdl, convs, max_new = args
    enc = None
    try:
        texts = [render(c) for c in convs]
        enc = tok(texts, return_tensors="pt", padding=True, truncation=True, max_length=7000).to(mdl.device)
        with torch.no_grad():
            g = mdl.generate(**enc, max_new_tokens=max_new, do_sample=False, temperature=None, top_p=None, top_k=None,
                             stop_strings=["</tool>", "</answer>"], tokenizer=tok, pad_token_id=tok.pad_token_id)
        return [tok.decode(r, skip_special_tokens=True).strip() for r in g[:, enc["input_ids"].shape[1]:]]
    except torch.OutOfMemoryError:
        enc = None
        torch.cuda.empty_cache()
        if len(convs) == 1:
            return [""]
        h = len(convs) // 2
        return _gen_chunk((mdl, convs[:h], max_new)) + _gen_chunk((mdl, convs[h:], max_new))


def generate_batch(convs, bs=CONFIG.get("batch_size", 8), max_new=CONFIG.get("max_new_tokens", 700)):
    order = sorted(range(len(convs)), key=lambda i: sum(len(m["content"]) for m in convs[i]))
    convs_sorted = [convs[i] for i in order]
    chunks = [convs_sorted[i:i + bs] for i in range(0, len(convs_sorted), bs)]
    jobs = [(MODELS[k % len(MODELS)], c, max_new) for k, c in enumerate(chunks)]
    with ThreadPoolExecutor(len(MODELS)) as ex:
        parts = list(ex.map(_gen_chunk, jobs))
    flat = [x for p in parts for x in p]
    out = [None] * len(convs)
    for k, i in enumerate(order):
        out[i] = flat[k]
    return out


for mode in MODES:
    t0 = time.time()
    res = agent.run_batch([x["question"] for x in tests], generate_batch, search, with_tools=(mode == "tools"))
    path = OUT / f"{TAG}__{mode}.jsonl"
    with path.open("w") as f:
        for x, r in zip(tests, res):
            f.write(json.dumps({"id": x["id"], "answer": r["answer"], "tool_calls": r["tool_calls"]}) + "\n")
    print(mode, "done", len(res), "in", round(time.time() - t0), "s ->", path)
    print("sample:", res[0]["answer"][:300])
