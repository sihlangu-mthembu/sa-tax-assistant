"""Kaggle kernel: QLoRA fine-tune on train/sft.jsonl (loss on assistant turns only), then evaluate the
fine-tuned model with tools on the frozen test set. Outputs: /kaggle/working/adapter, <tag>__tools.jsonl, log."""
CONFIG = {}
import glob, json, math, os, subprocess, sys, time, zipfile
from pathlib import Path

MODEL = CONFIG.get("model", "Qwen/Qwen3-4B-Instruct-2507")
EPOCHS = CONFIG.get("epochs", 2)
LR = CONFIG.get("lr", 2e-4)
MAXLEN = CONFIG.get("max_len", 4096)
TAG = CONFIG.get("tag", MODEL.split("/")[-1] + "-sa-tax")
OUT = Path("/kaggle/working")
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "rank_bm25", "transformers>=4.56", "accelerate",
                "peft>=0.13", "bitsandbytes>=0.45"], check=False)


def find_bundle() -> Path:
    for root in glob.glob("/kaggle/input/**/harness", recursive=True):
        return Path(root).parent
    dest = Path("/kaggle/working/bundle")
    for z in glob.glob("/kaggle/input/**/*.zip", recursive=True):
        with zipfile.ZipFile(z) as f:
            f.extractall(dest / Path(z).stem)
    for root in glob.glob(str(dest) + "/**/harness", recursive=True):
        return Path(root).parent
    raise SystemExit("bundle not found")


B = find_bundle()
sys.path.insert(0, str(B))
import torch  # noqa: E402
# Language-model layers only: multimodal towers (Gemma 4 vision/audio) use layers LoRA cannot wrap.
LORA_TARGETS = r"^(?!.*(vision|visual|audio|embed_vision|embed_audio)).*\.(q_proj|k_proj|v_proj|o_proj|gate_proj|up_proj|down_proj)$"
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training  # noqa: E402
from transformers import (AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, Trainer,  # noqa: E402
                          TrainingArguments)

tok = AutoTokenizer.from_pretrained(MODEL)
if tok.pad_token is None:
    tok.pad_token = tok.eos_token


def render(msgs, gen=False):
    return tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=gen, enable_thinking=False)


def encode(conv):
    """Token ids for the whole conversation; labels only on assistant replies."""
    ids, labels = [], []
    prev = ""
    for k, m in enumerate(conv):
        if m["role"] != "assistant":
            continue
        prefix = render(conv[:k], gen=True)
        full = render(conv[:k + 1])
        p_ids = tok(prefix, add_special_tokens=False)["input_ids"]
        f_ids = tok(full, add_special_tokens=False)["input_ids"]
        if not ids:
            ids, labels = list(p_ids), [-100] * len(p_ids)
        else:
            ext = p_ids[len(ids):]
            ids += ext
            labels += [-100] * len(ext)
        ext = f_ids[len(ids):]
        ids += ext
        labels += ext
    return ids[:MAXLEN], labels[:MAXLEN]


rows = [json.loads(l) for l in (B / "train" / "sft.jsonl").read_text().splitlines() if l.strip()]
data = []
for r in rows:
    i, l = encode(r["messages"])
    if any(x != -100 for x in l):
        data.append({"input_ids": i, "labels": l})
print("examples", len(data), "mean tokens", sum(len(d["input_ids"]) for d in data) / len(data))


class DS(torch.utils.data.Dataset):
    def __len__(self):
        return len(data)

    def __getitem__(self, i):
        return data[i]


def collate(batch):
    n = max(len(b["input_ids"]) for b in batch)
    ids = torch.full((len(batch), n), tok.pad_token_id)
    lab = torch.full((len(batch), n), -100)
    att = torch.zeros((len(batch), n), dtype=torch.long)
    for j, b in enumerate(batch):
        L = len(b["input_ids"])
        ids[j, :L] = torch.tensor(b["input_ids"])
        lab[j, :L] = torch.tensor(b["labels"])
        att[j, :L] = 1
    return {"input_ids": ids, "labels": lab, "attention_mask": att}


bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16,
                         bnb_4bit_use_double_quant=True)
model = AutoModelForCausalLM.from_pretrained(MODEL, quantization_config=bnb, device_map={"": 0},
                                             dtype=torch.float16)
model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
                                         target_modules=LORA_TARGETS))
model.print_trainable_parameters()
import inspect, math  # noqa: E402
_steps = math.ceil(len(data) / 8) * EPOCHS
# Experiment tracking: the run's parameters and loss curve go to an MLflow store saved with the kernel output.
REPORT_TO = []
if CONFIG.get("mlflow", True):
    try:
        import mlflow  # noqa: F401
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "mlflow-skinny"], check=False)
    os.environ.setdefault("MLFLOW_TRACKING_URI", "file:/kaggle/working/mlruns")
    os.environ.setdefault("MLFLOW_EXPERIMENT_NAME", "sa-tax-assistant")
    os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
    REPORT_TO = ["mlflow"]
