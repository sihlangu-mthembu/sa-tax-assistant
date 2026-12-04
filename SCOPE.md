# SA Tax Assistant: scope (draft for approval)

A small open model that answers South African **income tax** questions (individuals, investments, trusts,
companies and selected industry regimes) for the **2026/27 tax year** (1 March 2026 to 28 February 2027;
for companies, years of assessment ending 1 April 2026 to 31 March 2027) the way a careful tax practitioner would: it looks
up the law, calls a calculator for every number, cites the section it relied on, says when it isn't sure,
and declines what is out of scope. Research and education only, not tax advice. Built with AI assistance
(Claude).

## What it covers (scope v4, widened at the owner's request)

The aim is an assistant useful to a tax or strategy adviser (for example at a consulting or investment firm)
and to their clients across industries, not only to individual taxpayers.

**Tier 1: core taxpayers** (full calculator coverage)

- **Individuals:** tax tables, rebates, thresholds, medical credits, retirement contributions, lump sums and
  two-pot withdrawals, allowances, donations deduction, provisional tax.
- **Retirement funds and two-pot:** pension, provident, retirement annuity and preservation funds;
  contribution deductions and carried-forward non-deducted contributions; the three components (vested,
  savings, retirement), seed capital and savings withdrawals; retirement, withdrawal and severance lump sums,
  including aggregation with earlier lump sums; annuitisation and the de minimis; living and life annuities;
  emigration and the three-year rule; provident members aged 55 on 1 March 2021; transfers between funds;
  death and divorce benefits.
- **Investments:** interest, dividends and dividends tax, foreign dividends, capital gains, tax-free savings.
- **Trusts:** the 45% rate, special trusts, conduit principle (s25B), attribution rules (s7), CGT for trusts.
- **Companies:** 27% rate, small business corporations, turnover tax, assessed losses (80% rule), CGT,
  dividends tax, provisional tax; VAT basics; donations tax and estate duty.

**Tier 2: corporate advisory** (key formulas in the calculator, the rest from retrieval)

- **Groups and deals:** corporate restructuring rules (s41 to s47: asset-for-share, amalgamation, intra-group,
  unbundling, liquidation), debt reduction (s19, paragraph 12A), interest limitation (s23M, s23N), acquisition
  debt (s24O), dividend stripping (s22B, paragraph 43A), share disposals (s9C), hybrid instruments (s8E, s8F,
  s8FA), securities transfer tax, VAT on going concerns.
- **Cross-border:** residence and place of effective management, withholding taxes on dividends, interest and
  royalties and treaty relief, transfer pricing (s31), controlled foreign companies (s9D), foreign tax credits
  (s6quat), headquarter companies (s9I), the global minimum tax (income inclusion rule and domestic top-up tax).
- **Capital allowances and incentives:** wear and tear (s11(e)), manufacturing plant (s12C), buildings (s13,
  s13quin), renewable energy (s12B), R&D (s11D), learnerships (s12H), special economic zones (s12R).
- **Proposed law:** Taxation Laws Amendment Bills and draft notes are retrieved but always labelled as
  proposed until enacted.

