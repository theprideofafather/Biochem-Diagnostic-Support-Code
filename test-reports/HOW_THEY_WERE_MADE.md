# How the defence test reports were made

Every file here is invented: no real patient appears in any of them. They are a fresh set for the
defence, made with the project's own scripts but with new seeds and new patient prefixes, so none is
the same file as the samples in the project's `docs/sample-reports/` (D-104, D-110, D-148).

Run from the project folder, with the backend's virtual environment:

```
backend/.venv/Scripts/python scripts/generate_synthetic.py --layout l1 --seed 621 --patients 8 --fault-rate 0.1 --prefix DEFA --out test-reports/l1
backend/.venv/Scripts/python scripts/generate_synthetic.py --layout l2 --seed 623 --patients 6 --fault-rate 0.1 --prefix DEFB --out test-reports/l2
backend/.venv/Scripts/python scripts/generate_synthetic.py --layout l3 --seed 616 --patients 3 --fault-rate 0.1 --prefix DEFP --out test-reports/l3
backend/.venv/Scripts/python scripts/generate_synthetic.py --layout l4 --seed 604 --patients 3 --fault-rate 0.1 --prefix DEFS --out test-reports/l4
backend/.venv/Scripts/python scripts/make_trend_samples.py test-reports/trends DEFT
backend/.venv/Scripts/python scripts/make_cough_samples.py test-reports/cough DEFC
```

The same command always writes the same files. The seeds for L1, L2 and L3 were chosen, from twenty
tried for each, so that the demonstration shows a critical value, a possible critical in the review
queue and a change since the last result; the values themselves come from the generator.

| Folder | Layout | Made by | Patients |
|---|---|---|---|
| `l1/` | CSV, one row per result | the synthetic generator, with planted faults | DEFA-0001 to 0008 |
| `l2/` | CSV, one row per visit, a column per test | the synthetic generator, with planted faults | DEFB-0001 to 0006 |
| `l3/` | Typed PDF reports in the five sample-template styles | the synthetic generator, with planted faults | DEFP-0001 to 0003 |
| `l4/` | Analyser slips saved as text | the synthetic generator, with planted faults | DEFS-0001 to 0003 |
| `trends/` | Five visits, fixed values drifting steadily | `make_trend_samples.py` | DEFT-0001 to 0004 |
| `cough/` | Respiratory tests in PDFs and slips; TB tests in a wide CSV | `make_cough_samples.py`, fixed values | DEFC-0001 to 0010 |
| `extra/` | CSV, one row per result | written by hand, fixed values | DEFX-0001 to 0006 |

The trend and cough files tell the same stories as the project's samples (TRND and COUGH), under
new patient numbers: `docs/sample-reports/README.md` describes each patient. What each file should
do, and the counts checked by uploading it, are in `TEST_REPORTS.md` at the top of this folder.

`extra/` was added on 13 November 2026, after a check of what the other files cover: uploaded
together, they never raised five of the 25 comment rules (cholestatic pattern, isolated raised
bilirubin, urea raised with normal creatinine, eGFR 15 or below, triglycerides too high for a
calculated LDL) and had no critical low value. Its six invented patients each show one of these,
with values chosen against the reference ranges in `backend/seeds/reference_ranges.csv`, and its
`answer_key.csv` lists every result. None of its patients or values appears in the project's
`docs/sample-reports/` or in any evaluation.
