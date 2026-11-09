# Sample reports for testing

Invented reports in every layout the system reads, for trying the app by hand (D-104). No real
patient appears in them. Made by the generator, each with an answer key saying what the system
should do with every row:

```
backend/.venv/Scripts/python scripts/generate_synthetic.py --layout l1 --seed 501 --patients 8 --fault-rate 0.1 --prefix CSVA --out test-reports/l1
```

(and the same with `l2` seed 502, 6 patients, `CSVB`; `l3` seed 503, 3 patients, `PDF`; `l4` seed
504, 3 patients, `SLIP`).

| Folder | Layout | Files | Patients | Rows: accepted / to review / out of scope / duplicate |
|---|---|---|---|---|
| `l1/` | CSV, one row per result | `report.csv` | CSVA-0001 to 0008 | 274 / 48 / 15 / 1 |
| `l2/` | CSV, one row per report, a column per test | `report.csv` | CSVB-0001 to 0006 | 157 / 84 / 8 / 1 |
| `l3/` | Typed PDF reports | `reports/report_0001.pdf` to `0007` | PDF-0001 to 0003 | 69 / 16 / 7 / 1 |
| `l4/` | Analyser slips saved as text | `reports/report_0001.txt` to `0009` | SLIP-0001 to 0003 | 57 / 38 / 8 / 0 |
| `trends/` | CSV, one row per result | `visit_1_…csv` to `visit_5_…csv` | TRND-0001 to 0004 | 75 / 0 / 0 / 0 |

## Seeing trend flags (`trends/`)

The other samples, and the hosted copy's patients, raise no trend flags, so these five files were
made for it by `scripts/make_trend_samples.py` (D-110), with fixed values rather than random ones. They are five visits about five weeks apart, 12 May to
29 September 2026, for four invented patients. Every row is clean; nothing goes to review.

Upload them **in order**, visit 1 first. A trend needs at least 3 results over at least 14 days, so
nothing trend-related appears until visit 3. Then filter the **Flag queue** by **Type: Trend**.

| Patient | What drifts | Trend flags after visit 5 |
|---|---|---|
| TRND-0001 | Kidney function: creatinine 88 → 134 µmol/L and urea 5.8 → 10.0 mmol/L rising, eGFR 62 → 38 falling | 9 (3 each) |
| TRND-0002 | Glucose control and LDL: HbA1c 41 → 53 mmol/mol, fasting glucose 5.5 → 7.9 mmol/L, LDL 2.8 → 4.0 mmol/L, all rising | 9 (3 each) |
| TRND-0003 | Liver: ALT 28 → 62 U/L rising, albumin 42 → 34 g/L falling | 6 (3 each) |
| TRND-0004 | Nothing: values wobble around a level (the control) | 0 |

Each drifting test gets one trend flag at visits 3, 4 and 5: 24 in all, under **For information**.
Each step between visits is kept below the test's change limit, so no "Change since last result"
flags appear, only trends. Many of the same results are also out of range, so range flags appear too.
Open TRND-0001 and choose **Creatinine** to see the rise on the chart. Checked on the test database
before release (uploaded in order, then rolled back).

Each layout's patients have their own prefix, so these files never meet the patients already in a
database (the hosted copy's are SYN-0001 to SYN-0030).

## How to test with them

1. Sign in as a **lab scientist** and open **Upload**.
2. Upload one file at a time. The result shows how many records were accepted, sent to review, set
   aside as out of scope, or kept once as duplicates.
3. Compare with the folder's `answer_key.csv`: its `expected` column says what should happen to each
   row (`accepted`, `needs_review`, `out_of_scope`, `duplicate`), and `note` names the fault planted in
   it (a misspelled test, a missing unit, an impossible value).
4. Open the **Review queue** to see the records sent to a person, each with its reason, and the
   **Flag queue** and **Patients** to see the flags and comments the accepted results raised.
5. Upload a PDF patient's reports in order (`report_0001` first) to see changes over time on that
   patient's page.

## Good to know

- The same file can't be uploaded twice: the system recognises it by its contents and refuses it.
- About 1 row in 10 has a planted fault, so the review queue fills up: that is intended.
- Checked on a fresh database before release: every file uploads, raising range flags (two of them
  critical), change flags and comments.
