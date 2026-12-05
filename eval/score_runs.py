"""Score generation files against the frozen test set.
Usage: python eval/score_runs.py runs/<tag>__<mode>.jsonl [...]
Key figures are checked automatically; answers without key figures are marked by the judge model (Gemini)
with each question's rubric. Writes results/<tag>__<mode>.json and updates results/RESULTS.md."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from harness import gemini  # noqa: E402
from harness.score import cites_ok, figure_score, judge_prompt, parse_judge, summarise  # noqa: E402

TEST = ROOT / "eval" / "testset_v1.jsonl"
assert hashlib.sha256(TEST.read_bytes()).hexdigest() == \
    "8653172d8d76c56a5333d64b2271b0933596aeb88c64dd40a4aaf1c5e871fd85", "test set differs from the frozen v1"
tests = {json.loads(l)["id"]: json.loads(l) for l in TEST.read_text().splitlines() if l.strip()}
RES = ROOT / "results"
# Two judge models share the marking: each question always goes to the same one (by id), so every system is
# marked identically, and the free-tier daily quota is doubled.
import os  # noqa: E402
JUDGES = os.environ.get("JUDGE_MODELS", "gemini-3.1-flash-lite,gemini-3.1-flash-lite-preview").split(",")


FIGURES_ONLY = "--figures-only" in sys.argv


def judge_for(tid: str) -> str:
    return JUDGES[int(hashlib.sha256(tid.encode()).hexdigest(), 16) % len(JUDGES)]
RES.mkdir(exist_ok=True)


def score_file(path: Path, present_only: bool = False) -> dict:
    gens = {json.loads(l)["id"]: json.loads(l) for l in path.read_text().splitlines() if l.strip()}
    rows = []
    for tid, item in tests.items():
        if present_only and tid not in gens:
            continue
        g = gens.get(tid, {"answer": "", "tool_calls": []})
        ans = g["answer"] or ""
        fs = figure_score(item, ans)
        if fs is None and FIGURES_ONLY:
            continue
        if fs is None:
            s, why = parse_judge(gemini.generate([{"role": "user", "content": judge_prompt(item, ans)}],
                                                 temperature=0, max_tokens=300, json_mode=True,
                                                 model=judge_for(tid)))
        else:
            s, why = fs, "key figures"
        rows.append({"id": tid, "category": item["category"], "domain": item["domain"], "score": s,
                     "figure_score": fs, "cites_ok": cites_ok(item, ans), "judge_reason": why,
                     "tool_calls": len(g.get("tool_calls") or []),
                     "used_calc": any('"calc"' in c["call"] for c in g.get("tool_calls") or [])})
    summ = summarise(rows)
    summ["tool_use_rate"] = round(sum(r["tool_calls"] > 0 for r in rows) / len(rows), 4)
    summ["calc_use_on_figure_items"] = round(
        sum(r["used_calc"] for r in rows if r["figure_score"] is not None) /
        max(1, sum(r["figure_score"] is not None for r in rows)), 4)
    summ["judge_model"] = " / ".join(JUDGES) + " (split by question)"
    out = {"run": path.stem, "summary": summ, "rows": rows}
    if not present_only and not FIGURES_ONLY:
        (RES / f"{path.stem}.json").write_text(json.dumps(out, indent=1))
    if FIGURES_ONLY:
        (RES / f"{path.stem}.figures.json").write_text(json.dumps(out["summary"], indent=1))
    return out


def table() -> None:
    runs = [f for f in sorted(RES.glob("*__*.json")) if "summary" in json.loads(f.read_text())]
    lines = ["# Results on the frozen test set (v1, 338 questions)", "",
             "Overall = mean item score: key figures checked automatically (all must be within R1), written answers "
             "marked 0 / 0.5 / 1 by a judge model against the reference and rubric.", "",
             "| Run | Overall | All figures right | Written answers | Cites a right section | Uses tools |",
             "|---|---|---|---|---|---|"]
    for f in runs:
        s = json.loads(f.read_text())["summary"]
        lines.append(f"| {f.stem} | {s['overall']:.3f} | {s['figures_all_correct']:.3f} | {s['written_mean']:.3f} | "
                     f"{s['citation_rate']:.3f} | {s['tool_use_rate']:.2f} |")
    lines += ["", "## By category", ""]
    cats = sorted({c for f in runs for c in json.loads(f.read_text())["summary"]["by_category"]})
    lines += ["| Run | " + " | ".join(cats) + " |", "|---|" + "---|" * len(cats)]
    for f in runs:
        bc = json.loads(f.read_text())["summary"]["by_category"]
        lines.append(f"| {f.stem} | " + " | ".join(f"{bc.get(c, 0):.2f}" for c in cats) + " |")
    (RES / "RESULTS.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    present = "--present-only" in sys.argv
    for p in [a for a in sys.argv[1:] if not a.startswith("--")]:
        o = score_file(Path(p), present)
        if present:
            for r in o["rows"]:
                print(r["id"], r["score"], r["figure_score"], r["cites_ok"], r["judge_reason"][:100])
        print(p, json.dumps({k: o["summary"][k] for k in ("overall", "figures_all_correct", "written_mean",
                                                          "citation_rate", "tool_use_rate")}))
    if not present and not FIGURES_ONLY:
        table()
