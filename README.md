# Second Mark

Independent pricing and early-warning signals for private credit, built from the SEC's
BDC schedule-of-investments data sets.

## Run

```bash
pip install -r requirements.txt
python scripts/run_pipeline.py
```

Downloads Q2 and Q3 2026 SEC BDC data (~160 MB) into `data/raw/`, then writes to `outputs/`:

- `disagreement_2026q3.csv`: same borrower and tranche class, marked far apart by different managers
- `drift_2026q2_to_q3.csv`: per-fund mark changes quarter over quarter, plus new PIK
- `fund_level_2026q3.csv`: one row per borrower, tranche and fund

## Layout

- `secondmark/ingest.py`: download SEC data sets
- `secondmark/positions.py`: clean positions, marks, PIK, tranche class, manager
- `secondmark/entities.py`: match borrowers across lenders (deterministic first pass)
- `secondmark/analytics.py`: disagreement and drift
- `secondmark/agents/`: LLM layer (planned): match review, filing reader, loan memo

## Known limits

Matching is a first pass. Generic one-word names (e.g. "target", "signal") still collide,
and tranche detection is coarse. Every flagged item needs review before it goes to a client.
