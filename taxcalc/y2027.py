"""Reference calculator: South African personal income tax, 2027 year of assessment
(1 March 2026 to 28 February 2027). Every figure below is from the SARS Budget 2026 Tax Guide
and SARS rate pages (see sources/SOURCES.md). It produces the checked answers in the test set and
is the calculator tool the assistant calls; the language model never does tax arithmetic itself.
"""
from __future__ import annotations

YEAR = "2027 year of assessment (1 March 2026 - 28 February 2027)"

BRACKETS = [  # (lower bound exclusive, upper bound inclusive, base tax, marginal rate)
    (0, 245_100, 0, 0.18),
    (245_100, 383_100, 44_118, 0.26),
    (383_100, 530_200, 79_998, 0.31),
    (530_200, 695_800, 125_599, 0.36),
    (695_800, 887_000, 185_215, 0.39),
    (887_000, 1_878_600, 259_783, 0.41),
    (1_878_600, float("inf"), 666_339, 0.45),
]
REBATES = {"primary": 17_820, "secondary": 9_765, "tertiary": 3_249}
THRESHOLDS = {"under_65": 99_000, "65_to_74": 153_250, "75_plus": 171_300}
INTEREST_EXEMPTION = {"under_65": 23_800, "65_plus": 34_500}
MEDICAL_CREDIT = {"main": 376, "first_dependant": 376, "additional": 254}  # per month
RETIREMENT_CAP, RETIREMENT_PCT = 430_000, 0.275
TFSA_ANNUAL, TFSA_LIFETIME, TFSA_PENALTY = 46_000, 500_000, 0.40
CGT = {"annual_exclusion": 50_000, "death_exclusion": 440_000, "primary_residence": 3_000_000, "inclusion": 0.40}
DIVIDENDS_TAX = 0.20
RATE_PER_KM = 4.95
SUBSISTENCE = {"meals_and_incidentals": 595, "incidentals_only": 184}
DONATIONS_EXEMPT = 150_000
WITHDRAWAL = [(0, 27_500, 0, 0.0), (27_500, 726_000, 0, 0.18), (726_000, 1_089_000, 125_730, 0.27),
              (1_089_000, float("inf"), 223_740, 0.36)]
RETIREMENT_LUMP = [(0, 550_000, 0, 0.0), (550_000, 770_000, 0, 0.18), (770_000, 1_155_000, 39_600, 0.27),
                   (1_155_000, float("inf"), 143_550, 0.36)]


def _table(amount: float, table) -> float:
    for lo, hi, base, rate in table:
        if amount <= hi:
            return base + rate * max(0.0, amount - lo)
    raise ValueError(amount)


def rebate(age: int) -> int:
    r = REBATES["primary"]
    if age >= 65:
        r += REBATES["secondary"]
    if age >= 75:
        r += REBATES["tertiary"]
    return r


def normal_tax(taxable_income: float, age: int, medical_credits: float = 0.0) -> float:
    """Tax payable for the year after rebates and medical credits, never below zero."""
    gross = _table(max(0.0, taxable_income), BRACKETS)
    return max(0.0, gross - rebate(age) - medical_credits)


def medical_scheme_credit(members: int, months: int = 12) -> float:
    """Section 6A: members = taxpayer plus dependants on the scheme."""
    if members <= 0:
        return 0.0
    per_month = MEDICAL_CREDIT["main"] + (MEDICAL_CREDIT["first_dependant"] if members >= 2 else 0) \
        + MEDICAL_CREDIT["additional"] * max(0, members - 2)
    return per_month * months


def additional_medical_credit(age: int, disabled: bool, contributions: float, out_of_pocket: float,
                              scheme_credit: float, taxable_income: float) -> float:
    """Section 6B additional medical expenses tax credit."""
    if age >= 65 or disabled:
        return max(0.0, 0.333 * (max(0.0, contributions - 3 * scheme_credit) + out_of_pocket))
    base = max(0.0, contributions - 4 * scheme_credit) + out_of_pocket - 0.075 * taxable_income
    return max(0.0, 0.25 * base)


