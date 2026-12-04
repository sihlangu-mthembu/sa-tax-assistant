# Kaggle environment probe: GPU, internet, and which candidate models exist on Hugging Face.
import json, subprocess, sys
print(subprocess.run(["nvidia-smi"], capture_output=True, text=True).stdout or "no GPU")
import torch
print("torch", torch.__version__, "cuda", torch.cuda.is_available(), torch.cuda.device_count())
try:
    from huggingface_hub import HfApi
    api = HfApi()
    for m in ["Qwen/Qwen3.5-4B", "Qwen/Qwen3.5-4B-Instruct", "google/gemma-4-E4B-it", "google/gemma-4-e4b-it",
              "Qwen/Qwen3-4B-Instruct-2507", "Qwen/Qwen3-4B"]:
        try:
            i = api.model_info(m)
            print("MODEL", m, "ok gated=", getattr(i, "gated", None), "lib=", i.library_name)
        except Exception as e:
            print("MODEL", m, "missing", type(e).__name__)
    found = [x.id for x in api.list_models(search="Qwen3.5-4B", limit=10)] + \
            [x.id for x in api.list_models(search="gemma-4-E4B", author="google", limit=10)]
    print("SEARCH", found)
except Exception as e:
    print("no internet or hub error", e)
r = subprocess.run([sys.executable, "-m", "pip", "download", "--no-deps", "-q", "-d", "/tmp/x", "peft"], capture_output=True, text=True)
print("pip ok" if r.returncode == 0 else "pip failed: " + r.stderr[-300:])
for p in ["unsloth", "vllm", "transformers", "trl", "peft", "bitsandbytes"]:
    try:
        mod = __import__(p); print("PKG", p, getattr(mod, "__version__", "?"))
    except Exception as e:
        print("PKG", p, "not installed")
