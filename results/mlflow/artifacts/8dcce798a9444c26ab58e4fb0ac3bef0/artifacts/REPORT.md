# SA Tax Assistant: results

Base model: `Qwen/Qwen3.5-4B`. Fine-tuned adapter: `EmperiusG/sa-tax-assistant-lora`. Test set: 338 questions, frozen before any training data existed (`eval/FROZEN.md`). Research and education only, not tax advice. Built with AI assistance (Claude).

## Headline

| System | Overall | All key figures right | Written answers (judge) | Cites a right section | Uses tools |
|---|---|---|---|---|---|
| Small model + retrieval + calculator | 52.7% | 70.8% | 27.6% | 33.0% | 97.0% |
| Fine-tuned small model + retrieval + calculator | 78.4% | 85.6% | 66.1% | 55.8% | 95.3% |

The same model **without** retrieval and the calculator got every key figure right on **19.0%** of the 195 figure
questions (figures-only scoring), so the tools take it from 19.0% to 70.8% and fine-tuning to 85.6%.

**Weak spot:** neither version passes any of the 7 long adviser briefs (multi-issue memos on deals, pharma and
private capital). The fine-tuned answers find the right area but cover too few of the issues the marking scheme expects.

## By question type

| Type | Small model + retrieval + calculator | Fine-tuned small model + retrieval + calculator |
|---|---|---|
| Calculations | 75.8% | 92.6% |
| Facts | 55.7% | 64.3% |
| Applying a rule | 23.8% | 63.3% |
| Adviser briefs | 0.0% | 0.0% |
| Uncertainty | 18.2% | 77.3% |
| Refusal and scope | 60.0% | 100.0% |
| Wrong-year traps | 25.0% | 100.0% |
| Proposed vs enacted law | 85.7% | 85.7% |

## By area

| Area | Small model + retrieval + calculator | Fine-tuned small model + retrieval + calculator |
|---|---|---|
| agriculture | 0.0% | 33.3% |
| asset management | 16.7% | 50.0% |
| behaviour | 44.4% | 92.6% |
| capital allowances | 50.0% | 75.0% |
| company | 64.3% | 89.3% |
| construction | 33.3% | 25.0% |
| cross-border | 61.1% | 83.3% |
| deals | 40.0% | 60.0% |
| energy | 66.7% | 100.0% |
| financial services | 20.0% | 40.0% |
| investment | 46.2% | 84.6% |
| manufacturing | 33.3% | 100.0% |
| mining | 33.3% | 95.8% |
| non-profit | 57.7% | 73.1% |
| pending law | 100.0% | 75.0% |
| personal | 67.4% | 80.9% |
| pharma | 40.0% | 30.0% |
| private capital | 13.2% | 68.4% |
| real estate | 0.0% | 100.0% |
| retirement | 58.8% | 83.8% |
| technology | 66.7% | 50.0% |
| trust | 56.2% | 78.1% |
| vat | 80.0% | 90.0% |

## Training

- Examples: 1673; epochs: 2; learning rate: 0.0002; QLoRA r=16, alpha=32, all attention and MLP projections; loss on assistant turns only.
- Hardware: Kaggle free tier, one NVIDIA T4 (16 GB), about 11 hours.
- Training loss: 8.267 at the start, 1.522 at the end.

## How it was measured

- Calculation and fact questions: every key figure must appear in the answer within R1 (or 0.01 for rates).
- Written answers (rules, briefs, refusals, uncertainty, wrong year, proposed law): marked 0, 0.5 or 1 by gemini-3.1-flash-lite / gemini-3.1-flash-lite-preview (split by question) against an expert reference and a per-question rubric.
- Same retrieval index, calculator, prompt and step limit for every system.

## Limits

- The knowledge cards and the test set were written by the same project; the comparison between systems is fair (they share the knowledge base), but absolute scores would be lower on a different knowledge base.
- The judge is a model and can be wrong; figure-based items are checked automatically.
- One tax year (2026/27). Not tax advice.