def taxable_interest(interest: float, age: int) -> float:
    return max(0.0, interest - INTEREST_EXEMPTION["65_plus" if age >= 65 else "under_65"])


def retirement_deduction(contributions: float, remuneration: float, taxable_income_before: float) -> float:
    """Section 11F, simplified: 27.5% of the greater of remuneration and taxable income, capped at R430 000
    (taxable income here is before this deduction and before any taxable capital gain)."""
    limit = min(RETIREMENT_CAP, RETIREMENT_PCT * max(remuneration, taxable_income_before))
    return min(contributions, limit, taxable_income_before)


def taxable_capital_gain(net_gain: float, death_year: bool = False) -> float:
    excl = CGT["death_exclusion"] if death_year else CGT["annual_exclusion"]
    return max(0.0, net_gain - excl) * CGT["inclusion"]


def tfsa_penalty(contributed_this_year: float) -> float:
    return max(0.0, contributed_this_year - TFSA_ANNUAL) * TFSA_PENALTY


def withdrawal_lump_tax(amount: float) -> float:
    """Pre-retirement lump sum withdrawal, assuming no earlier lump sums."""
    return _table(amount, WITHDRAWAL)


def retirement_lump_tax(amount: float) -> float:
    """Lump sum at retirement or severance, assuming no earlier lump sums."""
    return _table(amount, RETIREMENT_LUMP)


def taxable_travel_reimbursement(km: float, rate_paid: float) -> float:
    """Reimbursive travel: the part above R4.95/km is taxable (simplified: no other compensation)."""
    return max(0.0, rate_paid - RATE_PER_KM) * km


# ---------------------------------------------------------------- companies, trusts, investments
COMPANY_RATE = 0.27                       # years of assessment ending 1 April 2026 - 31 March 2027
SBC = [(0, 99_000, 0, 0.0), (99_000, 365_000, 0, 0.07), (365_000, 550_000, 18_620, 0.21),
       (550_000, float("inf"), 57_470, 0.27)]
TURNOVER = [(0, 600_000, 0, 0.0), (600_000, 950_000, 0, 0.01), (950_000, 1_400_000, 3_500, 0.02),
            (1_400_000, float("inf"), 12_500, 0.03)]
TURNOVER_MAX = 2_300_000                  # qualifying turnover limit from 1 March 2026 (was R1 million)
TRUST_RATE = 0.45                         # trusts other than special trusts
INCLUSION = {"individual": 0.40, "special_trust": 0.40, "company": 0.80, "trust": 0.80}
ASSESSED_LOSS_FLOOR, ASSESSED_LOSS_PCT = 1_000_000, 0.80
VAT_RATE = 0.15


def company_tax(taxable_income: float) -> float:
    return max(0.0, taxable_income) * COMPANY_RATE


def sbc_tax(taxable_income: float) -> float:
    """Small business corporation (s12E), years of assessment ending 1 April 2026 - 31 March 2027."""
    return _table(max(0.0, taxable_income), SBC)


def turnover_tax(turnover: float) -> float:
    """Micro business turnover tax (Sixth Schedule); only for qualifying turnover up to R2.3 million."""
    if turnover > TURNOVER_MAX:
        raise ValueError("turnover above R2.3 million does not qualify for turnover tax")
    return _table(max(0.0, turnover), TURNOVER)


def trust_tax(taxable_income: float, special: bool = False) -> float:
    """Special trusts use the individual table without rebates; other trusts pay a flat 45%."""
    if special:
        return _table(max(0.0, taxable_income), BRACKETS)
    return max(0.0, taxable_income) * TRUST_RATE