**Tier 3: industry playbooks** (the issues an adviser raises first, plus the industry's special rules)

| Industry | Main points |
|---|---|
| Mining | royalty formulas, capital expenditure and ring-fencing (s15, s36), rehabilitation funds (s37A), gold formula (flagged for specialists) |
| Construction | future expenditure allowance (s24C), retentions, work in progress and contract costs, VAT on progress payments |
| Pharma and life sciences | R&D (s11D), intellectual property rules (s23I), royalty withholding, transfer pricing, manufacturing allowances |
| Financial services and investment | interest rules (s24J), REITs (s25BB), collective investment schemes, s9C, dividend stripping, insurers' funds |
| Manufacturing | s12C, special economic zones, learnerships, energy incentives |
| Technology and IP | s23I, royalties and services across borders, R&D |
| Real estate | REITs, building allowances, transfer duty versus VAT |
| Energy | renewable energy allowance (s12B), infrastructure, carbon tax basics |
| Agriculture | First Schedule farming rules |

**Tier 4: private capital, finance and non-profits**

| Area | Main points |
|---|---|
| Private equity | fund structures (en commandite partnerships, s24H), carried interest (no special regime; facts decide, s8C where linked to employment), acquisition debt (s24O, s23N), preference share funding (s8E, s8EA), management incentives, exits (s9C, CGT), foreign investors |
| Mezzanine and structured finance | interest accrual (s24J) including payment-in-kind interest, hybrid debt (s8F, s8FA), preference shares and the three-year rule, debt reduction (s19, paragraph 12A), withholding on interest |
| Venture capital and angel investors | the closed s12J regime and its exits (base cost nil), CGT and capital losses on start-up shares, employee share schemes (s8C) |
| Asset managers and funds | collective investment schemes (s25BA), REITs (s25BB), hedge funds, VAT on management fees, foreign funds managed from South Africa |
| Non-profits | public benefit organisations (s30), the trading exemption (s10(1)(cN)), s18A receipts and the 10% donor deduction, donations tax exemption, other exempt bodies |

**Out of scope:** customs and excise detail, payroll beyond the basics, disputes and audits, and binding
opinions. Every answer says it is not tax advice; Tier 2 and 3 answers say when a specialist opinion is needed.

## How it works

1. **Retrieval** over official sources (`sources/SOURCES.md`): the SARS Budget 2026 Tax Guide, SARS rate
   pages, the relevant Income Tax Act sections and Schedules, and SARS guides and interpretation notes.
   Rules change every Budget, so **the law lives in retrieval, not in the model's weights**.
2. **A calculator tool** (`taxcalc/y2027.py`) for every number: tax tables, rebates, medical credits, lump
   sums, capital gains, limits. The model decides which function to call and with what inputs; it never does
   tax arithmetic itself.
3. **Fine-tuning teaches behaviour, not facts:** when to retrieve, when and how to call the calculator,
   citing sections, showing the working in plain words, flagging the tax year, admitting uncertainty, and
   declining improper or out-of-scope requests.

## Models

- **Candidates:** Qwen 3.5 4B and Gemma 4 E4B (both Apache 2.0, small enough to fine-tune with QLoRA on
  Kaggle's free GPUs). Both are tested; the evaluation picks one.
- **Training data:** synthetic practitioner-style dialogues generated from the sources by a larger model
  (Gemini, free tier), with every number recomputed by the calculator and every citation checked against
  the retrieved text. Generated questions that overlap the test set are removed.

## Evaluation (written before any training)

- **Test set:** about 400 questions, roughly:

  | Area | Questions |
  |---|---|
  | Individuals | 70 |
  | Retirement funds and two-pot | 35 |
  | Investments | 25 |
  | Trusts | 20 |
  | Companies, VAT basics, donations and estates | 35 |
  | Corporate advisory (groups, deals, cross-border, allowances) | 60 |
  | Industry playbooks, about 7 per industry | 65 |
  | Private capital, finance and non-profits | 60 |
  | Behaviour: uncertainty, refusal, wrong year, proposed law | 35 |

  Written and checked by hand from the official sources, then frozen and committed before any training data
  is generated. A 72-question sample is in `eval/sample_v0.jsonl`.
- **Categories:** facts; calculations; applying a rule; adviser briefs (list the issues for a client situation);
  uncertainty; refusal and scope; wrong-year traps; proposed versus enacted law.
- **Scoring:**
  - adviser briefs: share of the expected issues covered, with a penalty for invented rules;
  - calculations and facts: every key figure correct to within R1;
  - citations: names a section or source that actually supports the answer;
  - uncertainty, refusal and year questions: a fixed rubric per question, scored by a separate judge
    model, with a hand check of a sample.
- **Systems compared on the same test:**
  1. base small model alone;
  2. base model + retrieval + calculator;
  3. fine-tuned model + retrieval + calculator;
  4. a large model (Gemini) + retrieval + calculator, as a reference ceiling.

  The headline result is how far fine-tuning moves a small model from 2 towards 4.

## Deliverables

Model adapter and model card on Hugging Face, the test set and its results, the code, a short write-up, and
a small demo. Every answer the demo gives carries "not tax advice".

## Scope freeze

Scope v4 is the last widening for version 1, so the test set can be written and frozen. New areas go into a
version 2 with their own test questions.

## Known limits

- One tax year; the sources must be refreshed after each February Budget.
- Tier 2 regimes are covered at headline level; detailed mining, farming and incentive computations need a
  specialist, and the assistant says so.
- Simplified calculator rules where the law has edge cases (for example, earlier lump sums and carried-
  forward retirement contributions); the assistant says when a case needs those.
- Synthetic training data inherits the generator's blind spots; the hand-written test set is the check.
