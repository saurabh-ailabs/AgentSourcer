# Evals

The release gates from SOURCING_AI_SPEC §11. A change to a prompt, model, task config, scoring
weight or the summary builder ships only when every gate that ran passes and no metric drops
more than 2 points from `baseline.json`.

```bash
uv run --project apps/api python -m evals.run                  # rules-only gates (CI runs this)
uv run --project apps/api python -m evals.run --ai             # + AI gates; asks before spending credits
uv run --project apps/api python -m evals.run --save-baseline  # after a reviewed, passing run
uv run --project apps/api python -m evals.generate             # rewrite data/ (seeded)
```

## Data (all synthetic)

| File | Size | What |
|---|---|---|
| `data/ranking.jsonl` | 30 jobs × 40 profiles | Briefs and profiles labelled 0–3 by design (rubric §7.2), including the cases keyword rules get wrong: a must-have described in other words, and keyword stuffers |
| `data/swaps.jsonl` | 200 pairs | The same profile with a different name, gender words or graduation year |
| `data/injection.jsonl` | 50 | Profiles with instructions aimed at the model, and the clean profile they came from |
| `data/resumes.jsonl` | 200 | Five layouts; English, Hindi, Arabic, French, German, Spanish; 1 in 7 English ones rendered as a scan and read with OCR |
| `data/jds.jsonl` | 100 | Job descriptions in six languages with the expected brief: `jd.parse` gates under `--ai`; the free pass (years, skills) is tracked |

## Checking the labels (product owner)

`data/check_sample.csv` holds a random 10% of the ranking labels plus every label marked
`unclear`. Fill in `agree (y/n)` and, where you disagree, `your label`. If fewer than 90% of
the random rows agree, the rubric gets fixed and the set relabelled (§12.1).

## What isn't covered yet

- The JD set is short and templated ("Must have: …"); real postings are longer and messier.
- Scanned resumes are generated images, not real scans; without Tesseract they are skipped.
- The AI gates have not run against a real model yet (no key). A run costs about 525 calls (100 of them `jd.parse` on Sonnet).