def taxable_gain(net_gain: float, person: str = "individual", death_year: bool = False) -> float:
    """Taxable capital gain. Annual exclusion only for individuals and special trusts."""
    excl = 0.0
    if person in ("individual", "special_trust"):
        excl = CGT["death_exclusion"] if death_year else CGT["annual_exclusion"]
    return max(0.0, net_gain - excl) * INCLUSION[person]


def assessed_loss_setoff(taxable_income_before: float, balance_brought_forward: float) -> float:
    """Companies (s20(1)(a)): set-off limited to the greater of R1 million and 80% of taxable income."""
    cap = max(ASSESSED_LOSS_FLOOR, ASSESSED_LOSS_PCT * max(0.0, taxable_income_before))
    return min(balance_brought_forward, cap, max(0.0, taxable_income_before))


def dividends_tax(amount: float) -> float:
    return amount * DIVIDENDS_TAX


def vat_in_inclusive_price(price_incl: float) -> float:
    return price_incl * VAT_RATE / (1 + VAT_RATE)


# ---------------------------------------------------------------- mining royalty (Act 28 of 2008, s4)
def royalty_rate(ebit: float, gross_sales: float, refined: bool) -> float:
    """Royalty percentage: 0.5 + EBIT / (gross sales x 12.5 refined or 9 unrefined) x 100,
    at least 0.5% and at most 5% (refined) or 7% (unrefined)."""
    k, cap = (12.5, 5.0) if refined else (9.0, 7.0)
    pct = 0.5 + max(0.0, ebit) / (gross_sales * k) * 100
    return min(cap, max(0.5, pct))


def royalty(ebit: float, gross_sales: float, refined: bool) -> float:
    return gross_sales * royalty_rate(ebit, gross_sales, refined) / 100


# ---------------------------------------------------------------- corporate advisory
WHT = {"dividends": 0.20, "interest": 0.15, "royalties": 0.15}   # domestic rates on payments to non-residents;
                                                                 # tax treaties may reduce them
STT_RATE = 0.0025                                                # securities transfer tax
R_AND_D_UPLIFT = 1.50                                            # s11D: 150% of qualifying R&D expenditure
S12C_MANUFACTURING = [0.40, 0.20, 0.20, 0.20]                    # new and unused manufacturing plant
S13QUIN_RATE = 0.05                                              # commercial buildings, a year
INTEREST_LIMIT_PCT = 0.30                                        # s23M: 30% of adjusted taxable income (tax EBITDA)
GMT_MIN_RATE, GMT_REVENUE_EUR = 0.15, 750_000_000                # global minimum tax (Pillar Two)


def withholding_tax(amount: float, kind: str, treaty_rate: float | None = None) -> float:
    """Final withholding tax on dividends, interest or royalties paid to a non-resident."""
    rate = WHT[kind] if treaty_rate is None else min(WHT[kind], treaty_rate)
    return amount * rate


def securities_transfer_tax(consideration: float, market_value: float | None = None) -> float:
    return max(consideration, market_value or 0.0) * STT_RATE


def r_and_d_deduction(qualifying_expenditure: float) -> float:
    return qualifying_expenditure * R_AND_D_UPLIFT


def s12c_schedule(cost: float) -> list[float]:
    return [cost * p for p in S12C_MANUFACTURING]


def s23m_limit(adjusted_taxable_income: float, interest_received: float = 0.0,
               other_interest_incurred: float = 0.0) -> float:
    """Simplified s23M cap on interest to a creditor in a controlling relationship that is not taxed on it:
    interest received + 30% of adjusted taxable income (tax EBITDA) - other interest incurred.
    The excess carries forward (five years). Edge cases need the full section."""
    return max(0.0, interest_received + INTEREST_LIMIT_PCT * max(0.0, adjusted_taxable_income)
               - other_interest_incurred)


def gmt_top_up(jurisdiction_etr: float, excess_profit: float) -> float:
    """Global minimum tax top-up for one jurisdiction: (15% - ETR) x excess profit (after substance carve-out)."""
    return max(0.0, GMT_MIN_RATE - jurisdiction_etr) * max(0.0, excess_profit)


