"""Reference ceiling: the same agent loop, tools and test set, with Gemini as the model.
Writes runs/gemini-<model>__tools.jsonl."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from harness import agent, gemini  # noqa: E402
from harness.retrieval import Search  # noqa: E402

tests = [json.loads(l) for l in (ROOT / "eval" / "testset_v1.jsonl").read_text().splitlines() if l.strip()]
search = Search()
res = agent.run_batch([t["question"] for t in tests],
                      lambda convs: [gemini.generate(c, temperature=0, max_tokens=900) for c in convs],
                      search, with_tools=True)
out = ROOT / "runs" / f"gemini-{gemini.model_name()}__tools.jsonl"
out.parent.mkdir(exist_ok=True)
with out.open("w") as f:
    for t, r in zip(tests, res):
        f.write(json.dumps({"id": t["id"], "answer": r["answer"], "tool_calls": r["tool_calls"]}) + "\n")
print("wrote", out)
