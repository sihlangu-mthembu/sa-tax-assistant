"""Minimal Gemini client with throttling, retries and a disk cache (free tier friendly)."""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import requests

API = "https://generativelanguage.googleapis.com/v1beta"
CACHE = Path(os.environ.get("GEMINI_CACHE", "cache/gemini"))
_last = [0.0]


def model_name() -> str:
    return os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")


def generate(messages: list[dict], temperature: float = 0.0, max_tokens: int = 1200, min_interval: float = 4.5,
             json_mode: bool = False, model: str | None = None) -> str:
    mname = model or model_name()
    sys_text = "\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in messages if m["role"] != "system"]
    body = {"contents": contents, "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens}}
    if sys_text:
        body["systemInstruction"] = {"parts": [{"text": sys_text}]}
    if json_mode and mname.startswith("gemini"):
        body["generationConfig"]["responseMimeType"] = "application/json"
    key = hashlib.sha256(json.dumps([mname, body], sort_keys=True).encode()).hexdigest()
    CACHE.mkdir(parents=True, exist_ok=True)
    cf = CACHE / f"{key}.json"
    if cf.exists():
        return json.loads(cf.read_text())["text"]
    headers = {"x-goog-api-key": os.environ["GEMINI_API_KEY"], "Content-Type": "application/json"}
    for attempt in range(8):
        wait = min_interval - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            r = requests.post(f"{API}/models/{mname}:generateContent", headers=headers, json=body, timeout=180)
        except requests.RequestException:
            time.sleep(min(120, 10 * 2 ** attempt))
            continue
        if r.status_code == 429 or r.status_code >= 500:
            print(f"Gemini {r.status_code}: {r.text[:400]}", flush=True)
            if r.status_code == 429 and "PerDay" in r.text:
                raise RuntimeError("Gemini daily quota exhausted for " + mname)
            time.sleep(min(300, 15 * 2 ** attempt))
            continue
        r.raise_for_status()
        cand = r.json().get("candidates", [{}])[0]
        text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
        cf.write_text(json.dumps({"text": text}))
        return text
    raise RuntimeError("Gemini: too many retries (quota?)")