# ---------------------------------------------------------------- private capital and non-profits
PBO_BASIC_EXEMPTION_FLOOR, PBO_BASIC_EXEMPTION_PCT = 200_000, 0.05   # s10(1)(cN)(ii)(dd)
DONATION_DEDUCTION_PCT = 0.10                                          # s18A: 10% of taxable income
HYBRID_EQUITY_YEARS = 3                                                # s8E: redemption within 3 years


def pbo_taxable_trading(other_trading_receipts: float, total_receipts: float) -> float:
    """PBO trading receipts that are not integral, occasional or approved: exempt up to the greater of
    R200 000 and 5% of total receipts; the rest is taxable (before deductions)."""
    exempt = max(PBO_BASIC_EXEMPTION_FLOOR, PBO_BASIC_EXEMPTION_PCT * total_receipts)
    return max(0.0, other_trading_receipts - exempt)


def s18a_deduction(donations: float, taxable_income_before: float) -> tuple[float, float]:
    """Deduction for donations to s18A-approved organisations: capped at 10% of taxable income (before the
    deduction); the excess carries forward. Returns (deductible now, carried forward)."""
    now = min(donations, DONATION_DEDUCTION_PCT * max(0.0, taxable_income_before))
    return now, donations - now


def s12j_exit_gain(proceeds: float) -> float:
    """Section 12J venture capital shares: base cost is deemed nil, so the whole proceeds are a capital gain."""
    return proceeds


def is_hybrid_equity_by_redemption(years_to_compulsory_redemption: float) -> bool:
    """Simplified s8E test: a share redeemable (or puttable) within three years is a hybrid equity instrument,
    so its dividends are taxed as income. The full section has further limbs."""
    return years_to_compulsory_redemption <= HYBRID_EQUITY_YEARS


# ---------------------------------------------------------------- retirement funds and two-pot
SEED_PCT, SEED_CAP = 0.10, 30_000          # once-off, from the vested component at 31 August 2024
SAVINGS_MIN_WITHDRAWAL = 2_000             # one savings withdrawal per fund per tax year
ANNUITISATION_DE_MINIMIS = 360_000         # from 1 March 2026 (was R247 500); cumulative across the retirement
                                           # component and the non-vested part of the vested component
LIVING_ANNUITY_COMMUTE = 150_000           # from 1 March 2026 (was R125 000); per insurer or fund
LIVING_ANNUITY_DRAWDOWN = (0.025, 0.175)   # annual income between 2.5% and 17.5% of the capital


def seed_capital(vested_value_31_aug_2024: float) -> float:
    return min(SEED_PCT * vested_value_31_aug_2024, SEED_CAP)


def savings_withdrawal_tax(withdrawal: float, other_taxable_income: float, age: int) -> float:
    """Two-pot savings withdrawal benefit: added to taxable income and taxed at marginal rates
    (the extra tax it causes), not on the lump sum tables."""
    if withdrawal < SAVINGS_MIN_WITHDRAWAL:
        raise ValueError("the minimum savings withdrawal is R2 000")
    return normal_tax(other_taxable_income + withdrawal, age) - normal_tax(other_taxable_income, age)


def retirement_lump_tax_cumulative(amount: float, earlier_lumps: float = 0.0,
                                   disallowed_contributions: float = 0.0) -> float:
    """Retirement or severance lump sum on the retirement table, aggregated with earlier lump sums (from
    retirement since 1 October 2007, withdrawals since 1 March 2009, severance since 1 March 2011):
    tax on (earlier + this) minus tax on earlier. Contributions never deducted reduce this lump sum first."""
    taxable = max(0.0, amount - disallowed_contributions)
    return _table(earlier_lumps + taxable, RETIREMENT_LUMP) - _table(earlier_lumps, RETIREMENT_LUMP)


def may_commute_in_full(retirement_interest: float) -> bool:
    return retirement_interest <= ANNUITISATION_DE_MINIMIS
