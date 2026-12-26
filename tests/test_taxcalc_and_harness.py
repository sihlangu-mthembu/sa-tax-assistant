"""Unit, statutory-invariant, adversarial, retrieval, and scoring tests for sa-tax-assistant."""

from __future__ import annotations

import itertools
import json
import math
import unittest

from harness import retrieval, score, tools
from taxcalc import y2027 as t


class StatutoryInvariantsTests(unittest.TestCase):
    def test_all_five_progressive_tables_are_continuous_at_every_bracket_boundary(self):
        for name, table in (
            ("BRACKETS", t.BRACKETS),
            ("SBC", t.SBC),
            ("TURNOVER", t.TURNOVER),
            ("WITHDRAWAL", t.WITHDRAWAL),
            ("RETIREMENT_LUMP", t.RETIREMENT_LUMP),
        ):
            with self.subTest(table=name):
                for prev, nxt in itertools.pairwise(table):
                    lo_p, hi_p, base_p, rate_p = prev
                    lo_n, _hi_n, base_n, _rate_n = nxt
                    self.assertEqual(hi_p, lo_n)
                    expected_base = base_p + rate_p * (hi_p - lo_p)
                    self.assertAlmostEqual(base_n, expected_base, places=2)

    def test_thresholds_match_rebates_exactly(self):
        for band, age in (("under_65", 40), ("65_to_74", 68), ("75_plus", 78)):
            thr = t.THRESHOLDS[band]
            with self.subTest(band=band):
                self.assertAlmostEqual(t.normal_tax(thr, age), 0.0, places=2)
                self.assertGreater(t.normal_tax(thr + 1, age), 0.0)

    def test_worked_2026_27_statutory_examples(self):
        # Section 6A: taxpayer + 2 dependants = 3 members for 12 months: (376 + 376 + 254) * 12 = 12,072
        self.assertEqual(t.medical_scheme_credit(3, 12), 12_072.0)
        # Section 11F: 27.5% of max(rem, ti) capped at R430,000 and taxable income
        self.assertEqual(t.retirement_deduction(500_000, 2_000_000, 2_000_000), 430_000.0)
        self.assertEqual(t.retirement_deduction(100_000, 500_000, -50_000), 0.0)
        # CGT individual vs company
        self.assertAlmostEqual(t.taxable_gain(250_000, "individual"), 80_000.0)
        self.assertAlmostEqual(t.taxable_gain(250_000, "company"), 200_000.0)
        self.assertEqual(t.taxable_gain(-100_000, "individual"), 0.0)
        # s20(1)(a) assessed loss set-off: greater of R1m and 80% of TI
        self.assertEqual(t.assessed_loss_setoff(2_000_000, 1_800_000), 1_600_000.0)
        self.assertEqual(t.assessed_loss_setoff(1_100_000, 1_500_000), 1_000_000.0)
        # Two-pot savings withdrawal: marginal extra tax
        extra = t.savings_withdrawal_tax(30_000, 400_000, 35)
        self.assertAlmostEqual(extra, 30_000 * 0.31, places=2)
        # Cumulative retirement lump sum: R550k earlier + R220k now -> all in 18% bracket = R39,600
        self.assertAlmostEqual(t.retirement_lump_tax_cumulative(220_000, earlier_lumps=550_000), 39_600.0)
        # Mining royalty floor & ceiling
        self.assertEqual(t.royalty_rate(-10_000, 1_000_000, refined=True), 0.5)
        self.assertEqual(t.royalty_rate(900_000, 1_000_000, refined=True), 5.0)
        self.assertEqual(t.royalty_rate(900_000, 1_000_000, refined=False), 7.0)
        # s18A carry-forward
        now, cf = t.s18a_deduction(80_000, 500_000)
        self.assertEqual((now, cf), (50_000.0, 30_000.0))


