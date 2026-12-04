# Test set v1: frozen

`eval/testset_v1.jsonl`: 338 questions, frozen on 4 December 2026 before any training data was generated.

SHA-256: `8653172d8d76c56a5333d64b2271b0933596aeb88c64dd40a4aaf1c5e871fd85`

Training-data generation checks every training question against this file and drops near-duplicates. Any
later change to the test set is a new version (v2) with its own results; v1 results are never re-scored on an
edited file.