_want = dict(output_dir="/kaggle/working/ckpt", per_device_train_batch_size=1, gradient_accumulation_steps=8,
             num_train_epochs=EPOCHS, learning_rate=LR, lr_scheduler_type="cosine", warmup_ratio=0.03,
             logging_steps=10, save_strategy="no", fp16=True, gradient_checkpointing=True, report_to=REPORT_TO,
             group_by_length=True, optim="paged_adamw_8bit", seed=7)
_ok = set(inspect.signature(TrainingArguments.__init__).parameters)
if "warmup_ratio" not in _ok:  # transformers 5 dropped warmup_ratio: same 3% warm-up as steps
    _want.pop("warmup_ratio"); _want["warmup_steps"] = max(1, round(0.03 * _steps))
print("TrainingArguments dropped (not supported by this version):", [k for k in _want if k not in _ok], flush=True)
args = TrainingArguments(**{k: v for k, v in _want.items() if k in _ok})
args._n_gpu = 1  # train on one T4 (the 4-bit model sits on GPU 0); no DataParallel. The second GPU is used for eval.


class SlicedLossTrainer(Trainer):
    """Computes logits only at positions that have a label (the assistant's turns).
    Qwen3.5's vocabulary is ~248k tokens, so full-sequence logits for a 2-4k token conversation
    need 4+ GB and run a T4 out of memory; the prompt and tool results never need logits."""

    def compute_loss(self, model, inputs, return_outputs=False, num_items_in_batch=None):
        labels = inputs.pop("labels")
        losses, out = [], None
        for j in range(labels.shape[0]):  # normally one row per step
            pos = (labels[j, 1:] != -100).nonzero(as_tuple=True)[0]  # predict token pos+1 from position pos
            out = model(input_ids=inputs["input_ids"][j:j + 1], attention_mask=inputs["attention_mask"][j:j + 1],
                        logits_to_keep=pos)
            losses.append(torch.nn.functional.cross_entropy(out.logits[0].float(), labels[j, pos + 1]))
        loss = torch.stack(losses).mean()
        return (loss, out) if return_outputs else loss


t0 = time.time()
trainer = SlicedLossTrainer(model=model, args=args, train_dataset=DS(), data_collator=collate)
trainer.train()
print("training minutes", round((time.time() - t0) / 60, 1))
model.save_pretrained(OUT / "adapter")
tok.save_pretrained(OUT / "adapter")
json.dump({"model": MODEL, "epochs": EPOCHS, "lr": LR, "examples": len(data), "log": trainer.state.log_history},
          open(OUT / "train_log.json", "w"), indent=1)
del model, trainer
torch.cuda.empty_cache()

subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "-q", "torchao"], check=False)  # PEFT rejects Kaggle's torchao 0.10
if not CONFIG.get("eval", True):  # plan B: train only; evaluate the adapter in a separate evalbase kernel
    print("eval skipped (CONFIG eval=false)"); raise SystemExit(0)

# ---- evaluate the fine-tuned model with tools (same settings as the baseline run)
from harness import agent  # noqa: E402
from harness.retrieval import Search  # noqa: E402
from peft import PeftModel  # noqa: E402

tok.padding_side = "left"
MODELS = []
for dev in range(min(2, torch.cuda.device_count())):
    base = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float16, device_map={"": dev})
    MODELS.append(PeftModel.from_pretrained(base, str(OUT / "adapter")).merge_and_unload().eval())
for _m in MODELS:   # warm up one at a time before running copies in parallel threads
    _e = tok(["Hello"], return_tensors="pt").to(_m.device)
    with torch.no_grad():
        _m.generate(**_e, max_new_tokens=4, do_sample=False, pad_token_id=tok.pad_token_id)
tests = [json.loads(l) for l in (B / "eval" / "testset_v1.jsonl").read_text().splitlines() if l.strip()]
search = Search()
from concurrent.futures import ThreadPoolExecutor  # noqa: E402


def _gen_chunk(args):
    """Generate for a chunk; on CUDA out-of-memory, split the chunk in half and retry."""
    mdl, convs, max_new = args
    enc = None
    try:
        texts = [render(c, gen=True) for c in convs]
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


def generate_batch(convs, bs=CONFIG.get("batch_size", 8), max_new=700):
    order = sorted(range(len(convs)), key=lambda i: sum(len(m["content"]) for m in convs[i]))
    convs_sorted = [convs[i] for i in order]
    chunks = [convs_sorted[i:i + bs] for i in range(0, len(convs_sorted), bs)]
    with ThreadPoolExecutor(len(MODELS)) as ex:
        parts = list(ex.map(_gen_chunk, [(MODELS[k % len(MODELS)], c, max_new) for k, c in enumerate(chunks)]))
    flat = [x for p in parts for x in p]
    out = [None] * len(convs)
    for k, i in enumerate(order):
        out[i] = flat[k]
    return out


t0 = time.time()
res = agent.run_batch([x["question"] for x in tests], generate_batch, search, with_tools=True)
with (OUT / f"{TAG}__tools.jsonl").open("w") as f:
    for x, r in zip(tests, res):
        f.write(json.dumps({"id": x["id"], "answer": r["answer"], "tool_calls": r["tool_calls"]}) + "\n")
print("eval minutes", round((time.time() - t0) / 60, 1), "sample:", res[0]["answer"][:300])