class AdversarialValidationAndToolsTests(unittest.TestCase):
    def test_invalid_inputs_raise_value_error_instead_of_crashing_or_returning_negative_tax(self):
        bad_calls = [
            lambda: t.royalty_rate(100_000, 0, True),
            lambda: t.royalty_rate(100_000, -500, False),
            lambda: t.dividends_tax(-50_000),
            lambda: t.vat_in_inclusive_price(-115),
            lambda: t.withholding_tax(100_000, "dividends", treaty_rate=-0.05),
            lambda: t.withholding_tax(100_000, "dividends", treaty_rate=1.5),
            lambda: t.withholding_tax(100_000, "unknown_kind"),
            lambda: t.s18a_deduction(-10_000, 500_000),
            lambda: t.assessed_loss_setoff(500_000, -100_000),
            lambda: t.medical_scheme_credit(2, 15),
            lambda: t.medical_scheme_credit(2, -1),
            lambda: t.medical_scheme_credit(-1, 12),
            lambda: t.normal_tax(500_000, age=-5),
            lambda: t.normal_tax(500_000, age=35, medical_credits=-10_000),
            lambda: t.normal_tax(float("nan"), age=35),
            lambda: t.normal_tax(float("inf"), age=35),
            lambda: t.seed_capital(-100_000),
            lambda: t.taxable_travel_reimbursement(-100, 6.0),
            lambda: t.s12j_exit_gain(-10_000),
            lambda: t.is_hybrid_equity_by_redemption(-1),
            lambda: t.retirement_lump_tax_cumulative(500_000, earlier_lumps=-100_000),
            lambda: t.turnover_tax(-50_000),
            lambda: t.turnover_tax(2_500_000),
            lambda: t.gmt_top_up(-0.05, 1_000_000),
        ]
        for fn in bad_calls:
            with self.subTest(fn=fn), self.assertRaises(ValueError):
                fn()

    def test_statutory_losses_return_zero_cleanly(self):
        self.assertEqual(t.normal_tax(-200_000, 35), 0.0)
        self.assertEqual(t.company_tax(-500_000), 0.0)
        self.assertEqual(t.sbc_tax(-100_000), 0.0)
        self.assertEqual(t.trust_tax(-100_000, special=True), 0.0)
        self.assertEqual(t.taxable_capital_gain(-50_000), 0.0)
        self.assertEqual(t.retirement_deduction(50_000, 200_000, -100_000), 0.0)
        self.assertEqual(t.s18a_deduction(20_000, -100_000), (0.0, 20_000.0))

    def test_tool_call_boundary_rejects_booleans_nan_and_non_dict_args(self):
        r_bool = json.loads(tools.call("normal_tax", {"taxable_income": 500_000, "age": True}))
        self.assertIn("error", r_bool)
        r_nan = json.loads(tools.call("company_tax", {"taxable_income": math.nan}))
        self.assertIn("error", r_nan)
        r_list = json.loads(tools.call("normal_tax", [500_000, 35]))  # type: ignore[arg-type]
        self.assertIn("error", r_list)
        r_unk = json.loads(tools.call("os_system", {"cmd": "id"}))
        self.assertIn("error", r_unk)
        # Valid bool param still works!
        r_ok = json.loads(tools.call("trust_tax", {"taxable_income": 300_000, "special": True}))
        self.assertIn("result", r_ok)


class RetrievalAndScoringTests(unittest.TestCase):
    def test_zero_dep_bm25_loads_all_cards_in_utf8_and_retrieves_sections(self):
        passages = retrieval.load_passages()
        self.assertGreaterEqual(len(passages), 130)
        s = retrieval.Search(passages)
        hits = s("section 6A medical scheme tax credit R376", k=5)
        self.assertTrue(any("medical-credits" in h["source"] for h in hits))
        self.assertIn("s11f", retrieval.tokens("Under s. 11F and section 11F"))
        self.assertIn("17820", retrieval.tokens("Primary rebate is R17 820"))

    def test_section_refs_handles_dotted_and_joined_citations(self):
        self.assertEqual(score.section_refs("Under s. 11F of the Act"), {"11f"})
        self.assertEqual(score.section_refs("See sections 6A and 6B"), {"6a", "6b"})
        self.assertEqual(score.section_refs("paragraphs 5 and 45 of the Eighth Schedule"), {"5", "45"})
        self.assertEqual(score.section_refs("s10(1)(i) interest exemption"), {"10"})


class AuditFixes(unittest.TestCase):
    def test_a_number_after_a_citation_is_not_a_section(self):
        from harness.score import section_refs
        for text, want in {"section 23M, 30% of tax EBITDA": {"23m"}, "s 7C, 2027": {"7c"}, "s 6A and 12 months": {"6a"}, "section 8 and 45 000 rand": {"8"},
                           "the person's 5 dependants": set(), "sections 11, 12 and 13": {"11", "12", "13"}, "ss 8F and 8FA": {"8f", "8fa"},
                           "paragraph 2(d)": {"2"}}.items():
            self.assertEqual(section_refs(text), want, text)

    def test_a_whole_number_sent_as_a_decimal_is_accepted(self):
        from taxcalc import y2027
        self.assertEqual(y2027.medical_scheme_credit(2.0, 12.0), y2027.medical_scheme_credit(2, 12))
        with self.assertRaises(ValueError):
            y2027.medical_scheme_credit(2.5)


if __name__ == "__main__":
    unittest.main()
