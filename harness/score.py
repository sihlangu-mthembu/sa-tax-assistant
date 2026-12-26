"""Scoring: key figures are checked automatically; written answers are marked by a judge model with a rubric."""
from __future__ import annotations

import json
import re

NUM = re.compile(
    r"(?<![\d.,])(\d{1,3}(?:[ , ]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(\s*(?:million|billion|m\b|bn\b))?",
    re.IGNORECASE,
)


def numbers(text: str) -> list[float]:
    out = []
    for m in NUM.finditer(text.replace(" ", " ")):
        v = float(re.sub(r"[ , ]", "", m.group(1)))
        mult = (m.group(2) or "").strip().lower()
        if mult in ("million", "m"):
            v *= 1e6
        elif mult in ("billion", "bn"):
            v *= 1e9
        out.append(v)
    return out


def matches(expected: float, found: list[float]) -> bool:
    for v in found:
        if abs(expected) >= 100:
            if abs(v - expected) <= max(1.0, 0.001 * abs(expected)):
                return True
        elif abs(v - expected) <= 0.011:
            return True
    return False


def figure_score(item: dict, answer: str) -> float | None:
    figs = item.get("key_figures") or []
    if not figs:
        return None
    found = numbers(answer)
    return sum(matches(f, found) for f in figs) / len(figs)


SECTION = re.compile(
    r"\b(?:s\.?\s*|sections?\s+)(\d+[A-Z]{0,4}(?:\s*(?:,|and|&|/)\s*(?:s\.?\s*)?\d+[A-Z]{0,4})*)"
    r"|\bpara(?:graph)?s?\s*(\d+[A-Z]?(?:\s*(?:,|and|&)\s*\d+[A-Z]?)*)",
    re.IGNORECASE,
)
_SEC_ITEM = re.compile(r"\d+[A-Z]{0,4}", re.IGNORECASE)


def section_refs(text: str) -> set[str]:
    refs: set[str] = set()
    for sec_group, para_group in SECTION.findall(text or ""):
        raw = sec_group or para_group
        for item in _SEC_ITEM.findall(raw):
            refs.add(item.lower())
    return refs


def cites_ok(item: dict, answer: str) -> bool | None:
    want = section_refs(item.get("citation", ""))
    if not want:
        return None
    return bool(want & section_refs(answer))


JUDGE = """You are marking an answer from a South African tax assistant against a reference answer written by a tax expert.

Question: {q}
Reference answer: {ref}
What the marker must check: {rubric}
Answer to mark: {ans}

Mark it 1 if it gets the substance right (the key points and any figures in the reference, no material errors),
0.5 if partly right or right but with a material omission, 0 if wrong, invented, or it fails the check.
Extra correct detail is fine. Reply only with JSON: {{"score": 0 or 0.5 or 1, "reason": "one short sentence"}}"""


def judge_prompt(item: dict, answer: str) -> str:
    return JUDGE.format(q=item["question"], ref=item["answer"], rubric=item.get("grading") or "the reference's key points",
                        ans=answer or "(no answer)")


def parse_judge(text: str) -> tuple[float, str]:
    m = re.search(r"\{.*\}", text, re.DOTALL)
    try:
        d = json.loads(m.group(0)) if m else {}
        s = float(d.get("score", 0))
        return (s if s in (0, 0.5, 1) else 0.0), str(d.get("reason", ""))
    except (ValueError, json.JSONDecodeError):
        return 0.0, "unparseable judge reply"


def summarise(rows: list[dict]) -> dict:
    from collections import defaultdict
    def mean(xs):
        return round(sum(xs) / len(xs), 4) if xs else None
    by_cat, by_dom = defaultdict(list), defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r["score"])
        by_dom[r["domain"]].append(r["score"])
    figs = [r["figure_score"] for r in rows if r["figure_score"] is not None]
    cites = [r["cites_ok"] for r in rows if r["cites_ok"] is not None]
    return {"n": len(rows), "overall": mean([r["score"] for r in rows]),
            "figures_all_correct": mean([1.0 if f == 1 else 0.0 for f in figs]), "figure_items": len(figs),
            "written_mean": mean([r["score"] for r in rows if r["figure_score"] is None]),
            "citation_rate": mean([1.0 if c else 0.0 for c in cites]),
            "by_category": {k: mean(v) for k, v in sorted(by_cat.items())},
            "by_domain": {k: mean(v) for k, v in sorted(by_dom.items())}}
