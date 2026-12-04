# SA Tax Assistant: scope (draft for approval)

A small open model that answers South African **income tax** questions (individuals, investments, trusts,
companies and selected industry regimes) for the **2026/27 tax year** (1 March 2026 to 28 February 2027;
for companies, years of assessment ending 1 April 2026 to 31 March 2027) the way a careful tax practitioner would: it looks
up the law, calls a calculator for every number, cites the section it relied on, says when it isn't sure,
and declines what is out of scope. Research and education only, not tax advice. Built with AI assistance
(Claude).

## What it covers (scope v2, widened at the owner's request)

**Tier 1: full depth** (calculator functions and broad test coverage)

- **Individuals:** tax tables, rebates, thresholds, medical credits, retirement contributions, lump sums and
  two-pot withdrawals, allowances, donations deduction, provisional tax basics.
- **Investments:** interest exemption, dividends and dividends tax, foreign dividends, capital gains (shares,
  homes, year of death), tax-free savings.
- **Trusts:** the 45% rate, special trusts, the conduit principle (s25B), attribution rules (s7), CGT for
  trusts.
- **Companies:** the 27% rate, small business corporations, turnover tax, assessed losses (80% rule), CGT for
  companies, dividends tax, provisional tax.
- **Donations tax and estate duty:** headline rules.

**Tier 2: industry and other regimes** (headline rules, key formulas, retrieval-led)

- **Mining:** the royalty formulas (refined and unrefined), capital expenditure and ring-fencing (s15, s36),
  rehabilitation funds (s37A). The gold mining formula is answered from retrieval and flagged for
  specialist checking.
- **Farming:** the First Schedule basics.
- **Incentives:** R&D (s11D), special economic zones (s12R), learnerships (s12H), renewable energy (s12B).
- **VAT basics:** rate, registration thresholds, VAT in a price. Full VAT compliance stays out.

**Out of scope:** customs and excise, transfer pricing, controlled foreign companies, the global minimum tax,
payroll beyond the basics, disputes and audits, and any year other than 2026/27 except to say that the year
differs. These get a short "outside my scope" answer and a pointer to SARS or a registered tax practitioner.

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

- **Test set:** about 250 questions, roughly:

  | Area | Questions |
  |---|---|
  | Individuals | 90 |
  | Investments | 30 |
  | Trusts | 25 |
  | Companies | 40 |
  | Mining, farming, incentives and VAT basics | 40 |
  | Uncertainty, refusal and wrong-year questions | 25 |

  Written and checked by hand from the official sources, then frozen and committed before any training data
  is generated. A 43-question sample is in `eval/sample_v0.jsonl`.
- **Categories:** facts; calculations; applying a rule; uncertainty; refusal and scope; wrong-year traps.
- **Scoring:**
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

## Known limits

- One tax year; the sources must be refreshed after each February Budget.
- Tier 2 regimes are covered at headline level; detailed mining, farming and incentive computations need a
  specialist, and the assistant says so.
- Simplified calculator rules where the law has edge cases (for example, earlier lump sums and carried-
  forward retirement contributions); the assistant says when a case needs those.
- Synthetic training data inherits the generator's blind spots; the hand-written test set is the check.
