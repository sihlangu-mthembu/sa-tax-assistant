# SA Tax Assistant

A small open model, fine-tuned to answer South African income tax questions for the 2026/27 tax year the way a
careful practitioner would: it retrieves the law, calls a calculator for every number, cites its sources, flags
uncertainty and declines what is out of scope. **Research and education only, not tax advice.**

Status: scope and test-set sample drafted ([SCOPE.md](SCOPE.md), [eval/SAMPLE.md](eval/SAMPLE.md)).
The test set is frozen before any training data is generated.

| Path | What |
|---|---|
| `taxcalc/y2027.py` | Reference calculator, 2027 year of assessment, figures checked against SARS ([sources](sources/SOURCES.md)) |
| `eval/` | Test-set sample and the script that computes its answers |
| `sources/` | Official sources used for retrieval (downloaded by script, not committed) |

Built with AI assistance (Claude).
