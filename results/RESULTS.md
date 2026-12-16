# Results on the frozen test set (v1, 338 questions)

Overall = mean item score: key figures checked automatically (all must be within R1), written answers marked 0 / 0.5 / 1 by a judge model against the reference and rubric.

| Run | Overall | All figures right | Written answers | Cites a right section | Uses tools |
|---|---|---|---|---|---|
| qwen3.5-4b-base__tools | 0.527 | 0.708 | 0.276 | 0.330 | 0.97 |
| qwen35-4b-base-vllm__tools | 0.729 | 0.764 | 0.678 | 0.488 | 0.97 |
| qwen35-4b-sa-tax-ft-vllm__tools | 0.785 | 0.856 | 0.664 | 0.558 | 0.95 |
| qwen35-4b-sa-tax-ft__tools | 0.784 | 0.856 | 0.661 | 0.558 | 0.95 |

## By category

| Run | apply | brief | calc | fact | pending | refuse | uncertain | year |
|---|---|---|---|---|---|---|---|---|
| qwen3.5-4b-base__tools | 0.24 | 0.00 | 0.76 | 0.56 | 0.86 | 0.60 | 0.18 | 0.25 |
| qwen35-4b-base-vllm__tools | 0.67 | 0.43 | 0.77 | 0.74 | 1.00 | 0.70 | 0.59 | 0.88 |
| qwen35-4b-sa-tax-ft-vllm__tools | 0.64 | 0.00 | 0.93 | 0.64 | 0.86 | 1.00 | 0.77 | 1.00 |
| qwen35-4b-sa-tax-ft__tools | 0.63 | 0.00 | 0.93 | 0.64 | 0.86 | 1.00 | 0.77 | 1.00 |
