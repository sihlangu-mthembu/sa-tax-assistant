"""The calculator tool: a whitelist of taxcalc.y2027 functions the model may call by name."""

from __future__ import annotations

import inspect
import json
import math

from taxcalc import y2027 as t

FUNCTIONS = [
    "normal_tax",
    "rebate",
    "medical_scheme_credit",
    "additional_medical_credit",
    "taxable_interest",
    "retirement_deduction",
    "taxable_gain",
    "tfsa_penalty",
    "withdrawal_lump_tax",
    "retirement_lump_tax",
    "retirement_lump_tax_cumulative",
    "taxable_travel_reimbursement",
    "seed_capital",
    "savings_withdrawal_tax",
    "company_tax",
    "sbc_tax",
    "turnover_tax",
    "trust_tax",
    "assessed_loss_setoff",
    "dividends_tax",
    "vat_in_inclusive_price",
    "royalty_rate",
    "royalty",
    "withholding_tax",
    "securities_transfer_tax",
    "r_and_d_deduction",
    "s12c_schedule",
    "s23m_limit",
    "gmt_top_up",
    "pbo_taxable_trading",
    "s18a_deduction",
    "s12j_exit_gain",
    "is_hybrid_equity_by_redemption",
]

_BOOL_PARAMS = {
    ("additional_medical_credit", "disabled"),
    ("taxable_gain", "death_year"),
    ("trust_tax", "special"),
    ("royalty_rate", "refined"),
    ("royalty", "refined"),
}


def signatures() -> str:
    lines = []
    for name in FUNCTIONS:
        fn = getattr(t, name)
        doc = (inspect.getdoc(fn) or "").split("\n")[0]
        lines.append(f"- {name}{inspect.signature(fn)}" + (f": {doc}" if doc else ""))
    return "\n".join(lines)


def call(fn: str, args: dict) -> str:
    if fn not in FUNCTIONS:
        return json.dumps({"error": f"unknown function {fn}"})
    if not isinstance(args, dict):
        return json.dumps({"error": f"TypeError: args must be a JSON object, got {type(args).__name__}"})
    for k, v in args.items():
        if isinstance(v, bool) and (fn, k) not in _BOOL_PARAMS:
            return json.dumps({"error": f"TypeError: parameter {k!r} cannot be boolean"})
        if isinstance(v, float) and not math.isfinite(v):
            return json.dumps({"error": f"ValueError: parameter {k!r} must be finite"})
    try:
        out = getattr(t, fn)(**args)
    except Exception as e:  # noqa: BLE001
        return json.dumps({"error": f"{type(e).__name__}: {e}"})
    if isinstance(out, float):
        if not math.isfinite(out):
            return json.dumps({"error": "ValueError: calculation returned non-finite result"})
        out = round(out, 2)
    elif isinstance(out, (list, tuple)):
        out = [round(x, 2) if isinstance(x, float) else x for x in out]
    return json.dumps({"result": out}, allow_nan=False)
