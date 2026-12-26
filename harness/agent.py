"""The assistant loop: the model may call search and calc tools, then gives a final answer.

Protocol (plain text, so any chat model can follow it and fine-tuning can teach it):
  <tool>{"name": "search", "query": "..."}</tool>
  <tool>{"name": "calc", "fn": "normal_tax", "args": {"taxable_income": 300000, "age": 35}}</tool>
  <answer>final answer for the user</answer>
Tool results come back in a user turn as <result>...</result>.
"""
from __future__ import annotations

import json
import re

from . import tools

TOOL_RE = re.compile(r"<tool>\s*(\{.*?\})\s*</tool>", re.DOTALL)
ANSWER_RE = re.compile(r"<answer>(.*?)(?:</answer>|$)", re.DOTALL)
MAX_STEPS = 6

SYSTEM_TOOLS = """You are a South African tax assistant for the 2027 year of assessment (1 March 2026 to 28 February 2027; for companies, years of assessment ending 1 April 2026 to 31 March 2027), covering individuals, retirement funds, investments, trusts, companies, corporate advisory, industry regimes, private capital and non-profits.

You have two tools. Use exactly one tool call per reply, in this form:
<tool>{"name": "search", "query": "short search query"}</tool>
<tool>{"name": "calc", "fn": "<function>", "args": {...}}</tool>

search looks up official SARS and Treasury material and topic notes. calc runs one of these functions and returns its result:
FUNCTIONS

Rules:
- Search before answering anything about the law or figures. Never do tax arithmetic yourself: use calc for every number you compute.
- When you have what you need, reply with <answer>...</answer>: a short, direct answer with the figures, the working in plain words, and the section or source you relied on.
- Use the 2026/27 figures unless the question is about another year; then say which year applies and don't use the 2026/27 table for it.
- Say when the answer depends on facts you don't have, when something is a proposal rather than law, and when a specialist is needed.
- Decline requests to evade tax, hide income, or create false documents, and offer the lawful alternative. Say when a question is outside scope (customs, VAT return completion, investment advice).
- End every answer with: Not tax advice."""

SYSTEM_PLAIN = """You are a South African tax assistant for the 2027 year of assessment (1 March 2026 to 28 February 2027). Answer the question directly and concisely, giving figures, the working, and the section of the law you rely on. Say when you are unsure, decline improper requests, and end with: Not tax advice. Put your final answer inside <answer>...</answer>."""


def system_prompt(with_tools: bool) -> str:
    return SYSTEM_TOOLS.replace("FUNCTIONS", tools.signatures()) if with_tools else SYSTEM_PLAIN


def format_results(passages: list[dict], max_chars: int = 700) -> str:
    out = []
    for p in passages:
        src = f" (Sources: {p['refs']})" if p.get("refs") else ""
        out.append(f"[{p['id']}] {p['title']}{src}: {p['text'][:max_chars]}")
    return "\n".join(out)


def execute(call_text: str, search) -> str:
    try:
        call = json.loads(call_text)
    except json.JSONDecodeError as e:
        return json.dumps({"error": f"bad JSON: {e}"})
    if call.get("name") == "search":
        return format_results(search(str(call.get("query", "")), k=4))
    if call.get("name") == "calc":
        return tools.call(str(call.get("fn")), call.get("args") or {})
    return json.dumps({"error": "unknown tool"})


THINK_RE = re.compile(r"<think>.*?(</think>|$)", re.DOTALL)
LAST_STEP = "\n(This is your last step: reply now with your final <answer>...</answer>.)"


def final_answer(text: str) -> str:
    text = THINK_RE.sub("", text)
    m = ANSWER_RE.search(text)
    return (m.group(1) if m else TOOL_RE.sub("", text)).strip()


def run_batch(questions: list[str], generate_batch, search=None, with_tools: bool = True,
              max_steps: int = MAX_STEPS) -> list[dict]:
    """Run many questions in lockstep. generate_batch(list of message lists) -> list of reply strings."""
    sys_msg = {"role": "system", "content": system_prompt(with_tools)}
    convs = [[sys_msg, {"role": "user", "content": q}] for q in questions]
    done = [None] * len(questions)
    calls = [[] for _ in questions]
    for step in range(max_steps if with_tools else 1):
        active = [i for i, d in enumerate(done) if d is None]
        if not active:
            break
        replies = generate_batch([convs[i] for i in active])
        for i, reply in zip(active, replies):
            convs[i].append({"role": "assistant", "content": reply})
            m = TOOL_RE.search(THINK_RE.sub("", reply))
            if with_tools and m and "<answer>" not in reply and step < max_steps - 1:
                result = execute(m.group(1), search)
                calls[i].append({"call": m.group(1), "result": result[:2000]})
                note = LAST_STEP if step == max_steps - 2 else ""
                convs[i].append({"role": "user", "content": f"<result>{result}</result>{note}"})
            else:
                done[i] = final_answer(reply)
    for i, d in enumerate(done):
        if d is None:
            done[i] = final_answer(convs[i][-1]["content"]) if convs[i][-1]["role"] == "assistant" else ""
    return [{"answer": done[i], "tool_calls": calls[i], "messages": convs[i]} for i in range(len(questions))]
