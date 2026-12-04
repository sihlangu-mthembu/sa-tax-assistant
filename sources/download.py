"""Download the official sources (SARS, National Treasury, the Royalty Act) and turn them into passages.

Writes corpus/official.jsonl (one passage per line: id, source, title, url, text) and corpus/manifest.json.
Runs on GitHub Actions; the documents are not committed to the repository.
"""
from __future__ import annotations

import io
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "corpus"
UA = {"User-Agent": "Mozilla/5.0 (research; github.com/sihlangu-mthembu/sa-tax-assistant)"}
SOURCES = [
    ("budget-tax-guide-2026", "SARS Budget 2026 Tax Guide", "https://archive.treasury.gov.za/documents/national%20budget/2026/sars/Budget%202026%20Tax%20guide.pdf"),
    ("budget-review-2026-ch4", "Budget Review 2026, chapter 4", "https://archive.treasury.gov.za/documents/National%20Budget/2026/review/Chapter%204.pdf"),
    ("sars-budget-2026-faq", "SARS Budget 2026 FAQs", "https://www.sars.gov.za/about/sars-tax-and-customs-system/budget/budget-2026-frequently-asked-questions/"),
    ("sars-rates-individuals", "SARS rates of tax for individuals", "https://www.sars.gov.za/tax-rates/income-tax/rates-of-tax-for-individuals/"),
    ("sars-interest-dividends", "SARS interest and dividends", "https://www.sars.gov.za/tax-rates/income-tax/interest-and-dividends/"),
    ("sars-companies-trusts-sbc", "SARS companies, trusts and SBCs", "https://www.sars.gov.za/tax-rates/income-tax/companies-trusts-and-small-business-corporations-sbc/"),
    ("sars-cgt", "SARS capital gains tax rates", "https://www.sars.gov.za/tax-rates/income-tax/capital-gains-tax-cgt/"),
    ("sars-other-taxes", "SARS other taxes", "https://www.sars.gov.za/tax-rates/other-taxes/"),
    ("sars-turnover-tax", "SARS turnover tax rates", "https://www.sars.gov.za/tax-rates/turnover-tax/"),
    ("sars-lump-sums", "SARS retirement lump sum benefits", "https://www.sars.gov.za/tax-rates/income-tax/retirement-lump-sum-benefits/"),
    ("sars-tfsa", "SARS tax-free investments", "https://www.sars.gov.za/individuals/tax-free-investments/"),
    ("sars-two-pot", "SARS two-pot tax directives", "https://www.sars.gov.za/latest-news/tax-directives-enhancements-and-tax-implications-of-the-two-pot-retirement-system/"),
    ("treasury-two-pot-faq", "National Treasury two-pot FAQ", "https://www.treasury.gov.za/comm_media/press/2024/2024%20Two-pot%20System%20Updated%20%20FAQ%20August%202024.pdf"),
    ("sars-gmt", "SARS global minimum tax", "https://www.sars.gov.za/types-of-tax/global-minimum-tax/"),
    ("sars-pbo", "SARS public benefit organisations", "https://www.sars.gov.za/types-of-tax/public-benefit-organisations/"),
    ("sars-allowances-guide", "SARS guide for employers on allowances", "https://www.sars.gov.za/guide-for-employers-in-respect-of-allowances/"),
    ("sars-vcc-guide", "SARS guide on venture capital companies", "https://www.sars.gov.za/lapd-it-g30-guide-on-venture-capital-companies"),
    ("sars-in24-pbo", "SARS Interpretation Note 24 (PBO partial taxation)", "https://www.sars.gov.za/legal-intr-in-24-public-benefit-organisations-partial-taxation"),
    ("treasury-8e-withdrawal", "National Treasury statement on s8E (3 Sept 2025)", "https://www.treasury.gov.za/comm_media/press/2025/2025090301%20Media%20statement%20-%20Hybrid%20Equity%20Instrument.pdf"),
    ("royalty-act", "Mineral and Petroleum Resources Royalty Act 28 of 2008", "https://www.treasury.gov.za/Legislation/acts/2008/Royalty%20%20Act%20%2028%20of%20%202008.pdf"),
    ("sars-lump-sum-guide", "SARS guide on the tax payable on lump sum benefits", "https://www.sars.gov.za/lapd-it-g03-guide-on-the-calculation-of-the-tax-payable-on-lump-sum-benefits"),
    ("sars-abc-cgt-individuals", "SARS ABC of CGT for individuals", "https://www.sars.gov.za/legal-pub-guide-cgt02-abc-guide-on-cgt-for-individuals"),
    ("sars-abc-cgt-companies", "SARS ABC of CGT for companies", "https://www.sars.gov.za/legal-pub-guide-cgt03-abc-guide-on-cgt-for-companies"),
    ("sars-pbo-guide", "SARS tax exemption guide for PBOs", "https://www.sars.gov.za/legal-pub-guide-it26-tax-exemption-guide-for-public-benefit-organisations-in-south-africa"),
]


def get(url: str) -> requests.Response:
    for attempt in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=120)
            if r.status_code < 500:
                return r
        except requests.RequestException as e:
            print(f"retry {url}: {e}", file=sys.stderr)
        time.sleep(5 * (attempt + 1))
    r.raise_for_status()
    return r


def pdf_text(content: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(content)).pages)


def html_text(content: bytes, url: str) -> tuple[str, str | None]:
    soup = BeautifulSoup(content, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    pdf = None
    for a in main.find_all("a", href=True):
        if a["href"].lower().endswith(".pdf"):
            pdf = urljoin(url, a["href"])
            break
    return main.get_text("\n"), pdf


def chunks(text: str, size: int = 1400, overlap: int = 200) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    paras, out, cur = text.split("\n\n"), [], ""
    for p in paras:
        if len(cur) + len(p) + 2 <= size:
            cur = f"{cur}\n\n{p}" if cur else p
            continue
        if cur:
            out.append(cur)
        while len(p) > size:
            out.append(p[:size])
            p = p[size - overlap:]
        cur = (out[-1][-overlap:] + "\n\n" + p) if out and overlap else p
    if cur:
        out.append(cur)
    return [c for c in out if len(c.strip()) > 80]


def main() -> None:
    OUT.mkdir(exist_ok=True)
    passages, manifest = [], []
    for sid, title, url in SOURCES:
        try:
            r = get(url)
            r.raise_for_status()
            if url.lower().endswith(".pdf") or r.headers.get("content-type", "").startswith("application/pdf"):
                text, followed = pdf_text(r.content), None
            else:
                text, pdf = html_text(r.content, url)
                followed = None
                if len(text) < 3000 and pdf:          # landing page for a PDF guide
                    text, followed = pdf_text(get(pdf).content), pdf
            cs = chunks(text)
            for k, c in enumerate(cs):
                passages.append({"id": f"{sid}#{k}", "source": sid, "title": title, "url": followed or url, "text": c})
            manifest.append({"id": sid, "url": url, "followed_pdf": followed, "chars": len(text), "passages": len(cs)})
            print(f"{sid}: {len(text)} chars, {len(cs)} passages")
        except Exception as e:  # noqa: BLE001
            manifest.append({"id": sid, "url": url, "error": str(e)[:200]})
            print(f"{sid}: FAILED {e}", file=sys.stderr)
    (OUT / "official.jsonl").write_text("\n".join(json.dumps(p, ensure_ascii=False) for p in passages) + "\n")
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(len(passages), "passages")


if __name__ == "__main__":
    main()
