"""Experiment tracking with MLflow: one parent run for the fine-tune, child runs for each evaluated system.

The completed QLoRA run (Kaggle, December 2026) is imported from runs/train_log.json and results/*.json: its settings,
the training-loss curve and the scored evaluations. New training runs report to MLflow directly
(kaggle/train/train.py, report_to="mlflow").

  python eval/mlflow_track.py            # writes results/mlflow/mlflow.db
  mlflow ui --backend-store-uri sqlite:///results/mlflow/mlflow.db
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import mlflow

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from harness.score import figure_score  # noqa: E402

DB = ROOT / "results" / "mlflow" / "mlflow.db"
DB.parent.mkdir(parents=True, exist_ok=True)
DB.unlink(missing_ok=True)
shutil.rmtree(DB.parent / "artifacts", ignore_errors=True)
ART = DB.parent / "artifacts"
os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
mlflow.set_tracking_uri(f"sqlite:///{DB}")
mlflow.create_experiment("sa-tax-assistant", artifact_location=ART.resolve().as_uri())
mlflow.set_experiment("sa-tax-assistant")

tests = {json.loads(l)["id"]: json.loads(l) for l in open(ROOT / "eval" / "testset_v1.jsonl")}


def figures_from_run(path: Path) -> dict | None:
    """Code-scored: share of figure questions with every key figure right (no judge model)."""
    if not path.exists():
        return None
    s = [figure_score(tests[r["id"]], r["answer"]) for r in map(json.loads, path.open())]
    s = [x for x in s if x is not None]
    return {"figure_items": len(s), "figures_all_correct": round(sum(x == 1 for x in s) / len(s), 4)}


log = json.loads((ROOT / "runs" / "train_log.json").read_text())
SYSTEMS = [
    ("base + tools", "results/qwen3.5-4b-base__tools.json", "runs/qwen3.5-4b-base__tools.jsonl", "transformers, 2x T4"),
    ("fine-tuned + tools", "results/qwen35-4b-sa-tax-ft__tools.json", "runs/qwen35-4b-sa-tax-ft__tools.jsonl", "transformers, 2x T4"),
    ("fine-tuned + tools, served by vLLM", None, "runs/qwen35-4b-sa-tax-ft-vllm__tools.jsonl", "vLLM behind LiteLLM Router, 2x T4"),
]

with mlflow.start_run(run_name="qwen3.5-4b-qlora-v1") as parent:
    mlflow.set_tags({"source": "imported from the completed Kaggle run (runs/train_log.json)",
                     "adapter": "huggingface.co/EmperiusG/sa-tax-assistant-lora", "test_set": "eval/testset_v1.jsonl (frozen)",
                     "test_set_sha256": "8653172d8d76c56a5333d64b2271b0933596aeb88c64dd40a4aaf1c5e871fd85"})
    mlflow.log_params({"base_model": log["model"], "method": "QLoRA (4-bit base)", "lora_r": 16, "lora_alpha": 32,
                       "lora_dropout": 0.05, "lora_targets": "attention + MLP projections (language model)",
                       "epochs": log["epochs"], "learning_rate": log["lr"], "scheduler": "cosine, 3% warm-up",
                       "batch": "1 x 8 gradient accumulation", "optimizer": "paged_adamw_8bit", "examples": log["examples"],
                       "loss": "assistant turns only", "hardware": "Kaggle T4 16 GB", "seed": 7})
    for e in log["log"]:
        if "loss" in e:
            mlflow.log_metric("train_loss", e["loss"], step=e["step"])
        if e.get("learning_rate") is not None:
            mlflow.log_metric("learning_rate", e["learning_rate"], step=e["step"])
    mlflow.log_artifact(str(ROOT / "results" / "MODEL_CARD.md"))
    mlflow.log_artifact(str(ROOT / "results" / "REPORT.md"))

    for name, summary_path, run_path, serving in SYSTEMS:
        figs = figures_from_run(ROOT / run_path)
        if figs is None:
            continue
        with mlflow.start_run(run_name=name, nested=True):
            mlflow.set_tags({"serving": serving, "generations": run_path})
            metrics = dict(figs)
            if summary_path and (ROOT / summary_path).exists():
                s = json.loads((ROOT / summary_path).read_text())["summary"]
                metrics.update({k: s[k] for k in ("overall", "written_mean", "citation_rate", "tool_use_rate",
                                                  "calc_use_on_figure_items") if k in s})
                mlflow.set_tag("judge_model", s.get("judge_model", ""))
            serving_json = ROOT / "results" / "serving__vllm.json"
            if "vLLM" in serving and serving_json.exists():
                v = json.loads(serving_json.read_text())
                metrics.update({"wall_seconds": v["wall_seconds"], "output_tokens_per_second": v["output_tokens_per_second"],
                                "call_latency_p50_s": v["call_latency_s"]["p50"], "call_latency_p95_s": v["call_latency_s"]["p95"]})
                mlflow.set_tag("serving_path", v["serving_path"])
            mlflow.log_metrics(metrics)
            print(f"{name:40} {metrics}")

    retrieval = ROOT / "results" / "retrieval.json"
    if retrieval.exists():
        r = json.loads(retrieval.read_text())
        with mlflow.start_run(run_name="retrieval benchmark", nested=True):
            mlflow.set_tags({"questions_labelled": r["questions_labelled"], "passages": r["passages"]})
            for method, m in r["methods"].items():
                key = "".join(c if c.isalnum() else "_" for c in method.lower())[:40].strip("_")
                mlflow.log_metrics({f"{key}.{k.replace('@', '_at_')}": v for k, v in m.items()})
    print("experiment written to", DB.relative_to(ROOT))
