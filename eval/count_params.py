"""Exact parameter counts for the base models and the LoRA adapter used in kaggle/train/train.py.
Builds each model from its config on the meta device (no weights downloaded)."""
import json, sys
from accelerate import init_empty_weights
from transformers import AutoConfig, AutoModelForCausalLM
from peft import LoraConfig, get_peft_model

out = {}
for name in sys.argv[1:]:
    cfg = AutoConfig.from_pretrained(name)
    with init_empty_weights():
        model = AutoModelForCausalLM.from_config(cfg)
    total = sum(p.numel() for p in model.parameters())
    emb = sum(p.numel() for n, p in model.named_parameters() if "embed" in n)
    model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
                           target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]))
    lora = sum(p.numel() for n, p in model.named_parameters() if "lora_" in n)
    out[name] = {"total_params": total, "embedding_params": emb, "lora_trainable_params": lora,
                 "lora_pct_of_total": round(100 * lora / total, 3)}
    print(name, out[name], flush=True)
open("results/params.json", "w").write(json.dumps(out, indent=2))
